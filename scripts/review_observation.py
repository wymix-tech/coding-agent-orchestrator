"""Bind review tickets to host-observed task prompts and original output bytes.

This is provenance, not semantic certification. Never infer roles from ordering.
"""
import copy
import hashlib
import json
import re

from scripts.cao_sessions import save_session

PREFIX = 'CAO_REVIEW_TICKET '


def ticket(run, layer):
    return {'run_id': run['id'], 'layer': layer, 'input_sha256': run['input_sha256']}


def task_marker(run, layer):
    return PREFIX + json.dumps(ticket(run, layer), sort_keys=True, separators=(',', ':'))


def observe(repo, work, session, raw, event):
    if not work or not session:
        return
    native_file = raw.get('native_session_file')
    if isinstance(native_file, str) and native_file and len(native_file) < 4096:
        session['native_session_file'] = native_file
        save_session(repo, session)
    if event in {'prompt_submit', 'subagent_start'}:
        prompt = raw.get('prompt')
        if not isinstance(prompt, str) or len(prompt.encode()) > 128 * 1024:
            return
        markers = re.findall(r'(?m)^(?:Task:[ \t]*)?' + PREFIX + r'(\{[^\n]+\})\s*$', prompt)
        if len(markers) != 1:
            return
        try:
            value = json.loads(markers[0])
        except ValueError:
            return
        if not isinstance(value, dict) or not isinstance(value.get('layer'), str):
            return
        reviews = (work.get('sdd') or {}).get('native_reviews') or {}
        run = reviews.get(value.get('layer')) or {}
        if not run or value != ticket(run, value.get('layer')):
            return
        if session['id'] in run.get('existing_session_ids', []):
            return
        from scripts.review_packages import prompt_matches
        if not prompt_matches(repo, run, prompt):
            session['review_binding_error'] = 'NATIVE_REVIEW_PROMPT_PACKAGE_REQUIRED'
            save_session(repo, session)
            return
        previous = session.get('review_ticket')
        if previous and previous != value:
            return  # An existing task cannot be relabeled by a later prompt.
        session['review_ticket'] = value
        save_session(repo, session)
    if session.get('review_ticket'):
        auto_bind(repo, work, session)
        if event == 'post_tool' and not raw.get('isError', raw.get('is_error', False)):
            collect_written_artifact(repo, work, session, raw)
            from scripts.review_packages import observe_reads
            observe_reads(repo, work, session, raw)
    if event in {'turn_end', 'stop', 'subagent_stop'} and session.get('review_ticket'):
        message = raw.get('last_assistant_message')
        if isinstance(message, str) and message.strip() and len(message.encode()) <= 1024 * 1024:
            run = (work.get('sdd', {}).get('native_reviews') or {}).get(session['review_ticket']['layer']) or {}
            if (run.get('execution_binding') or {}).get('session_id') == session['id']:
                record_output(repo, work, run, session, raw, message=message)
            save_session(repo, session)


def read_requirements(repo, run, session):
    """Evaluate reads against an observation snapshot, never later session state."""
    if not run.get('context_package'):
        return [], [], None
    try:
        from scripts.review_packages import policy
        package = policy(repo, run, check_claims=False)
        missing_reads = sorted(set(package.get('required_reads', [])) - set(session.get('review_read_paths', [])))
        # An output observation supplies its own final-output phase.
        phases = set(session.get('review_completed_phases', [])) | {'final_output_observed'}
        missing_phases = sorted(set(package.get('required_phases', [])) - phases)
        return missing_reads, missing_phases, None
    except (ValueError, OSError, KeyError) as exc:
        return [], [], str(exc)


def parseable(repo, record):
    from scripts.native_obligations import load_findings
    from scripts.path_guard import repo_file
    try:
        load_findings(repo_file(repo, record['path']))
        return True
    except (ValueError, OSError, KeyError):
        return False


def record_output(repo, work, run, session, raw, *, message=None, artifact=None):
    """Append one immutable observation; identical bytes may have different timing."""
    from scripts.review_dispatch import bundle_root
    if 'review_output_history' not in session:
        # Preserve old single-value provenance without inventing event order or timing.
        session['review_output_history'] = output_candidates(repo, run, session)
        observed_hash = session.get('review_output_sha256')
        if observed_hash:
            session['review_output_history'].append({'legacy': True, 'message_sha256': observed_hash, 'eligible': False})
    history = session['review_output_history']
    session['review_output_history_version'] = 1
    event_id = raw.get('event_id') or raw.get('eventId') or raw.get('toolCallId') or raw.get('tool_call_id')
    if event_id is not None and any(row.get('host_event_id') == event_id for row in history):
        return
    sequence = max((row.get('observation_sequence', 0) for row in history), default=0) + 1
    root = bundle_root(repo, work, run['layer'], run)
    root.mkdir(parents=True, exist_ok=True)
    event_key = hashlib.sha256((session['id'] + ':' + str(sequence)).encode()).hexdigest()[:24]
    row = {**ticket(run, run['layer']), 'session_id': session['id'],
           'event_id': event_key, 'host_event_id': event_id, 'observation_sequence': sequence,
           'reviewer': copy.deepcopy((run.get('execution_binding') or {}).get('reviewer')),
           'host': session.get('host'), 'host_session_id': session.get('host_session_id'),
           'review_read_paths': list(session.get('review_read_paths', [])),
           'review_completed_phases': list(session.get('review_completed_phases', []))}
    if message is not None:
        original = root / ('original-message-' + event_key + '.txt')
        findings = root / ('message-findings-' + event_key + '.md')
        for path, content in ((original, message), (findings, extract_findings(message))):
            if path.exists() and path.read_bytes() != content.encode():
                raise ValueError('NATIVE_REVIEW_COLLECTED_EVIDENCE_CHANGED')
            if not path.exists():
                path.write_text(content, encoding='utf-8')
        row.update(artifact_record(repo, findings), original_message=artifact_record(repo, original),
                   message_sha256=hashlib.sha256(message.strip().encode()).hexdigest())
        session['review_output_sha256'] = row['message_sha256']
        session['review_completed_phases'] = sorted(set(session.get('review_completed_phases', [])) | {'final_output_observed'})
    else:
        row.update(artifact)
    missing_reads, missing_phases, context_error = read_requirements(repo, run, row)
    row.update(missing_required_reads=missing_reads, missing_required_phases=missing_phases,
               context_error=context_error, parseable=parseable(repo, row))
    row['eligible'] = row['parseable'] and not missing_reads and not missing_phases and not context_error
    history.append(row)
    # Acknowledgements are retained but cannot replace findings selected earlier.
    if row['eligible'] or (row['parseable'] and not session.get('review_message_artifact')):
        session['review_message_artifact'] = {**artifact_record(repo, repo / row['path']), 'source_event_id': event_key}


def output_candidates(repo, run, session):
    from scripts.path_guard import repo_file
    history = session.get('review_output_history')
    if history is None:
        # Legacy output can be recovered, but missing temporal evidence is never invented.
        records = [*session.get('review_artifacts', []), session.get('review_message_artifact') or {}]
        history = [{**record, 'legacy': True, 'eligible': not run.get('context_package')}
                   for record in records if record]
    rows = []
    for record in history:
        row = dict(record)
        if row.get('legacy') and row.get('message_sha256'):
            recovered = session.get('review_recovered_legacy_outputs', {}).get(row['message_sha256'])
            if recovered:
                row.update(recovered, eligible=not run.get('context_package'))
        row['intact'] = False
        try:
            row['actual_sha256'] = hashlib.sha256(repo_file(repo, row['path']).read_bytes()).hexdigest()
            row['intact'] = row['actual_sha256'] == row['sha256']
            original = row.get('original_message')
            if original:
                row['intact'] = row['intact'] and hashlib.sha256(repo_file(repo, original['path']).read_bytes()).hexdigest() == original['sha256']
        except (ValueError, OSError, RuntimeError, KeyError):
            pass
        row['parseable'] = parseable(repo, row) if row['intact'] else False
        identity = (row.get('legacy') or
                    all(row.get(key) == value for key, value in ticket(run, run['layer']).items())
                    and row.get('session_id') == (run.get('execution_binding') or {}).get('session_id')
                    and row.get('reviewer') == (run.get('execution_binding') or {}).get('reviewer'))
        row['identity_matches'] = bool(identity)
        row['eligible'] = bool(row.get('eligible') and row['parseable'] and row['intact'] and identity)
        rows.append(row)
    return rows


def extract_findings(message):
    # Only the host's explicit trailing transport envelope is removed.
    findings = re.sub(r'\n```acceptance-report[ \t]*\n.*?\n```[ \t]*\s*\Z', '', message, flags=re.S)
    return findings.strip() if findings != message else message


def artifact_record(repo, path):
    return {'path': path.relative_to(repo).as_posix(),
            'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'collector_version': 1}


def auto_bind(repo, work, session):
    value = session['review_ticket']
    run = (work.get('sdd', {}).get('native_reviews') or {}).get(value['layer']) or {}
    if run.get('execution_binding') or session.get('kind') != 'subagent':
        return
    from scripts.cao_sessions import load_session
    parent = load_session(repo, session.get('parent_session_id'), host=session.get('host'))
    if not parent or parent.get('kind') != 'primary' or parent.get('status') != 'active':
        return
    from scripts.review_binding import delegated_reviewer
    from scripts.native_obligations import review_inputs
    from scripts.cao_snapshot import code_snapshot
    try:
        delegated_reviewer(repo, run, review_inputs(repo, work, code_snapshot),
                           (parent['host'], parent['host_session_id']), session['id'],
                           run['model'], run['id'], run['input_sha256'])
    except ValueError as exc:
        session['review_binding_error'] = str(exc)
        save_session(repo, session)
        return
    from scripts.review_dispatch import stamp_report
    stamp_report(repo, work, value['layer'], run)
    from scripts.cao_work_store import save_work
    save_work(repo, work)


def collect_written_artifact(repo, work, session, raw):
    # Only a successful host-observed write by the bound reviewer may attest a file.
    name = raw.get('tool_name') or raw.get('toolName') or raw.get('name')
    payload = raw.get('tool_input') or raw.get('input') or raw.get('arguments') or raw.get('args') or {}
    if name not in {'write', 'write_file'} or not isinstance(payload, dict):
        return
    run = (work.get('sdd', {}).get('native_reviews') or {}).get(session['review_ticket']['layer']) or {}
    if (run.get('execution_binding') or {}).get('session_id') != session['id']:
        return
    from scripts.path_guard import provider_artifact
    from scripts.bmad_project import output_dirs
    try:
        path = provider_artifact(repo, payload.get('path') or payload.get('file_path') or '', output_dirs(repo))
        content = payload.get('content')
        if not isinstance(content, str) or len(content.encode()) > 1024 * 1024 or path.read_bytes() != content.encode():
            return
        from scripts.review_dispatch import bundle_root
        root = bundle_root(repo, work, run['layer'], run)
        root.mkdir(parents=True, exist_ok=True)
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        snapshot = root / ('findings-' + sha + path.suffix)
        if snapshot.exists() and snapshot.read_bytes() != content.encode():
            session['review_binding_error'] = 'NATIVE_REVIEW_COLLECTED_EVIDENCE_CHANGED'
            save_session(repo, session)
            return
        if not snapshot.exists():
            snapshot.write_bytes(content.encode())
        records = session.setdefault('review_artifacts', [])
        record = {**artifact_record(repo, snapshot), 'source_path': path.relative_to(repo).as_posix()}
        record_output(repo, work, run, session, raw, artifact=record)
        if record not in records:
            records.append(record)
        save_session(repo, session)
    except (ValueError, OSError, RuntimeError):
        return


def validate_source(repo, run, source):
    if run.get('task_binding_version') != 1:
        return  # Historical unbound evidence is not retroactively recertified.
    from scripts.cao_sessions import load_session
    binding = run.get('execution_binding') or {}
    session = load_session(repo, binding.get('session_id'), host=binding.get('host')) or {}
    if session.get('review_ticket') != ticket(run, run['layer']):
        raise ValueError('NATIVE_REVIEW_TASK_MISMATCH')
    _, _, context_error = read_requirements(repo, run, session)
    if context_error:
        raise ValueError(context_error)
    rows = output_candidates(repo, run, session)
    actual = hashlib.sha256(source.read_bytes()).hexdigest()
    # A source path identifies its event even when a later event has equal bytes.
    relative = source.relative_to(repo).as_posix()
    exact = [row for row in rows if row.get('path') == relative]
    matches = exact or [row for row in rows if row.get('sha256') == actual]
    for row in reversed(matches):
        if row['eligible'] and row.get('sha256') == actual:
            return row
    if matches:
        if not any(row['identity_matches'] for row in matches):
            raise ValueError('NATIVE_REVIEW_TASK_MISMATCH: the source event belongs to a different bound reviewer or ticket')
        if any(not row['intact'] for row in matches):
            raise ValueError('NATIVE_REVIEW_COLLECTED_EVIDENCE_CHANGED')
        if any(row.get('legacy') for row in matches) and run.get('context_package'):
            raise ValueError('NATIVE_REVIEW_OUTPUT_TIMING_UNPROVEN: resume the bound reviewer and re-emit complete findings')
        if any(row['parseable'] for row in matches):
            raise ValueError('NATIVE_REVIEW_OUTPUT_BEFORE_REQUIRED_READS: resume the bound reviewer, complete required reads and re-emit complete findings')
        raise ValueError('NATIVE_REVIEW_FINDINGS_INVALID: acknowledgements are not findings')
    if any(row.get('path') and not row['intact'] for row in rows):
        raise ValueError('NATIVE_REVIEW_COLLECTED_EVIDENCE_CHANGED')
    if rows:
        raise ValueError('NATIVE_REVIEW_OUTPUT_SOURCE_MISMATCH: use the exact collected artifact bytes')
    raise ValueError('NATIVE_REVIEW_OUTPUT_UNOBSERVED: collect the bound reviewer output through its host adapter')



def validate_source_event(repo, run, source, report):
    """Validate a report's explicit event pin without replacing it with equal bytes."""
    selected = validate_source(repo, run, source)
    if 'source_event_id' not in report:
        return selected  # Legacy reports did not record a separate event reference.
    from scripts.cao_sessions import load_session
    from scripts.review_diagnostics import invalid
    binding = run.get('execution_binding') or {}
    session = load_session(repo, binding.get('session_id'), host=binding.get('host')) or {}
    actual = hashlib.sha256(source.read_bytes()).hexdigest()
    eligible = [row for row in output_candidates(repo, run, session)
                if row['eligible'] and row.get('sha256') == actual and row.get('event_id')]
    requested = report['source_event_id']
    if isinstance(requested, str) and requested:
        for row in eligible:
            if row['event_id'] == requested:
                return row
    invalid('NATIVE_REVIEW_OUTPUT_EVENT_MISMATCH', '$.source_event_id',
            {'eligible_event_ids': [row['event_id'] for row in eligible]}, requested)

def diagnose(repo, work, layer):
    from scripts.cao_sessions import load_session
    run = (work.get('sdd', {}).get('native_reviews') or {}).get(layer) or {}
    binding = run.get('execution_binding') or {}
    session = load_session(repo, binding.get('session_id'), host=binding.get('host')) or {}
    missing_reads, missing_phases, context_error = read_requirements(repo, run, session)
    artifacts = output_candidates(repo, run, session)
    candidates = [row for row in artifacts if row['eligible']]
    selection_error = None
    selected = None
    from scripts.review_dispatch import bundle_root
    report_path = bundle_root(repo, work, layer, run) / 'report.json' if run else None
    if report_path is not None and report_path.is_file():
        try:
            previous = json.loads(report_path.read_text())
            if previous.get('source_sha256'):
                selected = next((row for row in candidates
                                 if row['sha256'] == previous['source_sha256']
                                 and (not previous.get('source_event_id') or row.get('event_id') == previous['source_event_id'])), None)
                if selected is None:
                    selection_error = 'NATIVE_REVIEW_REPORT_SOURCE_UNAVAILABLE'
        except (ValueError, OSError, AttributeError):
            selection_error = 'NATIVE_REVIEW_REPORT_INVALID'
    if not selection_error and not selected and len({row['sha256'] for row in candidates}) > 1:
        selection_error = 'NATIVE_REVIEW_SOURCE_AMBIGUOUS'
    binding_error = session.get('review_binding_error')
    if binding and session.get('review_ticket') != ticket(run, layer):
        binding_error = 'NATIVE_REVIEW_TASK_MISMATCH'
        if not missing_reads and not missing_phases:
            selection_error = binding_error
    phase = ('resolved' if run.get('status') == 'passed' else 'classified' if run.get('status') == 'classified'
             else 'collected' if candidates else 'bound' if binding else 'prepared')
    next_step = ('Repair the frozen context package: ' + context_error if context_error else
                 'Resume the bound reviewer and complete required reads: ' + ', '.join(missing_reads) if missing_reads else
                 'Resume the bound reviewer and complete required phases: ' + ', '.join(missing_phases) if missing_phases else
                 'Use review draft with a candidate path; use --source explicitly when outputs differ.' if candidates else
                 'Resume the same bound reviewer, recheck inputs and re-emit complete findings; acknowledgements cannot qualify earlier output.' if artifacts else
                 'Collect the bound reviewer output or recover the exact observed legacy message.')
    if selection_error:
        next_step = selection_error + ': select an eligible candidate using review draft --source <path>; classify the selected findings again.'
    return {'ok': context_error is None, 'layer': layer, 'run_id': run.get('id'), 'input_sha256': run.get('input_sha256'),
            'phase': phase, 'binding': binding, 'session_status': session.get('status'),
            'binding_error': binding_error,
            'completion_ready': not context_error and not selection_error and not binding_error and bool(candidates),
            'source_selection_error': selection_error, 'selected_source_event_id': selected.get('event_id') if selected else None,
            'missing_required_reads': missing_reads, 'missing_required_phases': missing_phases,
            'context_error': context_error, 'original_message_sha256': session.get('review_output_sha256'),
            'artifacts': artifacts, 'candidates': candidates, 'next': next_step}


def recover(repo, work, layer, source):
    """Restore legacy output only after matching its previously observed full message."""
    from scripts.cao_sessions import load_session
    from scripts.path_guard import provider_artifact
    from scripts.bmad_project import output_dirs
    from scripts.review_dispatch import bundle_root
    from scripts.path_guard import repo_file
    run = (work.get('sdd', {}).get('native_reviews') or {}).get(layer) or {}
    binding = run.get('execution_binding') or {}
    session = load_session(repo, binding.get('session_id'), host=binding.get('host')) or {}
    if not binding or session.get('review_ticket') != ticket(run, layer):
        raise ValueError('NATIVE_REVIEW_EXECUTION_UNBOUND')
    path = provider_artifact(repo, source, output_dirs(repo))
    if path.stat().st_size > 1024 * 1024:
        raise ValueError('NATIVE_REVIEW_OUTPUT_TOO_LARGE')
    message = path.read_text(encoding='utf-8-sig')
    return recover_message(repo, work, layer, message)


def recover_message(repo, work, layer, message, source_event_id=None):
    from scripts.cao_sessions import load_session
    from scripts.review_dispatch import bundle_root
    from scripts.path_guard import repo_file
    run = (work.get('sdd', {}).get('native_reviews') or {}).get(layer) or {}
    binding = run.get('execution_binding') or {}
    session = load_session(repo, binding.get('session_id'), host=binding.get('host')) or {}
    if not binding or session.get('review_ticket') != ticket(run, layer):
        raise ValueError('NATIVE_REVIEW_EXECUTION_UNBOUND')
    if len(message.encode()) > 1024 * 1024:
        raise ValueError('NATIVE_REVIEW_OUTPUT_TOO_LARGE')
    actual = hashlib.sha256(message.strip().encode()).hexdigest()
    history = session.get('review_output_history')
    if history is not None:
        matching = [row for row in history if row.get('message_sha256') == actual
                    and (source_event_id is None or row.get('event_id') == source_event_id)]
        if not matching:
            raise ValueError('NATIVE_REVIEW_OUTPUT_SOURCE_MISMATCH: recovery requires an observed original message')
        row = matching[-1]
        if row.get('legacy'):
            return recover_legacy_message(repo, work, layer, run, session, message, actual)
        original = row['original_message']
        content = extract_findings(message)
        # Recover bytes into the existing event identity, preserving its original timing.
        for record, text in ((original, message), (row, content)):
            target = repo_file(repo, record['path'])
            if hashlib.sha256(text.encode()).hexdigest() != record['sha256']:
                raise ValueError('NATIVE_REVIEW_OUTPUT_SOURCE_MISMATCH')
            if target.exists() and target.read_bytes() != text.encode():
                raise ValueError('NATIVE_REVIEW_COLLECTED_EVIDENCE_CHANGED')
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                target.write_text(text, encoding='utf-8')
        validate_source(repo, run, repo / row['path'])
        return {'ok': True, 'findings_file': row['path'], 'source_event_id': row['event_id'],
                'original_message_sha256': actual, 'next': 'Draft from this observed event.'}
    expected = session.get('review_output_sha256')
    if not expected or actual != expected:
        raise ValueError('NATIVE_REVIEW_OUTPUT_SOURCE_MISMATCH: recovery requires the exact observed original message')
    return recover_legacy_message(repo, work, layer, run, session, message, expected)


def recover_legacy_message(repo, work, layer, run, session, message, expected):
    from scripts.review_dispatch import bundle_root
    root = bundle_root(repo, work, layer, run)
    root.mkdir(parents=True, exist_ok=True)
    original = root / ('recovered-original-message-' + expected + '.txt')
    findings = root / ('recovered-findings-' + expected + '.md')
    content = extract_findings(message)
    for target, text in ((original, message), (findings, content)):
        if target.exists() and target.read_bytes() != text.encode():
            raise ValueError('NATIVE_REVIEW_COLLECTED_EVIDENCE_CHANGED')
        if not target.exists():
            target.write_text(text, encoding='utf-8')
    record = {**artifact_record(repo, findings), 'recovered_from_sha256': expected,
              'original_message': artifact_record(repo, original)}
    session['review_message_artifact'] = record
    if 'review_output_history' in session:
        session.setdefault('review_recovered_legacy_outputs', {})[expected] = record
    save_session(repo, session)
    # Restoring legacy bytes cannot retroactively prove read-before-output order.
    validate_source(repo, run, findings)
    return {'ok': True, 'findings_file': findings.relative_to(repo).as_posix(),
            'original_message_sha256': expected, 'next': 'Generate a fresh triage with review draft.'}
