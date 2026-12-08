"""Exact managed evidence paths; never exclude arbitrary product files."""
from pathlib import Path
import re
import uuid


def resolve(repo, work, value):
    from scripts.path_guard import repo_file, provider_artifact
    from scripts.cao_provider_workflows import provider_output_dirs
    path = repo_file(repo, value)
    name = path.relative_to(repo.resolve()).as_posix()
    lexical = Path(value) if Path(value).is_absolute() else repo / value
    try:
        requested = lexical.relative_to(repo).as_posix()
    except ValueError:
        requested = ''
    if requested.startswith('.orchestrator/evidence/') and name != requested:
        raise ValueError('DERIVED_EVIDENCE_SYMLINK')
    if not name.startswith('.orchestrator/evidence/'):
        return provider_artifact(repo, value, provider_output_dirs(work['sdd']['provider'], repo))
    parts = Path(name).parts
    if (len(parts) != 5 or parts[2] != work['id'] or not parts[3].isdigit()
            or not re.fullmatch(r'event-[a-f0-9]{32}\.json', parts[4])
            or name not in (work.get('sdd') or {}).get('derived_evidence_outputs', [])):
        raise ValueError('DERIVED_EVIDENCE_UNREGISTERED')
    for entry in (lexical, *lexical.parents):
        if entry == repo:
            break
        if entry.is_symlink():
            raise ValueError('DERIVED_EVIDENCE_SYMLINK')
    return path


def allocate(repo, work):
    from scripts.lifecycle_guard import guard_path
    from scripts.cao_work_store import save_work
    guard_path(repo, work['id'])
    name = f'.orchestrator/evidence/{work["id"]}/{work.get("execution_generation", 0)}/event-{uuid.uuid4().hex}.json'
    work.setdefault('sdd', {}).setdefault('derived_evidence_outputs', []).append(name)
    path = resolve(repo, work, name)
    if path.exists():
        raise ValueError('DERIVED_EVIDENCE_EXISTS')
    save_work(repo, work)
    return path


def record(args):
    import json
    from copy import deepcopy
    from scripts.cao_runtime import repo_root, sha256_file
    from scripts.cao_work_store import resolve_work
    from scripts.state_store import repo_transaction, atomic_json
    from scripts.json_inputs import read
    from scripts.lifecycle_contract import inputs
    from scripts.orchestration_policy import enabled
    repo = repo_root(args.repo)
    with repo_transaction(repo):
        work = resolve_work(repo, args.work)
        if not work or not enabled(work) or work.get('status') != 'active':
            raise ValueError('ACTIVE_PROVIDER_OWNED_WORK_REQUIRED')
        path = resolve(repo, work, args.draft)
        if path.relative_to(repo).as_posix() not in work['sdd'].get('derived_evidence_outputs', []):
            raise ValueError('DERIVED_EVIDENCE_DRAFT_REQUIRED')
        original = json.loads(path.read_text())
        if not isinstance(original, dict) or not isinstance(original.get('checks'), list) or not original['checks']:
            raise ValueError('DERIVED_EVIDENCE_DRAFT_INVALID')
        expected = inputs(repo, work)
        if any(original.get(key) != expected[key] for key in ('work_id', 'provider', 'requirement_sha256', 'code_snapshot')):
            raise ValueError('DERIVED_EVIDENCE_STALE')
        body, _ = read(args.input, repo=repo)
        if not isinstance(body, dict) or set(body) - {'checks', 'summary'} or not isinstance(body.get('checks'), list):
            raise ValueError('DERIVED_EVIDENCE_JUDGMENTS_REQUIRED')
        report = deepcopy(original)
        known = {item['id']: item for item in report['checks']}
        seen = set()
        for judgment in body['checks']:
            if (not isinstance(judgment, dict) or set(judgment) - {'id', 'status', 'description'}
                    or judgment.get('id') not in known or judgment['id'] in seen
                    or judgment.get('status') not in {'pending', 'passed', 'failed'}):
                raise ValueError('DERIVED_EVIDENCE_JUDGMENT_INVALID')
            seen.add(judgment['id'])
            if 'description' in judgment and (not isinstance(judgment['description'], str) or not judgment['description'].strip()):
                raise ValueError('DERIVED_EVIDENCE_JUDGMENT_INVALID')
            known[judgment['id']].update(judgment)
        if 'summary' in body:
            if not isinstance(body['summary'], str):
                raise ValueError('DERIVED_EVIDENCE_JUDGMENT_INVALID')
            report['summary'] = body['summary']
        statuses = {item['status'] for item in report['checks']}
        report['status'] = 'failed' if 'failed' in statuses else 'passed' if statuses == {'passed'} else 'pending'
        report['derived_from'] = {'path': path.relative_to(repo).as_posix(), 'sha256': sha256_file(path)}
        output = allocate(repo, work)
        atomic_json(output, report)
        print(json.dumps({'ok': True, 'report': output.relative_to(repo).as_posix(), 'draft': report,
                          'next': 'Bind this immutable revision after confirming all native check results.'}, ensure_ascii=False))
        return 0
