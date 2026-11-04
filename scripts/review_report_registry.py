"""Explicit editable report identities; registration never certifies report evidence."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

from scripts.path_guard import repo_file

ROLES = {'triage', 'resolution', 'refresh'}


def canonical_editable(name):
    return name in {'report.json', 'resolution.json'} or bool(re.fullmatch(r'resolution-refresh(?:-(?:[2-9]|[1-9][0-9]+))?\.json', name))


def records(work):
    sdd = work.get('sdd') or {}
    return ([run for key, run in (sdd.get('native_reviews') or {}).items() if key != '_contract']
            + [row['review'] for row in sdd.get('native_review_history', []) if isinstance(row.get('review'), dict)])


def registered_outputs(repo, work):
    result = set()
    for run in records(work):
        registry = run.get('report_registry') or {}
        if registry and registry.get('version') != 1:
            raise ValueError('NATIVE_REVIEW_REPORT_REGISTRY_VERSION_UNSUPPORTED')
        for row in registry.get('entries', []):
            if (row.get('work_id') != work['id'] or row.get('run_id') != run.get('id')
                    or row.get('layer') != run.get('layer') or row.get('role') not in ROLES):
                raise ValueError('NATIVE_REVIEW_REPORT_REGISTRY_INVALID')
            path = _target(repo, work, run['layer'], run, row['path'])
            _role(path, row['role'])
            _protect(repo, work, path, allow_frozen=True)
            if row.get('identity_sha256') != _identity(row):
                raise ValueError('NATIVE_REVIEW_REPORT_REGISTRY_INVALID: output identity changed')
            result.add(path.relative_to(repo).as_posix())
    return result


def _identity(row):
    fields = ('work_id', 'run_id', 'layer', 'role', 'path', 'created_by', 'event')
    return hashlib.sha256(json.dumps({key: row.get(key) for key in fields}, sort_keys=True).encode()).hexdigest()


def _target(repo, work, layer, run, value):
    from scripts.review_dispatch import bundle_root
    root = bundle_root(repo, work, layer, run)
    raw = Path(value)
    raw = raw if raw.is_absolute() else repo / raw
    # Reject links even if they currently resolve inside the editable bundle.
    for part in (raw, *raw.parents):
        if part == repo:
            break
        if part.is_symlink():
            raise ValueError('NATIVE_REVIEW_REPORT_PATH_FORBIDDEN: symlink')
    path = repo_file(repo, str(raw))
    if path.parent != root or path.suffix.lower() != '.json':
        raise ValueError('NATIVE_REVIEW_REPORT_PATH_FORBIDDEN: use a JSON report in the current layer bundle')
    return path


def assert_registered(repo, work, layer, value):
    from scripts.review_dispatch import bundle_root
    run = ((work.get('sdd') or {}).get('native_reviews') or {}).get(layer) or {}
    path = repo_file(repo, value)
    name = path.relative_to(repo).as_posix()
    entries = (run.get('report_registry') or {}).get('entries', [])
    if name in registered_outputs(repo, work) and any(row['path'] == name for row in entries):
        return name
    root = bundle_root(repo, work, layer, run) if run.get('id') else None
    # Canonical legacy names preserve precisely the old boundary. Existing custom
    # frozen reports retain compatibility only on tickets created before activation.
    if root and path.parent == root and not run.get('report_registry_version'):
        if canonical_editable(path.name):
            return name
    if not run.get('report_registry_version') and name in {*(run.get('triage_hashes') or {}), *(run.get('evidence_hashes') or {})}:
        from scripts.review_artifacts import outputs
        if name in outputs(repo, work):
            return name
    from scripts.review_diagnostics import ReviewValidationError
    error = ReviewValidationError('NATIVE_REVIEW_REPORT_UNREGISTERED', [{
        'code': 'NATIVE_REVIEW_REPORT_UNREGISTERED', 'field': '$.report', 'path': name,
        'stage': 'registration', 'expected': 'registered editable report output', 'actual': name,
        'next': 'Create review resolution-draft --layer <layer> --output <path>, or explicitly migrate an existing valid report with review report-prepare --layer <layer> --output <path> --adopt.'}])
    from scripts.review_guidance import launcher_argv
    base = launcher_argv() + ['sdd', 'review']
    error.next_commands = [{'argv': base + [('draft' if run.get('status') == 'running' else 'resolution-draft'), '--layer', layer],
                            'purpose': 'Use the generated registered report instead of copying findings or guessing report paths.'}]
    if root and path.parent == root and path.suffix.lower() == '.json' and path.is_file():
        error.next_commands.append({'argv': base + ['report-prepare', '--layer', layer, '--output', name, '--adopt'],
                                    'purpose': 'Explicitly validate this existing report for adoption; sources and stage rules still apply.'})
    raise error


def _protect(repo, work, path, *, allow_frozen=False):
    name = path.relative_to(repo).as_posix()
    frozen, immutable = set(), set()
    for record in records(work):
        frozen.update(record.get('triage_hashes') or {})
        frozen.update(record.get('evidence_hashes') or {})
        for key in ('input_manifest', 'context_package'):
            ref = record.get(key) or {}
            if isinstance(ref, dict) and ref.get('path'):
                immutable.add(ref['path'])
        binding = record.get('execution_binding') or {}
        if binding.get('session_id'):
            from scripts.cao_sessions import load_session
            from scripts.review_observation import output_candidates
            session = load_session(repo, binding['session_id'], host=binding.get('host')) or {}
            for candidate in output_candidates(repo, record, session):
                if candidate.get('path'):
                    immutable.add(candidate['path'])
                original = candidate.get('original_message') or {}
                if original.get('path'):
                    immutable.add(original['path'])
        manifest_ref = record.get('input_manifest') or {}
        if manifest_ref.get('path'):
            manifest_path = repo_file(repo, manifest_ref['path'])
            if manifest_path.is_file():
                manifest = json.loads(manifest_path.read_text())
                immutable.update(row['path'] for row in manifest.get('files', []))
    # A report cannot hide a frozen input or an immutable bundle artifact.
    reserved = {'input-manifest.json', 'context-policy.json', 'dispatch.json', 'findings.json'}
    if name in immutable or (name in frozen and not allow_frozen) or path.name in reserved:
        raise ValueError('NATIVE_REVIEW_REPORT_PATH_FORBIDDEN: frozen evidence')
    tracked = subprocess.run(['git', 'ls-files', '--error-unmatch', '--', name], cwd=repo,
                             capture_output=True, timeout=10)
    if tracked.returncode == 0:
        raise ValueError('NATIVE_REVIEW_REPORT_PATH_FORBIDDEN: tracked input')
    # Inputs explicitly named anywhere in the Work cannot become editable output.
    def referenced(value):
        if isinstance(value, dict):
            return any((key in {'path', 'source', 'spec', 'criteria', 'declaration_file'} and item == name)
                       or referenced(item) for key, item in value.items() if key not in {'report_registry', 'native_reviews', 'native_review_history'})
        return isinstance(value, list) and any(referenced(item) for item in value)
    if referenced(work):
        raise ValueError('NATIVE_REVIEW_REPORT_PATH_FORBIDDEN: declared input')
    from scripts.cao_runtime import config
    from scripts.cao_provider_workflows import workflow_command_identities
    import fnmatch
    cfg = config(repo)
    if any(fnmatch.fnmatchcase(name, pattern) for pattern in (cfg.get('rules') or {}).get('files', [])):
        raise ValueError('NATIVE_REVIEW_REPORT_PATH_FORBIDDEN: rule input')
    sdd = work.get('sdd') or {}
    dependencies = set(sdd.get('native_execution_dependencies') or []) | set(sdd.get('native_review_dependencies') or [])
    if name in dependencies:
        raise ValueError('NATIVE_REVIEW_REPORT_PATH_FORBIDDEN: dependency input')
    commands = [row.get('command', '') for row in (cfg.get('verification') or {}).get('scripts', [])]
    commands.append(((sdd.get('workflow') or {}).get('execution') or {}).get('command', ''))
    for command in commands:
        for identity in workflow_command_identities(command):
            try:
                candidate = repo_file(repo, identity)
            except ValueError:
                continue
            if candidate == path:
                raise ValueError('NATIVE_REVIEW_REPORT_PATH_FORBIDDEN: verification input')

def _role(path, role):
    if path.name == 'report.json' and role != 'triage':
        raise ValueError('NATIVE_REVIEW_REPORT_ROLE_CONFLICT')
    if canonical_editable(path.name) and path.name != 'report.json' and role not in {'resolution', 'refresh'}:
        raise ValueError('NATIVE_REVIEW_REPORT_ROLE_CONFLICT')


def register(repo, work, layer, value, role, *, source, adopt=False):
    run = ((work.get('sdd') or {}).get('native_reviews') or {}).get(layer) or {}
    if role not in ROLES or not run.get('id'):
        raise ValueError('NATIVE_REVIEW_REPORT_REGISTRY_INVALID')
    path = _target(repo, work, layer, run, value)
    _role(path, role)
    name = path.relative_to(repo).as_posix()
    existing = next((row for row in (run.get('report_registry') or {}).get('entries', []) if row['path'] == name), None)
    if existing and existing['role'] != role:
        raise ValueError('NATIVE_REVIEW_REPORT_ROLE_CONFLICT')
    _protect(repo, work, path, allow_frozen=bool(existing))
    if existing:
        return existing
    canonical = canonical_editable(path.name)
    if path.exists() and not adopt and not (canonical and not run.get('report_registry_version') and source in {'draft', 'prepare', 'resolution-draft'}):
        raise ValueError('NATIVE_REVIEW_REPORT_EXISTS: use explicit report-prepare --adopt')
    row = {'work_id': work['id'], 'run_id': run['id'], 'layer': layer, 'role': role, 'path': name,
           'created_by': source, 'event': 'adopted' if adopt else 'created'}
    row['identity_sha256'] = _identity(row)
    if adopt:
        row['previous_sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
    run.setdefault('report_registry', {'version': 1, 'entries': []})['entries'].append(row)
    return row


def prepare(repo, work, layer, output, *, adopt=False):
    if not adopt:
        raise ValueError('NATIVE_REVIEW_REPORT_ADOPT_REQUIRED')
    from scripts.review_diagnostics import read_report, report_shape, resolution_schema, validate_triage_hashes, validate_frozen_findings
    from scripts.native_obligations import validate_reviewer, validate_finding_content, load_findings, validate_finding_mapping, dispatch
    from scripts.review_observation import validate_source, validate_source_event
    run = ((work.get('sdd') or {}).get('native_reviews') or {}).get(layer) or {}
    path = _target(repo, work, layer, run, output)
    report = read_report(path)
    if report.get('run_id') != run.get('id') or report.get('input_sha256') != run.get('input_sha256'):
        raise ValueError('NATIVE_REVIEW_RUN_STALE_OR_MISMATCH')
    validate_reviewer(run, report)
    source = repo_file(repo, str(report.get('findings_file') or ''))
    if run.get('task_binding_version') != 1:
        raise ValueError('NATIVE_REVIEW_OUTPUT_UNOBSERVED: adoption requires observed source identity')
    validate_source(repo, run, source)
    actual_source_sha = hashlib.sha256(source.read_bytes()).hexdigest()
    if report.get('source_sha256') != actual_source_sha:
        raise ValueError('NATIVE_REVIEW_REPORT_SOURCE_MISMATCH')
    validate_source_event(repo, run, source, report)
    raw = load_findings(source)
    report_shape(report, dispatch=dispatch(work))
    validate_finding_mapping(raw, report['findings'])
    validate_finding_content(run, report, source, raw)
    role = 'triage'
    if run.get('status') in {'classified', 'passed'}:
        validate_triage_hashes(repo, run)
        validate_frozen_findings(run, report)
        resolution_schema(report)
        expected = {item['id'] for item in run.get('findings', []) if item['disposition'] == 'patch'}
        if (not isinstance(report.get('resolved_ids'), list) or set(report['resolved_ids']) != expected
                or not isinstance(report.get('resolutions'), list)
                or {item['id'] for item in report['resolutions']} != expected
                or len(report['resolved_ids']) != len(expected) or len(report['resolutions']) != len(expected)):
            raise ValueError('NATIVE_REVIEW_RESOLUTION_EVIDENCE_REQUIRED')
        role = 'refresh' if run.get('status') == 'passed' else 'resolution'
    name = path.relative_to(repo).as_posix()
    changed = not any(row['path'] == name for row in (run.get('report_registry') or {}).get('entries', []))
    row = register(repo, work, layer, output, role, source='report-prepare', adopt=True)
    return {'ok': True, 'report': row['path'], 'registration': row,
            'boundary_changed': changed, 'refresh_required': changed,
            'reason': 'output_boundary_changed',
            'next': ('Output boundary registration changed. Existing execution receipts remain unchanged; refresh affected execution evidence once. Later report edits preserve product inputs.' if changed
                     else 'Report identity is already registered; its output boundary is unchanged.')}
