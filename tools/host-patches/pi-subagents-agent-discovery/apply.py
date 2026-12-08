"""Reversible local discovery guidance patch for installed pi-subagents 0.88.0."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

GUIDANCE = ("Use an exact registered agent name, not the host or model name. "
            "Pi does not imply an agent named pi. If the runtime name has not been confirmed "
            "for this project, call subagent({ action: 'list' }) before launching. "
            "Choose from the returned names; use worker only if listed. After Unknown agent, "
            "select a valid returned name instead of retrying the invented name.")
OLD_ENABLE = ("Enabled: subagent. If your tool list includes subagent (possibly prefixed), call it now. "
              "Otherwise, wait for the next user prompt; do not retry now.")
NEW_ENABLE = ("Enabled: subagent. If your tool list includes subagent (possibly prefixed), " + GUIDANCE +
              " Otherwise, wait for the next user prompt; do not retry now.")
OLD_SCHEMA = "One-child agent or management target."
NEW_SCHEMA = ("Exact registered agent name or management target; not a host or model name. "
              "Discover names with action: 'list' before first launch; do not infer pi from the Pi host.")
SOURCE_FILES = {
    'src/extension/tool-activation.js': [
        (OLD_ENABLE, NEW_ENABLE),
        ('Full tools are available on the next model request.', 'Full tools are available on the next model request. ' + GUIDANCE)],
    'src/extension/tool-description.js': [
        ('SAFETY-CRITICAL SUBAGENT GUIDANCE:\n', 'SAFETY-CRITICAL SUBAGENT GUIDANCE:\n- ' + GUIDANCE + '\n')],
    'src/extension/schemas.js': [(OLD_SCHEMA, NEW_SCHEMA)],
    'skills/pi-subagents/SKILL.md': [
        ('## Calls\n', '## Calls\n\n' + GUIDANCE + '\n')],
}

def prepare(root):
    version = json.loads((root / 'package.json').read_text())['version']
    if version != '0.88.0':
        raise ValueError('Unsupported version: ' + version + '; review upstream changes before applying')
    patches = dict(SOURCE_FILES)
    for source_name in ('src/extension/tool-activation.js', 'src/extension/tool-description.js', 'src/extension/schemas.js'):
        # Locate the actual shipped chunks rather than relying on generated filenames.
        for old, new in SOURCE_FILES[source_name]:
            candidates = [path for path in (root / 'bundle').glob('*.js')
                          if old in path.read_text() or new in path.read_text()]
            if len(candidates) != 1:
                raise ValueError('Expected one runtime chunk for ' + source_name)
            patches.setdefault(candidates[0].relative_to(root).as_posix(), []).append((old, new))
    changes = {}
    for name, replacements in patches.items():
        path = root / name
        if path.is_symlink():
            raise ValueError('Refusing symlink: ' + name)
        original = path.read_text()
        updated = original
        for old, new in replacements:
            if new in updated:
                continue
            if updated.count(old) != 1:
                raise ValueError('Unexpected patch context: ' + name)
            updated = updated.replace(old, new, 1)
        if updated != original:
            changes[name] = (path.read_bytes(), updated.encode())
    return changes

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    root = args.root.resolve()
    changes = prepare(root)
    result = {'root': str(root), 'files': sorted(changes), 'applied': args.apply}
    if args.apply and changes:
        backup = Path(tempfile.mkdtemp(prefix='pi-subagents-discovery-backup-', dir='/private/tmp'))
        for name, (original, _) in changes.items():
            path = backup / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(original)
        result['backup'] = str(backup)
        result['original_sha256'] = {name: hashlib.sha256(old).hexdigest() for name, (old, _) in changes.items()}
        written = []
        try:
            for name, (_, updated) in changes.items():
                (root / name).write_bytes(updated)
                written.append(name)
        except BaseException:
            for name in written:
                shutil.copyfile(backup / name, root / name)
            raise
        (backup / 'patch-result.json').write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))

if __name__ == '__main__':
    main()
