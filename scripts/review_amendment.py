"""Audited semantic revisions of an intact, classified independent review."""
from copy import deepcopy
import hashlib

from scripts.path_guard import repo_file
from scripts.review_diagnostics import invalid, read_report, report_shape, validate_triage_hashes


def amend(repo, work, layer, report_path, patch_path):
    """Validate everything before publishing an immutable new judgment version.

    The caller persists Work under its usual transaction. Existing artifacts are
    never edited; a failed request leaves both Work and reports untouched.
    """
    from scripts.native_obligations import (require_review_integrity, dispatch, validate_reviewer,
        validate_finding_mapping, validate_finding_content, validate_judgments, load_findings, complete_report_metadata)
    from scripts.cao_snapshot import code_snapshot
    from scripts.review_observation import validate_source_event
    from scripts.review_report_registry import assert_registered, register
    from scripts.review_dispatch import bundle_root
    from scripts.state_store import atomic_json

    shadow = deepcopy(work)
    run = ((shadow.get('sdd') or {}).get('native_reviews') or {}).get(layer) or {}
    if run.get('status') != 'classified':
        raise ValueError('NATIVE_REVIEW_AMENDMENT_CLASSIFIED_REQUIRED: passed reviews require explicit reopen/restart')
    # Never make a hand-edited frozen report authoritative through this API.
    validate_triage_hashes(repo, run)
    require_review_integrity(repo, shadow, code_snapshot)
    name = assert_registered(repo, shadow, layer, report_path)
    current_revision = run.get('judgment_revision', 1)
    current_report = run.get('judgment_report')
    if current_report and current_report != name:
        invalid('NATIVE_REVIEW_AMENDMENT_VERSION_CONFLICT', '$.report', current_report, name)
    if name not in run.get('triage_hashes', {}):
        raise ValueError('NATIVE_REVIEW_AMENDMENT_FROZEN_REPORT_REQUIRED')
    report = complete_report_metadata(run, read_report(repo_file(repo, name)))
    if not report.get('findings_file'):
        raise ValueError('NATIVE_REVIEW_AMENDMENT_FROZEN_REPORT_REQUIRED')
    patch = deepcopy(patch_path) if isinstance(patch_path, dict) else read_report(repo_file(repo, patch_path))
    allowed = {'expected_sha256', 'expected_revision', 'reason', 'evidence', 'findings'}
    if set(patch) - allowed:
        invalid('NATIVE_REVIEW_AMENDMENT_FIELD_FORBIDDEN', '$', sorted(allowed), sorted(set(patch) - allowed))
    sha = hashlib.sha256(repo_file(repo, name).read_bytes()).hexdigest()
    if patch.get('expected_sha256') != sha or type(patch.get('expected_revision')) is not int or patch['expected_revision'] != current_revision:
        invalid('NATIVE_REVIEW_AMENDMENT_VERSION_CONFLICT', '$.expected_revision',
                {'revision': current_revision, 'sha256': sha},
                {'revision': patch.get('expected_revision'), 'sha256': patch.get('expected_sha256')})
    if not isinstance(patch.get('reason'), str) or not patch['reason'].strip():
        invalid('NATIVE_REVIEW_AMENDMENT_REASON_REQUIRED', '$.reason', 'nonempty reason')
    evidence = patch.get('evidence')
    if not isinstance(evidence, list) or not evidence or any(not isinstance(p, str) or not p.strip() for p in evidence):
        invalid('NATIVE_REVIEW_AMENDMENT_EVIDENCE_REQUIRED', '$.evidence', 'nonempty file path array')
    references = []
    for value in evidence:
        path = repo_file(repo, value)
        if not path.is_file():
            invalid('NATIVE_REVIEW_AMENDMENT_EVIDENCE_REQUIRED', '$.evidence', 'existing evidence file', value)
        references.append({'path': path.relative_to(repo).as_posix(), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
    changes = patch.get('findings')
    if not isinstance(changes, list) or not changes:
        invalid('NATIVE_REVIEW_AMENDMENT_JUDGMENTS_REQUIRED', '$.findings', 'nonempty semantic patch array')
    semantic = {'id', 'verdict', 'disposition', 'evidence', 'defer_reason', 'reject_reason', 'violates_frozen_intent'}
    findings = {row['id']: row for row in report['findings']}
    affected = []
    for index, row in enumerate(changes):
        if not isinstance(row, dict) or set(row) - semantic or row.get('id') not in findings or row['id'] in affected:
            invalid('NATIVE_REVIEW_AMENDMENT_JUDGMENT_INVALID', f'$.findings[{index}]', 'unique existing finding ID and semantic fields', row)
        if len(row) == 1:
            invalid('NATIVE_REVIEW_AMENDMENT_JUDGMENT_INVALID', f'$.findings[{index}]', 'changed judgment', row)
        target = findings[row['id']]
        target.update(row)
        target.pop('resolved', None)
        affected.append(row['id'])
    # The complete original classify contract applies again, except its deliberate
    # pre-repair snapshot equality and running-only state transition.
    report_shape(report, dispatch=dispatch(shadow))
    validate_reviewer(run, report)
    if report.get('run_id') != run['id'] or report.get('input_sha256') != run['input_sha256']:
        raise ValueError('NATIVE_REVIEW_RUN_STALE_OR_MISMATCH')
    source = repo_file(repo, report['findings_file'])
    validate_source_event(repo, run, source, report)
    raw = load_findings(source)
    validate_finding_mapping(raw, report['findings'])
    validate_finding_content(run, report, source, raw)
    conflicts, loopback = validate_judgments(report, dispatch(shadow))
    revision = current_revision + 1
    path = bundle_root(repo, shadow, layer, run) / f'triage-amendment-{revision}.json'
    if path.exists():
        raise ValueError('NATIVE_REVIEW_AMENDMENT_VERSION_CONFLICT: revision artifact already exists')
    register(repo, shadow, layer, str(path), 'triage', source='amendment')
    relative = path.relative_to(repo).as_posix()
    report['resolutions'] = [row for row in report.get('resolutions', []) if row.get('id') not in affected]
    report['resolved_ids'] = [value for value in report.get('resolved_ids', []) if value not in affected]
    audit = {'revision': revision, 'previous_revision': current_revision, 'previous_report': name,
             'previous_sha256': sha, 'reason': patch['reason'], 'evidence': references,
             'affected_findings': affected, 'report': relative}
    report['amendment'] = audit
    run.setdefault('judgment_history', []).append({**deepcopy(audit), 'previous_findings': deepcopy(run['findings'])})
    run.update(findings=deepcopy(report['findings']), intent_conflicts=conflicts,
               loopback_required=loopback, judgment_revision=revision, judgment_report=relative,
               classified_count=len(report['findings']))
    # Cached results can no longer certify the full submission. Existing drafts
    # stay inspectable and must be reconciled against these frozen judgments.
    for key in ('report_check', 'report_check_result', 'resolution_evidence', 'resolution_hashes'):
        run.pop(key, None)
    run['invalidated_resolution_ids'] = sorted(set(run.get('invalidated_resolution_ids', [])) | set(affected))
    # atomic_json owns serialization; hash the published bytes afterwards.
    atomic_json(path, report)
    run['triage_hashes'][relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    work.clear()
    work.update(shadow)
    return {'ok': True, 'report': relative, 'sha256': run['triage_hashes'][relative], 'revision': revision, 'review': run,
            'invalidated_resolution_ids': affected, 'preserve_review': True,
            'next': 'Reconcile affected resolutions with the revised findings, then run report-check before submission.'}
