"""Durable cross-Work switch journal and write barrier; no product rollback."""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
import json
import uuid

_authorized = ContextVar('cao_operation_writer', default=False)


def root(repo):
    path = repo / '.orchestrator/operations'
    for entry in (path, *path.parents):
        if entry == repo:
            break
        if entry.is_symlink():
            raise ValueError('OPERATION_SYMLINK')
    return path



def operation_path(repo, identity):
    from scripts.runtime_store import identifier
    path = root(repo) / (identifier(identity) + '.json')
    if path.is_symlink():
        raise ValueError('OPERATION_SYMLINK')
    return path

def pending(repo):
    rows = []
    for path in root(repo).glob('*.json'):
        if path.is_symlink():
            raise ValueError('OPERATION_SYMLINK')
        row = json.loads(path.read_text())
        if row.get('status') not in {'committed', 'aborted'}:
            rows.append(row)
    return rows


def barrier(repo):
    if not _authorized.get() and pending(repo):
        raise ValueError('WORK_TRANSITION_PENDING: use cao switch recover --operation <id>')


@contextmanager
def authorized():
    token = _authorized.set(True)
    try:
        yield
    finally:
        _authorized.reset(token)


def semantic(work):
    from scripts.lifecycle_guard import digest
    return digest({k: v for k, v in work.items() if k not in {'state_revision', 'updated_at', 'pending_events'}})


def preview(repo, target_id):
    from scripts.recovery_plan import read_work, plan
    from scripts.cao_defaults import WORK_DIR
    target = read_work(repo, target_id)
    if target['status'] == 'completed':
        raise ValueError('WORK_ITEM_ALREADY_COMPLETED')
    works = [read_work(repo, p.stem) for p in (repo / WORK_DIR).glob('*.json')]
    active = [w for w in works if w['status'] == 'active']
    if len(active) > 1:
        raise ValueError('MULTIPLE_ACTIVE_WORK_ITEMS')
    source = active[0] if active else None
    recovery = plan(repo, target)
    from scripts.project_verification import project_prerequisite
    from scripts.cao_completion import work_sdd_ready
    blockers = []
    if project_prerequisite(repo, target if target.get('project_binding') else None):
        blockers.append('PROJECT_PREPARATION_REQUIRED')
    if not work_sdd_ready(repo, target)[0]:
        blockers.append('SDD_NOT_INSTALLED')
    from scripts.provider_restart import restart_state
    from scripts.cao_providers import detect_current_host
    if not restart_state(repo, detect_current_host())['ready']:
        blockers.append('HOST_RESTART_REQUIRED')
    from scripts.cao_runtime import sha256_file
    if sha256_file(repo / target['requirement']['path']) != target['requirement']['sha256']:
        blockers.append('REQUIREMENT_CHANGED_REANCHOR_REQUIRED')
    active_children = []
    if source:
        from scripts.orchestration_policy import enabled as provider_owned
        from scripts.recovery_plan import plan as recovery_plan
        if recovery_plan(repo, source).get('unresolved_runs'):
            blockers.append('SOURCE_RUN_UNRESOLVED')
        # In-flight host effects are observations, not controllable processes.
        from scripts.host_effects import effects
        unresolved_effects = effects(repo, source['id'], pending_only=True)
        if unresolved_effects and not provider_owned(source):
            blockers.append('SOURCE_HOST_EFFECT_UNRESOLVED')
        from scripts.cao_sessions import list_sessions
        active_children = [{k: row.get(k) for k in ('id', 'host', 'host_session_id', 'parent_session_id', 'last_event_at')} for row in list_sessions(repo)
                           if row.get('kind') == 'subagent' and row.get('status') == 'active' and row.get('work_item_id') == source['id']]
        if active_children and not provider_owned(source):
            blockers.append('SOURCE_CHILD_SESSION_UNRESOLVED')
        if provider_owned(source):
            from scripts.runtime_conflicts import state as conflict_state
            actual = conflict_state(repo, source, operation='activate')
            if not actual['ready'] and not any(name in blockers for name in ('SOURCE_RUN_UNRESOLVED', 'SOURCE_HOST_EFFECT_UNRESOLVED')):
                blockers.append('SOURCE_HOST_EFFECT_UNRESOLVED')
            unresolved_effects = actual['conflicts']
    else:
        unresolved_effects = []
    from scripts.orchestration_policy import enabled as provider_owned
    if provider_owned(target):
        from scripts.runtime_conflicts import state as conflict_state
        actual = conflict_state(repo, target, operation='activate')
        if not actual['ready']:
            if not blockers:
                blockers.append('RUNTIME_WRITE_CONFLICT')
            unresolved_effects = actual['conflicts']
    return {'source': source, 'target': target, 'recovery': recovery,
            'active_children': active_children, 'unresolved_effects': unresolved_effects, 'blockers': blockers, 'ready': not blockers, 'pending_operations': pending(repo)}


def blocked_next(state):
    """Explain the actual blocker, including when there is no active source."""
    code = state['blockers'][0]
    target = state['target']
    source = state['source']
    if code == 'PROJECT_PREPARATION_REQUIRED':
        return state['recovery'].get('next') or 'Inspect cao project inspect and complete project preparation.'
    if code == 'REQUIREMENT_CHANGED_REANCHOR_REQUIRED':
        return ('Inspect changed requirement ' + target['requirement']['path'] + ' for Work ' + target['id']
                + '; preserve the edited candidate and reconcile the anchored requirement before switching.')
    if code == 'HOST_RESTART_REQUIRED':
        return 'Restart the configured host, then retry cao switch --to ' + target['id']
    if code == 'SDD_NOT_INSTALLED':
        return 'Inspect cao status --work ' + target['id'] + ' and complete SDD installation before switching.'
    if source:
        if code == 'SOURCE_HOST_EFFECT_UNRESOLVED':
            return 'Inspect cao runtime effects --work ' + source['id'] + ' --pending'
        if code == 'SOURCE_CHILD_SESSION_UNRESOLVED':
            return 'Inspect cao sessions list --work ' + source['id'] + ' --status active and collect the child execution results.'
        if code == 'SOURCE_RUN_UNRESOLVED':
            return 'Inspect cao runtime runs --work ' + source['id'] + ' and resolve the existing execution before switching.'
    return 'Inspect cao switch --to ' + target['id'] + ' --check --full-json'


def switch(repo, target_id, reason, session=None, host=None):
    from scripts.state_store import repo_transaction, atomic_json
    from scripts.cao_sessions import create_handoff
    from scripts.cao_work_store import load_work, queue_event
    from scripts.project_context import make_binding
    from scripts.cao_snapshot import anchor_verification
    from scripts.cao_runtime import config
    from scripts.lifecycle_guard import digest
    with repo_transaction(repo):
        barrier(repo)
        # Explicit mutation may seal interrupted authorized Work writes before read-only preflight.
        from scripts.cao_defaults import WORK_DIR
        for path in (repo / WORK_DIR).glob("*.json"):
            load_work(repo, path.stem)
        state = preview(repo, target_id)
        source, target = state['source'], state['target']
        if source and source['id'] == target_id:
            if session and host:
                from scripts.cao_sessions import register_session
                register_session(repo, target, session, host, event='resume')
            return {'ok': True, 'status': 'unchanged', 'work_id': target_id}
        if not state['ready']:
            return {'ok': False, 'error': state['blockers'][0], 'blockers': state['blockers'], 'unresolved_effects': state['unresolved_effects'], 'active_children': state['active_children'], 'next': blocked_next(state)}
        if target.get('blockers'):
            return {'ok': False, 'error': 'TARGET_BLOCKERS_UNRESOLVED'}
        from scripts.cao_providers import host_session_identity
        from scripts.cao_sessions import list_sessions, load_session
        explicit_session = bool(session)
        if not session:
            from scripts.control_context import identity as control_identity
            identity = control_identity(repo, target_id)
            env_identity = host_session_identity(host)
            if not identity and env_identity and load_session(repo, env_identity[1], env_identity[0]):
                identity = env_identity
            if identity:
                host, session = identity
        if session:
            observed = load_session(repo, session, host)
            if not observed:
                if not explicit_session or not host:
                    raise ValueError('SWITCH_OBSERVED_COORDINATOR_REQUIRED')
            else:
                if observed.get('kind') != 'primary' or observed.get('work_item_id') not in {None, target_id, (source or {}).get('id')}:
                    raise ValueError('SWITCH_OBSERVED_COORDINATOR_REQUIRED')
                host, session = observed['host'], observed['host_session_id']
        handoff = create_handoff(repo, source, session, host, reason) if source else None
        if source:
            source = load_work(repo, source['id'])
        planned_target = deepcopy(target)
        if target['status'] == 'todo':
            planned_target['project_binding'] = make_binding(repo, target.get('deferred_scopes'))
            anchor_verification(repo, planned_target, config(repo))
            from scripts.review_changes import capture_baseline
            capture_baseline(repo, planned_target)
        if session and host:
            planned_target.setdefault('resume', {})['last_agent'] = host
        from scripts.cao_runtime import now
        planned_target['started_at'] = planned_target.get('started_at') or now()
        planned_target['status'] = 'active'
        planned_target['execution_generation'] = int(target.get('execution_generation', 0)) + 1
        changes = []
        if source:
            after = deepcopy(source)
            after.setdefault('resume', {}).setdefault('pending', []).append('Execution re-anchored to another Work; inspect changed inputs before returning.')
            after['status'] = 'suspended'
            after['execution_generation'] = int(source.get('execution_generation', 0)) + 1
            changes.append({'before': source, 'after': after})
        changes.append({'before': target, 'after': planned_target})
        identity = 'switch-' + uuid.uuid4().hex
        operation = {'version': 1, 'id': identity, 'status': 'prepared', 'reason': reason,
                     'target': target_id, 'source': source['id'] if source else None,
                     'changes': changes, 'handoff_id': handoff['id'] if handoff else None,
                     'session': session, 'host': host,
                     'product_snapshot': (handoff or {}).get('continuity', {}).get('product_snapshot'),
                     'config_fingerprint': digest(config(repo))}
        from scripts.lifecycle_guard import digest
        operation['intent_sha256'] = digest({k: v for k, v in operation.items() if k != 'status'})
        atomic_json(root(repo) / (identity + '.json'), operation)
        return recover(repo, identity)


def _recover(repo, identity):
    from scripts.runtime_store import identifier
    from scripts.state_store import repo_transaction, atomic_json
    from scripts.cao_work_store import load_work, save_work, queue_event
    from scripts.cao_sessions import register_session
    path = operation_path(repo, identity)
    with repo_transaction(repo), authorized():
        operation = json.loads(path.read_text())
        from scripts.lifecycle_guard import digest
        if operation.get('intent_sha256') != digest({k: v for k, v in operation.items() if k not in {'status', 'intent_sha256'}}):
            raise ValueError('OPERATION_INTENT_INVALID')
        if operation['status'] not in {'prepared', 'applying', 'committed'}:
            raise ValueError('OPERATION_STATUS_INVALID')
        if any(change['before']['id'] != change['after']['id'] for change in operation['changes']):
            raise ValueError('OPERATION_WORK_MISMATCH')
        if operation['id'] != identity:
            raise ValueError('OPERATION_ID_MISMATCH')
        if operation['status'] == 'committed':
            return {'ok': True, 'status': 'unchanged', 'operation': identity}
        if operation.get('config_fingerprint'):
            from scripts.cao_runtime import config
            from scripts.lifecycle_guard import digest
            if digest(config(repo)) != operation['config_fingerprint']:
                raise ValueError('SWITCH_RECOVERY_CONFIG_CHANGED')
        if operation.get('product_snapshot'):
            from scripts.cao_snapshot import code_snapshot
            if code_snapshot(repo) != operation['product_snapshot']:
                raise ValueError('SWITCH_RECOVERY_PRODUCT_CHANGED')
        # Validate ALL records before touching any of them.
        for change in operation['changes']:
            actual = load_work(repo, change['before']['id'])
            if semantic(actual) not in {semantic(change['before']), semantic(change['after'])}:
                raise ValueError('SWITCH_RECOVERY_CONFLICT')
        if operation.get('kind') == 'amend':
            import base64
            from scripts.path_guard import repo_file
            target = repo_file(repo, operation['requirement_path'])
            before_bytes = base64.b64decode(operation['before_bytes'])
            after_bytes = base64.b64decode(operation['after_bytes'])
            if target.read_bytes() not in {before_bytes, after_bytes}:
                raise ValueError('AMEND_RECOVERY_SOURCE_CONFLICT')
            import os, tempfile
            fd, name = tempfile.mkstemp(dir=target.parent)
            try:
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(after_bytes)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(name, target)
            finally:
                if os.path.exists(name):
                    os.unlink(name)
        operation['status'] = 'applying'
        atomic_json(path, operation)
        for change in operation['changes']:
            actual = load_work(repo, change['before']['id'])
            if semantic(actual) == semantic(change['after']):
                continue
            planned = deepcopy(change['after'])
            planned['state_revision'] = actual.get('state_revision', 0)
            queue_event(planned, {'event': 'work.switched', 'work_item_id': planned['id'],
                                 'operation_id': identity, 'idempotency_key': identity + planned['id']})
            save_work(repo, planned)
        if operation.get('session') and operation.get('host'):
            register_session(repo, load_work(repo, operation['target']), operation['session'], operation['host'], event='switch')
        operation['status'] = 'committed'
        atomic_json(path, operation)
        return {'ok': True, 'status': 'switched', 'operation': identity,
                'target': operation['target'], 'handoff_id': operation.get('handoff_id'),
                'next': 'Run cao next --work ' + operation['target']}




def recover(repo, identity):
    """Bound identical conflict retries; a changed inspected input permits recovery."""
    from scripts.runtime_store import identifier
    from scripts.state_store import atomic_json
    from scripts.lifecycle_guard import digest, guard_path
    from scripts.cao_snapshot import code_snapshot
    from scripts.cao_runtime import CONFIG_REL
    identity = identifier(identity)
    operation = json.loads(operation_path(repo, identity).read_text())
    if operation.get('status') == 'committed':
        return _recover(repo, identity)
    observed = {}
    for change in operation.get('changes', []):
        wid = change['before']['id']
        guard_path(repo, wid)
        observed[wid] = (repo / '.orchestrator/work' / (wid + '.json')).read_text()
    signature = digest({'work': observed, 'config': (repo / CONFIG_REL).read_text(), 'product': code_snapshot(repo)})
    repair_path = root(repo) / 'repairs' / (identity + '.json')
    if repair_path.is_symlink() or repair_path.parent.is_symlink():
        raise ValueError('OPERATION_SYMLINK')
    previous = json.loads(repair_path.read_text()) if repair_path.exists() else {}
    if previous.get('signature') == signature and previous.get('attempts', 0) >= 2:
        raise ValueError('OPERATION_RECOVERY_PAUSED: inspect and correct the recorded conflict before retrying')
    try:
        return _recover(repo, identity)
    except ValueError as exc:
        attempts = min(2, previous.get('attempts', 0) + 1) if previous.get('signature') == signature else 1
        atomic_json(repair_path, {'signature': signature, 'attempts': attempts, 'reason': str(exc)[:1200]})
        if attempts >= 2:
            raise ValueError('OPERATION_RECOVERY_PAUSED: ' + str(exc)) from exc
        raise

def abort(repo, identity, check=False):
    from scripts.runtime_store import identifier
    from scripts.lifecycle_guard import digest
    from scripts.recovery_plan import read_work
    from scripts.state_store import repo_transaction, atomic_json
    path = operation_path(repo, identity)
    with repo_transaction(repo):
        operation = json.loads(path.read_text())
        if operation.get('intent_sha256') != digest({k: v for k, v in operation.items() if k not in {'status', 'intent_sha256'}}):
            raise ValueError('OPERATION_INTENT_INVALID')
        if operation['status'] == 'aborted':
            return {'ok': True, 'status': 'unchanged', 'operation': identity}
        if operation['status'] != 'prepared':
            raise ValueError('OPERATION_ALREADY_APPLYING: recover rather than overwrite progress')
        for change in operation['changes']:
            if semantic(read_work(repo, change['before']['id'])) != semantic(change['before']):
                raise ValueError('OPERATION_ABORT_CONFLICT')
        if operation.get('kind') == 'amend':
            import base64
            from scripts.path_guard import repo_file
            if repo_file(repo, operation['requirement_path']).read_bytes() != base64.b64decode(operation['before_bytes']):
                raise ValueError('AMEND_SOURCE_ALREADY_APPLIED')
        if not check:
            operation['status'] = 'aborted'
            atomic_json(path, operation)
        return {'ok': True, 'status': 'eligible' if check else 'aborted', 'check_only': check, 'operation': identity}

def command(args):
    from scripts.cao_runtime import repo_root
    repo = repo_root(args.repo)
    if args.switch_action in {'recover', 'abort'} and not args.operation:
        raise ValueError('OPERATION_ID_REQUIRED')
    if args.switch_action not in {'recover', 'abort'} and not args.to:
        raise ValueError('TARGET_WORK_REQUIRED')
    if args.switch_action == 'abort':
        result = abort(repo, args.operation, args.check)
    elif args.switch_action == 'recover':
        if args.check:
            from scripts.runtime_store import identifier
            result = {'ok': True, 'check_only': True, 'operation': json.loads(operation_path(repo, args.operation).read_text())}
        else:
            result = recover(repo, args.operation)
    elif args.check:
        state = preview(repo, args.to)
        result = {'ok': True, 'check_only': True, **state}
    else:
        result = switch(repo, args.to, args.reason, args.session, args.host)
    if not getattr(args, 'full_json', False):
        from scripts.continuity_view import bounded_output
        result = bounded_output(result)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['ok'] else 2


def register_parser(sub):
    p = sub.add_parser('switch', help='Switch Work through a durable recoverable journal')
    p.add_argument('switch_action', nargs='?', choices=['recover', 'abort'])
    p.add_argument('--repo', default='.')
    p.add_argument('--to')
    p.add_argument('--operation')
    p.add_argument('--reason', default='explicit task switch')
    p.add_argument('--session')
    p.add_argument('--host')
    p.add_argument('--check', action='store_true')
    p.set_defaults(fn=command)
