"""Explicit recorded inspection of a host effect; not an execution receipt."""
import json


def inspection_evidence(repo, args):
    from scripts.path_guard import repo_file
    from scripts.cao_runtime import sha256_file
    if not args.reason.strip():
        raise ValueError('EFFECT_INSPECTION_REASON_REQUIRED')
    if args.evidence != '-':
        path = repo_file(repo, args.evidence)
        if not path.is_file() or not path.read_bytes().strip():
            raise ValueError('EFFECT_INSPECTION_EVIDENCE_REQUIRED')
    try:
        from scripts.json_inputs import read
        inspection, reference = read(args.evidence, repo=repo)
    except (ValueError, UnicodeError):
        raise ValueError('EFFECT_INSPECTION_IDENTITY_REQUIRED: evidence must be JSON with host, session_id, tool_call_id, resolution and observations')
    if not isinstance(inspection, dict) or any(inspection.get(field) != value for field, value in
            [('host', args.host), ('session_id', args.session or None), ('tool_call_id', args.call), ('resolution', args.resolution)]):
        raise ValueError('EFFECT_INSPECTION_IDENTITY_MISMATCH')
    if getattr(args, 'observation_event', None) and inspection.get('observation_event_id') != args.observation_event:
        raise ValueError('EFFECT_INSPECTION_IDENTITY_MISMATCH')
    if not isinstance(inspection.get('observations'), str) or not inspection['observations'].strip():
        raise ValueError('EFFECT_INSPECTION_OBSERVATIONS_REQUIRED')
    if args.evidence == '-':
        reference['inspection'] = inspection
    return reference


def settle(repo, work, args):
    from scripts.cao_runtime import now
    from scripts.cao_work_store import queue_event, save_work
    from scripts.host_effects import effects
    key = (args.host, args.session or None, args.call)
    rows = [row for row in effects(repo, work['id']) if (row['host'], row['session_id'], row['tool_call_id']) == key
            and (not getattr(args, 'observation_event', None) or row.get('observation_event_id') == args.observation_event)]
    if not rows:
        raise ValueError('HOST_EFFECT_NOT_FOUND')
    if rows[0]['state'] == 'resolved':
        return {'ok': True, 'status': 'already_resolved', 'effect': rows[0]}
    evidence = inspection_evidence(repo, args)
    row = {'event': 'tool.effect.settled', 'work_item_id': work['id'], 'host': args.host,
           'session_id': args.session or None, 'tool_call_id': args.call, 'source': 'agent_declaration',
           'resolution': args.resolution, 'reason': args.reason,
           'evidence': evidence,
           'occurred_at': now()}
    if getattr(args, 'observation_event', None):
        row['observation_event_id'] = args.observation_event
    queue_event(work, row)
    save_work(repo, work)
    return {'ok': True, 'resolution': row, 'note': 'Explicit inspection declaration; no process termination or completion is certified.'}
