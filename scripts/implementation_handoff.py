"""Bind native implementation handoffs to observed launches, not child labels."""
import hashlib
import re

from scripts.cao_runtime import now
from scripts.cao_sessions import list_sessions, load_session, save_session
from scripts.cao_tool_policy import _event_key
from scripts.cao_work_store import queue_event, save_work
from scripts.native_obligations import implementation_contract
from scripts.native_route import intent_hash
from scripts.path_guard import repo_file


def _initial(work):
    from scripts.orchestration_policy import enabled
    if enabled(work):
        return False
    sdd = work.get('sdd') or {}
    return (sdd.get('provider') == 'bmad'
            and (sdd.get('route_decision') or {}).get('build_route') == 'dispatch')


def _identity(repo, work):
    decision = work['sdd']['route_decision']
    return {'work_id': work['id'], 'route_id': decision['id'],
            'requirement_sha256': work['requirement']['sha256'],
            'intent_sha256': intent_hash(repo_file(repo, decision['primary_artifact'])),
            'contract': implementation_contract(repo, work)}


def _matches(row, identity):
    return all(row.get(key) == value for key, value in identity.items())


def _blocked(reason, instruction):
    return {'ready': False, 'reason': reason, 'next': instruction}


def launch_request(repo, work, raw):
    """Recognize the native implementation assignment, never all child calls."""
    if not work or not _initial(work):
        return False
    payload = raw.get('input') or raw.get('tool_input') or raw.get('arguments') or {}
    if not isinstance(payload, dict) or not isinstance(payload.get('task'), str):
        return False
    if _event_key(raw, 'toolName', 'tool_name', 'tool', 'name').lower() != 'subagent':
        return False
    try:
        expected = _prompt(repo, work, implementation_contract(repo, work))
        return _digest(payload['task']) == _digest(expected)
    except (OSError, ValueError, KeyError):
        return False


def _prompt(repo, work, contract):
    text = repo_file(repo, contract['path']).read_text()
    match = re.search(r'(?im)^.*launch a subagent[^\n]*\n', text)
    if not match:
        raise ValueError('NATIVE_IMPLEMENTATION_PROMPT_UNAVAILABLE')
    block = re.search(r'(?m)^>[^\n]*(?:\n>[^\n]*)*', text[match.end():])
    if not block:
        raise ValueError('NATIVE_IMPLEMENTATION_PROMPT_UNAVAILABLE')
    prompt = '\n'.join(re.sub(r'^> ?', '', line) for line in block[0].splitlines()).strip()
    if '{spec_file}' not in prompt:
        raise ValueError('NATIVE_IMPLEMENTATION_PROMPT_UNAVAILABLE')
    return prompt.replace('{spec_file}', str(repo_file(repo, work['sdd']['route_decision']['primary_artifact'])))


def _digest(prompt):
    return hashlib.sha256(prompt.strip().removeprefix('Task: ').encode()).hexdigest()


def reserve_launch(repo, work, session, raw):
    """Reserve only after current native gates pass; this is not execution proof."""
    from scripts.cao_native_sync import implementation_preflight
    from scripts.project_verification import project_prerequisite
    from scripts.cao_tool_policy import verification_capability_state
    project = project_prerequisite(repo, work)
    if project:
        return _blocked(project['reason'], project['instruction'])
    for state in (implementation_preflight(repo, work), verification_capability_state(repo, work)):
        if not state['ready']:
            return state
    if (not session or session.get('kind') != 'primary' or session.get('status') != 'active'
            or session.get('work_item_id') != work['id']):
        return _blocked('NATIVE_IMPLEMENTATION_COORDINATOR_UNOBSERVED', 'Resume an active primary session before dispatching implementation.')
    identity = _identity(repo, work)
    preparation = work['sdd'].get('implementation_preparation') or {}
    if (preparation.get('contract') != identity['contract'] or preparation.get('route_id') != identity['route_id']
            or preparation.get('session_id') != session['host_session_id']
            or preparation.get('host') != session['host']):
        return _blocked('NATIVE_IMPLEMENTATION_HANDOFF_REQUIRED',
                        'After route acceptance, read the complete current implementation step in this coordinator session; earlier reads are not preparation evidence.')
    from scripts.cao_native_sync import _read_native_status
    spec = repo_file(repo, work['sdd']['route_decision']['primary_artifact'])
    status, _, _, _ = _read_native_status('bmad', [spec])
    if status != 'in_progress' or not re.search(r'(?m)^baseline_commit:\s*\S+', spec.read_text()):
        return _blocked('NATIVE_IMPLEMENTATION_STATUS_REQUIRED', 'Set the approved SPEC in-progress and capture baseline_commit before dispatch.')
    payload = raw.get('input') or raw.get('tool_input') or raw.get('arguments') or {}
    if (payload.get('async') is not False or payload.get('worktree', False) is not False
            or payload.get('context', 'fresh') != 'fresh' or payload.get('fork')
            or (payload.get('agent') != 'worker' and payload.get('context') != 'fresh')
            or any(key in payload for key in ('tasks', 'chain', 'session', 'resume', 'runId', 'workflow', 'args', 'options', 'action'))):
        return _blocked('NATIVE_IMPLEMENTATION_TRANSPORT_UNSUPPORTED', 'Use one synchronous, context-free implementation task in the current repository; no inherited session or alternate worktree.')
    cwd = payload.get('cwd', str(repo))
    if not isinstance(cwd, str) or repo_file(repo, cwd) != repo.resolve():
        return _blocked('NATIVE_IMPLEMENTATION_CWD_MISMATCH', 'Launch implementation in the current Work repository.')
    try:
        expected = _prompt(repo, work, identity['contract'])
    except ValueError as exc:
        return _blocked(str(exc), 'Restore the installed native implementation prompt; do not invent a replacement task.')
    if payload['task'].strip() != expected:
        return _blocked('NATIVE_IMPLEMENTATION_TASK_MISMATCH', 'Use the literal native implementation handoff with only its SPEC path substituted.')
    call = _event_key(raw, 'toolCallId', 'tool_call_id', 'tool_use_id', 'call_id')
    if not call:
        return _blocked('NATIVE_IMPLEMENTATION_CALL_ID_REQUIRED', 'A host-observed launch call identity is required.')
    # A failed plugin result alone says nothing about a live child process.
    for coordinator in list_sessions(repo):
        prior = coordinator.get('implementation_launch') or {}
        if prior.get('work_id') != work['id']:
            continue
        if coordinator['id'] == session['id'] and prior.get('call_id') == call:
            if prior.get('finished') or prior.get('inspection'):
                return _blocked('NATIVE_IMPLEMENTATION_LAUNCH_CLOSED', 'This invocation already returned; inspect its partial effects before an explicitly requested new attempt.')
            return {'ready': True} if _matches(prior, identity) else _blocked('NATIVE_IMPLEMENTATION_LAUNCH_STALE', 'Use a new observed launch after repairing current inputs.')
        child = load_session(repo, prior.get('child_session_id'), host=coordinator['host'])
        inspected = bool(prior.get('inspection'))
        if prior and ((not prior.get('finished') and not inspected) or (not child and not inspected)
                      or (child and child.get('status') != 'ended')):
            return _blocked('NATIVE_IMPLEMENTATION_RUN_UNRESOLVED', 'Inspect the existing launch and child status; wait for actual child shutdown. If no child was observed, record explicit plugin/file inspection with cao runtime settle-launch. Do not retry automatically.')
    from scripts.host_effects import effects
    if effects(repo, work['id'], pending_only=True):
        return _blocked('NATIVE_IMPLEMENTATION_EFFECT_UNRESOLVED',
                        'Inspect unfinished host calls with cao runtime effects; child shutdown does not settle unknown effects. Use the existing audited settle-effect inspection before a new writer.')
    session['implementation_launch'] = {**identity, 'call_id': call, 'task_sha256': _digest(expected),
        'existing_session_ids': [item['id'] for item in list_sessions(repo)], 'observed_at': now(), 'finished': False}
    save_session(repo, session)
    queue_event(work, {'event': 'sdd.implementation.launch_observed', 'session_id': session['host_session_id'],
                       'call_id': call, 'route_id': identity['route_id'], 'occurred_at': now()})
    save_work(repo, work)
    return {'ready': True}


def observe(repo, work, session, raw, event):
    if not work or not session or not _initial(work):
        return
    if event == 'post_tool' and session.get('kind') == 'primary':
        launch = session.get('implementation_launch') or {}
        call = _event_key(raw, 'toolCallId', 'tool_call_id', 'tool_use_id', 'call_id')
        if call and call == launch.get('call_id'):
            launch['finished'] = True
            launch['is_error'] = bool(raw.get('isError', raw.get('is_error', False)))
            save_session(repo, session)
        return
    if session.get('kind') != 'subagent' or event not in {'subagent_start', 'prompt_submit'}:
        return
    prompt = raw.get('prompt')
    if not isinstance(prompt, str) or len(prompt.encode()) > 128 * 1024:
        return
    parent = load_session(repo, session.get('parent_session_id'), host=session['host'])
    if (not parent or parent.get('kind') != 'primary' or parent.get('status') != 'active'
            or parent.get('work_item_id') != work['id'] or session.get('status') != 'active'):
        return
    launch = parent.get('implementation_launch') or {}
    identity = _identity(repo, work)
    if (not _matches(launch, identity) or launch.get('finished') or launch.get('inspection')
            or session['id'] in launch.get('existing_session_ids', [])
            or _digest(prompt) != launch.get('task_sha256')
            or launch.get('child_session_id') not in {None, session['id']}):
        return
    if launch.get('child_session_id') == session['id']:
        return  # Replayed prompts never manufacture another handoff observation.
    launch['child_session_id'] = session['id']
    save_session(repo, parent)
    session['implementation_binding'] = {**identity, 'parent_session_id': parent['id'], 'launch_call_id': launch['call_id']}
    save_session(repo, session)
    work['sdd']['native_implementation'] = {**identity, 'session_id': session['host_session_id'],
        'host': session['host'], 'mode': 'subagent', 'launch_call_id': launch['call_id'], 'observed_at': now()}
    queue_event(work, {'event': 'sdd.implementation.observed', 'mode': 'subagent', 'route_id': identity['route_id'],
                       'session_id': session['host_session_id'], 'call_id': launch['call_id'], 'occurred_at': now()})
    save_work(repo, work)


def child_write_state(repo, work, session_id):
    evidence = work['sdd'].get('native_implementation') or {}
    session = load_session(repo, session_id, host=evidence.get('host'))
    binding = (session or {}).get('implementation_binding') or {}
    parent = load_session(repo, binding.get('parent_session_id'), host=(session or {}).get('host'))
    launch = (parent or {}).get('implementation_launch') or {}
    if (session and session.get('status') == 'active' and session.get('kind') == 'subagent'
            and session.get('work_item_id') == work['id'] and parent and parent.get('status') == 'active'
            and parent.get('work_item_id') == work['id'] and launch.get('child_session_id') == session['id']
            and evidence.get('session_id') == session['host_session_id'] and evidence.get('host') == session['host']
            and binding.get('launch_call_id') == launch.get('call_id') == evidence.get('launch_call_id')
            and all(_matches(row, _identity(repo, work)) for row in (launch, binding, evidence))):
        return {'ready': True}
    return _blocked('NATIVE_IMPLEMENTATION_CHILD_UNBOUND',
                    'The coordinator must dispatch the current literal native task and observe this actual child; a child label or step read is not a handoff.')


def settle_launch(repo, work, args):
    """An explicit inspected disposition is not process or completion proof."""
    from scripts.effect_resolution import inspection_evidence, settle
    parent = load_session(repo, args.session, host=args.host)
    launch = (parent or {}).get('implementation_launch') or {}
    if not parent or parent.get('work_item_id') != work['id'] or launch.get('call_id') != args.call:
        raise ValueError('NATIVE_IMPLEMENTATION_LAUNCH_NOT_FOUND')
    active = [row for row in list_sessions(repo)
              if row.get('parent_session_id') in {parent['id'], parent['host_session_id']}
              and row.get('work_item_id') == work['id'] and row.get('host') == args.host
              and row.get('kind') == 'subagent' and row.get('status') == 'active'
              and row['id'] not in launch.get('existing_session_ids', [])]
    if active:
        raise ValueError('NATIVE_IMPLEMENTATION_CHILD_ACTIVE: inspect the actual child/plugin shutdown first')
    evidence = inspection_evidence(repo, args)
    if launch.get('inspection'):
        return {'ok': True, 'status': 'already_inspected', 'resolution': launch['inspection']}
    # Resolve a missing parent-tool result using the existing audited mechanism.
    # Returned tool results keep their original already_resolved contract.
    from scripts.host_effects import effects
    if any((row['host'], row['session_id'], row['tool_call_id']) == (args.host, args.session, args.call)
           for row in effects(repo, work['id'])):
        settle(repo, work, args)
    resolution = {'source': 'agent_declaration', 'resolution': args.resolution,
                  'evidence': evidence, 'reason': args.reason, 'occurred_at': now()}
    launch['inspection'] = resolution
    save_session(repo, parent)
    queue_event(work, {'event': 'sdd.implementation.launch_inspected', 'work_item_id': work['id'],
                       'host': args.host, 'session_id': args.session, 'tool_call_id': args.call, **resolution})
    save_work(repo, work)
    return {'ok': True, 'resolution': resolution,
            'note': 'Explicit inspection declaration only; no process termination, implementation success or gate approval is certified.'}


def bound_context(repo, work, session):
    if not work or not session or not session.get('implementation_binding'):
        return ''
    from scripts.orchestration_policy import enabled
    if enabled(work):
        return ''
    try:
        state = child_write_state(repo, work, session['host_session_id'])
    except (ValueError, OSError, KeyError, RuntimeError):
        return ''
    if not state['ready']:
        return ''
    source = work['sdd']['route_decision']['primary_artifact']
    return ('\nCAO_IMPLEMENTATION_BOUND: host startup matched this actual child to the coordinator dispatch. '
            'Start from the assigned SPEC `' + source + '`; do not run coordinator bootstrap/status or register its workflow. '
            'Current write, approval and review gates still apply; this handoff does not certify completion.')


def initial_child_guard(repo, work, session_id, kind):
    if not _initial(work):
        return None
    contract = implementation_contract(repo, work)
    if not contract or not contract['subagent_default']:
        return None
    if kind == 'subagent':
        evidence = work['sdd'].get('native_implementation') or {}
        session = load_session(repo, session_id, host=evidence.get('host'))
        pending = any((row.get('implementation_launch') or {}).get('work_id') == work['id']
                      and not (row.get('implementation_launch') or {}).get('inspection')
                      and not (row.get('implementation_launch') or {}).get('finished')
                      for row in list_sessions(repo))
        if ((session or {}).get('implementation_binding') or not evidence or pending
                or evidence.get('session_id') == session_id):
            return child_write_state(repo, work, session_id)
        return None
    for row in list_sessions(repo):
        launch = row.get('implementation_launch') or {}
        if launch.get('work_id') != work['id'] or launch.get('inspection'):
            continue
        child = load_session(repo, launch.get('child_session_id'), host=row['host'])
        if not launch.get('finished') or not child or child.get('status') != 'ended':
            return _blocked('NATIVE_IMPLEMENTATION_CHILD_REQUIRED', 'Resolve the active implementation assignment before another writer changes its product files.')
    return None
