"""Preparation checks may fail before baseline acceptance or native review.

They never update Work verification, gates, or final acceptance results.
"""
import json
import uuid
import os
import re

from scripts.cao_runtime import repo_root, config, ensure_initialized, now
from scripts.cao_work_store import resolve_work
from scripts.cao_snapshot import code_snapshot, verification_snapshot
from scripts.completion_policy import normalize_scripts
from scripts.provider_restart import restart_state
from scripts.cao_providers import detect_current_host
from scripts.state_store import atomic_json, repo_transaction
from scripts.runtime_store import safe_path
from scripts.verification_runner import run_script
from scripts.verification_setup import PROJECT_PREPARATION_POLICY


def command(args):
    repo = repo_root(args.repo)
    with repo_transaction(repo):
        ensure_initialized(repo)
        restart = restart_state(repo, detect_current_host())
        if not restart['ready']:
            raise ValueError(restart['reason'])
        context_owner = resolve_work(repo, args.work)
        work = None if getattr(args, 'project', False) else context_owner
        if work and work.get('status') != 'active':
            raise ValueError('VERIFICATION_PROBE_ACTIVE_WORK_REQUIRED')
        cfg = config(repo)
        from scripts.project_context import load_context, context_state, selected_scopes
        if not work and not load_context(repo):
            raise ValueError('PROJECT_CONTEXT_REQUIRED')
        scopes = selected_scopes(load_context(repo), getattr(args, 'scope', None), context_owner) if not work else None
        if not work:
            background = context_state(repo, scopes, work=context_owner, check_sources=True)
            if not background['ready']:
                raise ValueError(background['reason'])
            cfg = scoped_config(repo, cfg, scopes)
        checks = [c for c in normalize_scripts(cfg.get('verification', {}).get('scripts', [])) if c['required']]
        if not work:
            from scripts.managed_verification import input_hashes
            if any(entry['sha256'] is None for entry in input_hashes(repo, scopes).values()):
                raise ValueError('VERIFICATION_MANAGED_INPUT_MISSING')
            context = load_context(repo)
            needs_tests = any(context['scopes'][scope]['technology'].get('test_framework', {}).get('status') != 'not_applicable' for scope in scopes)
            if needs_tests and not any('tests' in c.get('gates', []) for c in checks):
                raise ValueError('PROJECT_VERIFICATION_TEST_ENTRY_REQUIRED')
        if not checks:
            raise ValueError('VERIFICATION_PROBE_ENTRIES_REQUIRED')
        before = probe_inputs(repo, cfg, scopes) if not work else {'code': code_snapshot(repo), 'verification': verification_snapshot(cfg, repo)}
        run_id = 'probe-' + uuid.uuid4().hex
        path = safe_path(repo, work['id'], 'runs', run_id + '.json') if work else repo / '.orchestrator/project/verification-runs' / (run_id + '.json')
        certifications = {}
        if not work:
            for scope in scopes:
                current = read_project_result(repo, scope)
                certifications[scope] = certification(repo, scope, current)
                running = current.get('running') or {}
                if running:
                    try:
                        os.kill(running['owner_pid'], 0)
                    except ProcessLookupError:
                        pass
                    else:
                        raise ValueError('PROJECT_VERIFICATION_CHECK_RUNNING')
        record = {'at': now(), 'id': run_id, 'purpose': 'baseline_preparation', 'work_item_id': work['id'] if work else None,
                  'inputs': before, 'status': 'running'}
        if not work:
            record['owner'] = {'kind': 'project', 'scopes': scopes}
            record['purpose'] = 'initialization'
            for scope in scopes:
                atomic_json(project_result_path(repo, scope), {'certification': certifications[scope], 'running': {'id': run_id, 'owner_pid': os.getpid()}})
        atomic_json(path, record)
    results = []
    for check in checks:
        try:
            result = run_script(check['command'], repo, cfg['verification'].get('timeout_seconds', 300))
        except Exception as exc:
            results.append({'name': check['name'], 'status': 'error', 'reason': str(exc)})
            continue
        from scripts.preparation_result import status as preparation_status
        state = preparation_status(result)
        discovered = result.get('test_discovery') or {}
        if 'tests' in check.get('gates', []) and (not discovered.get('observed') or discovered.get('maximum_count', 0) == 0):
            state = 'blocked'
            result['reason'] = 'VERIFICATION_PROBE_NONEMPTY_TESTS_REQUIRED'
        results.append({**result, 'name': check['name'], 'status': state})
    java_runtime = None
    if not work:
        from scripts.java_runtime import observe as observe_java_runtime
        java_runtime = observe_java_runtime(repo, load_context(repo), scopes)
        if java_runtime and (java_runtime['status'] in {'mismatch', 'conflict'}
                             or java_runtime['status'] == 'unavailable' and java_runtime.get('expected_major')):
            results.append({'name': 'java-runtime', 'status': 'blocked',
                            'reason': 'PROJECT_JAVA_RUNTIME_MISMATCH: ' + str(java_runtime)})
    with repo_transaction(repo):
        try:
            after = probe_inputs(repo, scoped_config(repo, config(repo), scopes), scopes) if not work else {'code': code_snapshot(repo), 'verification': verification_snapshot(config(repo), repo)}
        except (ValueError, OSError, RuntimeError) as exc:
            after = None
            results.append({'status': 'stale', 'reason': str(exc)})
        status = ('stale' if after != before else 'error' if any(x['status'] == 'error' for x in results)
                  else 'failed' if any(x['status'] == 'failed' for x in results)
                  else 'blocked' if any(x['status'] == 'blocked' for x in results) else 'passed')
        record.update(status=status, results=results, java_runtime=java_runtime)
        atomic_json(path, record)
        if not work:
            for scope in scopes:
                atomic_json(project_result_path(repo, scope), {'status': status, 'run_id': run_id,
                    'standard': project_standard(repo, scope) if after is not None else None, 'java_runtime': java_runtime,
                    'certification': certifications[scope], 'at': now(), 'results': results})
    next_step = ('Resolve the Java runtime mismatch/unavailable runtime shown above by selecting the accepted JDK or configuring an explicit build toolchain; CAO never switches it automatically.'
                 if java_runtime and (java_runtime['status'] in {'mismatch', 'conflict'}
                                      or java_runtime['status'] == 'unavailable' and java_runtime.get('expected_major')) else
                 'Review the actual preparation results; accept the applicable baseline, then continue the native workflow. This probe does not qualify final acceptance.')
    print(json.dumps({'ok': status == 'passed', **record, 'next': next_step}, ensure_ascii=False, indent=2))
    return {'passed': 0, 'failed': 1, 'blocked': 2, 'stale': 2, 'error': 3}[status]


def project_result_path(repo, scope):
    from scripts.project_setup import scope_path
    scope_path(repo, scope)  # shared validated scope grammar and link protection
    return repo / '.orchestrator/project/verification-checks' / (scope + '.json')


def read_project_result(repo, scope):
    from scripts.project_context import read
    return read(project_result_path(repo, scope)) or {}


def scoped_config(repo, cfg, scopes):
    from copy import deepcopy
    from scripts.managed_verification import owned_files
    selected = deepcopy(cfg)
    owned = owned_files(repo)
    def applicable(check):
        name = check['name']
        if name.startswith('setup-'):
            return any(name.startswith('setup-' + scope + '-') for scope in {*scopes, 'root'})
        bound = {entry['scope'] for path, entry in owned.items() if path in check['command']}
        return not bound or bool(bound & {*scopes, 'root'})
    selected['verification']['scripts'] = [c for c in normalize_scripts(cfg.get('verification', {}).get('scripts', [])) if applicable(c)]
    return selected


def project_standard(repo, scope):
    from scripts.project_context import fingerprint, load_context
    return {'preparation_policy': PROJECT_PREPARATION_POLICY, 'context': fingerprint(load_context(repo), [scope]),
            'verification': verification_snapshot(scoped_config(repo, config(repo), [scope]), repo, managed_scopes=[scope])}


def probe_inputs(repo, cfg, scopes):
    from scripts.project_context import load_context
    roots = [base for scope in scopes for base in load_context(repo)['scopes'][scope]['paths']]
    return {'code': code_snapshot(repo, include_roots=roots),
            'standards': {scope: project_standard(repo, scope) for scope in scopes}}


def project_state(repo, scopes=None, work=None):
    from scripts.project_context import load_context, selected_scopes
    for scope in selected_scopes(load_context(repo), scopes, work):
        record = read_project_result(repo, scope)
        standard = project_standard(repo, scope)
        certified = certification(repo, scope, record) or {}
        failed = [row for row in record.get('results', []) if row.get('status') == 'failed']
        repair = ((work or {}).get('sdd') or {}).get('completion_repair') or {}
        diagnosed = repair.get('kind') == 'product' and repair.get('source') == 'project_preparation' and repair.get('run_id') == record.get('run_id')
        product_failure = (work and work.get('status') == 'active' and record.get('status') in {'failed', 'error', 'blocked'}
                           and record.get('standard') == standard and certified.get('status') == 'passed'
                           and certified.get('standard') == standard and (bool(failed) or diagnosed)
                           and (diagnosed or (all(row.get('status') in {'passed', 'failed'} for row in record.get('results', []))
                                              and all(assertion_failure(row) for row in failed))))
        if not product_failure and (record.get('status') != 'passed' or record.get('standard') != standard):
            runtime = record.get('java_runtime') or {}
            java_blocked = (runtime.get('status') in {'mismatch', 'conflict'}
                            or runtime.get('status') == 'unavailable' and runtime.get('expected_major'))
            reason = 'PROJECT_JAVA_RUNTIME_MISMATCH' if java_blocked else 'PROJECT_VERIFICATION_CHECK_REQUIRED'
            next_step = (runtime.get('next') or 'Resolve the accepted Java runtime mismatch.') if java_blocked else (
                'Review existing checks against accepted project technology and project-wide quality standards, then run `cao verification check --project --scope ' + scope + '`; inspect failures and repair project-wide checks before creating or resuming Work. Keep the pending Work unchanged; do not derive baseline scripts from its requirement.' + (' Existing standard certification is valid: inspect this failure, then record its diagnosis with `cao lifecycle repair --kind product|environment|baseline|unknown --reason <diagnosis>`. A product diagnosis permits repair in the current Work but never certifies final completion.' if work and certified.get('standard') == standard else ''))
            return {'ready': False, 'reason': reason, 'java_runtime': runtime or None,
                    'next': next_step,
                    'scope': scope, 'last_status': record.get('status'),
                    'repair_command': 'cao lifecycle repair --kind product|environment|baseline|unknown --reason <diagnosis>' if work and certified.get('standard') == standard else None}
    return {'ready': True}


def assertion_failure(row):
    """Only recognize explicit assertion diagnostics; mixed/unknown failures block."""
    text = row.get('stdout_tail', '') + '\n' + row.get('stderr_tail', '')
    if re.search(r'(?:ImportError|ModuleNotFoundError|FileNotFoundError|PermissionError|RuntimeError|SyntaxError|ERROR:|errors=[1-9])', text):
        return False
    return bool(re.search(r'(?:AssertionError|^FAIL: |^FAILED .+ - AssertionError)', text, re.MULTILINE))


def certification(repo, scope, current):
    if current.get('status') == 'passed':
        return {k: current[k] for k in ('status', 'run_id', 'standard', 'at') if k in current}
    if current.get('certification'):
        return current['certification']
    # Historical project probes are execution facts, unlike a failed latest view.
    from scripts.project_context import read
    standard = project_standard(repo, scope)
    folder = repo / '.orchestrator/project/verification-runs'
    if folder.is_symlink():
        raise ValueError('PROJECT_VERIFICATION_HISTORY_SYMLINK')
    for path in sorted(folder.glob('probe-*.json'), reverse=True):
        if path.is_symlink():
            raise ValueError('PROJECT_VERIFICATION_HISTORY_SYMLINK')
        row = read(path) or {}
        if (row.get('status') == 'passed' and row.get('id') == path.stem
                and (row.get('inputs') or {}).get('standards', {}).get(scope) == standard):
            return {'status': 'passed', 'run_id': row['id'], 'standard': standard, 'at': row.get('at'), 'source': 'project_probe_history'}
    return None
