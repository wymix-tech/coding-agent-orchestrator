"""Coordinator-reported SDD review history; never execution or completion authority."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from scripts.cao_runtime import now
from scripts.state_store import atomic_json, repo_transaction

POLICY = 'coordinator-records-v1'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', value):
        raise ValueError('REVIEW_RECORD_ID_INVALID')
    return value


def folder(repo, work):
    return repo / '.orchestrator/review-records' / identifier(work['id'])


def history(repo, work):
    root = folder(repo, work)
    if root.is_symlink() or root.parent.is_symlink():
        raise ValueError('REVIEW_RECORD_PATH_UNSAFE')
    rows = []
    for path in root.glob('*.json'):
        if path.is_symlink():
            raise ValueError('REVIEW_RECORD_PATH_UNSAFE')
        row = json.loads(path.read_text())
        if (not isinstance(row, dict) or not isinstance(row.get('id'), str)
                or not isinstance(row.get('body'), dict)
                or type(row.get('sequence')) is not int
                or row.get('operation') not in {'announce', 'record'}):
            raise ValueError('REVIEW_RECORD_HISTORY_INVALID: ' + path.name)
        rows.append(row)
    return sorted(rows, key=lambda r: (r['sequence'], r['id']))


def legacy(work):
    sdd = work.get('sdd') or {}
    rows = [(name, run) for name, run in (sdd.get('native_reviews') or {}).items() if name != '_contract']
    rows.extend((item.get('layer', 'historical'), item.get('review', {})) for item in sdd.get('native_review_history', []) if isinstance(item, dict))
    for unit in (sdd.get('native_units') or {}).values():
        rows.extend((name, run) for name, run in (unit.get('reviews') or {}).items() if name != '_contract')
    result, seen = [], set()
    for name, run in rows:
        if not isinstance(run, dict):
            continue
        rid = run.get('id') or digest([name, run])[:24]
        if rid in seen:
            continue
        seen.add(rid)
        result.append({'id': rid, 'name': name, 'provenance': 'legacy_import',
                       'status': 'completed' if run.get('status') == 'passed' else 'historical_incomplete',
                       'legacy_status': run.get('status'), 'report': run.get('report'), 'read_only': True})
    return result


def migration_backup(repo, work):
    from scripts.cao_work_store import work_path
    import shutil
    path = repo / '.orchestrator/backups/review-policy' / (work['id'] + '.json')
    if not path.exists() and work_path(repo, work['id']).is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(work_path(repo, work['id']), path)


def migrate(repo, work, *, apply=False):
    result = {'review_policy': POLICY, 'changed': work.get('review_policy') != POLICY,
              'legacy': legacy(work), 'status_preserved': work.get('status')}
    if apply and result['changed']:
        from scripts.cao_work_store import save_work, work_path
        migration_backup(repo, work)
        work['review_policy'] = POLICY
        work.setdefault('review_records', [])
        save_work(repo, work)
    return result


def provenance(repo):
    from scripts.cao_providers import host_session_identity
    from scripts.cao_sessions import load_session
    identity = host_session_identity(None)
    if not identity:
        return {'source': 'manual', 'claim': 'coordinator_reported'}
    session = load_session(repo, identity[1], host=identity[0])
    if session and (session.get('kind') == 'subagent' or session.get('review_ticket')):
        raise ValueError('REVIEW_RECORD_COORDINATOR_ONLY')
    return {'source': 'coordinator_reported', 'host': identity[0], 'session_id': identity[1]}


def required(body, key):
    value = body.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError('REVIEW_RECORD_REQUIRED: ' + key)
    return value


def references(repo, items):
    if not isinstance(items, list):
        raise ValueError('REVIEW_RECORD_REFERENCES_INVALID')
    result = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError('REVIEW_RECORD_REFERENCE_INVALID')
        ref = dict(item)
        try:
            path = (repo / str(item.get('path', ''))).resolve()
            path.relative_to(repo.resolve())
            ref.update(availability='available', sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        except (OSError, ValueError):
            ref['availability'] = 'unavailable'
        result.append(ref)
    return result


def append(repo, work, body, *, review=None):
    """One immutable batch/result file is committed before repairing its Work index."""
    from scripts.cao_work_store import save_work
    if not isinstance(body, dict):
        raise ValueError('REVIEW_RECORD_OBJECT_REQUIRED')
    request = required(body, 'request_id')
    source = provenance(repo)
    operation = 'record' if review else 'announce'
    if review:
        identifier(review)
        required(body, 'summary')
        if body.get('status') not in {'completed', 'failed', 'cancelled'}:
            raise ValueError('REVIEW_RECORD_STATUS_INVALID')
        if body.get('outcome') not in {None, 'approved', 'changes_requested', 'inconclusive'}:
            raise ValueError('REVIEW_RECORD_OUTCOME_INVALID')
    else:
        required(body, 'provider')
        reviews = body.get('reviews')
        if not isinstance(reviews, list) or not reviews or any(not isinstance(v, dict) for v in reviews):
            raise ValueError('REVIEW_RECORD_REVIEWS_REQUIRED')
        keys = [required(v, 'key') for v in reviews]
        if len(set(keys)) != len(keys):
            raise ValueError('REVIEW_RECORD_DUPLICATE_KEY')
        for value in reviews:
            required(value, 'name'); required(value, 'scope')
    with repo_transaction(repo):
        records = history(repo, work)
        payload = {'operation': operation, 'review': review, 'body': body}
        existing = next((v for v in records if v.get('request_id') == request), None)
        if existing and existing['input_sha256'] != digest(payload):
            raise ValueError('REVIEW_RECORD_REQUEST_CONFLICT')
        if existing:
            record = existing
        else:
            rid = 'record-' + digest({'work': work['id'], 'request': request})[:24]
            record = {'id': rid, 'request_id': request, 'operation': operation, 'input_sha256': digest(payload),
                      'created_at': now(), 'sequence': max((r['sequence'] for r in records), default=0) + 1, 'provenance': source, 'body': body,
                      'event_id': rid, 'work_id': work['id'], 'generation': work.get('execution_generation', 0),
                      'occurred_at': now(), 'source': 'coordinator-declaration', 'references': []}
            if review:
                previous = [v for v in records if v.get('review') == review]
                announced = any(any(r['id'] == review for r in v.get('reviews', [])) for v in records)
                record.update(review=review, late_recorded=not announced,
                              references=references(repo, body.get('references', [])))
                if previous:
                    record['supersedes'] = previous[-1]['id']
            else:
                record['reviews'] = [{**v, 'id': 'review-' + digest([work['id'], request, v['key']])[:24],
                                      'status': 'announced'} for v in body['reviews']]
            root = folder(repo, work)
            root.mkdir(parents=True, exist_ok=True)
            atomic_json(root / (rid + '.json'), record)
        if work.get('review_policy') != POLICY:
            migration_backup(repo, work)
        index = sorted(set(work.get('review_records', [])) | {record['id']})
        if work.get('review_records') != index or work.get('review_policy') != POLICY:
            work.update(review_policy=POLICY, review_records=index)
            save_work(repo, work)
        return record


def status(repo, work):
    try:
        records = history(repo, work)
    except (OSError, ValueError) as exc:
        return {'review_policy': POLICY, 'blocking': False, 'reviews': [], 'legacy': legacy(work), 'history': [], 'diagnostic': str(exc)}
    current = {}
    for value in records:
        for announced in value.get('reviews', []):
            current.setdefault(announced['id'], announced)
        if value.get('review'):
            rid = value['review']
            current[rid] = {**current.get(rid, {'id': rid}), **value['body'], 'record': value['id'],
                            'late_recorded': value.get('late_recorded', False), 'provenance': value['provenance'],
                            'references': value.get('references', [])}
    return {'review_policy': POLICY, 'blocking': False, 'reviews': list(current.values()),
            'legacy': legacy(work), 'history': records}


def command(args):
    from scripts.cao_runtime import repo_root
    from scripts.cao_work_store import resolve_work
    repo = repo_root(args.repo)
    with repo_transaction(repo):
        work = resolve_work(repo, args.work)
        if not work:
            raise ValueError('WORK_ITEM_NOT_FOUND')
        action = args.review_action
        if action in {'status', 'diagnose'}:
            result = status(repo, work)
        elif action == 'migrate':
            result = migrate(repo, work, apply=args.apply)
        elif action in {'announce', 'record'}:
            from scripts.json_inputs import read
            body, _ = read(args.input)
            result = append(repo, work, body, review=getattr(args, 'review', None))
        else:
            print(json.dumps({'ok': False, 'error': 'SDD_REVIEW_EXECUTION_CONTROL_RETIRED',
                              'next': 'SDD and Host own reviews. Use cao sdd review announce, record, or status in the coordinator session.'}))
            return 2
    print(json.dumps({'ok': True, **result}, ensure_ascii=False, indent=2))
    return 0
