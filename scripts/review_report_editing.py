"""Apply semantic report patches without transferring protocol identity ownership."""
from copy import deepcopy
import hashlib
import json

from scripts.path_guard import repo_file
from scripts.review_diagnostics import ReviewValidationError


def _error(field, expected, actual, finding_id=None, code='NATIVE_REVIEW_REPORT_PATCH_INVALID'):
    raise ReviewValidationError(code, [{'code': code, 'field': field, 'expected': expected,
        'actual': actual, 'finding_id': finding_id, 'stage': 'report-update',
        'next': 'Inspect the current report, preserve source identity, and retry a semantic patch with its current SHA-256.'}])


def _object(value, allowed, field, finding_id=None):
    if not isinstance(value, dict):
        _error(field, 'object', value, finding_id)
    for key in value:
        if key not in allowed:
            _error(field + '.' + key, sorted(allowed), value[key], finding_id)


def _text(value, field, finding_id=None):
    if not isinstance(value, str) or not value.strip():
        _error(field, 'nonempty string', value, finding_id)
    return value


def _rows(value, field):
    if not isinstance(value, list):
        _error(field, 'array', value)
    return value


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _source(repo, run, report):
    from scripts.native_obligations import validate_reviewer, load_findings, validate_finding_mapping, validate_finding_content
    from scripts.review_observation import validate_source, validate_source_event
    for key, expected in (('run_id', run.get('id')), ('input_sha256', run.get('input_sha256'))):
        if report.get(key) != expected:
            _error('$.' + key, expected, report.get(key), code='NATIVE_REVIEW_RUN_STALE_OR_MISMATCH')
    validate_reviewer(run, report)
    source = repo_file(repo, _text(report.get('findings_file'), '$.findings_file'))
    validate_source(repo, run, source)
    if report.get('source_sha256') != _sha(source):
        _error('$.source_sha256', _sha(source), report.get('source_sha256'), code='NATIVE_REVIEW_REPORT_SOURCE_MISMATCH')
    validate_source_event(repo, run, source, report)
    raw = load_findings(source)
    validate_finding_mapping(raw, report.get('findings', []))
    validate_finding_content(run, report, source, raw)


def _verification(repo, work, value, snapshot, field, fid):
    from scripts.native_execution import receipts, explain_receipt
    _object(value, {'kind', 'assertion', 'observed', 'execution_id', 'path'}, field, fid)
    kind = value.get('kind')
    if not isinstance(kind, str) or kind not in {'test', 'static', 'manual'}:
        _error(field + '.kind', ['test', 'static', 'manual'], kind, fid)
    result = {'kind': kind, 'code_snapshot': snapshot,
              'assertion': _text(value.get('assertion'), field + '.assertion', fid),
              'observed': _text(value.get('observed'), field + '.observed', fid)}
    if kind == 'manual':
        if 'execution_id' in value:
            _error(field + '.execution_id', 'manual evidence path', value['execution_id'], fid)
        path = repo_file(repo, _text(value.get('path'), field + '.path', fid))
        result['evidence'] = [{'path': path.relative_to(repo).as_posix(), 'sha256': _sha(path)}]
    else:
        if 'path' in value:
            _error(field + '.path', 'explicit execution_id for test/static', value['path'], fid)
        execution_id = _text(value.get('execution_id'), field + '.execution_id', fid)
        matching = [row for row in receipts(work) if row.get('run_id') == execution_id]
        if len(matching) != 1 or matching[0].get('status') != 'passed' or not matching[0].get('reports'):
            _error(field + '.execution_id', 'passed execution belonging to current Work', execution_id, fid,
                   code='NATIVE_REVIEW_RESOLUTION_EXECUTION_REQUIRED')
        row = matching[0]
        refs = deepcopy(row['reports'])
        if not explain_receipt(repo, work, refs).get('fresh'):
            _error(field + '.execution_id', 'current unmodified execution evidence', execution_id, fid,
                   code='NATIVE_REVIEW_RESOLUTION_EXECUTION_REQUIRED')
        result['evidence'] = refs
    return result


def update(repo, work, layer, report, patch_file):
    """Atomically edit an existing registered draft; caller retains lifecycle ownership.

    The CLI already holds this transaction; direct users receive the same locking
    and optimistic compare semantics. No Work state is changed by this function.
    """
    from scripts.state_store import repo_transaction
    with repo_transaction(repo, owner_metadata=False):
        return _update(repo, work, layer, report, patch_file)


def _update(repo, work, layer, report_path, patch_file):
    from scripts.review_report_registry import assert_registered, _target, _protect
    from scripts.review_diagnostics import read_report, validate_frozen_findings, validate_triage_hashes
    from scripts.native_obligations import review_inputs, require_repair_integrity, dispatch
    from scripts.cao_snapshot import code_snapshot
    from scripts.state_store import atomic_json
    from scripts.review_changes import inventory
    run = ((work.get('sdd') or {}).get('native_reviews') or {}).get(layer) or {}
    if run.get('status') not in {'running', 'classified', 'passed'}:
        _error('$.layer', 'running, classified, or unbound refresh draft', run.get('status'))
    assert_registered(repo, work, layer, report_path)
    path = _target(repo, work, layer, run, report_path)
    _protect(repo, work, path)
    before = path.read_bytes()
    before_sha = hashlib.sha256(before).hexdigest()
    patch = deepcopy(patch_file) if isinstance(patch_file, dict) else read_report(repo_file(repo, patch_file))
    _object(patch, {'expected_sha256', 'findings', 'resolutions'}, '$')
    if patch.get('expected_sha256') != before_sha:
        _error('$.expected_sha256', before_sha, patch.get('expected_sha256'), code='NATIVE_REVIEW_REPORT_VERSION_CONFLICT')
    report = read_report(path)
    _source(repo, run, report)
    classified = run.get('status') in {'classified', 'passed'}
    if classified:
        require_repair_integrity(repo, work, code_snapshot)
        validate_triage_hashes(repo, run)
        validate_frozen_findings(run, report)
    snapshot = review_inputs(repo, work, code_snapshot)['code_snapshot']
    if report.get('code_snapshot') != snapshot:
        for resolution in report.get('resolutions', []):
            for check in resolution.get('verification', []):
                check['stale'] = True
    report['code_snapshot'] = snapshot
    findings = {row['id']: row for row in report['findings']}
    seen = set()
    for index, row in enumerate(_rows(patch.get('findings', []), '$.findings')):
        field = f'$.findings[{index}]'
        _object(row, {'id', 'verdict', 'disposition', 'evidence', 'defer_reason', 'reject_reason', 'violates_frozen_intent'}, field)
        fid = _text(row.get('id'), field + '.id')
        if fid not in findings or fid in seen:
            _error(field + '.id', sorted(findings), fid, fid)
        seen.add(fid)
        if classified:
            _error(field, 'amendment required for frozen judgments', row, fid, code='NATIVE_REVIEW_CLASSIFICATION_CHANGED')
        for key, value in row.items():
            if key == 'id':
                continue
            if key == 'verdict' and (not isinstance(value, str) or value not in {'high', 'medium', 'low', 'false', 'maybe-false'}):
                _error(field + '.' + key, 'supported verdict', value, fid)
            if key == 'disposition' and (not isinstance(value, str) or value not in ({'patch', 'defer', 'reject', 'bad_spec', 'intent_gap'} if dispatch(work) else {'patch', 'defer', 'reject'})):
                _error(field + '.' + key, 'supported disposition', value, fid)
            if key == 'violates_frozen_intent':
                if type(value) is not bool:
                    _error(field + '.' + key, 'boolean', value, fid)
            else:
                _text(value, field + '.' + key, fid)
            findings[fid][key] = value
    resolutions = {}
    for index, row in enumerate(_rows(report.get('resolutions', []), '$.resolutions')):
        field = f'$.resolutions[{index}]'
        if not isinstance(row, dict):
            _error(field, 'resolution object', row)
        fid = row.get('id')
        if not isinstance(fid, str) or fid not in findings or fid in resolutions or findings[fid].get('disposition') != 'patch':
            _error(field + '.id', 'unique patch finding', fid)
        if row.get('content_sha256') != findings[fid].get('content_sha256'):
            _error(field + '.content_sha256', findings[fid].get('content_sha256'), row.get('content_sha256'), fid,
                   code='NATIVE_REVIEW_FINDING_CONTENT_MISMATCH')
        resolutions[fid] = row
    original = {}
    if run.get('input_manifest'):
        original = {row['path']: row['sha256'] for row in json.loads(repo_file(repo, run['input_manifest']['path']).read_text())['files']}
    _, products = inventory(repo, work)
    products = {row['path']: row for row in products}
    seen = set()
    for index, row in enumerate(_rows(patch.get('resolutions', []), '$.resolutions')):
        field = f'$.resolutions[{index}]'
        _object(row, {'id', 'explanation', 'changes', 'verification'}, field)
        fid = _text(row.get('id'), field + '.id')
        if not classified or fid not in findings or findings[fid].get('disposition') != 'patch' or fid in seen:
            _error(field + '.id', 'unique classified patch finding', fid, fid)
        seen.add(fid)
        target = resolutions.setdefault(fid, {'id': fid, 'content_sha256': findings[fid]['content_sha256'], 'explanation': '', 'changes': [], 'verification': []})
        if 'explanation' in row:
            if not isinstance(row['explanation'], str):
                _error(field + '.explanation', 'string', row['explanation'], fid)
            target['explanation'] = row['explanation']
        if 'changes' in row:
            changes = []
            for number, change in enumerate(_rows(row['changes'], field + '.changes')):
                prefix = f'{field}.changes[{number}]'
                _object(change, {'path', 'reason'}, prefix, fid)
                name = _text(change.get('path'), prefix + '.path', fid)
                reason = _text(change.get('reason'), prefix + '.reason', fid)
                file = repo_file(repo, name)
                name = file.relative_to(repo).as_posix()
                if name in products and file.is_file() and _sha(file) != original.get(name):
                    changes.append({'path': name, 'sha256': _sha(file), 'reason': reason})
                elif name in original and name not in products and not file.exists():
                    changes.append({'path': name, 'deleted': True, 'previous_sha256': original[name], 'reason': reason})
                else:
                    _error(prefix + '.path', 'actual changed or deleted product file', name, fid)
            target['changes'] = changes
        if 'verification' in row:
            target['verification'] = [_verification(repo, work, check, snapshot, f'{field}.verification[{number}]', fid)
                                      for number, check in enumerate(_rows(row['verification'], field + '.verification'))]
    if 'resolutions' in patch:
        report['resolutions'] = list(resolutions.values())
    # Recheck immediately before replacement, including callers editing outside CAO.
    if path.read_bytes() != before:
        _error('$.expected_sha256', before_sha, _sha(path), code='NATIVE_REVIEW_REPORT_VERSION_CONFLICT')
    atomic_json(path, report)
    return {'ok': True, 'status': 'draft', 'report': path.relative_to(repo).as_posix(), 'sha256': _sha(path),
            'completion_ready': False, 'next': 'Continue semantic edits; report-check and explicit classify/submit remain required.'}
