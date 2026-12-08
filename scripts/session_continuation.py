"""Bounded navigation correction after a phase transition; no gate authority."""


def suggest(work, session, action, raw, *, runtime_ready):
    if not work or not session or not runtime_ready:
        return None
    turn = session.get('user_turn_id')
    intent = session.get('execution_intent') or {}
    binding = work.get('request_binding') or {}
    route = ((work.get('sdd') or {}).get('route_decision') or {}).get('id')
    transitioned = bool(route and route != session.get('turn_start_route_id'))
    compacted = bool(turn and session.get('compacted_turn_id') == turn)
    from scripts.orchestration_policy import enabled as provider_owned
    native_action = (action.get('reason') == 'NATIVE_IMPLEMENTATION_CONTINUE'
                     or provider_owned(work) and action.get('reason') == 'NATIVE_WORKFLOW_CONTINUE')
    if (not turn or raw.get('user_turn_id') != turn or session.get('continued_turn_id') == turn
            or session.get('kind') != 'primary' or session.get('work_item_id') != work['id']
            or work.get('status') != 'active' or work.get('blockers') or work.get('pause') or session.get('pending_question')
            or intent.get('intent') != 'execute' or intent.get('turn_id') != turn
            or intent.get('work_id') != work['id'] or intent.get('source_id') != session.get('latest_user_source')
            or binding.get('kind') != 'host-user-input' or binding.get('requirement') != work.get('requirement')
            or action.get('type') != 'agent' or not native_action
            or raw.get('can_continue') is not True or raw.get('waiting_for_input') is not False
            or raw.get('outcome') != 'completed' or not (transitioned or compacted)):
        return None
    return {'turn_id': turn, 'reason': 'CURRENT_ACTION_REFRESH',
            'instruction': 'Reconcile the current Work with the latest user instructions. ' + action['instruction']}


def runtime_ready(repo, work):
    from scripts.recovery_plan import plan
    from scripts.host_effects import effects
    from scripts.cao_sessions import list_sessions
    from scripts.work_operations import pending
    try:
        from scripts.orchestration_policy import enabled as provider_owned
        if provider_owned(work):
            from scripts.runtime_conflicts import state
            return not work.get('pause') and not pending(repo) and state(repo, work, operation='activate')['ready']
        if pending(repo) or plan(repo, work).get('unresolved_runs') or effects(repo, work['id'], pending_only=True):
            return False
        return not any(s.get('kind') == 'subagent' and s.get('status') == 'active'
                       and s.get('work_item_id') == work['id'] for s in list_sessions(repo))
    except (ValueError, OSError, KeyError, RuntimeError):
        return False


def declare_intent(repo, work, identity, source_id, intent):
    from scripts.cao_sessions import load_session, save_session
    from scripts.request_binding import select_source
    if intent not in {'execute', 'plan', 'query', 'pause'}:
        raise ValueError('REQUEST_INTENT_REQUIRED')
    select_source(repo, work['requirement'], source_id, identity)
    session = load_session(repo, identity[1], host=identity[0]) if identity else None
    if (not session or session.get('kind') != 'primary' or session.get('status') != 'active'
            or session.get('work_item_id') != work['id'] or not session.get('user_turn_id')
            or session.get('latest_user_source') != source_id):
        raise ValueError('REQUEST_CURRENT_TURN_REQUIRED')
    declaration = {'intent': intent, 'source_id': source_id, 'turn_id': session['user_turn_id'],
                   'work_id': work['id'], 'declared_by': 'agent', 'authority': 'continuation-only'}
    from scripts.orchestration_policy import enabled as provider_owned
    if provider_owned(work) and intent in {'pause', 'execute'}:
        from scripts.cao_work_store import queue_event, save_work
        from scripts.cao_runtime import now
        if intent == 'pause':
            work['pause'] = {'source_id': source_id, 'turn_id': session['user_turn_id'], 'occurred_at': now()}
        else:
            work.pop('pause', None)
        queue_event(work, {'event': 'work.intent.' + intent, 'work_id': work['id'], 'work_item_id': work['id'],
                          'idempotency_key': 'intent:' + work['id'] + ':' + source_id + ':' + intent,
                          'generation': work.get('execution_generation', 0), 'source': 'coordinator-declaration',
                          'references': [{'source_id': source_id}], 'intent': declaration})
        save_work(repo, work)
    session['execution_intent'] = declaration
    save_session(repo, session)
    return declaration
