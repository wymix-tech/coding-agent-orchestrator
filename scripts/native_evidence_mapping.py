"""Read-only native result interpretation; declarations never create receipts."""
import hashlib
import json


def source_path(repo, work, relative):
    from pathlib import Path
    from scripts.path_guard import provider_artifact
    from scripts.cao_provider_workflows import provider_output_dirs
    lexical = Path(relative) if Path(relative).is_absolute() else repo / relative
    for entry in (lexical, *lexical.parents):
        if entry == repo:
            break
        if entry.is_symlink():
            raise ValueError('NATIVE_MAPPING_SOURCE_SYMLINK')
    return provider_artifact(repo, relative, provider_output_dirs(work['sdd']['provider'], repo))


def pointer(body, value):
    if not isinstance(value, str) or not value.startswith('/'):
        raise ValueError('NATIVE_MAPPING_POINTER_REQUIRED')
    try:
        for token in value[1:].split('/'):
            token = token.replace('~1', '/').replace('~0', '~')
            body = body[int(token)] if isinstance(body, list) else body[token]
    except (KeyError, IndexError, TypeError, ValueError):
        raise ValueError('NATIVE_MAPPING_POINTER_UNAVAILABLE: ' + value) from None
    return body


def map_source(repo, work, relative, *, declaration=None):
    from scripts.native_reports import read, outcome
    path = source_path(repo, work, relative)
    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError('NATIVE_MAPPING_SOURCE_TOO_LARGE')
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    parsed, diagnostics = None, []
    try:
        parsed = read(repo, work, path)
    except ValueError as exc:
        reason = str(exc)
        if any(code in reason for code in ('WRONG_SCOPE', 'WRONG_SNAPSHOT', 'IDENTITY_CONFLICT')):
            raise
        if declaration is not None and 'NOT_PASSED' in reason:
            raise
        diagnostics.append({'reason': reason})
    identities = dict((parsed or {}).get('identities', {}))
    try:
        native_body = json.loads(raw)
    except (ValueError, UnicodeError):
        native_body = None
    if isinstance(native_body, dict):
        identities.update({key: native_body[key] for key in
                           ('work_id', 'work_item_id', 'provider', 'requirement_sha256', 'code_snapshot') if key in native_body})
    expected = {'work_id': work['id'], 'work_item_id': work['id'], 'provider': work['sdd']['provider'],
                'requirement_sha256': work['requirement']['sha256']}
    if any(key in identities and identities[key] != value for key, value in expected.items()):
        raise ValueError('NATIVE_MAPPING_WRONG_SCOPE')
    # Inspect recognized canonical facts independently of parser success. A
    # custom object-valued result must not mask a failure or a second identity.
    native_rows = native_body if isinstance(native_body, list) else [native_body]
    canonical = {}
    for row in native_rows:
        if not isinstance(row, dict):
            continue
        if declaration is not None:
            # Mapping may interpret fields, but cannot erase existing corrupt refs.
            from scripts.path_guard import repo_file
            from scripts.cao_runtime import sha256_file
            for field in ('tests', 'results', 'items', 'checks'):
                for check in row.get(field, []) if isinstance(row.get(field), list) else []:
                    if not isinstance(check, dict):
                        continue
                    refs = check.get('evidence', [])
                    if not isinstance(refs, list):
                        raise ValueError('NATIVE_COMPLETION_REFERENCE_REQUIRED')
                    for ref in refs:
                        if not isinstance(ref, dict) or not isinstance(ref.get('path'), str) or not isinstance(ref.get('sha256'), str):
                            raise ValueError('NATIVE_COMPLETION_REFERENCE_REQUIRED')
                        target = repo_file(repo, ref['path'])
                        if not target.is_file() or sha256_file(target) != ref['sha256']:
                            raise ValueError('NATIVE_COMPLETION_REFERENCE_CHANGED')
        for key in (*expected, 'code_snapshot'):
            if key in row:
                if key in canonical and canonical[key] != row[key]:
                    raise ValueError('NATIVE_MAPPING_IDENTITY_CONFLICT')
                canonical[key] = row[key]
                if key in expected and row[key] != expected[key]:
                    raise ValueError('NATIVE_MAPPING_WRONG_SCOPE: ' + key)
        failed = any(isinstance(row.get(key), str) and outcome(row[key]) == 'failed'
                     for key in ('status', 'outcome', 'result'))
        failed = failed or type(row.get('exit_code')) is int and row['exit_code'] != 0
        for key in ('tests', 'results', 'items', 'checks'):
            values = row.get(key)
            if isinstance(values, list):
                failed = failed or any(isinstance(value, dict) and 'status' in value
                                       and outcome(value['status']) == 'failed' for value in values)
            if isinstance(values, dict):
                failed = failed or any(type(values.get(field)) is int and values[field] > 0
                                       for field in ('failed', 'failures', 'errors'))
                failed = failed or any(type(values.get(field)) is int and values[field] <= 0
                                       for field in ('count', 'total'))
        if declaration is not None and failed:
            raise ValueError('NATIVE_COMPLETION_REPORT_NOT_PASSED')
    identities.update(canonical)
    declared = 'passed' if parsed else 'failed' if any('NOT_PASSED' in row['reason'] for row in diagnostics) else 'unknown'
    if declaration is not None:
        if not isinstance(declaration, dict) or set(declaration) - {'outcome', 'identities', 'checks', 'source_sha256'}:
            raise ValueError('NATIVE_MAPPING_OBJECT_REQUIRED')
        if declaration.get('source_sha256', digest) != digest:
            raise ValueError('NATIVE_MAPPING_SOURCE_CHANGED')
        try:
            body = json.loads(raw)
        except (ValueError, UnicodeError):
            raise ValueError('NATIVE_MAPPING_JSON_SOURCE_REQUIRED') from None
        declared = outcome(pointer(body, declaration['outcome'])) if 'outcome' in declaration else declared
        expected = {'work_id': work['id'], 'work_item_id': work['id'], 'provider': work['sdd']['provider'],
                    'requirement_sha256': work['requirement']['sha256']}
        mappings = declaration.get('identities', {})
        if not isinstance(mappings, dict) or set(mappings) - {*expected, 'code_snapshot'}:
            raise ValueError('NATIVE_MAPPING_IDENTITY_INVALID')
        for key, selector in mappings.items():
            value = pointer(body, selector)
            if key in identities and identities[key] != value:
                raise ValueError('NATIVE_MAPPING_IDENTITY_CONFLICT')
            identities[key] = value
        for key, value in expected.items():
            if key in identities and identities[key] != value:
                raise ValueError('NATIVE_MAPPING_WRONG_SCOPE: ' + key)
        checks, coverage = [], set()
        rows = declaration.get('checks', [])
        if not isinstance(rows, list):
            raise ValueError('NATIVE_MAPPING_CHECK_INVALID')
        for row in rows:
            if (not isinstance(row, dict) or not isinstance(row.get('id'), str) or not row['id'].strip()
                    or not isinstance(row.get('description'), str) or not row['description'].strip()):
                raise ValueError('NATIVE_MAPPING_CHECK_INVALID')
            status = outcome(pointer(body, row.get('status')))
            gates, refs = row.get('gates', []), row.get('evidence', [])
            if not isinstance(gates, list) or any(not isinstance(gate, str) for gate in gates) or not isinstance(refs, list):
                raise ValueError('NATIVE_MAPPING_CHECK_INVALID')
            from scripts.path_guard import repo_file
            from scripts.cao_runtime import sha256_file
            for ref in refs:
                if not isinstance(ref, dict) or not isinstance(ref.get('path'), str):
                    raise ValueError('NATIVE_MAPPING_REFERENCE_INVALID')
                target = repo_file(repo, ref['path'])
                if sha256_file(target) != ref.get('sha256'):
                    raise ValueError('NATIVE_MAPPING_REFERENCE_CHANGED')
            checks.append({**row, 'status': status, 'gates': gates, 'evidence': refs})
            if status == 'passed' and refs:
                coverage.update(gates)
        parsed = {'adapter': work['sdd']['provider'] + ':mapped-result-v1', 'outcome': declared,
                  'identities': identities, 'evidence_types': ['acceptance_result'], 'gate_coverage': sorted(coverage),
                  'check_records': checks, 'checks_observed': len(checks), 'exit_codes': [], 'commands': [],
                  'source': path.relative_to(repo).as_posix()}
        from scripts.native_reports import criterion_coverage
        criteria = criterion_coverage(work, checks)
        if criteria:
            parsed['criterion_coverage'] = criteria
        diagnostics = [] if declared != 'unknown' else [{'reason': 'NATIVE_MAPPING_OUTCOME_UNKNOWN'}]
    if path.read_bytes() != raw:
        raise ValueError('NATIVE_MAPPING_SOURCE_CHANGED')
    return {'provider': work['sdd']['provider'], 'work_id': work['id'],
            'requirement_sha256': work['requirement']['sha256'],
            'source': {'path': path.relative_to(repo).as_posix(), 'sha256': digest},
            'declared_outcome': declared,
            'identity': {'values': identities, 'missing': sorted({'work_id', 'requirement_sha256'} - identities.keys()),
                         'authority': 'native-declaration'},
            'coverage': (parsed or {}).get('gate_coverage', []), 'diagnostics': diagnostics, 'normalized': parsed}


def observation(repo, work, path, declaration):
    mapped = map_source(repo, work, path.relative_to(repo).as_posix(), declaration=declaration)
    if mapped['declared_outcome'] != 'passed' or not mapped.get('normalized'):
        raise ValueError('NATIVE_MAPPING_OUTCOME_' + mapped['declared_outcome'].upper())
    result = mapped['normalized']
    from scripts.lifecycle_contract import inputs
    binding = inputs(repo, work)
    if 'code_snapshot' in result['identities'] and result['identities']['code_snapshot'] != binding['code_snapshot']:
        raise ValueError('NATIVE_COMPLETION_REPORT_WRONG_SNAPSHOT')
    result['mapping_binding'] = {key: binding[key] for key in ('work_id', 'requirement_sha256', 'code_snapshot')}
    return result
