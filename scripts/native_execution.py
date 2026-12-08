"""Record an explicitly requested native command, without adding acceptance rules."""
import json
import uuid
import time


def material_inputs(repo, work):
    from scripts.evidence_domains import capture
    domains = capture(repo, work)
    return {key: domains[key] for key in ('product', 'native_sources', 'native_scope', 'native_dependencies', 'policy')}


def receipts(work):
    sdd = work.get('sdd') or {}
    rows = [*sdd.get('completion_executions', []), *sdd.get('native_host_executions', [])]

    def chronology(row):
        sequence = row.get('observation_sequence')
        observed = row.get('at', 0)
        failed = row.get('status') != 'passed'
        if type(sequence) is int and sequence > 0:
            return (row.get('status') == 'running', 1, sequence, failed, observed)
        # Old CLI receipts have integer seconds while host receipts use fractions.
        # Their order inside one second is unprovable: never let a pass mask an
        # unknown/failure in that bucket. New sequences establish exact admission.
        return (row.get('status') == 'running', 0, int(observed), failed, observed)

    return sorted(rows, key=chronology)


def next_observation_sequence(work):
    """Allocate under the repository transaction, across both execution sources."""
    return max((row['observation_sequence'] for row in receipts(work)
                if type(row.get('observation_sequence')) is int and row['observation_sequence'] > 0), default=0) + 1


def binding_readiness(repo, work):
    """Read process prerequisites only; never evaluate receipt guidance here."""
    from scripts.lifecycle_contract import prerequisites
    try:
        return prerequisites(repo, work)
    except (ValueError, OSError, RuntimeError, KeyError) as exc:
        return {'ready': False, 'reason': str(exc), 'obligations': []}


def execution_navigation(repo, work, row, *, fresh=False):
    """Separate observed execution facts from phase-dependent use of its proof."""
    ready = binding_readiness(repo, work) if fresh else {'ready': False}
    review = next((item for item in ready.get('obligations', [])
                   if item.get('obligation') == 'native_review'), {})
    phase = review.get('review_phase', 'not_applicable' if review.get('ready') else 'unknown')
    bind_ready = bool(fresh and ready.get('ready') and row.get('reports'))
    usage = (['review_resolution'] if fresh and phase == 'repair_pending' else [])
    if bind_ready:
        usage.append('native_completion')
    return {'execution_status': row.get('status'), 'review_phase': phase,
            'evidence_usage': usage, 'completion_bind_ready': bind_ready,
            'preserve_review': review.get('preserve_review', False),
            'next_commands': execution_guidance(repo, work, row, fresh=fresh, readiness=ready)}


def execution_guidance(repo, work, row, *, fresh=False, readiness=None):
    """Only suggest a replay admitted by the same command policy as execute."""
    commands = []
    from scripts.review_guidance import launcher_argv
    prefix = launcher_argv() + ['lifecycle']
    identity = ['--work', work['id']] if work.get('id') else []
    if fresh:
        # A successful check may belong to the repair phase. Use the same
        # read-only prerequisites as bind, without evaluating receipt guidance
        # again through completion evidence (which would recurse).
        ready = binding_readiness(repo, work) if readiness is None else readiness
        if not ready.get('ready'):
            from scripts.review_guidance import progress_commands, anchor_commands
            blockers = ready.get('blockers', [])
            if blockers and blockers[0].get('obligation') == 'native_review':
                progress = blockers[0].get('review_progress')
                if progress:
                    commands = progress_commands(work, progress)
                    if commands:
                        return anchor_commands(work, commands)
            return [{'argv': launcher_argv() + ['next', *identity],
                     'purpose': 'Continue the current workflow phase. Preserve this execution for repair evidence; completion binding prerequisites are not satisfied.'}]
        canonical = row.get('canonical_report')
        refs = [ref for ref in row.get('reports', []) if not canonical or ref['path'] == canonical]
        refs = refs[:20]
        if refs:
            argv = [*prefix, 'bind', *identity]
            for ref in refs:
                argv.extend(['--report', ref['path']])
            commands.append({'argv': argv, 'purpose': 'Bind immutable execution output.'})
    else:
        command = row.get('command')
        output = row.get('requested_report') or row.get('output')
        if not output:
            from scripts.path_guard import repo_file
            recorded = [ref.get('path') for ref in row.get('reports', []) if isinstance(ref.get('path'), str)]
            canonical = row.get('canonical_report')
            candidates = ([canonical] if canonical in recorded else []) + recorded
            for candidate in candidates:
                try:
                    path = repo_file(repo, candidate)
                except (ValueError, OSError):
                    continue
                if path.parent.is_dir() and path.suffix.lower() in {'.md', '.txt', '.log', '.json', '.yaml', '.yml'}:
                    output = candidate
                    break
        if row.get('status') == 'running':
            commands.append({'argv': [*prefix, 'executions', *identity],
                             'purpose': 'Inspect unresolved effects before explicitly retrying.'})
        if command and output:
            try:
                validate_command(work, command, repo)
            except (ValueError, OSError, RuntimeError):
                pass
            else:
                argv = [*prefix, 'execute', *identity, '--command', command, '--report', output]
                if row.get('status') == 'running':
                    argv.extend(['--retry-of', row['run_id']])
                commands.append({'argv': argv, 'purpose': 'Capture fresh output from the recorded command.'})
    return commands


def receipt_review_impact(repo, work):
    """Diagnose source changes against frozen review inputs, never source prose.

    A source full hash can change for completion metadata while frozen Intent,
    instructions and acceptance remain current. Missing review context cannot
    establish that exception. Repair evidence alone retains the prior review.
    """
    from scripts.native_obligations import review_inputs, active_layers, review_integrity
    from scripts.cao_snapshot import code_snapshot
    if (work.get('sdd') or {}).get('provider') != 'bmad':
        return {'state': 'not_applicable', 'refresh_code_review': False}
    records = (work.get('sdd') or {}).get('native_reviews') or {}
    unknown = {'state': 'unknown', 'refresh_code_review': None,
               'reason': 'NATIVE_REVIEW_INPUTS_UNAVAILABLE'}
    if not any(key != '_contract' and isinstance(run, dict) for key, run in records.items()):
        return unknown
    try:
        current = review_inputs(repo, work, code_snapshot)
        layers = active_layers(repo, work)
        if not layers or any(not (records.get(layer) or {}).get('inputs') for layer in layers):
            return unknown
        affected, fields = [], set()
        for layer in layers:
            before = records[layer]['inputs']
            changed = {key for key in set(before) | set(current)
                       if key != 'code_snapshot' and before.get(key) != current.get(key)}
            if changed:
                affected.append(layer)
                fields.update(changed)
        if fields:
            return {'state': 'input_stale', 'refresh_code_review': True,
                    'reason': 'NATIVE_REVIEW_STALE', 'changed_inputs': sorted(fields)[:20],
                    'affected_layers': affected[:20], 'affected_layers_total': len(affected)}
        integrity = review_integrity(repo, work, inputs=current)
        if integrity['ready']:
            return {'state': 'current', 'refresh_code_review': False}
        if integrity.get('stale_kind') == 'repair_evidence':
            return {'state': 'repair_evidence_stale', 'refresh_code_review': False,
                    'reason': integrity['reason'], 'layer': integrity.get('layer')}
        if integrity.get('changed_inputs'):
            return {'state': 'input_stale', 'refresh_code_review': True,
                    'reason': integrity['reason'], 'changed_inputs': integrity['changed_inputs'][:20],
                    'affected_layers': integrity.get('affected_layers', [])[:20]}
        return {**unknown, 'reason': integrity.get('reason') or unknown['reason']}
    except (ValueError, OSError, RuntimeError, KeyError):
        return unknown


def explain_receipt(repo, work, reports, *, binding=None):
    """Explain the existing receipt admission policy without changing any state.

    Latest failures, repair boundaries and exact binding generation exceptions
    deliberately share the boolean wrapper's single acceptance loop.
    """
    from scripts.lifecycle_contract import inputs
    from scripts.cao_runtime import sha256_file
    from scripts.path_guard import repo_file
    from scripts.evidence_domains import changed
    from scripts.native_obligations import digest
    rows = receipts(work)
    reports = list(reports)
    codes = {'unobserved': 'NATIVE_COMPLETION_EXECUTION_SOURCE_REQUIRED',
             'report_changed': 'NATIVE_COMPLETION_REPORT_CHANGED',
             'input_stale': 'NATIVE_COMPLETION_EVIDENCE_STALE',
             'generation_stale': 'NATIVE_COMPLETION_REEXECUTION_REQUIRED',
             'failed_or_unresolved': 'NATIVE_EXECUTION_NOT_PASSED', 'current': None}
    related = [row for row in rows if any(ref.get('path') == wanted.get('path')
               for ref in row.get('reports', []) for wanted in reports)]
    selected = related[-1] if related else (rows[-1] if rows else {})

    def result(reason, row=None, *, changes=None, changed_inputs=()):
        row = selected if row is None else row
        diagnostics = dict(changes or {})
        paths = sorted(set(diagnostics.get('changed_paths', [])))
        diagnostics.update(changed_paths=paths[:20], changed_paths_total=len(paths),
                           changed_paths_truncated=len(paths) > 20)
        domains = diagnostics.get('changed_domains', [])
        diagnostics['refresh_code_review'] = bool(
            set(domains) & {'native_dependencies', 'policy'} or
            ('product' in domains and not diagnostics.get('output_boundary_only')))
        if set(domains) & {'native_sources', 'native_scope'}:
            impact = receipt_review_impact(repo, work)
            diagnostics['review_impact'] = impact
            if not diagnostics['refresh_code_review']:
                diagnostics['refresh_code_review'] = impact['refresh_code_review']
        diagnostics['refresh_project_baseline'] = bool(set(domains) & {'product', 'policy', 'baseline'})
        diagnostics['refresh_native_completion'] = reason != 'current'
        if changed_inputs:
            diagnostics['changed_inputs'] = list(changed_inputs)
        canonical = row.get('canonical_report')
        refs = [dict(ref) for ref in row.get('reports', []) if not canonical or ref['path'] == canonical]
        navigation = execution_navigation(repo, work, row, fresh=reason == 'current')
        next_commands = navigation['next_commands']
        if reason == 'unobserved' and not next_commands:
            # Unrelated reports have no trusted execution identity. Existing
            # admitted checks remain useful candidates for a fresh capture.
            seen = set()
            for candidate in reversed(rows[-20:]):
                if candidate.get('status') != 'passed':
                    continue
                for command in execution_guidance(repo, work, candidate):
                    key = tuple(command['argv'])
                    if key not in seen:
                        next_commands.append(command)
                        seen.add(key)
        return {'fresh': reason == 'current', 'reason': reason, 'error': codes[reason],
                'run_id': row.get('run_id'), 'command': row.get('command'),
                'canonical_reports': refs[:20], 'diagnostics': diagnostics, **diagnostics,
                **navigation, 'next_commands': next_commands}

    if not rows:
        return result('unobserved')
    if rows[-1].get('status') != 'passed':
        return result('failed_or_unresolved', rows[-1])
    if reports and not related:
        return result('unobserved', {})
    # A report path is trusted only at its recorded hash, even if a caller has
    # supplied the new hash after editing it. Never relabel tampering as absence.
    damaged, unobserved = [], False
    for ref in reports:
        if not any(ref.get('path') == known.get('path') for row in related for known in row.get('reports', [])):
            unobserved = True
            continue
        recorded = any(ref in row.get('reports', []) for row in related)
        try:
            intact = sha256_file(repo_file(repo, ref['path'])) == ref['sha256']
        except (ValueError, OSError):
            intact = False
        if not recorded or not intact:
            damaged.append(ref['path'])
    if damaged:
        return result('report_changed', changes={'changed_domains': ['reports'], 'changed_paths': damaged})
    if unobserved:
        return result('unobserved')
    current = inputs(repo, work)
    material = material_inputs(repo, work)
    repair = (work.get('sdd') or {}).get('completion_repair') or {}
    excluded = set()
    if repair.get('kind') == 'product':
        if 'execution_boundary' not in repair:
            return result('generation_stale')
        excluded = set(repair['execution_boundary'])
    binding = binding if binding is not None else (work.get('sdd') or {}).get('completion_evidence') or {}
    bound_current = (repair.get('kind') != 'product' and binding.get('evidence_protocol') == 2 and binding.get('inputs') == current
                     and all(ref in binding.get('reports', []) for ref in reports))
    accepted = []
    blocker = None
    for row in reversed(rows):
        if row.get('run_id') in excluded:
            continue
        if (row.get('generation') != work.get('execution_generation', 0) and not bound_current) or row.get('inputs') != current or row.get('domains') != material:
            continue
        if row.get('status') != 'passed':
            blocker = row
            break
        accepted.extend(row.get('reports', []))
    if all(ref in accepted for ref in reports):
        return result('current')
    if blocker:
        return result('failed_or_unresolved', blocker)
    differences = changed(selected.get('domains') or {}, material)
    if 'product' in differences['changed_domains']:
        from scripts.review_report_registry import registered_outputs
        before, after = (selected.get('domains') or {}).get('product', {}), material.get('product', {})
        product_paths = {path for path in set(before) | set(after) if before.get(path) != after.get(path)}
        boundary_paths = sorted((set(before) - set(after)) & registered_outputs(repo, work))
        if boundary_paths:
            differences.update(output_boundary_changed=True, output_boundary_paths=boundary_paths[:20],
                               output_boundary_paths_total=len(boundary_paths),
                               output_boundary_only=product_paths == set(boundary_paths))
    changed_inputs = sorted(key for key in set(selected.get('inputs') or {}) | set(current)
                            if (selected.get('inputs') or {}).get(key) != current.get(key))
    if differences['changed_domains'] or changed_inputs:
        differences.update(previous_summary=digest({'inputs': selected.get('inputs'), 'domains': selected.get('domains')}),
                           current_summary=digest({'inputs': current, 'domains': material}))
        return result('input_stale', changes=differences, changed_inputs=changed_inputs)
    return result('generation_stale')


def receipt_error(explanation, *, code=None):
    """Carry structured diagnostics through existing ValueError boundaries."""
    reason = code or explanation['error'] or 'NATIVE_COMPLETION_EXECUTION_SOURCE_REQUIRED'
    detail = explanation['reason']
    if explanation.get('changed_paths'):
        detail += ': ' + ', '.join(explanation['changed_paths'])
    if explanation.get('run_id'):
        detail += ' (execution ' + explanation['run_id'] + ')'
    error = ValueError(reason + ': ' + detail)
    error.receipt_explanation = explanation
    error.diagnostics = [{'code': reason, 'field': 'verification',
                          'expected': 'current recorded execution and immutable report bytes',
                          'actual': explanation['reason'], 'freshness': explanation}]
    error.next_commands = explanation.get('next_commands', [])
    return error


def receipt_matches(repo, work, reports, *, binding=None):
    """Compatibility wrapper; admission and explanations cannot diverge."""
    return explain_receipt(repo, work, reports, binding=binding)['fresh']



def report_path(repo, requested, run_id):
    """A fresh execution owns fresh bytes; requested paths are stable aliases."""
    from scripts.path_guard import repo_file
    target = repo_file(repo, requested)
    return target.parent / '.cao-executions' / run_id / target.name


def resolve_report(repo, work, name):
    """Resolve an execution output request to its latest canonical receipt."""
    from scripts.path_guard import repo_file
    relative = repo_file(repo, name).relative_to(repo).as_posix()
    row = next((r for r in reversed(receipts(work)) if r.get('requested_report') == relative), None)
    if row:
        if row.get('status') != 'passed' or not row.get('reports'):
            raise ValueError('NATIVE_EXECUTION_NOT_PASSED: inspect latest execution ' + row['run_id'])
        return row['reports'][0]['path']
    return relative


def command(args):
    from scripts.cao_runtime import repo_root, now, sha256_file
    from scripts.cao_work_store import resolve_work, load_work, save_work, queue_event
    from scripts.lifecycle_contract import inputs, enabled
    from scripts.state_store import repo_transaction
    from scripts.path_guard import provider_artifact
    from scripts.cao_provider_workflows import provider_output_dirs
    from scripts.runtime_store import start_run
    from scripts.runtime_execution import execute, owner, owner_status, finish_execution
    from scripts.native_reports import read
    repo = repo_root(args.repo)
    with repo_transaction(repo):
        work = resolve_work(repo, args.work)
        if not work or not enabled(work) or work.get('status') != 'active':
            raise ValueError('ACTIVE_CONTRACT_2_WORK_REQUIRED')
        try:
            validate_command(work, args.command, repo)
        except ValueError as exc:
            if not hasattr(exc, 'admitted_commands'):
                raise
            print(json.dumps({'ok': False, 'error': str(exc),
                              'admitted_commands': exc.admitted_commands,
                              'admitted_commands_total': exc.admitted_commands_total,
                              'next': 'Reuse an admitted check with the requested output path. Declare a new command only when a different check is actually required.'}))
            return 2
        path = provider_artifact(repo, args.report, provider_output_dirs(work['sdd']['provider'], repo))
        if path.suffix.lower() not in {'.md', '.txt', '.log', '.json', '.yaml', '.yml'} or not path.parent.is_dir():
            raise ValueError('NATIVE_EXECUTION_LOG_PATH_REQUIRED')
        if path.relative_to(repo).as_posix() in material_inputs(repo, work)['native_sources']:
            raise ValueError('NATIVE_EXECUTION_REPORT_IS_SOURCE')
        known_outputs = set(work['sdd'].get('native_execution_reports', [])) | set(work['sdd'].get('native_completion_report_outputs', []))
        known_outputs.update(ref['path'] for ref in (work['sdd'].get('completion_evidence') or {}).get('reports', []))
        known_outputs.update(ref['path'] for execution in receipts(work) for ref in execution.get('reports', []))
        if path.exists() and path.relative_to(repo).as_posix() not in known_outputs:
            raise ValueError('NATIVE_EXECUTION_REPORT_PATH_OCCUPIED: choose a fresh report path; existing unregistered files remain inputs')
        pending = [r for r in work['sdd'].get('native_host_executions', []) if r.get('status') == 'running']
        if pending:
            retry = next((r for r in pending if r['run_id'] == args.retry_of), None)
            if retry is None:
                raise ValueError('NATIVE_EXECUTION_HOST_RETRY_REQUIRED: inspect unresolved host effects, then explicitly retry with --retry-of ' + pending[-1]['run_id'])
            retry.update(status='abandoned', observation_sequence=next_observation_sequence(work),
                         resolution={'source': 'agent_declaration', 'kind': 'explicit_retry',
                                     'retry_of': retry['run_id'], 'at': now()})
            queue_event(work, {'event': 'sdd.native_host.execution.abandoned', 'work_item_id': work['id'],
                               'run_id': retry['run_id'], 'resolution': retry['resolution']})
            save_work(repo, work)
            if len(pending) > 1:
                raise ValueError('NATIVE_EXECUTION_HOST_RETRY_REQUIRED: inspect and resolve each remaining host execution before running another check')
        run_id = 'native-' + uuid.uuid4().hex
        canonical = report_path(repo, args.report, run_id)
        outputs = work['sdd'].setdefault('native_execution_reports', [])
        outputs.append(canonical.relative_to(repo).as_posix())
        output = path.relative_to(repo).as_posix()
        if output not in outputs:
            outputs.append(output)
        from scripts.evidence_domains import dependencies
        observed_dependencies = dependencies(repo, work, [args.command])
        work['sdd']['native_execution_dependencies'] = sorted(set(work['sdd'].get('native_execution_dependencies', [])) | set(observed_dependencies))
        rows = work['sdd'].setdefault('completion_executions', [])
        repair = work['sdd'].get('completion_repair') or {}
        if repair.get('kind') == 'product' and 'execution_boundary' not in repair:
            repair['execution_boundary'] = [row['run_id'] for row in receipts(work)]
        if rows and rows[-1]['status'] == 'running':
            previous = rows[-1]['run_id']
            if owner_status(repo, work['id'], previous) == 'running' or args.retry_of != previous:
                raise ValueError('NATIVE_EXECUTION_UNRESOLVED: inspect runtime show; explicitly retry with --retry-of ' + previous + ' only after inspecting unknown effects')
            rows[-1]['status'] = 'abandoned'
            rows[-1]['resolution'] = {'source': 'agent_declaration', 'kind': 'explicit_retry',
                                     'retry_of': previous, 'at': now()}
            queue_event(work, {'event': 'sdd.completion.execution.abandoned', 'work_item_id': work['id'],
                               'run_id': previous, 'resolution': rows[-1]['resolution']})
        captured = inputs(repo, work)
        row = {'run_id': run_id, 'requested_report': output, 'report_protocol': 2, 'status': 'running', 'inputs': captured, 'command': args.command,
               'generation': work.get('execution_generation', 0), 'observation_sequence': next_observation_sequence(work), 'dependencies': observed_dependencies, 'domains': material_inputs(repo, work), 'at': time.time()}
        rows.append(row)
        start_run(repo, work['id'], run_id, 'native_completion', captured, generation=row['generation'])
        save_work(repo, work)
        wid = work['id']
    with owner(repo, wid, run_id):
        result = execute(repo, wid, run_id, 'command-0001', args.command, args.timeout_seconds, max_bytes=8 * 1024 * 1024)
        finish_execution(repo, wid, run_id, [result])
        with repo_transaction(repo):
            work = load_work(repo, wid)
            row = next(r for r in work['sdd']['completion_executions'] if r['run_id'] == run_id)
            valid = work['sdd']['completion_executions'][-1]['run_id'] == run_id and work.get('status') == 'active' and work.get('execution_generation', 0) == row['generation'] and inputs(repo, work) == captured and material_inputs(repo, work) == row['domains']
            row.setdefault('registration_sequence', row.get('observation_sequence'))
            row['observation_sequence'] = next_observation_sequence(work)
            row['completed_at'] = time.time()
            row.update(status='failed', exit_code=result['exit_code'], runtime=result['runtime'])
            if valid and max(result.get('stdout_bytes', 0), result.get('stderr_bytes', 0)) <= 8 * 1024 * 1024:
                # Store actual runner output, never merely attach an existing report.
                body = result.get('stdout_tail', '') + '\n' + result.get('stderr_tail', '')
                if path.suffix.lower() in {'.json', '.yaml', '.yml'}:
                    body = result.get('stdout_tail') or result.get('stderr_tail', '')
                try:
                    requested = provider_artifact(repo, args.report, provider_output_dirs(work['sdd']['provider'], repo))
                    path = provider_artifact(repo, canonical.relative_to(repo).as_posix(), provider_output_dirs(work['sdd']['provider'], repo))
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with path.open('x', encoding='utf-8') as stream:
                        stream.write(body)
                    # Never overwrite legacy references, even if not yet bound.
                    aliases = []
                    preserved = requested.exists()
                    if not preserved:
                        with requested.open('x', encoding='utf-8') as stream:
                            stream.write(body)
                        aliases = [{'path': output, 'sha256': sha256_file(requested)}]
                    row.update(reports=[{'path': path.relative_to(repo).as_posix(), 'sha256': sha256_file(path)}, *aliases],
                               requested_report_preserved=preserved,
                               canonical_report=path.relative_to(repo).as_posix())
                    try:
                        if result['exit_code'] != 0:
                            raise ValueError('NATIVE_EXECUTION_COMMAND_FAILED')
                        observation = read(repo, work, path, execution=row)
                        row['observation'] = observation
                        if inputs(repo, work) != captured or material_inputs(repo, work) != row['domains']:
                            raise ValueError('NATIVE_EXECUTION_INPUT_CHANGED')
                        work['sdd'].pop('completion_binding_failure', None)
                        row.update(status='passed', reports=[{'path': path.relative_to(repo).as_posix(), 'sha256': sha256_file(path)}, *aliases])
                    except (ValueError, OSError) as exc:
                        row['reason'] = str(exc)
                except (OSError, ValueError) as exc:
                    row.update(status='failed', reason='NATIVE_EXECUTION_ARTIFACT_WRITE_FAILED: ' + str(exc))
            elif not valid:
                row.update(status='stale', reason='NATIVE_EXECUTION_INPUT_CHANGED')
            queue_event(work, {'event': 'sdd.completion.executed', 'work_item_id': wid, 'run_id': run_id, 'status': row['status']})
            save_work(repo, work)
    print(json.dumps({'ok': row['status'] == 'passed', 'execution': row,
                      **execution_navigation(repo, work, row, fresh=row['status'] == 'passed'),
                      'next': 'Use execution.canonical_report for immutable result bytes. The requested --report path is a selector for bind/report-draft; an existing file is preserved.'}))
    return 0 if row['status'] == 'passed' else 2


def repair(args):
    from scripts.cao_runtime import repo_root, now
    from scripts.cao_work_store import resolve_work, save_work, queue_event
    from scripts.state_store import repo_transaction
    repo = repo_root(args.repo)
    with repo_transaction(repo):
        work = resolve_work(repo, args.work)
        if not work or work.get('status') != 'active' or work.get('lifecycle_contract') not in {1, 2}:
            raise ValueError('ACTIVE_CONTRACT_2_WORK_REQUIRED')
        run = work.get('verification') or {}
        if run.get('status') not in {'failed', 'blocked', 'error', 'stale'}:
            from scripts.verification_probe import read_project_result, project_standard, certification
            from scripts.project_context import load_context, selected_scopes
            records = [(scope, read_project_result(repo, scope)) for scope in selected_scopes(load_context(repo), work=work)]
            failed = [(scope, row) for scope, row in records if row.get('status') in {'failed', 'blocked', 'error'}]
            if not failed or len({row.get('run_id') for _, row in failed}) != 1:
                raise ValueError('FAILED_BASELINE_REQUIRED: inspect or rerun cao verification check --project for the bound scopes')
            for scope, row in failed:
                standard = project_standard(repo, scope)
                certified = certification(repo, scope, row) or {}
                if row.get('standard') != standard or certified.get('status') != 'passed' or certified.get('standard') != standard:
                    raise ValueError('PROJECT_VERIFICATION_CHECK_REQUIRED: establish the current project standard before classifying a product repair')
            run = {'run_id': failed[0][1]['run_id'], 'status': failed[0][1]['status'], 'source': 'project_preparation'}
        if not args.reason.strip():
            raise ValueError('REPAIR_REASON_REQUIRED')
        previous = work['sdd'].get('completion_repair')
        if previous and previous.get('kind') == 'product' and args.kind != 'product':
            raise ValueError('NATIVE_PRODUCT_REPAIR_UNRESOLVED: complete native repair before changing its classification')
        if previous:
            work['sdd'].setdefault('completion_repair_history', []).append(previous)
        row = {'kind': args.kind, 'reason': args.reason, 'run_id': run.get('run_id'), 'at': now(), 'source': run.get('source', 'work_verification')}
        if args.kind == 'product':
            row['execution_boundary'] = [item['run_id'] for item in receipts(work)]
        work['sdd']['completion_repair'] = row
        work['execution'].update(phase='implementation' if args.kind == 'product' else 'verification',
                                 step='implementation' if args.kind == 'product' else 'verification')
        queue_event(work, {'event': 'sdd.completion.repair.classified', 'work_item_id': work['id'], **row})
        save_work(repo, work)
    print(json.dumps({'ok': True, 'repair': row}))
    return 0


def validate_command(work, command, repo=None):
    """Only replay a recorded native invocation, never cat/echo an old result."""
    import shlex
    from pathlib import Path
    from scripts.native_validation import execution_command
    if not execution_command(command):
        raise ValueError('NATIVE_EXECUTION_COMMAND_UNBOUND: report replay and inline result synthesis are not native verification commands')
    def identity(value):
        tokens = shlex.split(value)
        if tokens and Path(tokens[0]).name.startswith('python'):
            tokens[0] = 'python'
        return tokens
    sdd = work.get('sdd') or {}
    expected = [value for row in (sdd.get('completion_evidence') or {}).get('observations', []) for value in row.get('commands', [])]
    expected.extend(row['command'] for row in receipts(work) if row.get('status') == 'passed' and row.get('command'))
    recorded = ((sdd.get('workflow') or {}).get('execution') or {}).get('command')
    if recorded:
        expected.append(recorded)
    if repo is not None:
        from scripts.cao_runtime import config
        from scripts.completion_policy import normalize_scripts
        expected.extend(row['command'] for row in normalize_scripts(config(repo).get('verification', {}).get('scripts', [])))
        from scripts.native_validation import commands
        expected.extend(commands(repo, work))
    if not expected or not any(identity(command) == identity(value) for value in expected):
        available = list(dict.fromkeys(expected))
        detail = 'NATIVE_EXECUTION_COMMAND_UNBOUND: use a recorded native command, accepted project check, or declare a command from the bound native specification with cao lifecycle declare'
        if available:
            detail += '; admitted checks: ' + '; '.join(available[:20])
        error = ValueError(detail)
        error.admitted_commands = available[:20]
        error.admitted_commands_total = len(available)
        raise error


def inspect_executions(args):
    from scripts.cao_runtime import repo_root
    from scripts.cao_work_store import resolve_work
    repo = repo_root(args.repo)
    if not 0 <= args.cursor <= 100000:
        raise ValueError('NATIVE_EXECUTION_CURSOR_INVALID')
    work = resolve_work(repo, args.work)
    if not work:
        raise ValueError('NO_WORK_ITEM')
    rows = list(reversed(receipts(work)))
    input_error = None
    selected = rows[args.cursor:args.cursor + args.limit]
    result = []
    for row in selected:
        try:
            explanation = explain_receipt(repo, work, row.get('reports', []))
            if not row.get('reports') and row.get('status') != 'passed':
                explanation.update(fresh=False, reason='failed_or_unresolved', error='NATIVE_EXECUTION_NOT_PASSED',
                                   run_id=row.get('run_id'), next_commands=execution_guidance(repo, work, row))
        except (ValueError, OSError, RuntimeError) as exc:
            input_error = str(exc)
            explanation = {'fresh': False, 'reason': 'input_stale', 'error': 'NATIVE_COMPLETION_SOURCE_INVALID',
                           'input_error': str(exc), 'next_commands': execution_guidance(repo, work, row)}
        result.append({**{k: row.get(k) for k in ('run_id', 'status', 'source', 'command', 'exit_code', 'reason', 'reports')},
                       'fresh': explanation['fresh'], 'freshness': explanation,
                       'diagnostics': explanation.get('diagnostics', {}),
                       'next_commands': explanation['next_commands']})
    print(json.dumps({'ok': True, 'executions': result, 'total': len(rows), 'input_error': input_error,
                      'next_cursor': args.cursor + len(selected) if args.cursor + len(selected) < len(rows) else None}))
    return 0
