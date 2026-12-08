"""Bound repeated native report repair attempts to unchanged actual inputs."""
import re


def signature(repo, work, names, request=None):
    from scripts.lifecycle_guard import digest
    from scripts.lifecycle_contract import inputs
    from scripts.path_guard import repo_file
    from scripts.cao_runtime import sha256_file
    # Observe selected paths even when select() rejects before expanding reports.
    # This is a retry fingerprint only; select() still owns evidence admission.
    names = set(names)
    selection = None
    if request and request.get('evidence'):
        from scripts.implementation_evidence import records
        try:
            rows = {row['id']: row for row in records(repo, work)}
            selection = {identity: rows.get(identity) for identity in request['evidence']}
            names.update(row['path'] for row in selection.values() if row)
        except (ValueError, OSError, RuntimeError) as exc:
            selection = {'unavailable': str(exc)}
    reports = {}
    for name in sorted(names):
        try:
            path = repo_file(repo, name)
            reports[name] = sha256_file(path) if path.is_file() else 'missing'
        except (ValueError, OSError, RuntimeError):
            reports[name] = 'unavailable'
    payload = {'reports': reports, 'inputs': inputs(repo, work)}
    if request is not None:
        payload['request'] = request
    if selection is not None:
        payload['selection'] = selection
    return digest(payload), reports


def current(repo, work):
    row = (work.get('sdd') or {}).get('completion_binding_failure')
    if not row or row.get('reason') in {'NATIVE_COMPLETION_GATE_UNKNOWN', 'NATIVE_COMPLETION_REPORT_REQUIRED'}:
        return None
    key, _ = signature(repo, work, list(row['reports']), row.get('request'))
    return row if row['signature'] == key else None


def record(repo, work, names, error, request=None):
    from scripts.cao_work_store import save_work, queue_event
    key, refs = signature(repo, work, names, request)
    previous = (work.get('sdd') or {}).get('completion_binding_failure') or {}
    attempts = min(2, int(previous.get('attempts', 0)) + 1) if previous.get('signature') == key else 1
    code = str(error).split(':', 1)[0]
    if not re.fullmatch('[A-Z][A-Z0-9_]+', code):
        code = 'NATIVE_COMPLETION_REPORT_INVALID'
    row = {'signature': key, 'reports': refs, 'attempts': attempts, 'paused': attempts >= 2,
           'reason': code, 'detail': str(error)[:1200]}
    if getattr(error, 'receipt_explanation', None):
        row['freshness'] = error.receipt_explanation
        row['diagnostics'] = getattr(error, 'diagnostics', [])
        row['next_commands'] = getattr(error, 'next_commands', [])
    if getattr(error, 'gate_navigation', None):
        row['gate_navigation'] = error.gate_navigation
    if request is not None:
        row['request'] = request
    work['sdd']['completion_binding_failure'] = row
    queue_event(work, {'event': 'sdd.completion.binding.failed', 'work_item_id': work['id'],
                       'reason': code, 'attempts': attempts, 'signature': key})
    save_work(repo, work)
    return row


def response(row):
    import shlex
    request = row.get('request') or {'report': list(row['reports'])}
    argv = ['cao', 'lifecycle', 'bind']
    for key in ('report', 'gate', 'evidence'):
        for value in request.get(key, []):
            argv.extend(['--' + key, value])
    command = shlex.join(argv)
    result = {'ok': False, 'error': 'NATIVE_COMPLETION_REPAIR_PAUSED' if row['paused'] else row['reason'],
            'repair': row, 'owner': 'agent', 'blocking_reports': list(row['reports']),
            'retry_command': command,
            'next': 'Inspect ' + ', '.join(row['reports']) + ': ' + row['detail'] +
                    '. Correct the report or source inputs, then retry `' + command +
                    '`. Unchanged requests remain paused; changed evidence selections are revalidated.'}

    for key in ('freshness', 'diagnostics', 'next_commands'):
        if key in row:
            result[key] = row[key]
    if result.get('next_commands'):
        result['next'] = 'Follow the recorded execution recovery commands; preserve native intent, valid review and historical receipt identities.'
    if row.get('gate_navigation'):
        result['gate_navigation'] = row['gate_navigation']
        result['next'] = row['gate_navigation']['next']
        result['next_commands'] = row['gate_navigation']['next_commands']
    return result
