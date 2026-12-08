"""Read-only writer conflict policy shared by execution and final sealing."""
import posixpath


def _path(value):
    value = posixpath.normpath(value.replace('\\', '/'))
    if value.startswith('/') or value == '..' or value.startswith('../') or ':' in value:
        raise ValueError('RUNTIME_CONFLICT_PATH_INVALID')
    return value


def _scope(scope, targets):
    if not isinstance(scope, dict):
        return [_path(path) for path in targets or []], [], not bool(targets)
    return ([_path(path) for path in scope.get('repository', [])],
            [_path(path) for path in scope.get('external', [])], scope.get('unknown', True))


def _overlap(left, right):
    return any(a == '.' or b == '.' or a == b or a.startswith(b + '/') or b.startswith(a + '/')
               for a in left for b in right)


def evaluate(rows, *, operation, targets, write_scope=None):
    if operation not in {'read', 'checkpoint', 'pause', 'write', 'activate', 'seal'}:
        raise ValueError('RUNTIME_CONFLICT_OPERATION_INVALID')
    if operation in {'read', 'checkpoint', 'pause'}:
        return {'ready': True, 'conflicts': [], 'diagnostics': []}
    requested, external, unknown = _scope(write_scope, targets)
    conflicts = []
    for row in rows:
        if row.get('state') == 'finished' or row.get('may_write') is False:
            continue
        owned = row.get('targets')
        scope = row.get('write_scope')
        if scope is None and owned == []:
            continue
        paths, outside, uncertain = _scope(scope, owned)
        if not uncertain and not paths and not outside:
            continue
        overlap = (unknown or uncertain or operation in {'activate', 'seal'}
                   or _overlap(requested, paths) or _overlap(external, outside))
        if overlap:
            conflicts.append(row)
    return {'ready': not conflicts, 'conflicts': conflicts,
            'diagnostics': ['Inspect the named running/unknown calls; session activity alone is not process liveness.'] if conflicts else []}


def observations(repo, work):
    from scripts.runtime_queries import runs
    from scripts.host_effects import effects
    rows = []
    for effect in effects(repo, work['id']):
        targets = effect.get('targets')
        if effect.get('effect') == 'read':
            targets = []
        elif not targets or effect.get('targets_omitted'):
            targets = None
        rows.append({'id': effect.get('observation_event_id') or ':'.join(str(effect.get(key) or '') for key in ('host', 'session_id', 'tool_call_id')),
                     'work_id': work['id'], 'generation': effect.get('generation'),
                     'state': 'finished' if effect['state'] == 'resolved' else effect.get('runtime_state') or 'outcome_unknown',
                     'may_write': effect.get('effect') != 'read', 'targets': targets,
                     'write_scope': effect.get('write_scope'),
                     'async': effect.get('async', False), 'tool_call_id': effect.get('tool_call_id'),
                     'host': effect.get('host'),
                     'source': 'host-observation', 'session_id': effect.get('session_id'), 'tool': effect.get('tool')})
    for run in runs(repo, work):
        if run.get('recovery_status') in {'complete', 'projection_missing'} and run.get('owner') != 'running':
            continue
        unknown_superseded = run.get('recovery_status') == 'superseded' and run.get('process_status') == 'unknown'
        if unknown_superseded or run.get('owner') == 'running' or run.get('recovery_status') in {'running', 'outcome_unknown', 'orphaned_start', 'result_uncommitted', 'receipt_incomplete'}:
            rows.append({'id': run['run_id'], 'work_id': work['id'], 'generation': run.get('generation'),
                         'state': 'running' if run.get('owner') == 'running' else 'outcome_unknown',
                         'may_write': True, 'targets': None, 'source': 'controlled-execution'})
    for row in (work.get('sdd') or {}).get('native_host_executions', []):
        if row.get('status') == 'running':
            rows.append({'id': row['run_id'], 'work_id': work['id'], 'generation': row.get('generation'),
                         'state': 'outcome_unknown', 'may_write': True, 'targets': None,
                         'source': 'host-execution'})
    return rows


def state(repo, work, *, operation, targets=(), session=None, write_scope=None):
    from scripts.cao_defaults import WORK_DIR
    from scripts.recovery_plan import read_work
    works = [work] + [read_work(repo, path.stem) for path in (repo / WORK_DIR).glob('*.json')
                      if path.stem != work['id']]
    rows = [row for item in works for row in observations(repo, item)]
    # The caller may continue inside its own synchronous delegation. Concrete
    # unfinished writes remain conflicts; an assignment is not a product lock.
    if session and session.get('kind') == 'subagent':
        parent = session.get('parent_session_id')
        if session.get('host') and parent:
            from scripts.cao_sessions import load_session
            parent = (load_session(repo, parent, host=session['host']) or {}).get('host_session_id', parent)
        own_call = session.get('parent_tool_call_id')
        rows = [row for row in rows if not (row.get('work_id') == work['id'] and parent and own_call and session.get('host')
                and row.get('host') == session['host'] and row.get('session_id') == parent
                and row.get('tool_call_id') == own_call and not row.get('async')
                and str(row.get('tool', '')).lower() in {'subagent', 'agent', 'task', 'spawn_agent'})]
    result = evaluate(rows, operation=operation, targets=list(targets), write_scope=write_scope)
    return {**result, 'reason': None if result['ready'] else 'RUNTIME_WRITE_CONFLICT',
            'next': 'Inspect the conflicting call/run and actual files/processes; wait or record inspected resolution. Do not replay unknown effects.'}


def write_permission(repo, work, raw, *, session=None):
    """Coordination constraints apply equally to product and native writes."""
    from scripts.cao_runtime import sha256_file
    if work.get('status') != 'active' or work.get('blockers') or work.get('pause'):
        return {'ready': False, 'reason': 'WORK_PAUSED', 'next': 'Resolve the recorded pause/blocker before further writes.'}
    if sha256_file(repo / work['requirement']['path']) != work['requirement']['sha256']:
        return {'ready': False, 'reason': 'REQUIREMENT_CHANGED_REANCHOR_REQUIRED',
                'next': 'Record the authorized scope amendment before further writes.'}
    from scripts.runtime_host import _effect_details
    details = _effect_details(repo, raw)
    return state(repo, work, operation='write', targets=details['targets'], session=session,
                 write_scope=details['write_scope'])
