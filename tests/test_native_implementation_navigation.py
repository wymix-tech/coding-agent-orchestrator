"""Initial implementation precedes independent review; closure stays strict."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.lifecycle_contract import next_action
from tests import test_protocol_consistency as fixtures


class InitialImplementationNavigation(unittest.TestCase):
    def action(self, *, state='in_progress', reviews=None, history=None, blocker=None, route='oneshot'):
        work = {'id': 'w', 'lifecycle_contract': 2, 'sdd': {'provider': 'bmad',
            'route_decision': {'build_route': route, 'contracts': {
                'implementation': {'path': '_bmad/step-03-implement.md'},
                'review': {'path': '_bmad/step-oneshot.md' if route == 'oneshot' else '_bmad/step-04-review.md'}}},
            'native_reviews': reviews or {}, 'native_review_history': history or []}}
        missing = blocker or {'obligation': 'native_review', 'ready': False,
            'reason': 'NATIVE_REVIEW_REQUIRED', 'next': 'Prepare missing reviewers now.'}
        with patch('scripts.cao_native_sync.native_sync_state', return_value={'state': 'observed', 'canonical': state}):
            return next_action(Path('/tmp'), work, native={'ready': False, 'blockers': [missing]})

    def test_initial_oneshot_follows_native_implement_section_before_review(self):
        result = self.action()
        self.assertEqual('NATIVE_IMPLEMENTATION_CONTINUE', result['reason'])
        self.assertEqual('implementation', result['native_phase'])
        self.assertIn('_bmad/step-oneshot.md', result['instruction'])
        self.assertIn('Implement', result['instruction'])
        self.assertIn('After implementation and native checks', result['instruction'])
        self.assertFalse(result['blocker']['ready'])

    def test_dispatch_uses_implementation_contract_instead_of_review_step(self):
        result = self.action(route='dispatch')
        self.assertEqual('NATIVE_IMPLEMENTATION_CONTINUE', result['reason'])
        self.assertIn('_bmad/step-03-implement.md', result['instruction'])

    def test_accepted_route_does_not_load_review_guide_during_initial_implementation(self):
        from scripts.cao_guidance import agent_guidance
        work = {'lifecycle_contract': 2, 'sdd': {'provider': 'bmad', 'route_decision': {'build_route': 'oneshot'}}}
        with patch('scripts.cao_guidance.restart_state', return_value={'ready': True}), \
             patch('scripts.cao_guidance.provider_native_skills', return_value=[]), \
             patch('scripts.cao_guidance.workflow_skill_identity', return_value=None):
            result = agent_guidance(Path('/tmp'), work, next_action=self.action())
        self.assertFalse(any('bmad-review-' in path for path in result['read_before_action']), result)

    def test_completed_or_reviewing_native_state_keeps_missing_review_gate(self):
        for state in ('completed', 'in_review', 'blocked', 'failed', None):
            with self.subTest(state=state):
                self.assertEqual('NATIVE_REVIEW_REQUIRED', self.action(state=state)['reason'])

    def test_existing_and_historical_reviews_never_become_initial_implementation(self):
        for status in ('running', 'classified', 'passed'):
            self.assertEqual('NATIVE_REVIEW_REQUIRED', self.action(reviews={'blind-hunter': {'id': 'r', 'status': status}})['reason'])
        self.assertEqual('NATIVE_REVIEW_REQUIRED', self.action(history=[{'review': {'id': 'old'}}])['reason'])

    def test_earlier_blockers_and_stale_review_keep_precedence(self):
        for reason in ('NATIVE_REVIEW_STALE', 'NATIVE_ROUTE_REQUIRED', 'VERIFICATION_BASELINE_REQUIRED'):
            result = self.action(blocker={'obligation': 'native_review', 'reason': reason, 'next': 'Recover.'})
            self.assertEqual(reason, result['reason'])

    def test_cli_bind_next_and_bootstrap_allow_initial_tdd_without_certifying_review(self):
        case = fixtures.ProtocolConsistency('runTest')
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.setup_oneshot()
        from scripts.cao_work_store import load_work, save_work
        work = load_work(case.repo, case.wid)
        work['lifecycle_contract'] = 2
        save_work(case.repo, work)
        case.spec.write_text(case.spec.read_text().replace("status: 'done'", "status: 'in-progress'"))
        rc, bound = case.run_cli('sdd', 'spec', 'bind', '--spec', case.spec.relative_to(case.repo), '--replace')
        self.assertEqual(0, rc, bound)
        self.assertEqual('NATIVE_IMPLEMENTATION_CONTINUE', bound['next_action']['reason'])
        rc, result = case.run_cli('next')
        self.assertEqual(0, rc, result)
        self.assertEqual('NATIVE_IMPLEMENTATION_CONTINUE', result['action']['reason'])
        rc, boot = case.run_cli('bootstrap')
        self.assertEqual(0, rc, boot)
        self.assertEqual('NATIVE_IMPLEMENTATION_CONTINUE', boot['next']['reason'])
        self.assertFalse(any('bmad-review-' in path for path in boot['guidance']['read_before_action']), boot['guidance'])
        for tool, payload in [('write', {'path': 'tests/test_new_feature.py', 'content': 'assert False'}),
                              ('bash', {'command': 'python3 preparation_suite.py'})]:
            rc, event = case.run_cli('host-event', '--host', 'pi', payload={
                'event': 'pre_tool', 'session_id': 'initial-implementation', 'toolName': tool, 'input': payload})
            self.assertEqual(0, rc, event)
            self.assertEqual('allow', event['decision'], event)
        (case.repo / 'tests').mkdir(exist_ok=True)
        (case.repo / 'tests/test_new_feature.py').write_text('assert False\n')
        rc, result = case.run_cli('next')
        self.assertEqual('NATIVE_IMPLEMENTATION_CONTINUE', result['action']['reason'])
        work = load_work(case.repo, case.wid)
        self.assertFalse(any(name != '_contract' for name in work['sdd'].get('native_reviews', {})))
        rc, result = case.run_cli('verify')
        self.assertNotEqual(0, rc, result)
        from scripts.native_obligations import review_state
        from scripts.cao_snapshot import code_snapshot
        self.assertEqual('NATIVE_REVIEW_REQUIRED', review_state(case.repo, work, code_snapshot)['reason'])
        case.fresh_report()
        rc, result = case.run_cli('next')
        self.assertEqual(0, rc, result)
        self.assertNotEqual('NATIVE_IMPLEMENTATION_CONTINUE', result['action']['reason'])

    def test_unknown_shell_denial_offers_read_diagnosis_without_weakening_review_gate(self):
        case = fixtures.ProtocolConsistency('runTest')
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.setup_oneshot()
        case.fresh_report()
        for command in ("python3 -c 'print(1)'", "awk 'NR>=1 && NR<=3 {print NR, $0}' _bmad-output/spec-fix.md"):
            rc, event = case.run_cli('host-event', '--host', 'pi', payload={
                'event': 'pre_tool', 'session_id': 'diagnostic-primary', 'toolName': 'bash', 'input': {'command': command}})
            self.assertEqual(0, rc, event)
            self.assertEqual('deny', event['decision'])
            self.assertIn('SHELL_EFFECT_UNKNOWN', event['reason'])
            self.assertIn('direct read tool', event['reason'])
            self.assertIn('review diagnose', event['reason'])
        rc, event = case.run_cli('host-event', '--host', 'pi', payload={
            'event': 'pre_tool', 'session_id': 'diagnostic-primary', 'toolName': 'read', 'input': {'path': '_bmad-output/spec-fix.md'}})
        self.assertEqual('allow', event['decision'], event)
        rc, event = case.run_cli('host-event', '--host', 'pi', payload={
            'event': 'pre_tool', 'session_id': 'diagnostic-primary', 'toolName': 'write', 'input': {'path': 'product.py', 'content': 'changed'}})
        self.assertEqual('deny', event['decision'], event)
        self.assertNotIn('SHELL_EFFECT_UNKNOWN', event['reason'])
