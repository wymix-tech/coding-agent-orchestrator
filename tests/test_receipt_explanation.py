"""One read-only explanation for completion, repair and execution inspection."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import native_execution


class ReceiptExplanation(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        (self.repo / 'result.log').write_text('passed')
        self.ref = {'path': 'result.log', 'sha256': hashlib.sha256(b'passed').hexdigest()}
        self.inputs = {'work_id': 'w', 'code_snapshot': 'code'}
        self.domains = {'product': {'app.py': {'sha256': 'code'}},
                        'native_sources': {'spec.md': {'sha256': 'spec'}},
                        'native_dependencies': {}, 'native_scope': {}, 'policy': {}}
        self.row = {'run_id': 'native-one', 'status': 'passed', 'generation': 0,
                    'command': 'python tests.py', 'requested_report': 'result.log',
                    'canonical_report': 'result.log', 'reports': [self.ref],
                    'inputs': copy.deepcopy(self.inputs), 'domains': copy.deepcopy(self.domains),
                    'observation_sequence': 1}
        self.work = {'id': 'w', 'execution_generation': 0,
                     'sdd': {'provider': 'openspec', 'completion_executions': [self.row]}}
        self.addCleanup(patch.stopall)
        patch('scripts.lifecycle_contract.inputs', side_effect=lambda *a, **k: self.inputs).start()
        # These receipt-only fixtures represent an otherwise completed workflow.
        patch('scripts.lifecycle_contract.prerequisites', return_value={'ready': True}).start()
        patch('scripts.native_execution.material_inputs', side_effect=lambda *a, **k: self.domains).start()
        patch('scripts.native_execution.validate_command').start()
        patch('scripts.review_guidance.launcher_argv', return_value=['cao']).start()

    def explain(self, **kwargs):
        before = copy.deepcopy(self.work)
        result = native_execution.explain_receipt(self.repo, self.work, [self.ref], **kwargs)
        self.assertEqual(before, self.work)
        self.assertEqual(result['fresh'], native_execution.receipt_matches(self.repo, self.work, [self.ref], **kwargs))
        return result

    def test_current_has_canonical_bind_command(self):
        result = self.explain()
        self.assertEqual('current', result['reason'])
        self.assertEqual('native-one', result['run_id'])
        self.assertEqual([self.ref], result['canonical_reports'])
        self.assertIn(['cao', 'lifecycle', 'bind', '--work', 'w', '--report', 'result.log'], [row['argv'] for row in result['next_commands']])

    def test_unobserved_is_distinct_from_stale_and_does_not_invent_command(self):
        self.work['sdd']['completion_executions'] = []
        result = self.explain()
        self.assertEqual('unobserved', result['reason'])
        self.assertEqual('NATIVE_COMPLETION_EXECUTION_SOURCE_REQUIRED', result['error'])
        self.assertFalse([row['argv'] for row in result['next_commands']])

    def test_tampering_and_missing_reports_are_report_changed(self):
        for missing in (False, True):
            if missing:
                (self.repo / 'result.log').unlink()
            else:
                (self.repo / 'result.log').write_text('tampered')
            result = self.explain()
            self.assertEqual('report_changed', result['reason'])
            self.assertEqual(['result.log'], result['changed_paths'])

    def test_native_source_only_change_preserves_review_and_baseline(self):
        self.domains['native_sources']['spec.md']['sha256'] = 'done'
        result = self.explain()
        self.assertEqual('input_stale', result['reason'])
        self.assertEqual(['native_sources'], result['changed_domains'])
        self.assertEqual(['spec.md'], result['changed_paths'])
        self.assertFalse(result['refresh_code_review'])
        self.assertFalse(result['refresh_project_baseline'])
        self.assertTrue(result['refresh_native_completion'])
        self.assertIn(['cao', 'lifecycle', 'execute', '--work', 'w', '--command', 'python tests.py', '--report', 'result.log'], [row['argv'] for row in result['next_commands']])

    def test_all_material_domains_are_distinguished_without_values(self):
        for domain in ('product', 'native_dependencies', 'policy'):
            with self.subTest(domain=domain):
                original = copy.deepcopy(self.domains)
                self.domains[domain]['secret.config'] = {'secret': 'DO-NOT-PRINT'}
                result = self.explain()
                self.assertEqual('input_stale', result['reason'])
                self.assertIn(domain, result['changed_domains'])
                self.assertNotIn('DO-NOT-PRINT', json.dumps(result))
                self.domains = original

    def test_changed_paths_are_bounded_with_count(self):
        self.domains['product'] = {f'file-{n}.py': {'sha256': str(n)} for n in range(80)}
        result = self.explain()
        self.assertLessEqual(len(result['changed_paths']), 20)
        self.assertEqual(81, result['changed_paths_total'])
        self.assertTrue(result['changed_paths_truncated'])

    def test_generation_is_stale_unless_exact_binding_exception_applies(self):
        self.work['execution_generation'] = 1
        self.assertEqual('generation_stale', self.explain()['reason'])
        binding = {'evidence_protocol': 2, 'inputs': self.inputs, 'reports': [self.ref]}
        self.assertEqual('current', self.explain(binding=binding)['reason'])
        self.domains['native_sources']['spec.md']['sha256'] = 'changed'
        self.assertEqual('input_stale', self.explain(binding=binding)['reason'])

    def test_product_repair_boundary_cannot_be_bypassed_by_binding(self):
        binding = {'evidence_protocol': 2, 'inputs': self.inputs, 'reports': [self.ref]}
        for repair in ({'kind': 'product'}, {'kind': 'product', 'execution_boundary': ['native-one']}):
            self.work['sdd']['completion_repair'] = repair
            self.assertEqual('generation_stale', self.explain(binding=binding)['reason'])

    def test_latest_failure_and_running_block_old_success(self):
        for status in ('failed', 'running', 'unavailable', 'abandoned'):
            with self.subTest(status=status):
                latest = {**self.row, 'run_id': 'native-two', 'status': status, 'observation_sequence': 2}
                self.work['sdd']['completion_executions'] = [self.row, latest]
                result = self.explain()
                self.assertEqual('failed_or_unresolved', result['reason'])
                self.assertEqual('native-two', result['run_id'])
                if status == 'running':
                    self.assertIn('--retry-of', result['next_commands'][-1]['argv'])

    def test_report_hash_must_belong_to_recorded_receipt(self):
        self.ref = {**self.ref, 'sha256': 'forged'}
        self.assertEqual('report_changed', self.explain()['reason'])

    def test_matching_older_pass_cannot_cross_current_failed_receipt(self):
        failure = {**self.row, 'run_id': 'failure', 'status': 'failed', 'reports': [], 'observation_sequence': 2}
        latest = {**self.row, 'run_id': 'latest', 'reports': [], 'observation_sequence': 3}
        self.work['sdd']['completion_executions'] = [self.row, failure, latest]
        self.assertEqual('failed_or_unresolved', self.explain()['reason'])

    def test_inspection_uses_explanation_without_changing_work(self):
        from argparse import Namespace
        from contextlib import redirect_stdout
        from io import StringIO
        self.domains['native_sources']['spec.md']['sha256'] = 'done'
        output = StringIO()
        args = Namespace(repo=str(self.repo), work='w', cursor=0, limit=20)
        with patch('scripts.cao_work_store.resolve_work', return_value=self.work), redirect_stdout(output):
            native_execution.inspect_executions(args)
        result = json.loads(output.getvalue())['executions'][0]
        self.assertFalse(result['fresh'])
        self.assertEqual('input_stale', result['freshness']['reason'])
        self.assertEqual(['spec.md'], result['freshness']['changed_paths'])

    def test_coverage_reports_exact_stale_source(self):
        from scripts.native_reports import validate_coverage
        self.domains['native_sources']['spec.md']['sha256'] = 'done'
        observation = {'evidence_types': ['execution_result'], 'identities': {}, 'check_records': [],
                       'gate_coverage': [], 'exit_codes': [0], 'commands': ['python tests.py']}
        with self.assertRaisesRegex(ValueError, 'NATIVE_COMPLETION_EVIDENCE_STALE.*spec.md') as caught:
            validate_coverage(self.repo, self.work, [self.ref], [observation], [])
        self.assertEqual('input_stale', caught.exception.receipt_explanation['reason'])

    def test_read_rejects_tampered_recorded_report_before_parsing(self):
        from scripts.native_reports import read
        (self.repo / 'result.log').write_text('an edited success summary')
        with self.assertRaisesRegex(ValueError, 'NATIVE_COMPLETION_REPORT_CHANGED.*result.log'):
            read(self.repo, self.work, self.repo / 'result.log')

    def test_receipt_error_carries_diagnostics_and_commands(self):
        result = self.explain()
        error = native_execution.receipt_error(result)
        self.assertEqual(result, error.diagnostics[0]['freshness'])
        self.assertEqual(result['next_commands'], error.next_commands)

    def test_lifecycle_evidence_state_reuses_stale_source_explanation(self):
        from scripts.lifecycle_contract import evidence_state
        self.work['sdd']['completion_evidence'] = {'reports': [self.ref], 'inputs': self.inputs,
                                                'evidence_protocol': 2}
        self.domains['native_sources']['spec.md']['sha256'] = 'done'
        with patch('scripts.completion_repairs.current', return_value=None):
            result = evidence_state(self.repo, self.work)
        self.assertFalse(result['ready'])
        self.assertEqual('input_stale', result['freshness']['reason'])
        self.assertEqual(['spec.md'], result['changed_paths'])
        self.assertTrue(result['next_commands'])

    def test_scoped_declaration_cannot_mask_its_stale_recorded_execution(self):
        from scripts.native_reports import validate_coverage
        self.work['requirement'] = {'sha256': 'req'}
        self.domains['native_sources']['spec.md']['sha256'] = 'done'
        observation = {'evidence_types': ['execution_result'],
                       'identities': {'work_id': 'w', 'code_snapshot': 'code', 'requirement_sha256': 'req'},
                       'check_records': [], 'gate_coverage': ['verification'], 'exit_codes': [0],
                       'commands': ['python tests.py']}
        with self.assertRaisesRegex(ValueError, 'NATIVE_COMPLETION_EVIDENCE_STALE.*spec.md'):
            validate_coverage(self.repo, self.work, [self.ref], [observation], ['verification'])

    def test_manual_report_is_unobserved_even_alongside_an_execution_report(self):
        (self.repo / 'manual.json').write_text('{}')
        manual = {'path': 'manual.json', 'sha256': hashlib.sha256(b'{}').hexdigest()}
        result = native_execution.explain_receipt(self.repo, self.work, [self.ref, manual])
        self.assertEqual('unobserved', result['reason'])
        self.assertFalse(result['fresh'])

    def test_adopted_output_boundary_change_is_not_product_repair(self):
        self.row['domains']['product']['review/final-report.json'] = {'sha256': 'prior'}
        with patch('scripts.review_report_registry.registered_outputs', return_value={'review/final-report.json'}):
            result = self.explain()
        self.assertEqual('input_stale', result['reason'])
        self.assertTrue(result['output_boundary_changed'])
        self.assertFalse(result['refresh_code_review'])
        self.assertEqual(['review/final-report.json'], result['output_boundary_paths'])

    def test_adopt_with_real_product_change_does_not_claim_output_only(self):
        self.row['domains']['product']['review/final-report.json'] = {'sha256': 'prior'}
        self.domains['product']['app.py']['sha256'] = 'new-code'
        with patch('scripts.review_report_registry.registered_outputs', return_value={'review/final-report.json'}):
            result = self.explain()
        self.assertTrue(result['refresh_code_review'])
        self.assertFalse(result.get('output_boundary_only', False))

    def test_unbound_command_lists_existing_project_checks(self):
        patch.stopall()
        from scripts.native_execution import validate_command
        self.work['sdd']['completion_executions'] = []
        with patch('scripts.cao_runtime.config', return_value={'verification': {'scripts': [{'command': 'mvn -B test'}]}}), \
                patch('scripts.native_validation.commands', return_value=[]):
            with self.assertRaisesRegex(ValueError, 'UNBOUND') as caught:
                validate_command(self.work, 'mvn -Dtest=DirectedTest test', self.repo)
        self.assertEqual(['mvn -B test'], caught.exception.admitted_commands)

    def bmad_review(self):
        self.work['sdd']['provider'] = 'bmad'
        reviewed = {'work_id': 'w', 'code_snapshot': 'review-code', 'intent_sha256': 'intent',
                    'instructions': {'review.md': 'rules'}, 'architecture_sha256': 'architecture',
                    'acceptance_standard_sha256': 'acceptance'}
        self.work['sdd']['native_reviews'] = {'blind-hunter': {'status': 'passed', 'inputs': copy.deepcopy(reviewed)}}
        self.domains['native_sources']['spec.md']['sha256'] = 'done'
        return reviewed

    def test_native_source_metadata_retains_current_frozen_review_inputs(self):
        current = self.bmad_review()
        with patch('scripts.native_obligations.review_inputs', return_value=current), \
                patch('scripts.native_obligations.active_layers', return_value=['blind-hunter']), \
                patch('scripts.native_obligations.review_integrity', return_value={'ready': True}):
            result = self.explain()
        self.assertFalse(result['refresh_code_review'])
        self.assertEqual('current', result['review_impact']['state'])

    def test_frozen_intent_instructions_architecture_and_acceptance_require_review(self):
        for field in ('intent_sha256', 'instructions', 'architecture_sha256', 'acceptance_standard_sha256'):
            with self.subTest(field=field):
                current = self.bmad_review()
                current[field] = 'new-sensitive-value'
                with patch('scripts.native_obligations.review_inputs', return_value=current), \
                        patch('scripts.native_obligations.active_layers', return_value=['blind-hunter']):
                    result = self.explain()
                self.assertTrue(result['refresh_code_review'])
                self.assertIn(field, result['review_impact']['changed_inputs'])
                self.assertNotIn('new-sensitive-value', json.dumps(result))

    def test_native_review_repair_evidence_stale_does_not_restart_review(self):
        current = self.bmad_review()
        with patch('scripts.native_obligations.review_inputs', return_value=current), \
                patch('scripts.native_obligations.active_layers', return_value=['blind-hunter']), \
                patch('scripts.native_obligations.review_integrity', return_value={
                    'ready': False, 'reason': 'NATIVE_REVIEW_STALE', 'stale_kind': 'repair_evidence',
                    'layer': 'blind-hunter', 'file': 'repair.json'}):
            result = self.explain()
        self.assertFalse(result['refresh_code_review'])
        self.assertEqual('repair_evidence_stale', result['review_impact']['state'])

    def test_unreadable_bmad_review_inputs_are_unknown_not_current(self):
        self.bmad_review()
        with patch('scripts.native_obligations.review_inputs', side_effect=ValueError('NATIVE_INTENT_STRUCTURE_INVALID')):
            result = self.explain()
        self.assertIsNone(result['refresh_code_review'])
        self.assertEqual('unknown', result['review_impact']['state'])

    def test_bmad_without_bound_review_cannot_claim_source_change_preserves_review(self):
        self.work['sdd']['provider'] = 'bmad'
        self.domains['native_sources']['spec.md']['sha256'] = 'unknown'
        result = self.explain()
        self.assertIsNone(result['refresh_code_review'])
        self.assertEqual('unknown', result['review_impact']['state'])

    def test_openspec_source_change_has_no_cao_review_applicability(self):
        self.domains['native_sources']['spec.md']['sha256'] = 'done'
        result = self.explain()
        self.assertFalse(result['refresh_code_review'])
        self.assertEqual('not_applicable', result['review_impact']['state'])

    def test_stale_legacy_receipt_replays_recorded_report_without_selector(self):
        for canonical in (True, False):
            with self.subTest(canonical=canonical):
                self.row.pop('requested_report', None)
                if not canonical:
                    self.row.pop('canonical_report', None)
                self.domains['native_sources']['spec.md']['sha256'] = 'done'
                result = self.explain()
                self.assertEqual('input_stale', result['reason'])
                replay = next(row['argv'] for row in result['next_commands'] if 'execute' in row['argv'])
                self.assertEqual('result.log', replay[replay.index('--report') + 1])
                self.assertEqual(b'passed', (self.repo / 'result.log').read_bytes())

    def test_legacy_fallback_still_requires_current_command_admission(self):
        self.row.pop('requested_report')
        self.row.pop('canonical_report')
        self.domains['native_sources']['spec.md']['sha256'] = 'done'
        with patch('scripts.native_execution.validate_command', side_effect=ValueError('UNBOUND')):
            self.assertFalse(self.explain()['next_commands'])

    def test_unknown_report_retains_admitted_existing_check_candidates(self):
        unknown = {'path': 'unknown.log', 'sha256': 'unknown'}
        result = native_execution.explain_receipt(self.repo, self.work, [unknown])
        self.assertEqual('unobserved', result['reason'])
        self.assertIsNone(result['run_id'])
        replay = next(row['argv'] for row in result['next_commands'] if 'execute' in row['argv'])
        self.assertIn('python tests.py', replay)

    def test_legacy_replay_captures_fresh_canonical_bytes_and_preserves_original(self):
        """Old command+reports receipts can recover through the real CLI."""
        patch.stopall()
        import shlex
        import sys
        from scripts.cao_work_store import save_work
        from tests.test_native_lifecycle_contract import NativeLifecycle
        case = NativeLifecycle('runTest')
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.bind()
        command = shlex.quote(sys.executable) + ' preparation_suite.py'
        first = case.check('lifecycle', 'execute', '--command', command,
                           '--report', 'openspec/legacy.log')['execution']
        original = case.repo / first['reports'][0]['path']
        original_bytes = original.read_bytes()
        work = case.work()
        legacy = work['sdd']['completion_executions'][0]
        for key in ('requested_report', 'output', 'canonical_report'):
            legacy.pop(key, None)
        original_receipt = copy.deepcopy(legacy)
        save_work(case.repo, work)
        (case.repo / 'feature.py').write_text('value = 2\n')
        inspected = case.check('lifecycle', 'executions')
        explanation = inspected['executions'][0]['freshness']
        self.assertEqual('input_stale', explanation['reason'])
        replay = next(row['argv'] for row in explanation['next_commands'] if 'execute' in row['argv'])
        self.assertEqual(first['reports'][0]['path'], replay[replay.index('--report') + 1])
        refreshed = case.check(*replay[replay.index('lifecycle'):])['execution']
        self.assertNotEqual(first['reports'][0]['path'], refreshed['canonical_report'])
        self.assertEqual(original_bytes, original.read_bytes())
        self.assertEqual(original_receipt, case.work()['sdd']['completion_executions'][0])
        case.check('lifecycle', 'bind', '--report', refreshed['canonical_report'])

    def test_unbound_stale_execution_already_guides_next_action(self):
        from scripts.lifecycle_contract import evidence_state, next_action
        self.domains['native_sources']['spec.md']['sha256'] = 'done'
        before = copy.deepcopy(self.work)
        state = evidence_state(self.repo, self.work)
        self.assertFalse(state['ready'])
        self.assertEqual('input_stale', state['freshness']['reason'])
        self.assertEqual(['spec.md'], state['freshness']['changed_paths'])
        action = next_action(self.repo, self.work, native={'ready': True})
        replay = next(row['argv'] for row in action['next_commands'] if 'execute' in row['argv'])
        self.assertIn('python tests.py', replay)
        self.assertEqual(before, self.work)

    def test_unbound_current_execution_offers_canonical_bind_without_certifying_completion(self):
        from scripts.lifecycle_contract import evidence_state
        state = evidence_state(self.repo, self.work)
        self.assertFalse(state['ready'])
        self.assertEqual('NATIVE_COMPLETION_EVIDENCE_REQUIRED', state['reason'])
        self.assertEqual('current', state['freshness']['reason'])
        self.assertIn(['cao', 'lifecycle', 'bind', '--work', 'w', '--report', 'result.log'],
                      [row['argv'] for row in state['next_commands']])
        self.assertNotIn('completion_evidence', self.work['sdd'])

    def test_product_repair_priority_retains_execution_context(self):
        from scripts.lifecycle_contract import evidence_state
        self.work['sdd']['completion_repair'] = {'kind': 'product', 'execution_boundary': ['native-one']}
        state = evidence_state(self.repo, self.work)
        self.assertEqual('NATIVE_PRODUCT_REPAIR_REQUIRED', state['reason'])
        self.assertEqual('generation_stale', state['freshness']['reason'])
        self.assertTrue(state['next_commands'])

    def test_agent_output_preserves_bounded_completion_freshness_and_commands(self):
        from scripts.cli_output import agent_view
        self.domains['native_sources']['spec.md']['sha256'] = 'done'
        explanation = self.explain()
        for key in ('completion_evidence', 'native_completion_evidence', 'native_completion', 'task_acceptance'):
            with self.subTest(key=key):
                value = {'ready': False, 'reason': 'NATIVE_COMPLETION_EVIDENCE_STALE',
                         'freshness': explanation, 'diagnostics': explanation['diagnostics'],
                         'next_commands': explanation['next_commands']}
                rendered = agent_view({key: value})[key]
                self.assertEqual(explanation, rendered['freshness'])
                self.assertEqual(explanation['next_commands'], rendered['next_commands'])
                self.assertEqual(explanation['diagnostics'], rendered['diagnostics'])

    def test_current_new_capture_offers_bind_instead_of_replaying_old_stale_binding(self):
        from scripts.lifecycle_contract import evidence_state
        self.work['sdd']['completion_evidence'] = {'reports': [self.ref], 'inputs': self.inputs,
                                                'evidence_protocol': 2}
        self.domains['native_sources']['spec.md']['sha256'] = 'done'
        fresh_ref = {'path': 'fresh.log', 'sha256': self.ref['sha256']}
        (self.repo / 'fresh.log').write_text('passed')
        fresh = {**copy.deepcopy(self.row), 'run_id': 'native-new', 'observation_sequence': 2,
                 'domains': copy.deepcopy(self.domains), 'reports': [fresh_ref], 'canonical_report': 'fresh.log'}
        self.work['sdd']['completion_executions'].append(fresh)
        before = copy.deepcopy(self.work)
        with patch('scripts.completion_repairs.current', return_value=None):
            state = evidence_state(self.repo, self.work)
        self.assertFalse(state['ready'])
        self.assertEqual('input_stale', state['freshness']['reason'])
        self.assertEqual('current', state['available_execution']['reason'])
        self.assertTrue(all('execute' not in row['argv'] for row in state['next_commands']))
        self.assertIn(['cao', 'lifecycle', 'bind', '--work', 'w', '--report', 'fresh.log'],
                      [row['argv'] for row in state['next_commands']])
        self.assertEqual(before, self.work)
