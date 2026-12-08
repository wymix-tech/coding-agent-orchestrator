"""Install and resolve the one project-owned CAO runtime file set."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import uuid
from pathlib import Path

LOCAL = Path('.agents/skills/coding-agent-orchestrator')
MANIFEST = '.cao-installation.json'
SOURCE = Path(__file__).resolve().parents[1]
if not (SOURCE / 'release-manifest.txt').is_file() and not (SOURCE / MANIFEST).is_file():
    SOURCE = Path(sysconfig.get_path('data')) / 'share/coding-agent-orchestrator'
REQUIRED = ('cao', 'SKILL.md', 'scripts/cao.py', 'scripts/cao_cli.py', 'hosts/pi/coding-orchestrator.ts', 'hooks/host-event.sh', 'protocol/work-item.schema.json', 'references/work-intake.md')


def safe_path(repo, path):
    relative = path.relative_to(repo)
    current = repo
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('PROJECT_CAO_SYMLINK_FORBIDDEN: ' + str(current))
    if not path.resolve().is_relative_to(repo.resolve()):
        raise ValueError('PROJECT_CAO_PATH_OUTSIDE_PROJECT')


def validate(root):
    for name in REQUIRED:
        target = root / name
        safe_path(root, target)
        if not target.is_file():
            raise ValueError('PROJECT_CAO_INSTALL_REQUIRED: missing ' + str(target) + '; run cao project-install --repo <project> --apply')
    manifest = root / MANIFEST
    if not manifest.is_file() and not (root / 'release-manifest.txt').is_file():
        raise ValueError('PROJECT_CAO_INSTALL_INCOMPLETE: installation manifest missing')
    files = json.loads(manifest.read_text()).get('files', {}) if manifest.is_file() else release_files(root)
    if files:
        for name in files:
            path = root / name
            safe_path(root, path)
            if not path.is_file():
                raise ValueError('PROJECT_CAO_INSTALL_INCOMPLETE: ' + name)
    return root


def runtime_root(repo):
    repo = Path(repo).resolve()
    # Explicit development entrypoints are used only for CAO's own test/build tools.
    if repo == SOURCE:
        return validate(SOURCE)
    root = repo / LOCAL
    safe_path(repo, root)
    return validate(root)


def release_files(source):
    manifest = source / 'release-manifest.txt'
    if not manifest.is_file():
        installed = source / MANIFEST
        if not installed.is_file():
            raise ValueError('PROJECT_CAO_SOURCE_MANIFEST_MISSING')
        names = list(json.loads(installed.read_text())['files'])
    else:
        includes, excludes = set(), set()
        for row in manifest.read_text().splitlines():
            row = row.strip()
            if not row or row.startswith('#'):
                continue
            excluded = row.startswith('!')
            pattern = row[1:].strip() if excluded else row
            matches = list(source.glob(pattern))
            if not matches and not excluded:
                raise ValueError('PROJECT_CAO_MANIFEST_ENTRY_MISSING: ' + pattern)
            for match in matches:
                for file in ([match] if match.is_file() else match.rglob('*')):
                    if file.is_file():
                        (excludes if excluded else includes).add(file.relative_to(source).as_posix())
        names = sorted(includes - excludes)
    forbidden = {'.git', '.worktrees', '__pycache__', 'node_modules', '.venv', 'tests', 'docs'}
    for name in names:
        path = source / name
        safe_path(source, path)
        if any(part in forbidden or part.endswith('.egg-info') for part in Path(name).parts):
            raise ValueError('PROJECT_CAO_MANIFEST_UNSAFE: ' + name)
    if not set(REQUIRED).issubset(names):
        raise ValueError('PROJECT_CAO_MANIFEST_INCOMPLETE')
    return names


def install(repo, source=SOURCE, *, apply=False, adopt=False):
    from scripts.state_store import atomic_json, repo_transaction
    repo, source = Path(repo).resolve(), Path(source).resolve()
    root = repo / LOCAL
    safe_path(repo, root)
    names = release_files(source)
    files = {name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in names}
    old = json.loads((root / MANIFEST).read_text()) if (root / MANIFEST).is_file() else {}
    owned = old.get('files', {})
    conflicts, unknown = [], []
    if root.exists():
        for path in root.rglob('*'):
            safe_path(repo, path)
            if not path.is_file():
                continue
            name = path.relative_to(root).as_posix()
            if name == MANIFEST:
                continue
            if name not in owned:
                if name not in files:
                    unknown.append(name)
                if name in files and path.read_bytes() != (source / name).read_bytes():
                    conflicts.append(name)
            elif hashlib.sha256(path.read_bytes()).hexdigest() != owned[name] and name in files and path.read_bytes() != (source / name).read_bytes():
                conflicts.append(name)
    result = {'root': str(root), 'files': len(files), 'unknown_preserved': unknown,
              'conflicts': conflicts, 'removed': sorted(set(owned) - set(files)), 'applied': False}
    if not apply:
        return result
    if conflicts and not adopt:
        raise ValueError('PROJECT_CAO_INSTALL_CONFLICT: preview conflicts; use --adopt after reviewing the backup-and-replace file list')
    # Existing unmanifested runtime copies are backed up before adopting the
    # selected runtime paths. Unknown files remain untouched and are reported.
    with repo_transaction(repo):
        backup = repo / '.orchestrator/backups/project-installation' / uuid.uuid4().hex
        root.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.cao-stage-', dir=root.parent) as temporary:
            stage = Path(temporary)
            if root.exists():
                shutil.copytree(root, stage, dirs_exist_ok=True)
            for name in names:
                target = stage / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source / name, target)
            for name in result['removed']:
                target = stage / name
                safe_path(stage, target)
                if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == owned[name]:
                    target.unlink()
            atomic_json(stage / MANIFEST, {'version': 1, 'files': files,
                'digest': hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()})
            validate(stage)
            had_previous = root.exists()
            if had_previous:
                backup.parent.mkdir(parents=True, exist_ok=True)
                os.replace(root, backup)
            try:
                os.replace(stage, root)
            except OSError:
                if had_previous:
                    os.replace(backup, root)
                raise
            if had_previous:
                result['backup'] = str(backup)
        result.update(applied=True, next='Reload the Host once after installation and adapter registration are complete.')
    return result


def command(args):
    result = install(Path(args.repo), Path(args.source), apply=args.apply, adopt=args.adopt)
    if args.apply and args.host:
        # Always run adapter registration from the freshly installed copy.
        response = subprocess.run([sys.executable, str(Path(result['root']) / 'scripts/cao.py'), 'host', 'install', '--repo', str(Path(args.repo).resolve()), '--host', args.host], text=True, capture_output=True,
                                  env={k: v for k, v in os.environ.items() if k != 'CAO_DEVELOPMENT'})
        result['host'] = {'exit_code': response.returncode, 'stdout': response.stdout, 'stderr': response.stderr}
        if response.returncode == 0:
            updated = subprocess.run([sys.executable, str(Path(result['root']) / 'scripts/cao.py'),
                'instructions', 'update', '--repo', str(Path(args.repo).resolve()), '--host', args.host, '--apply'],
                text=True, capture_output=True)
            result['instructions'] = {'exit_code': updated.returncode, 'stdout': updated.stdout, 'stderr': updated.stderr}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result.get('host', {}).get('exit_code') or result.get('instructions', {}).get('exit_code')))


def forward(arguments):
    """Called before domain imports; subprocess inherits stdin/cwd and exit status."""
    args = [a for a in arguments if a not in {'--agent-json', '--compact-json', '--full-json'}]
    if not args or args[0] in {'project-install', '-h', '--help', '--version'}:
        return None
    repo_arg = next((item.split('=', 1)[1] for item in arguments if item.startswith('--repo=')), None)
    if '--repo' in arguments:
        index = arguments.index('--repo') + 1
        if index == len(arguments):
            raise ValueError('PROJECT_CAO_REPO_ARGUMENT_REQUIRED')
        repo_arg = arguments[index]
    repo = Path(repo_arg or os.getcwd()).resolve()
    if repo_arg is None:
        repo = next((p for p in (repo, *repo.parents) if (p / '.orchestrator').is_dir() or (p / '.git').exists()), repo)
    if args[0] in {'init', 'bootstrap'} and repo != SOURCE and not (repo / LOCAL).exists():
        install(repo, SOURCE, apply=True)
    root = runtime_root(repo)
    if root == SOURCE:
        return None
    # A nested invocation may inherit this diagnostic from its parent. The
    # local runtime terminates routing through root == SOURCE above.
    env = {**os.environ, 'CAO_FORWARDED_ROOT': str(root)}
    return subprocess.call([sys.executable, str(root / 'scripts/cao.py'), *arguments], env=env)


def main():
    try:
        forwarded = forward(sys.argv[1:])
        if forwarded is not None:
            return forwarded
        from scripts.cao_cli import main as cli_main
        return cli_main()
    except (OSError, ValueError) as exc:
        print(json.dumps({'ok': False, 'error': str(exc)}))
        return 2
