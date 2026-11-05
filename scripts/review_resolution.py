"""Per-finding repair references and current native verification evidence."""
import hashlib
import json
from scripts.path_guard import repo_file


def file_hash(repo, reference, *, field='reference', finding_id=None):
    if not isinstance(reference, dict) or not reference.get('path') or not reference.get('sha256'):
        raise ValueError('NATIVE_REVIEW_RESOLUTION_REFERENCE_REQUIRED')
    path = repo_file(repo, reference['path'])
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != reference['sha256']:
        resolution_error('NATIVE_REVIEW_RESOLUTION_REFERENCE_CHANGED', field + '.sha256', reference['sha256'],
                         hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None, finding_id,
                         'Restore or recapture the named evidence from a real check; refresh the reference hash only after verifying its content.')
    return path.relative_to(repo).as_posix(), reference['sha256']


def validate(repo, work, run, report, current):
    if run.get('resolution_binding_version') != 1:
        return {}, {'protocol': 'legacy_declared_ids', 'note': 'Historical protocol; not recertified as per-finding evidence.'}
    from scripts.review_diagnostics import resolution_schema
    resolution_schema(report)
    expected = {f['id']: f for f in run.get('findings', report.get('findings', [])) if f['disposition'] == 'patch'}
    resolutions = report.get('resolutions', [])
    if not isinstance(resolutions, list) or any(not isinstance(row, dict) for row in resolutions):
        raise ValueError('NATIVE_REVIEW_RESOLUTION_EVIDENCE_REQUIRED')
    ids = [row.get('id') for row in resolutions]
    if len(ids) != len(set(ids)) or set(ids) != set(expected):
        raise ValueError('NATIVE_REVIEW_RESOLUTION_EVIDENCE_REQUIRED: one resolution per patch finding, with original content_sha256')
    if not expected:
        return {}, {'protocol': 1, 'items': []}
    if report.get('code_snapshot') != current['code_snapshot']:
        resolution_error('NATIVE_REVIEW_RESOLUTION_SNAPSHOT_STALE', '$.code_snapshot', current['code_snapshot'], report.get('code_snapshot'), None, 'Refresh the resolution draft and revalidate existing assertions after product edits.')
    manifest = json.loads(repo_file(repo, run['input_manifest']['path']).read_text())
    original = {row['path']: row for row in manifest['files']}
    from scripts.review_changes import inventory
    _, files = inventory(repo, work)
    products = {row['path']: row for row in files}
    hashes, summary = {}, []
    for resolution_index, row in enumerate(resolutions):
        prefix = f'$.resolutions[{resolution_index}]'
        finding = expected[row['id']]
        if not finding.get('content_sha256') or row.get('content_sha256') != finding['content_sha256']:
            resolution_error('NATIVE_REVIEW_FINDING_CONTENT_MISMATCH', prefix + '.content_sha256', finding.get('content_sha256'), row.get('content_sha256'), row['id'], 'Restore the original finding content hash from the resolution draft.')
        changes = row.get('changes')
        checks = row.get('verification')
        if not isinstance(changes, list) or not changes or not isinstance(checks, list) or not checks:
            raise ValueError('NATIVE_REVIEW_RESOLUTION_EVIDENCE_REQUIRED: changed files and verification are required')
        for change_index, ref in enumerate(changes):
            if not isinstance(ref, dict) or not str(ref.get('reason', '')).strip():
                raise ValueError('NATIVE_REVIEW_RESOLUTION_CHANGE_REQUIRED')
            name = ref.get('path')
            if ref.get('deleted') is True:
                if name not in original or name in products or ref.get('previous_sha256') != original[name]['sha256']:
                    raise ValueError('NATIVE_REVIEW_RESOLUTION_CHANGE_REQUIRED')
            else:
                name, sha = file_hash(repo, ref, field=f'{prefix}.changes[{change_index}]', finding_id=row['id'])
                if name not in products or (name in original and sha == original[name]['sha256']):
                    raise ValueError('NATIVE_REVIEW_RESOLUTION_CHANGE_REQUIRED: reference an actual product change since review')
                hashes[name] = sha
        authorities = []
        for check_index, check in enumerate(checks):
            if not isinstance(check, dict) or check.get('kind') not in {'test', 'static', 'manual'}:
                raise ValueError('NATIVE_REVIEW_RESOLUTION_VERIFICATION_REQUIRED')
            if check.get('stale') is True or check.get('code_snapshot') != current['code_snapshot']:
                resolution_error('NATIVE_REVIEW_RESOLUTION_VERIFICATION_REQUIRED', f'{prefix}.verification[{check_index}].code_snapshot', current['code_snapshot'], check.get('code_snapshot'), row['id'], 'Revalidate this assertion against the current product, update its observation and evidence, and remove stale after checking.')
            if (check.get('code_snapshot') != current['code_snapshot'] or not str(check.get('assertion', '')).strip()
                    or not str(check.get('observed', '')).strip()):
                raise ValueError('NATIVE_REVIEW_RESOLUTION_VERIFICATION_REQUIRED: identify the assertion, observed result and current snapshot')
            refs = check.get('evidence')
            if not isinstance(refs, list) or not refs:
                raise ValueError(f'NATIVE_REVIEW_RESOLUTION_VERIFICATION_REQUIRED: resolutions[id={row["id"]}].verification[{check_index}].evidence must be a nonempty array of path/sha256 references')
            observed_refs = []
            for ref_index, ref in enumerate(refs):
                name, sha = file_hash(repo, ref, field=f'{prefix}.verification[{check_index}].evidence[{ref_index}]', finding_id=row['id'])
                hashes[name] = sha
                observed_refs.append({'path': name, 'sha256': sha})
            if check['kind'] in {'test', 'static'}:
                from scripts.native_execution import explain_receipt, receipt_error
                explanation = explain_receipt(repo, work, observed_refs)
                if not explanation['fresh']:
                    error = receipt_error(explanation, code='NATIVE_REVIEW_RESOLUTION_EXECUTION_REQUIRED')
                    for detail in error.diagnostics:
                        detail.update(field=f'{prefix}.verification[{check_index}].evidence', finding_id=row['id'], stage='resolution')
                    raise error
                authorities.append('observed_execution')
            else:
                authorities.append('native_manual_declaration')
        summary.append({'id': row['id'], 'content_sha256': row['content_sha256'], 'verification_authorities': authorities})
    return hashes, {'protocol': 1, 'code_snapshot': current['code_snapshot'], 'items': summary}


def draft(repo, work, layer, *, refresh=False, output=None):
    from scripts.native_obligations import review_inputs
    from scripts.cao_snapshot import code_snapshot
    from scripts.review_dispatch import bundle_root
    from scripts.state_store import atomic_json
    from copy import deepcopy
    import shlex
    run = (work.get('sdd', {}).get('native_reviews') or {}).get(layer) or {}
    if run.get('status') not in {'classified', 'passed'}:
        raise ValueError('NATIVE_REVIEW_CLASSIFY_REQUIRED')
    from scripts.native_obligations import require_repair_integrity
    require_repair_integrity(repo, work, code_snapshot)
    root = bundle_root(repo, work, layer, run)
    from scripts.review_report_registry import register, _target
    path = _target(repo, work, layer, run, output) if output else root / 'resolution.json'
    seed = None
    if run.get('status') == 'passed':
        bound = run.get('evidence_hashes') or {}
        candidates = [entry['path'] for entry in (run.get('report_registry') or {}).get('entries', [])
                      if entry.get('role') in {'resolution', 'refresh'} and entry.get('path') in bound]
        prior = run.get('report') if run.get('report') in bound else (candidates[-1] if candidates else None)
        if prior and repo_file(repo, prior).is_file():
            seed = repo_file(repo, prior)
    if run.get('status') == 'passed' and output is None:
        bound = run.get('evidence_hashes') or {}
        if path.relative_to(repo).as_posix() in bound or seed is not None:
            seed = path if path.is_file() and path.relative_to(repo).as_posix() in bound else seed
            path = root / 'resolution-refresh.json'
            suffix = 2
            while path.relative_to(repo).as_posix() in bound:
                seed = path if path.is_file() else seed
                path = root / f'resolution-refresh-{suffix}.json'
                suffix += 1
    register(repo, work, layer, str(path), 'refresh' if run.get('status') == 'passed' else 'resolution', source='resolution-draft')
    current = review_inputs(repo, work, code_snapshot)
    relative = path.relative_to(repo).as_posix()
    route = (work.get('sdd', {}).get('route_decision') or {}).get('build_route')
    action = 'resolve' if route == 'dispatch' else 'submit'
    command = f'cao sdd review {action} --layer {shlex.quote(layer)} --report {shlex.quote(relative)}'
    classified = {}
    source = None
    for name in run.get('triage_hashes', {}):
        artifact = repo_file(repo, name)
        if not artifact.is_file():
            continue
        try:
            candidate = json.loads(artifact.read_text())
        except (ValueError, UnicodeError):
            candidate = None
        if isinstance(candidate, dict) and candidate.get('findings_file'):
            classified = candidate
            source = candidate['findings_file']
            break
    if source is None:
        source = next((name for name in run.get('triage_hashes', {})
                       if name != relative and repo_file(repo, name).is_file()), None)
    findings = [f for f in run['findings'] if f['disposition'] == 'patch']
    report = {**deepcopy(classified), 'schema_version': 2, 'input_sha256': run.get('input_sha256'),
              'reviewer': deepcopy(run.get('reviewer') or (run.get('execution_binding') or {}).get('reviewer')),
              'findings_file': source,
              'findings': [{**deepcopy(f), **({'resolved': True} if f['disposition'] == 'patch' else {})} for f in run['findings']],
              'run_id': run['id'], 'judgment_revision': run.get('judgment_revision', 1), 'code_snapshot': current['code_snapshot'], 'resolved_ids': [f['id'] for f in findings],
              'resolutions': [{'id': f['id'], 'content_sha256': f.get('content_sha256'), 'explanation': '', 'changes': [], 'verification': []} for f in findings]}
    status = 'created'
    if path.exists() or seed:
        existing = json.loads((path if path.exists() else seed).read_text())
        # Upgrade old partial drafts without replacing user-authored repair work.
        report.update(existing)
        status = 'existing'
        revision = run.get('judgment_revision', 1)
        if refresh and existing.get('judgment_revision', 1) != revision:
            # Only an audited amendment authorizes replacing frozen judgments.
            # Invalidate only amendments newer than this particular draft.
            affected = {finding_id for audit in run.get('judgment_history', [])
                        if audit['revision'] > existing.get('judgment_revision', 1)
                        for finding_id in audit['affected_findings']}
            report['findings'] = [{**deepcopy(row),
                **({'resolved': True} if row['disposition'] == 'patch' else {})}
                for row in run['findings']]
            report['resolutions'] = [row for row in report.get('resolutions', []) if row.get('id') not in affected]
            report['resolutions'].extend({'id': row['id'], 'content_sha256': row.get('content_sha256'),
                'explanation': '', 'changes': [], 'verification': []}
                for row in run['findings'] if row['id'] in affected and row['disposition'] == 'patch')
            report['resolved_ids'] = [row['id'] for row in report['findings'] if row.get('resolved') is True]
            report['judgment_revision'] = revision
            report['intent_conflicts'] = deepcopy(run.get('intent_conflicts', []))
        if refresh and report.get('code_snapshot') != current['code_snapshot']:
            report.setdefault('previous_verification', []).append({'code_snapshot': report.get('code_snapshot'),
                'resolutions': deepcopy(report.get('resolutions', []))})
            report['code_snapshot'] = current['code_snapshot']
            for resolution in report.get('resolutions', []):
                for check in resolution.get('verification', []):
                    check['stale'] = True
    from scripts.review_changes import inventory
    _, products = inventory(repo, work)
    original = {}
    if run.get('input_manifest'):
        manifest = json.loads(repo_file(repo, run['input_manifest']['path']).read_text())
        original = {row['path']: row['sha256'] for row in manifest['files']}
    report['available_changes'] = [row for row in products if row.get('sha256') != original.get(row['path'])]
    names = {row['path'] for row in products}
    report['available_changes'].extend({'path': name, 'deleted': True, 'previous_sha256': sha}
                                       for name, sha in original.items() if name not in names)
    from scripts.native_execution import receipts, explain_receipt
    executions = receipts(work)
    report['available_executions'] = [{key: row.get(key) for key in ('run_id', 'status', 'reports', 'command')}
                                      for row in executions]
    execution_refs = None
    if executions and executions[-1].get('status') == 'passed' and executions[-1].get('reports'):
        references = executions[-1]['reports']
        if explain_receipt(repo, work, references).get('fresh'):
            execution_refs = references
    examples = verification_examples(current['code_snapshot'], report['available_changes'], execution_refs)
    report['repair_guidance'] = {'verification_examples': examples,
        'instruction': 'Copy only the applicable structure into each resolution, then supply finding-specific assertions and actual observations. '
            'Use available_changes for exact changed-file hashes. Manual verification references the inspected file; '
            'test/static verification requires a fresh observed native execution report, not the source file. '
            'Examples do not constitute performed verification. Preserve frozen findings and fill resolutions instead; '
            'never copy identities or hashes from another Work.'}
    atomic_json(path, report)
    return {'ok': True, 'submit_command': command, 'report': relative,
            'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'judgment_revision': run.get('judgment_revision', 1),
            'status': status, 'review_code_snapshot': current['code_snapshot'], 'draft_code_snapshot': report.get('code_snapshot'), 'snapshot_fresh': report.get('code_snapshot') == current['code_snapshot'], 'verification_example': verification_example(current['code_snapshot']), 'verification_examples': examples, 'next': 'Use report-update with semantic repairs and an explicit execution_id or inspected manual path. CAO fills hashes; refresh the draft after final edits. A draft does not resolve findings.'}


def verification_examples(snapshot, changes, execution_refs):
    """Supply valid shapes and real references without asserting checks occurred."""
    from copy import deepcopy
    examples = {kind: {**verification_example(snapshot), 'kind': kind} for kind in ('test', 'static', 'manual')}
    if execution_refs:
        for kind in ('test', 'static'):
            examples[kind]['evidence'] = deepcopy(execution_refs)
    candidate = next((row for row in changes if row.get('sha256') and not row.get('deleted')), None)
    examples['manual']['evidence'] = ([{'path': candidate['path'], 'sha256': candidate['sha256']}] if candidate else
        [{'path': '<actual inspected file path>', 'sha256': '<current file hash>'}])
    return examples


def verification_example(snapshot):
    return {'kind': 'test', 'code_snapshot': snapshot,
            'assertion': '<finding-specific expected behavior>', 'observed': '<actual native check result>',
            'evidence': [{'path': '<captured native output path>', 'sha256': '<actual file hash>'}]}


def resolution_error(code, field, expected, actual, finding_id, action):
    from scripts.review_diagnostics import ReviewValidationError
    raise ReviewValidationError(code, [{'code': code, 'field': field, 'finding_id': finding_id,
                                       'expected': expected, 'actual': actual,
                                       'stage': 'resolution', 'next': action}])
