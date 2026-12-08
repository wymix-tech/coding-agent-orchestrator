"""Gate flags explain additional native evidence without expanding defaults."""
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.native_reports import validate_coverage
from scripts.completion_repairs import record, response


class GateBindingNavigation(unittest.TestCase):
    def failure(self, explicit=True, executions=None, receipt_matches=None, policy="provider-owned-v1"):
        work = {'id': 'work-1', 'orchestration_policy': policy, 'requirement': {'sha256': 'req'},
                'path_assessment': {'required_gates': ['tests', 'verification', 'integration_verification', 'integration_plan', 'requirements_clarification', 'code_review']},
                'sdd': {}}
        observation = {'evidence_types': ['execution_result'], 'check_records': [],
                       'identities': {}, 'gate_coverage': ['integration_verification'],
                       'exit_codes': [0], 'commands': ['python -m unittest']}
        receipt = {'status': 'passed', 'canonical_report': 'native.log', 'reports': [{'path': 'native.log'}]}
        with patch('scripts.native_reports.validate_references'), \
             patch('scripts.native_execution.receipt_matches', side_effect=receipt_matches or (lambda *args, **kwargs: True)), \
             patch('scripts.native_execution.receipts', return_value=[receipt] if executions is None else executions):
            with self.assertRaises(ValueError) as caught:
                validate_coverage(Path('/tmp'), work, [{'path': 'native.log'}], [observation],
                                  ['tests', 'verification', 'integration_verification'],
                                  explicit_gates=explicit)
        return caught.exception

    def test_explicit_extra_gate_explains_coverage_and_baseline(self):
        error = self.failure()
        self.assertTrue(str(error).startswith('NATIVE_COMPLETION_GATE_EVIDENCE_REQUIRED:'))
        details = error.gate_navigation
        self.assertEqual(['tests', 'verification', 'integration_verification'], details['requested_gates'])
        self.assertEqual(['integration_verification', 'verification'], details['covered_gates'])
        self.assertEqual(['tests'], details['missing_gates'])
        self.assertEqual('explicit_bind_flags', details['gate_origin'])
        self.assertEqual(['integration_verification'], details['default_native_gates'])
        self.assertEqual(['tests', 'verification'], details['project_baseline_gates'])
        self.assertEqual(['integration_plan', 'requirements_clarification'], details['process_gates'])
        self.assertEqual(['code_review'], details['informational_review_gates'])
        self.assertIn('omit', details['next'])
        command = details['next_commands'][0]['argv']
        self.assertEqual(['--gate', 'tests'], command[-2:])
        self.assertIn('native.log', command)
        self.assertIn('pending', details['next_commands'][0]['purpose'])

    def test_draft_guidance_skips_unrelated_failed_or_stale_receipts(self):
        referenced = {'status': 'passed', 'canonical_report': 'native.log', 'reports': [{'path': 'native.log'}]}
        unrelated = {'status': 'passed', 'canonical_report': 'other.log', 'reports': [{'path': 'other.log'}]}
        failed = {**referenced, 'status': 'failed'}
        self.assertEqual([], self.failure(executions=[unrelated]).gate_navigation['next_commands'])
        self.assertEqual([], self.failure(executions=[failed]).gate_navigation['next_commands'])
        self.assertEqual([], self.failure(executions=[referenced], receipt_matches=iter([True, False])).gate_navigation['next_commands'])
        command = self.failure(executions=[referenced, unrelated]).gate_navigation['next_commands'][0]['argv']
        self.assertIn('native.log', command)
        self.assertNotIn('other.log', command)

    def test_legacy_navigation_does_not_suggest_managed_draft_or_record(self):
        navigation = self.failure(policy='legacy').gate_navigation
        self.assertEqual([], navigation['next_commands'])
        self.assertNotIn('report-record', navigation['next'])

    def test_inferred_scope_is_identified_without_automatic_pass(self):
        self.assertEqual('inferred_report_coverage', self.failure(False).gate_navigation['gate_origin'])

    def test_paused_response_preserves_gate_navigation(self):
        navigation = {'requested_gates': ['tests'], 'missing_gates': ['tests'],
                      'next': 'Inspect actual results before recording judgments.',
                      'next_commands': [{'argv': ['cao', 'lifecycle', 'report-draft']}]}
        row = {'paused': True, 'reason': 'NATIVE_COMPLETION_GATE_EVIDENCE_REQUIRED',
               'reports': {'native.json': 'sha'}, 'detail': 'missing tests',
               'gate_navigation': navigation}
        result = response(row)
        self.assertEqual(navigation, result['gate_navigation'])
        self.assertEqual(navigation['next'], result['next'])
        self.assertEqual(navigation['next_commands'], result['next_commands'])

    def test_failure_record_retains_navigation_for_later_retries(self):
        error = self.failure()
        work = {'id': 'work-1', 'sdd': {}}
        with patch('scripts.completion_repairs.signature', return_value=('fingerprint', {'native.json': 'sha'})), \
             patch('scripts.cao_work_store.save_work'), patch('scripts.cao_work_store.queue_event'):
            row = record(Path('/tmp'), work, ['native.json'], error)
        self.assertEqual(error.gate_navigation, row['gate_navigation'])
        self.assertEqual(error.gate_navigation, response(row)['gate_navigation'])


class GateBindingCliNavigation(unittest.TestCase):
    def test_explicit_extra_gate_recovers_by_default_bind_without_expanding_draft(self):
        from tests.test_native_report_outputs import NativeReportOutputTests
        fixture = NativeReportOutputTests('runTest')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        native = fixture.native
        from scripts.cao_work_store import save_work
        work = native.work()
        if 'tests' not in work['path_assessment']['required_gates']:
            work['path_assessment']['required_gates'].append('tests')
            save_work(fixture.repo, work)
        fixture.execute()
        draft = native.check('lifecycle', 'report-draft', '--log', 'openspec/managed.log')
        self.assertNotIn('tests', {gate for check in draft['draft']['checks'] for gate in check['gates']})
        rc, revision = native.fixture.cli('lifecycle', 'report-record', '--draft', draft['report'], '--input', '-',
                                         payload={'checks': [{'id': check['id'], 'status': 'passed'}
                                                             for check in draft['draft']['checks']]})
        self.assertEqual(0, rc, revision)
        for _ in range(3):
            rc, failure = native.cli('lifecycle', 'bind', '--report', revision['report'], '--gate', 'tests')
            self.assertEqual(2, rc, failure)
            self.assertIn('gate_navigation', failure, failure)
            self.assertEqual(['tests'], failure['gate_navigation']['missing_gates'])
            self.assertEqual('explicit_bind_flags', failure['gate_navigation']['gate_origin'])
            self.assertEqual(['--gate', 'tests'], failure['next_commands'][0]['argv'][-2:])
        self.assertEqual('NATIVE_COMPLETION_REPAIR_PAUSED', failure['error'])
        native.check('lifecycle', 'bind', '--report', revision['report'])
        self.assertNotIn('tests', native.work()['sdd']['completion_evidence']['gates'])
