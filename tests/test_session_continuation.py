"""A continuation is a one-shot navigation correction, never an approval."""
import copy
import unittest


class ContinuationTests(unittest.TestCase):
    def state(self):
        work = {'id': 'w', 'status': 'active', 'requirement': {'sha256': 'req'},
                'request_binding': {'kind': 'host-user-input', 'requirement': {'sha256': 'req'}},
                'sdd': {'route_decision': {'id': 'new'}}}
        session = {'kind': 'primary', 'work_item_id': 'w', 'latest_user_source': 'source',
                   'user_turn_id': 'turn', 'turn_start_route_id': 'old',
                   'execution_intent': {'intent': 'execute', 'source_id': 'source', 'turn_id': 'turn', 'work_id': 'w'}}
        action = {'type': 'agent', 'reason': 'NATIVE_IMPLEMENTATION_CONTINUE', 'instruction': 'Implement'}
        raw = {'can_continue': True, 'waiting_for_input': False, 'outcome': 'completed', 'user_turn_id': 'turn'}
        return work, session, action, raw

    def test_explicit_execution_after_route_transition_can_correct_once(self):
        from scripts.session_continuation import suggest
        w, s, a, r = self.state()
        self.assertEqual('turn', suggest(w, s, a, r, runtime_ready=True)['turn_id'])
        s['continued_turn_id'] = 'turn'
        self.assertIsNone(suggest(w, s, a, r, runtime_ready=True))

    def test_unknown_wait_pause_abort_review_and_stale_source_never_continue(self):
        from scripts.session_continuation import suggest
        mutations = [lambda w,s,a,r: r.pop('waiting_for_input'),
                     lambda w,s,a,r: r.update(waiting_for_input=True),
                     lambda w,s,a,r: r.update(outcome='aborted'),
                     lambda w,s,a,r: r.update(can_continue=False),
                     lambda w,s,a,r: s['execution_intent'].update(intent='pause'),
                     lambda w,s,a,r: s.update(latest_user_source='new question'),
                     lambda w,s,a,r: s.update(kind='subagent'),
                     lambda w,s,a,r: a.update(reason='NATIVE_REVIEW_REQUIRED'),
                     lambda w,s,a,r: w.update(blockers=[{'reason': 'dependency'}]),
                     lambda w,s,a,r: w['requirement'].update(sha256='changed'),
                     lambda w,s,a,r: s.update(pending_question=True)]
        for mutate in mutations:
            values = self.state(); mutate(*values)
            self.assertIsNone(suggest(*values, runtime_ready=True))
        self.assertIsNone(suggest(*self.state(), runtime_ready=False))

    def test_compaction_triggers_only_same_turn_with_explicit_intent(self):
        from scripts.session_continuation import suggest
        w,s,a,r = self.state(); s['turn_start_route_id'] = 'new'
        self.assertIsNone(suggest(w,s,a,r,runtime_ready=True))
        s['compacted_turn_id'] = 'turn'
        self.assertIsNotNone(suggest(w,s,a,r,runtime_ready=True))
        s.pop('execution_intent')
        self.assertIsNone(suggest(w,s,a,r,runtime_ready=True))


class ContinuationIntegrationTests(unittest.TestCase):
    def test_real_host_compaction_corrects_once_and_new_question_invalidates_intent(self):
        from tests import test_protocol_consistency as fixtures
        from scripts.cao_work_store import load_work, save_work
        from scripts.cao_sessions import load_session
        case = fixtures.ProtocolConsistency('runTest')
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.setup_oneshot()
        work = load_work(case.repo, case.wid)
        work['lifecycle_contract'] = 2
        save_work(case.repo, work)
        from scripts.orchestration_policy import migrate
        migrate(case.repo, load_work(case.repo, case.wid))
        case.spec.write_text(case.spec.read_text().replace("status: 'done'", "status: 'in-progress'"))
        rc, out = case.run_cli('sdd', 'spec', 'bind', '--spec', case.spec.relative_to(case.repo), '--replace')
        self.assertEqual(0, rc, out)

        def event(name, **kw):
            rc, out = case.run_cli('host-event', '--host', 'pi', payload={
                'event': name, 'session_id': 'coordinator', 'user_turn_id': 'turn', **kw})
            self.assertEqual(0, rc, out)
            return out

        event('prompt_submit', prompt='Implement this feature')
        source = load_session(case.repo, 'coordinator', host='pi')['latest_user_source']
        for command in [('bind',), ('intent', '--intent', 'execute')]:
            rc, out = case.run_cli('request', *command, '--source', source, '--host', 'pi', '--session', 'coordinator')
            self.assertEqual(0, rc, out)
        event('after_compact')
        flags = dict(can_continue=True, waiting_for_input=False, outcome='completed')
        result = event('before_settle', **flags)
        self.assertIn('continuation', result, result)
        self.assertEqual('turn', result['continuation']['turn_id'], result)
        self.assertNotIn('continuation', event('before_settle', **flags))
        event('prompt_submit', prompt='What is the status?', user_turn_id='question')
        self.assertNotIn('continuation', event('before_settle', user_turn_id='question', **flags))
        self.assertNotEqual(0, case.run_cli('verify')[0], 'correction must not grant native review')
