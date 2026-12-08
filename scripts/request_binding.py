"""Associate observed user inputs with requirements; never infer approval."""
import re

from scripts.project_context import ROOT, read
from scripts.startup_request import pending_request


def _handoff_reception(repo, work, requirement, source_id, identity):
    if not work or not identity or work.get('requirement') != requirement:
        return None
    binding = work.get('request_binding') or {}
    if binding.get('source_id') != source_id or binding.get('requirement') != requirement:
        return None
    from scripts.cao_sessions import load_session, find_handoff
    from scripts.runtime_store import safe_path, read_record
    session = load_session(repo, identity[1], host=identity[0])
    if (not session or session.get('kind') != 'primary' or session.get('status') != 'active'
            or session.get('work_item_id') != work['id']):
        return None
    for path in safe_path(repo, work['id'], 'handoff-acceptance').glob('accept-*.json'):
        record = read_record(path) or {}
        original = record.get('request_binding') or {}
        if (record.get('work_id') != work['id'] or record.get('session_id') != session['id']
                or record.get('generation') != work.get('execution_generation')
                or original.get('source_id') != source_id or original.get('requirement') != requirement):
            continue
        handoff = find_handoff(repo, record.get('handoff_id'))
        if handoff and handoff.get('work_item') == work['id']:
            return path.stem
    return None


def select_source(repo, requirement, source_id, identity, *, work=None):
    pending = pending_request(repo)
    installation = (pending.get('purpose') == 'installation-recovery' and pending.get('source_id')
                    and source_id in {None, pending.get('source_id')})
    if installation and not source_id and identity:
        source_id = pending['source_id']
    if not source_id:
        return {'kind': 'requirement-file', 'requirement': dict(requirement)}
    if not isinstance(source_id, str) or not re.fullmatch(r'user-[a-f0-9]{64}', source_id):
        raise ValueError('REQUEST_SOURCE_INVALID')
    evidence = read(repo / ROOT / 'evidence' / (source_id + '.json'))
    if not evidence or evidence.get('id') != source_id or evidence.get('source') != 'host-user-input':
        raise ValueError('REQUEST_SOURCE_INVALID')
    owner = (evidence.get('host'), evidence.get('session_id'))
    association = 'installation-recovery' if installation else 'agent-selected'
    reception = None
    if not identity or tuple(identity) != owner:
        recovered = bool(installation and identity and owner == (pending.get('host'), pending.get('session_id'))
                         and any(context.get('host') == identity[0] == owner[0]
                                 and context.get('session_id') == identity[1]
                                 and context.get('source_id') == source_id
                                 for context in pending.get('recovery_contexts', [])))
        if not recovered:
            reception = _handoff_reception(repo, work, requirement, source_id, identity)
            if not reception:
                raise ValueError('REQUEST_SOURCE_SESSION_MISMATCH')
            association = 'handoff-recovery'
    return {'kind': 'host-user-input', 'source_id': source_id, 'host': owner[0],
            'session_id': owner[1], 'requirement': dict(requirement), 'association': association,
            **({'received_by': {'host': identity[0], 'session_id': identity[1]}} if association != 'agent-selected' else {}),
            **({'reception_id': reception} if reception else {})}


def record_binding(work, selected):
    """Record provenance and history in memory; callers commit their transaction."""
    from scripts.cao_runtime import now
    from scripts.cao_work_store import queue_event
    previous = work.get('request_binding')
    if previous == selected:
        return
    if previous:
        work.setdefault('request_binding_history', []).append(previous)
    work['request_binding'] = selected
    queue_event(work, {'event': 'request.bound', 'work_item_id': work['id'],
                      'binding': selected, 'previous': previous, 'occurred_at': now()})


def bind_source(repo, work, source_id, identity):
    """Explicit repair retains prior associations in the Work audit history."""
    from scripts.cao_work_store import save_work
    selected = select_source(repo, work['requirement'], source_id, identity, work=work)
    record_binding(work, selected)
    save_work(repo, work)
    return selected


def command(args):
    import json
    from scripts.cao_runtime import repo_root, locked_command
    from scripts.cao_work_store import load_work, load_index
    from scripts.cao_providers import host_session_identity

    @locked_command
    def run(args):
        repo = repo_root(args.repo)
        work = load_work(repo, args.work or load_index(repo).get('active_work'))
        if not work or work.get('status') != 'active':
            raise ValueError('ACTIVE_WORK_REQUIRED')
        identity = host_session_identity(args.host)
        if args.session and args.host:
            identity = (args.host, args.session)
        if args.request_action == 'intent':
            from scripts.session_continuation import declare_intent
            result = declare_intent(repo, work, identity, args.source, args.intent)
            print(json.dumps({'ok': True, 'execution_intent': result}))
        else:
            result = bind_source(repo, work, args.source, identity)
            print(json.dumps({'ok': True, 'request_binding': result}))
        return 0
    return run(args)
