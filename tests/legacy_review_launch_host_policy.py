# Historical retired CAO review-controller contract; not part of unittest discovery.
"""Review launch admission is committed only after the host allows the tool."""
import json
import unittest
from tests import test_protocol_consistency as fixtures


class ReviewLaunchHostPolicy(unittest.TestCase):
    def setUp(self):
        self.case = fixtures.ProtocolConsistency('runTest')
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.setup_oneshot()
        self.case.fresh_report()
        from scripts.cao_work_store import load_work, save_work
        self.work = load_work(self.case.repo, self.case.wid)
        self.run = self.work['sdd']['native_reviews']['blind-hunter']
        self.run.pop('execution_binding')
        save_work(self.case.repo, self.work)
        package = json.loads((self.case.repo / self.run['context_package']['path']).read_text())
        self.prompt = (self.case.repo / package['prompt']).read_text()
        manifest = {'version': 1, 'plugin': 'host-fixture', 'tool': 'review_plugin',
            'match': {'agent': 'reviewer'}, 'task_mode': 'single', 'prompt_field': 'content',
            'agent_field': 'agent', 'blocking_path': 'async', 'blocking_value': False}
        rc, out = self.case.run_cli('delegation', 'register', '--manifest-json', json.dumps(manifest))
        self.assertEqual(0, rc, out)
        rc, out = self.case.run_cli('host-event', '--host', 'pi', payload={
            'event': 'session_start', 'session_id': 'launch-coordinator'})
        self.assertEqual(0, rc, out)

    def launch(self):
        rc, out = self.case.run_cli('host-event', '--host', 'pi', payload={
            'event': 'pre_tool', 'session_id': 'launch-coordinator', 'toolName': 'review_plugin',
            'input': {'agent': 'reviewer', 'async': False, 'content': self.prompt}})
        self.assertEqual(0, rc, out)
        return out

    def session(self):
        from scripts.cao_sessions import load_session
        return load_session(self.case.repo, 'launch-coordinator', host='pi')

    def test_registered_content_prompt_is_a_review_launch_not_a_product_patch(self):
        result = self.launch()
        self.assertEqual('allow', result['decision'], result)
        self.assertEqual(1, self.session()['review_launch_calls'])
        self.assertEqual(1, len(self.session()['review_launch_reservations']))
        repeated = self.launch()
        self.assertEqual('deny', repeated['decision'])
        self.assertIn('DUPLICATE', repeated['reason'])
        self.assertEqual(1, self.session()['review_launch_calls'])

    def test_changed_frozen_prompt_names_exact_source_and_difference_without_reserving(self):
        original = self.prompt
        self.prompt += '\nchanged instructions\n'
        result = self.launch()
        self.assertEqual('deny', result['decision'])
        self.assertIn('NATIVE_REVIEW_PROMPT_PACKAGE_REQUIRED', result['reason'])
        self.assertIn('first_difference_line=', result['reason'])
        self.assertIn('prompt_file=', result['reason'])
        self.assertIn('expected_sha256=', result['reason'])
        self.assertEqual(0, self.session().get('review_launch_calls', 0))
        self.assertFalse(self.session().get('review_launch_reservations'))
        self.prompt = original
        self.assertEqual('allow', self.launch()['decision'])

    def test_host_context_denial_cannot_spend_or_reserve_an_unissued_launch(self):
        from scripts.cao_sessions import save_session
        session = self.session()
        session['review_ticket'] = {'layer': 'blind-hunter'}
        save_session(self.case.repo, session)
        result = self.launch()
        self.assertEqual('deny', result['decision'])
        self.assertIn('NATIVE_REVIEW_EXECUTION_UNBOUND', result['reason'])
        self.assertEqual(0, self.session().get('review_launch_calls', 0))
        self.assertFalse(self.session().get('review_launch_reservations'))
        session.pop('review_ticket')
        save_session(self.case.repo, session)
        self.assertEqual('allow', self.launch()['decision'])

    def test_unobserved_coordinator_cannot_bypass_launch_bookkeeping(self):
        for _ in range(2):
            rc, out = self.case.run_cli('host-event', '--host', 'pi', payload={
                'event': 'pre_tool', 'session_id': 'first-tool-only', 'toolName': 'review_plugin',
                'input': {'agent': 'reviewer', 'async': False, 'content': self.prompt}})
            self.assertEqual(0, rc, out)
            self.assertEqual('deny', out['decision'], out)
            self.assertIn('NATIVE_REVIEW_COORDINATOR_UNOBSERVED', out['reason'])
        self.assertFalse(self.session().get('review_launch_reservations'))

    def test_product_changed_after_ticket_preparation_cannot_launch_stale_reviewer(self):
        (self.case.repo / 'product.py').write_text('value = 999\n')
        result = self.launch()
        self.assertEqual('deny', result['decision'], result)
        self.assertIn('NATIVE_REVIEW_STALE', result['reason'])
        self.assertEqual(0, self.session().get('review_launch_calls', 0))
        self.assertFalse(self.session().get('review_launch_reservations'))

    def test_another_coordinator_cannot_relaunch_reserved_unbound_ticket(self):
        self.assertEqual('allow', self.launch()['decision'])
        rc, out = self.case.run_cli('host-event', '--host', 'pi', payload={
            'event': 'session_start', 'session_id': 'second-coordinator'})
        self.assertEqual(0, rc, out)
        rc, out = self.case.run_cli('host-event', '--host', 'pi', payload={
            'event': 'pre_tool', 'session_id': 'second-coordinator', 'toolName': 'review_plugin',
            'input': {'agent': 'reviewer', 'async': False, 'content': self.prompt}})
        self.assertEqual(0, rc, out)
        self.assertEqual('deny', out['decision'], out)
        self.assertIn('DUPLICATE', out['reason'])
