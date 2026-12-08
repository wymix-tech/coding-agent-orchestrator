"""Shared host-effect accounting; observations are not process ownership."""
def effects(repo, wid, pending_only=False):
    from scripts.runtime_queries import events, timestamp
    starts, finishes = {}, {}
    for event in events(repo, wid):
        key = (event.get('host'), event.get('session_id'), event.get('tool_call_id'))
        if not key[-1]:
            partial = event.get('observation_event_id') or (event.get('event_id') if event.get('event') == 'tool.started' else None)
            if not partial:
                continue
            key = (key[0], key[1], '@observation:' + partial)
        if event.get('event') == 'tool.started':
            starts[key] = event
        elif event.get('event') in {'tool.finished', 'tool.effect.settled'}:
            prior = finishes.get(key)
            rank = lambda row: (timestamp(row.get('occurred_at')), row.get('event') == 'tool.effect.settled')
            if prior is None or rank(event) > rank(prior):
                finishes[key] = event
    result = []
    for key, start in starts.items():
        finish = finishes.get(key)
        resolved = bool(finish)
        runtime_state = (finish or {}).get('runtime_state')
        if finish and finish.get('event') != 'tool.effect.settled':
            resolved = runtime_state == 'finished' or not start.get('async') and runtime_state not in {'running', 'outcome_unknown'}
        if pending_only and resolved:
            continue
        result.append({'event_id': start.get('event_id', str(key)),
                       'observation_event_id': start.get('event_id') if not start.get('tool_call_id') else None,
                       **{k: start.get(k) for k in ('host', 'session_id', 'tool_call_id', 'tool', 'occurred_at', 'coverage')},
                       **{k: start.get(k) for k in ('effect', 'targets', 'targets_omitted', 'generation', 'async', 'write_scope')},
                       'runtime_state': runtime_state,
                       'state': 'resolved' if resolved else 'outcome_unknown',
                       'resolution': finish.get('event') if finish else None,
                       'next': None if resolved else 'Inspect this exact call and its execution/plugin evidence; wait for live execution or use runtime settle-effect with matching inspection evidence. Session end alone does not settle effects.'})
    return sorted(result, key=lambda row: str(row.get('occurred_at')))
