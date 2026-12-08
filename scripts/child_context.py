"""Read-only assigned-task projection for observed implementation/review children."""
import json

from scripts.cao_providers import host_session_identity
from scripts.cao_sessions import load_session
from scripts.implementation_handoff import child_write_state
from scripts.recovery_plan import read_work
from scripts.orchestration_policy import enabled as provider_owned


def projection(repo, identity, *, requested_work=None):
    session = load_session(repo, identity[1], host=identity[0]) if identity else None
    if not session or (session.get('kind') != 'subagent' and not session.get('review_ticket')):
        return None
    wid = session.get('work_item_id')
    if requested_work and requested_work != wid:
        return {'ok': False, 'mode': 'assigned_task', 'error': 'STALE_CHILD_WORK', 'work_id': wid,
                'next': 'Use only your observed assigned Work; ask the coordinator to resolve a changed assignment.'}
    assignment = {'kind': 'unassigned', 'bound': False, 'reason': 'NATIVE_CHILD_ASSIGNMENT_REQUIRED'}
    try:
        work = read_work(repo, wid) if wid else None
        if work:
            ticket = session.get('review_ticket')
            if ticket:
                assignment = {'kind': 'review', 'bound': True, 'reason': 'SDD_REVIEW_HOST_OWNED',
                              'historical_ticket': ticket}
            elif provider_owned(work):
                assignment = {'kind': 'host_task', 'bound': False, 'reason': 'HOST_OWNED_ASSIGNED_TASK'}
            elif session.get('implementation_binding'):
                state = child_write_state(repo, work, session['host_session_id'])
                assignment = {'kind': 'implementation', 'bound': state['ready'],
                              'reason': 'NATIVE_IMPLEMENTATION_ASSIGNED' if state['ready'] else state['reason']}
                if state['ready']:
                    assignment['spec'] = work['sdd']['route_decision']['primary_artifact']
            else:
                assignment = {'kind': 'host_task', 'bound': False, 'reason': 'HOST_OWNED_ASSIGNED_TASK'}
            if work.get('status') != 'active' or session.get('status') != 'active':
                assignment.update(bound=False, reason='NATIVE_CHILD_WORK_NOT_ACTIVE')
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        assignment.update(bound=False, reason='NATIVE_CHILD_ASSIGNMENT_UNAVAILABLE', diagnostic=str(exc)[:300])
    if assignment['bound'] and assignment['kind'] == 'implementation':
        instruction = ('Continue your observed implementation assignment from the assigned SPEC. '
                       'Read its context and follow the existing native implementation prompt. '
                       'Do not run intake, register a coordinator workflow or create another implementation writer.')
    elif assignment['kind'] in {'review', 'host_task'}:
        instruction = ('Follow the task and inputs provided by the Host/SDD. '
                       'CAO does not control review agents, prompts, models or results. '
                       'The coordinator records metadata and results in the main session.')
    else:
        instruction = ('Ask the coordinator for the existing assigned task and inputs. '
                       'Do not restart intake/bootstrap preparation or infer write authority from a child role.')
    return {'ok': True, 'mode': 'assigned_task', 'work_id': wid,
            'session': {'host': session['host'], 'host_session_id': session['host_session_id'], 'kind': session['kind']},
            'assignment': assignment,
            'next': {'type': 'agent', 'reason': assignment['reason'], 'instruction': instruction},
            'authority': 'Navigation only. Existing product write, requirement approval and technical verification rules remain authoritative.'}


def emit_child_query(repo, args, *, include_action=False):
    value = projection(repo, host_session_identity(getattr(args, 'host', None)), requested_work=getattr(args, 'work', None))
    if value is None:
        return None
    if include_action:
        value['action'] = value['next']
    print(json.dumps(value, ensure_ascii=False))
    return 0 if value['ok'] else 2
