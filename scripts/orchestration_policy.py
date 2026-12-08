"""Versioned coordination behavior, independent of evidence lifecycle contracts."""
from copy import deepcopy
import json
import uuid

from scripts.cao_runtime import locked_repo
from scripts.lifecycle_guard import digest, guard_path, read_guard, verify
from scripts.lifecycle_migration import semantic_work, source_inputs
from scripts.state_store import atomic_json

POLICY = 'provider-owned-v1'


def version(work):
    value = work.get('orchestration_policy', 'legacy')
    if value not in {'legacy', POLICY}:
        raise ValueError('ORCHESTRATION_POLICY_UNSUPPORTED')
    return value


def enabled(work):
    return version(work) == POLICY


def _root(repo, work):
    guard_path(repo, work['id'])
    root = repo / '.orchestrator/orchestration/migrations' / work['id']
    for path in (root, *root.parents):
        if path == repo:
            break
        if path.is_symlink():
            raise ValueError('ORCHESTRATION_MIGRATION_SYMLINK')
    return root


def _latest(repo, work):
    rows = [(p, json.loads(p.read_text())) for p in _root(repo, work).glob('*.json')]
    return max(rows, key=lambda row: (row[1].get('sequence', 0), row[1]['created_at'], row[0].name)) if rows else (None, None)


def preflight(repo, work):
    current = version(work)
    errors = [] if work.get('status') in {'active', 'suspended'} else ['ACTIVE_OR_SUSPENDED_WORK_REQUIRED']
    return {'ok': not errors, 'eligible': not errors, 'work_id': work['id'],
            'from_policy': current, 'to_policy': POLICY, 'errors': errors,
            'source_inputs': source_inputs(repo, work),
            'preserved': ['lifecycle_contract', 'sdd', 'verification', 'requirement', 'resume', 'decisions'],
            'note': 'Policy migration preserves historical exceptions, pending runs and failed evidence.'}


@locked_repo
def migrate(repo, work):
    from scripts.cao_runtime import now
    from scripts.cao_work_store import save_work, load_work, queue_event
    actual = load_work(repo, work['id'])
    if not actual or digest(semantic_work(actual)) != digest(semantic_work(work)):
        raise ValueError('ORCHESTRATION_MIGRATION_PROGRESS_CHANGED')
    report = preflight(repo, actual)
    if not report['eligible']:
        raise ValueError(report['errors'][0])
    path, journal = _latest(repo, actual)
    if enabled(actual):
        if journal and journal['status'] == 'prepared':
            if digest(semantic_work(actual)) != journal['expected_after']:
                raise ValueError('ORCHESTRATION_MIGRATION_RECOVERY_CONFLICT')
            journal['status'] = 'committed'
            atomic_json(path, journal)
        return {'ok': True, 'status': 'unchanged', 'work_id': actual['id']}
    if journal and journal['status'] == 'prepared':
        if (digest(semantic_work(actual)) != journal['before_sha256']
                or report['source_inputs'] != journal['source_inputs']):
            raise ValueError('ORCHESTRATION_MIGRATION_RECOVERY_CONFLICT')
        planned = deepcopy(journal['planned_work'])
        planned['state_revision'] = actual.get('state_revision', 0)
    else:
        path = _root(repo, actual) / (uuid.uuid4().hex + '.json')
        planned = deepcopy(actual)
        planned['orchestration_policy'] = POLICY
        planned['execution_generation'] = int(actual.get('execution_generation', 0)) + 1
        queue_event(planned, {'event': 'cao.orchestration.migrated', 'work_item_id': actual['id'],
                             'from_policy': version(actual), 'to_policy': POLICY})
        journal = {'status': 'prepared', 'created_at': now(), 'sequence': (journal or {}).get('sequence', 0) + 1,
                   'previous_work': deepcopy(actual),
                   'before_sha256': digest(semantic_work(actual)), 'planned_work': deepcopy(planned),
                   'expected_after': digest(semantic_work(planned)), 'source_inputs': report['source_inputs']}
        atomic_json(path, journal)
    save_work(repo, planned)
    journal['status'] = 'committed'
    atomic_json(path, journal)
    return {'ok': True, 'status': 'migrated', 'work_id': actual['id'], 'journal': path.relative_to(repo).as_posix()}


@locked_repo
def rollback(repo, work, *, check=False):
    from scripts.cao_work_store import load_work, save_work, queue_event
    actual = load_work(repo, work['id']) if not check else work
    path, journal = _latest(repo, actual)
    if not journal:
        raise ValueError('ORCHESTRATION_MIGRATION_CHECKPOINT_REQUIRED')
    if journal['status'] == 'rolled_back':
        return {'ok': True, 'status': 'unchanged', 'check_only': check}
    signature = digest(semantic_work(actual))
    if journal['status'] == 'rollback_prepared' and signature == journal['rollback_sha256']:
        if not check:
            journal['status'] = 'rolled_back'
            atomic_json(path, journal)
        return {'ok': True, 'status': 'rolled_back', 'check_only': check}
    if actual.get('status') not in {'active', 'suspended'} or signature != journal['expected_after']:
        raise ValueError('ORCHESTRATION_ROLLBACK_PROGRESS_CHANGED')
    if source_inputs(repo, actual) != journal['source_inputs']:
        raise ValueError('ORCHESTRATION_ROLLBACK_SOURCES_CHANGED')
    if digest(semantic_work(journal['previous_work'])) != journal['before_sha256']:
        raise ValueError('ORCHESTRATION_ROLLBACK_CHECKPOINT_INVALID')
    if check:
        return {'ok': True, 'eligible': True, 'check_only': True, 'work_id': actual['id']}
    restored = deepcopy(journal['previous_work'])
    restored['state_revision'] = actual.get('state_revision', 0)
    restored['execution_generation'] = int(actual.get('execution_generation', 0)) + 1
    queue_event(restored, {'event': 'cao.orchestration.rollback', 'work_item_id': actual['id']})
    journal.update(status='rollback_prepared', rollback_sha256=digest(semantic_work(restored)))
    atomic_json(path, journal)
    save_work(repo, restored)
    journal['status'] = 'rolled_back'
    atomic_json(path, journal)
    return {'ok': True, 'status': 'rolled_back', 'work_id': actual['id']}


def command(args):
    from scripts.cao_runtime import repo_root, ensure_initialized, load_json
    from scripts.cao_work_store import work_path
    from scripts.state_store import repo_transaction
    repo = repo_root(args.repo)
    ensure_initialized(repo)
    preview = args.orchestration_command == 'preflight' or getattr(args, 'check', False)
    from contextlib import nullcontext
    with nullcontext() if preview else repo_transaction(repo):
        wid = args.work or load_json(repo / '.orchestrator/index.json', {}).get('active_work')
        if not wid:
            raise ValueError('NO_WORK_ITEM')
        guard = read_guard(repo, wid)
        work = load_json(work_path(repo, wid), None)
        if not isinstance(work, dict) or work.get('id') != wid:
            raise ValueError('ORCHESTRATION_WORK_INVALID')
        if preview:
            if guard and (guard.get('status') != 'committed'
                          or guard.get('protected') and guard.get('sha256') != digest(work)):
                raise ValueError('LIFECYCLE_GUARD_RECOVERY_REQUIRED')
        else:
            verify(repo, wid, work)
        if args.orchestration_command == 'rollback':
            result = rollback.__wrapped__(repo, work, check=True) if preview else rollback(repo, work)
        else:
            result = preflight(repo, work) if preview else migrate(repo, work)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result['ok'] else 2


def register(sub):
    parser = sub.add_parser('orchestration', help='Inspect or explicitly migrate coordination policy')
    actions = parser.add_subparsers(dest='orchestration_command', required=True)
    for name in ('preflight', 'migrate', 'rollback'):
        action = actions.add_parser(name)
        action.add_argument('--repo', default='.')
        action.add_argument('--work')
        action.add_argument('--check', action='store_true')
        action.set_defaults(fn=command)
