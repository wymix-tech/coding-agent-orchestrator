"""Idempotent ticket recovery using collected bytes and bounded native archives."""
import hashlib
import json
from pathlib import Path
from scripts.path_guard import repo_file


def canonical_source(repo, work, layer):
    from scripts.review_observation import diagnose, validate_source
    state = diagnose(repo, work, layer)
    artifacts = state['candidates']
    from scripts.review_dispatch import bundle_root
    run = work['sdd']['native_reviews'][layer]
    report = bundle_root(repo, work, layer, run) / 'report.json'
    if report.is_file():
        previous = json.loads(report.read_text())
        event_id = previous.get('source_event_id')
        if previous.get('source_sha256'):
            for artifact in reversed(artifacts):
                if artifact['sha256'] == previous['source_sha256'] and (not event_id or artifact.get('event_id') == event_id):
                    source = repo_file(repo, artifact['path'])
                    validate_source(repo, run, source)
                    return artifact['path']
            raise ValueError('NATIVE_REVIEW_REPORT_SOURCE_UNAVAILABLE: restore the pinned source event or explicitly select --source and classify it again')
    unique = {row['sha256']: row for row in artifacts}
    if len(unique) > 1:
        choices = ', '.join(row['path'] for row in unique.values())
        raise ValueError('NATIVE_REVIEW_SOURCE_AMBIGUOUS: select --source from ' + choices)
    if not unique:
        historical = state['artifacts']
        if historical:
            # Report the same actionable timing/parser error as explicit draft.
            validate_source(repo, run, repo_file(repo, historical[-1]['path']))
        raise ValueError('NATIVE_REVIEW_OUTPUT_UNOBSERVED')
    chosen = next(iter(unique.values()))
    source = repo_file(repo, chosen['path'])
    validate_source(repo, run, source)
    return source.relative_to(repo).as_posix()


def archive_candidates(repo, session, explicit=()):
    """Only explicit archives or the bound Pi session's repository directory."""
    candidates = [Path(name).expanduser() for name in explicit]
    recorded = session.get('native_session_file')
    if recorded:
        candidates.append(Path(recorded))
    if session.get('host') == 'pi':
        folder = Path.home() / '.pi/agent/sessions' / ('--' + str(repo.resolve()).strip('/').replace('/', '-') + '--')
        if folder.is_dir() and not folder.is_symlink():
            for index, path in enumerate(sorted(folder.glob('*.jsonl'))):
                if index >= 1000:
                    break
                candidates.append(path)
    return list(dict.fromkeys(candidates))


def archived_message(repo, session, explicit=(), expected_sha256=None):
    history = session.get('review_output_history') or []
    expected = {row['message_sha256'] for row in history if row.get('eligible') and row.get('message_sha256')}
    if expected_sha256 is not None:
        expected = {expected_sha256}
    if not expected and session.get('review_output_sha256'):
        expected = {session['review_output_sha256']}
    if not expected:
        return None
    native_id = session.get('host_session_id')
    for path in archive_candidates(repo, session, explicit):
        if not path.is_absolute():
            path = repo / path
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 64 * 1024 * 1024:
            continue
        with path.open(encoding='utf-8-sig') as stream:
            try:
                header = json.loads(stream.readline(2 * 1024 * 1024))
            except (ValueError, UnicodeError):
                continue
            if not isinstance(header, dict):
                continue
            identified = header.get('type') == 'session' and header.get('id') == native_id
            if not identified:
                continue
            for line in stream:
                if len(line.encode()) > 2 * 1024 * 1024:
                    continue
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                message = record.get('message') or {}
                if not isinstance(message, dict) or message.get('role') != 'assistant':
                    continue
                content = message.get('content') or []
                text = content if isinstance(content, str) else '\n'.join(item['text'] for item in content if isinstance(item, dict) and item.get('type') == 'text' and isinstance(item.get('text'), str))
                if hashlib.sha256(text.strip().encode()).hexdigest() in expected:
                    return text
    return None


def resume(repo, work, layers=None, transcripts=()):
    from scripts.cao_sessions import load_session
    from scripts.review_observation import diagnose, recover_message, ticket
    from scripts.review_dispatch import draft_report, bundle_root
    from scripts.native_obligations import active_layers, review_integrity
    integrity = review_integrity(repo, work)
    if not integrity['ready']:
        return {'ok': False, 'error': integrity['reason'], 'state': integrity,
                'next': integrity.get('next', 'Restore the named evidence or explicitly restart only the affected stale layers; resume never changes input identity.')}
    selected = layers or active_layers(repo, work)
    outputs = []
    for layer in selected:
        run = (work['sdd'].get('native_reviews') or {}).get(layer) or {}
        state = diagnose(repo, work, layer)
        row = {'layer': layer, 'run_id': run.get('id'), 'phase': state['phase']}
        if run.get('status') in {'classified', 'passed'}:
            row['next'] = 'Continue unresolved patches and native checks, then resolve.' if run['status'] == 'classified' else 'Reuse this resolved layer.'
            outputs.append(row)
            continue
        binding = run.get('execution_binding') or {}
        try:
            if not binding:
                row.update(phase='launch_required', error='NATIVE_REVIEW_EXECUTION_UNBOUND',
                           prompt_file=None,
                           next='Register the installed plugin contract with `cao delegation register --manifest-json <contract-json>` if missing, '
                                'then use `cao delegation launch --plugin <id> --agent <installed-agent>` to launch only unbound tickets. '
                                'Pass each frozen prompt verbatim; bind a NEW host-observed reviewer before inspection. '
                                'Independent external sessions may instead use the existing ticket attachment flow. '
                                'Preserve this ticket; restarting Pi or repeating resume alone cannot create a reviewer binding.')
                if run.get('context_package'):
                    from scripts.review_packages import policy
                    row['prompt_file'] = policy(repo, run, check_claims=False)['prompt']
                outputs.append(row)
                continue
            session = load_session(repo, binding.get('session_id'), host=binding.get('host')) or {}
            if not binding or session.get('review_ticket') != ticket(run, layer):
                raise ValueError('NATIVE_REVIEW_EXECUTION_UNBOUND: resume cannot retroactively bind a reviewer')
            report = bundle_root(repo, work, layer, run) / 'report.json'
            previous = json.loads(report.read_text()) if report.is_file() else {}
            pinned = next((record for record in state['artifacts']
                           if previous.get('source_event_id') and record.get('event_id') == previous['source_event_id']
                           and record.get('identity_matches') and not record['intact']), None)
            damaged_qualified = any(record.get('eligible') for record in session.get('review_output_history', [])) and not state['candidates']
            if not state['artifacts'] or damaged_qualified or pinned:
                message = (archived_message(repo, session, transcripts, expected_sha256=pinned['message_sha256'])
                           if pinned and pinned.get('message_sha256') else
                           archived_message(repo, session, transcripts) if not pinned else None)
                if message:
                    recover_message(repo, work, layer, message, source_event_id=pinned.get('event_id') if pinned else None)
                elif session.get('status') == 'active' and not session.get('review_output_sha256'):
                    row.update(phase='waiting', next='Wait for the bound reviewer; do not create another ticket.')
                    outputs.append(row)
                    continue
                else:
                    raise ValueError('NATIVE_REVIEW_ORIGINAL_UNAVAILABLE: supply --transcript <bound-session.jsonl> or explicitly restart this unrecoverable layer with a reason')
            source = canonical_source(repo, work, layer)
            report = bundle_root(repo, work, layer, run) / 'report.json'
            if report.is_file():
                previous = json.loads(report.read_text())
                if previous.get('findings'):
                    from scripts.native_obligations import load_findings, validate_finding_content
                    if previous.get('run_id') != run.get('id') or previous.get('input_sha256') != run.get('input_sha256'):
                        raise ValueError('NATIVE_REVIEW_RUN_STALE_OR_MISMATCH: preserve this report as historical; it belongs to another ticket')
                    validate_finding_content(run, previous, repo_file(repo, source), load_findings(repo_file(repo, source)))
                    if previous.get('findings_file') != source:
                        # Correct only the attested source pointer; preserve judgments.
                        from scripts.state_store import atomic_json
                        previous['findings_file'] = source
                        atomic_json(report, previous)
                    row.update(phase='drafted', source=source, report=report.relative_to(repo).as_posix(), next='Reuse the existing triage judgments; classify after all outputs are collected.')
                    outputs.append(row)
                    continue
            draft = draft_report(repo, work, layer, source)
            row.update(phase='drafted', source=source, report=draft['report'], next=draft['next'])
        except (ValueError, OSError, KeyError) as exc:
            row.update(phase='blocked', error=str(exc), next=state['next'])
        outputs.append(row)
    return {'ok': all(row['phase'] not in {'blocked', 'launch_required'} for row in outputs), 'layers': outputs,
            'next': ('Launch and bind the unbound tickets using each layer\'s next action; preserve existing bindings and outputs.'
                     if any(row['phase'] == 'launch_required' for row in outputs) else
                     'Wait for all outputs, judge the preserved drafts, then classify every layer before patches. Classified layers continue through native checks and resolution.')}
