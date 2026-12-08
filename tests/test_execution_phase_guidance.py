"""Successful checks are usable before completion binding is admissible."""
import copy
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.native_execution import execution_guidance


class ExecutionPhaseGuidance(unittest.TestCase):
    def setUp(self):
        self.repo = Path('/tmp')
        self.work = {'id': 'work', 'lifecycle_contract': 2, 'sdd': {}}
        self.row = {'status': 'passed', 'canonical_report': 'result.log',
                    'reports': [{'path': 'result.log', 'sha256': 'hash'}]}

    def commands(self, state):
        before = copy.deepcopy(self.work)
        with patch('scripts.lifecycle_contract.prerequisites', return_value=state) as evaluate, \
                patch('scripts.review_guidance.launcher_argv', return_value=['cao']):
            result = execution_guidance(self.repo, self.work, self.row, fresh=True)
        self.assertEqual(before, self.work)
        self.assertEqual(1, evaluate.call_count)
        return result

    def test_classified_check_is_not_premature_completion_binding(self):
        commands = self.commands({'ready': False, 'reason': 'NATIVE_REVIEW_REQUIRED',
                                  'blockers': [{'obligation': 'native_review', 'ready': False}]})
        self.assertFalse(any('bind' in item['argv'] for item in commands))
        self.assertEqual(['cao', 'next', '--work', 'work'], commands[0]['argv'])

    def test_native_finalize_and_other_blockers_do_not_recommend_bind(self):
        for obligation in ('native_finalize', 'baseline', 'active'):
            with self.subTest(obligation=obligation):
                commands = self.commands({'ready': False, 'blockers': [{'obligation': obligation}]})
                self.assertFalse(any('bind' in item['argv'] for item in commands))

    def test_ready_conditions_offer_exact_canonical_reference(self):
        commands = self.commands({'ready': True})
        self.assertEqual(['cao', 'lifecycle', 'bind', '--work', 'work', '--report', 'result.log'], commands[0]['argv'])

    def test_advisory_failure_does_not_turn_execution_success_into_error(self):
        with patch('scripts.lifecycle_contract.prerequisites', side_effect=ValueError('missing context')):
            commands = execution_guidance(self.repo, self.work, self.row, fresh=True)
        self.assertFalse(any('bind' in item['argv'] for item in commands))
        self.assertTrue(any('next' in item['argv'] for item in commands))

    def test_execution_navigation_separates_repair_evidence_from_binding(self):
        from scripts import native_execution
        self.assertTrue(hasattr(native_execution, 'execution_navigation'))
        state = {'ready': False, 'obligations': [{'obligation': 'native_review',
                 'review_phase': 'repair_pending', 'preserve_review': True}],
                 'blockers': [{'obligation': 'native_review'}]}
        with patch('scripts.lifecycle_contract.prerequisites', return_value=state) as evaluate:
            result = native_execution.execution_navigation(self.repo, self.work, self.row, fresh=True)
        self.assertEqual(1, evaluate.call_count)
        self.assertFalse(result['completion_bind_ready'])
        self.assertEqual('repair_pending', result['review_phase'])
        self.assertEqual(['review_resolution'], result['evidence_usage'])
        self.assertTrue(result['preserve_review'])

    def test_next_uses_precise_phase_reason_and_current_repair_command(self):
        from scripts.lifecycle_contract import next_action
        progress = {'phase': 'repair_pending', 'reason': 'NATIVE_REVIEW_REPAIR_REQUIRED',
                    'layers': {'code': {'phase': 'repair_pending'}}}
        blocker = {'obligation': 'native_review', 'reason': 'NATIVE_REVIEW_REQUIRED',
                   'progress_reason': progress['reason'], 'review_phase': progress['phase'],
                   'preserve_review': True, 'review_progress': progress, 'next': 'Finish existing repairs.'}
        result = next_action(self.repo, self.work, native={'ready': False, 'blockers': [blocker]})
        self.assertEqual('NATIVE_REVIEW_REPAIR_REQUIRED', result['reason'])
        self.assertEqual('repair_pending', result['review_phase'])
        self.assertIn('resolution-draft', result['next_commands'][0]['argv'])
