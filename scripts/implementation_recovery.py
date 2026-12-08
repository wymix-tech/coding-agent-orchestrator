"""Bounded diagnostic projection of interrupted work; never gate evidence."""
import heapq
import json

from scripts.cao_sessions import list_sessions
from scripts.runtime_queries import events, timestamp
from scripts.runtime_store import read_record, safe_path, settings

MAX_EVENTS = 200
MAX_ITEMS = 10


def observe_outcome(repo, session, raw):
    if raw.get('outcome') not in {'completed', 'aborted', 'error'}:
        return
    from scripts.cao_sessions import save_session
    from scripts.runtime_host import _effect_details
    from scripts.cao_tool_policy import _event_key
    session['last_run_outcome'] = raw['outcome']
    if raw['outcome'] == 'completed':
        session.pop('unfinished_calls', None)
    elif isinstance(raw.get('unfinished_calls'), list):
        calls = []
        for row in raw['unfinished_calls'][:20]:
            if not isinstance(row, dict):
                continue
            tool = _event_key(row, 'toolName', 'tool_name')
            call = _event_key(row, 'toolCallId', 'tool_call_id')
            if not tool or not call or len(tool) > 100 or len(call) > 256:
                continue
            calls.append({'tool': tool, 'call_id': call, **_effect_details(repo, row)})
        session['unfinished_calls'] = calls
    save_session(repo, session)


def _sessions(repo, work, session):
    selected = [session]
    if session.get('kind') == 'primary':
        selected += [row for row in list_sessions(repo)
                     if row.get('parent_session_id') in {session['id'], session['host_session_id']}
                     and row.get('kind') == 'subagent' and not row.get('review_ticket')]
    return [row for row in selected if row.get('work_item_id') == work['id'] and row.get('host') == session['host']]


def _observations(repo, work, session, scope, limitations):
    native_ids = {row['host_session_id'] for row in scope}
    count = 0

    def relevant():
        nonlocal count
        for row in events(repo, work['id']):
            if (row.get('source') == 'host_observation' and row.get('host') == session['host']
                    and row.get('session_id') in native_ids
                    and row.get('event') in {'tool.started', 'tool.finished', 'gate.denied'}):
                count += 1
                yield row
    try:
        rows = heapq.nlargest(MAX_EVENTS, relevant(), key=lambda row: timestamp(row.get('occurred_at')))
    except (ValueError, OSError, RuntimeError):
        limitations.append('HOST_OBSERVATION_UNAVAILABLE')
        rows = []
    if count > MAX_EVENTS:
        limitations.append('OBSERVATION_WINDOW_LIMITED')
    calls = {}
    for row in rows:
        if row['event'] == 'gate.denied':
            continue
        key = (row.get('session_id'), row.get('tool_call_id') or row.get('event_id'))
        call = calls.setdefault(key, {})
        call['start' if row['event'] == 'tool.started' else 'finish'] = row
        if 'targets' not in row or row.get('targets_omitted'):
            limitations.append('TARGET_COVERAGE_PARTIAL')
    return calls


def _bounded(values):
    values = sorted(set(values))
    return values[:MAX_ITEMS], max(0, len(values) - MAX_ITEMS)


def summary(repo, work, session):
    """Report facts and uncertainty, without replaying or modifying any run."""
    if not work or not session or session.get('work_item_id') != work['id']:
        return None
    scope = _sessions(repo, work, session)
    limitations = []
    cfg = settings(repo)
    if cfg['host_observation'] == 'off':
        limitations.append('HOST_OBSERVATION_DISABLED')
    calls = _observations(repo, work, session, scope, limitations)
    interrupted = (any(row.get('last_run_outcome') in {'aborted', 'error'} for row in scope)
                   or (session.get('implementation_launch') or {}).get('is_error')
                   or any('finish' not in call or call['finish'].get('is_error') for call in calls.values()))
    if not interrupted:
        return None
    if not calls:
        limitations.append('NO_HOST_TOOL_OBSERVATIONS')
    try:
        quota = read_record(safe_path(repo, work['id'], 'observation-quota.json')) or {}
        if quota.get('count', 0) >= cfg['max_observations'] or quota.get('bytes', 0) >= cfg['max_observation_bytes']:
            limitations.append('OBSERVATION_QUOTA_REACHED')
    except (ValueError, OSError, RuntimeError):
        limitations.append('HOST_OBSERVATION_UNAVAILABLE')
    succeeded, unknown, unknown_calls = [], [], []
    for call in calls.values():
        row = call.get('finish') or call.get('start')
        if row.get('effect') == 'read':
            continue
        targets = row.get('targets') or []
        if call.get('finish') and not call['finish'].get('is_error'):
            succeeded.extend(targets)
        else:
            unknown.extend(targets)
            unknown_calls.append((str(row.get('tool', 'unknown'))[:64] + ':'
                                  + str(row.get('tool_call_id') or 'uncorrelated')[:128]))
        if not targets:
            limitations.append('TOOL_EFFECT_SCOPE_UNKNOWN')
    for producer in scope:
        for call in producer.get('unfinished_calls', []):
            unknown.extend(call.get('targets') or [])
            unknown_calls.append(call['tool'] + ':' + call['call_id'])
            limitations.append('UNFINISHED_RESPONSE_CALL_NOT_EXECUTION_PROOF')
            if call.get('targets_omitted'):
                limitations.append('TARGET_COVERAGE_PARTIAL')
    reported, success_omitted = _bounded(succeeded)
    unknown_paths, unknown_omitted = _bounded(unknown)
    unknown_calls, calls_omitted = _bounded(unknown_calls)
    # Existing Work-start snapshots support NO_VCS. Changes are current-tree
    # facts, not attribution to a particular tool or implementation child.
    changes, baseline = [], 'unknown'
    if not work.get('review_baseline'):
        limitations.append('BASELINE_UNAVAILABLE')
    else:
        try:
            from scripts.review_changes import freeze, inventory
            snapshot, _ = inventory(repo, work)
            manifest = freeze(repo, work, snapshot)
            baseline = manifest['baseline']['kind']
            changes = [{'path': row['path'], 'status': row['status']} for row in manifest['changes']]
            if baseline == 'legacy_current_tree':
                baseline, changes = 'unknown', []
                limitations.append('BASELINE_UNAVAILABLE')
        except (ValueError, OSError, KeyError, RuntimeError):
            limitations.append('BASELINE_SCAN_UNAVAILABLE')
    changes_omitted = max(0, len(changes) - MAX_ITEMS)
    changes = changes[:MAX_ITEMS]
    # Long paths are omitted, not clipped into misleading file identities.
    short_changes = [row for row in changes if len(row['path'].encode()) <= 256]
    changes_omitted += len(changes) - len(short_changes)
    verification = work.get('verification') or {}
    active, active_omitted = _bounded([row['host_session_id'][:128] for row in scope
                                      if row.get('kind') == 'subagent' and row.get('status') != 'ended'])
    return {'authority': 'diagnostic-only', 'work_id': work['id'],
            'reported_success_paths': reported, 'unknown_effect_paths': unknown_paths,
            'unknown_calls': unknown_calls, 'current_changes': short_changes, 'baseline_kind': baseline,
            'active_child_sessions': active,
            'last_verification': {'status': verification.get('status') or 'not_recorded',
                                  'freshness': 'not_rechecked',
                                  'note': 'A previous result does not certify the current partial implementation.'},
            'omitted': {'reported_success_paths': success_omitted, 'unknown_effect_paths': unknown_omitted,
                        'unknown_calls': calls_omitted, 'current_changes': changes_omitted,
                        'active_child_sessions': active_omitted},
            'limitations': sorted(set(limitations)),
            'next': 'Inspect actual files and existing child status before resuming the approved native task. '
                    'No automatic retry or rollback; missing output never proves no changes. '
                    'Use cao runtime events --work ' + work['id'] + ' for paged observations.'}


def render(value):
    return ('CAO partial execution recovery (not acceptance evidence):\n'
            + json.dumps(value, ensure_ascii=False)
            + '\nSuccessful tool reports are not file verification. Current baseline changes may include other writers; '
              'failed or unfinished calls may still have side effects. Active session records do not prove a live process.')

