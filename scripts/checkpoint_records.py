"""Idempotent coordinator checkpoints in the existing Work event outbox."""
import re

FIELDS = ('summary', 'step', 'next', 'next_type', 'command', 'completed', 'pending',
          'item', 'resolve', 'cancel', 'unit', 'read', 'session', 'host')


def request(args):
    return {name: getattr(args, name, None) for name in FIELDS}


def prior(repo, work, args):
    identity = getattr(args, 'event_id', None)
    if not identity:
        return None
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', identity):
        raise ValueError('CHECKPOINT_EVENT_ID_INVALID')
    from scripts.runtime_store import work_events
    for row in work_events(repo, work['id']):
        if row.get('event_id') == identity:
            if row.get('event') != 'checkpoint.recorded' or row.get('request') != request(args):
                raise ValueError('CHECKPOINT_EVENT_CONFLICT')
            return row
    return None


def enqueue(repo, work, args):
    from scripts.cao_work_store import queue_event
    from scripts.cao_runtime import now, new_id
    from scripts.path_guard import repo_file
    identity = getattr(args, 'event_id', None) or new_id('checkpoint')
    refs = [{'path': repo_file(repo, name).relative_to(repo.resolve()).as_posix()}
            for name in getattr(args, 'read', [])]
    record = {'event': 'checkpoint.recorded', 'event_id': identity,
              'idempotency_key': 'checkpoint:' + work['id'] + ':' + identity,
              'work_id': work['id'], 'work_item_id': work['id'],
              'generation': work.get('execution_generation', 0), 'occurred_at': now(),
              'source': 'coordinator-declaration', 'references': refs, 'request': request(args),
              'summary': args.summary, 'execution': work.get('execution')}
    # Retain the runtime history transport consumed by existing event readers.
    from scripts.runtime_logs import redact_object
    from scripts.runtime_store import VERSION, settings
    record.update(schema_version=VERSION, recorded_at=now(), payload=redact_object({
        'execution': work.get('execution'), 'summary': args.summary,
        'completed': args.completed, 'pending': args.pending, 'session_id': args.session},
        settings(repo)['redact_values']))
    if args.session:
        record['session_id'] = args.session
    if args.host:
        record['host'] = args.host
    queue_event(work, record)
    work.setdefault('resume', {})['checkpoint_event_id'] = identity
    return record
