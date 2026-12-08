"""Provider-owned task revisions retain scope without freezing native wording."""
import copy
import hashlib
from pathlib import Path
import tempfile
import unittest

from scripts.native_progress import spec_task_state
from scripts.cao_plans import _checkbox_tasks
from scripts.acceptance_trace import coverage
from scripts.project_context import digest


class NativeTaskRevisions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.source = '_bmad-output/spec.md'
        (self.repo / '_bmad-output').mkdir()
        (self.repo / 'requirement.md').write_text('# Requirement\nLogin works\n')
        self.work = {'status': 'active', 'orchestration_policy': 'provider-owned-v1',
                     'requirement': {'sha256': 'req', 'path': 'requirement.md'},
                     'sdd': {'provider': 'bmad', 'route_decision': {'provider': 'bmad', 'route': 'direct-build',
                                              'requirement_sha256': 'req', 'primary_artifact': self.source}}}

    def observe(self, tasks):
        (self.repo / self.source).write_text('## Tasks & Acceptance\n' + tasks)
        return spec_task_state(self.repo, self.work, ['_bmad-output'], _checkbox_tasks)

    def seed(self):
        state = self.observe('- [ ] Never store password hashes\n')
        self.work['sdd']['spec_task_scope'] = state['spec_task_scope']
        return copy.deepcopy(state['spec_task_scope'])

    def test_revision_observed_with_baseline_prior_current_and_delta(self):
        self.seed()
        state = self.observe('- [x] Store BCrypt; never expose hashes\n')
        self.assertTrue(state['ready'], state)
        row = state['spec_task_scope'][self.source]
        self.assertEqual(['Never store password hashes'], row['descriptions'])
        event = row['revisions'][-1]
        self.assertEqual(['Never store password hashes'], event['prior'])
        self.assertEqual(['Store BCrypt; never expose hashes'], event['current'])
        self.assertEqual(event['prior'], event['removed'])
        self.assertEqual(event['current'], event['added'])
        self.assertEqual(hashlib.sha256((self.repo / self.source).read_bytes()).hexdigest(), event['sha256'])
        self.work['sdd']['spec_task_scope'] = state['spec_task_scope']
        self.assertEqual(state['spec_task_scope'], self.observe('- [x] Store BCrypt; never expose hashes\n')['spec_task_scope'])

    def test_deletion_does_not_disappear_or_block_native_sync(self):
        self.seed()
        state = self.observe('')
        self.assertTrue(state['ready'], state)
        self.assertEqual(0, state['observations'][self.source]['total'])
        self.assertEqual(['Never store password hashes'], state['spec_task_scope'][self.source]['descriptions'])

    def test_legacy_still_rejects_revision(self):
        self.seed()
        self.work.pop('orchestration_policy')
        state = self.observe('- [x] Store BCrypt\n')
        self.assertTrue(state['reason'].startswith('BMAD_SPEC_TASK_REMOVED'))

    def test_final_coverage_retains_removed_source_and_allows_explicit_native_mapping(self):
        self.seed()
        state = self.observe('- [x] Store BCrypt\n')
        self.work['sdd']['spec_task_scope'] = state['spec_task_scope']
        self.work['sdd']['workflow'] = {'artifacts': [self.source]}
        result = coverage(self.repo, self.work)
        old = next((item for item in result['missing'] if item['description'] == 'Never store password hashes'), None)
        self.assertIsNotNone(old, result)
        expected_id = 'src-' + digest({'path': self.source, 'text': old['description']})[:24]
        self.assertEqual(expected_id, old['id'])
        self.work['sdd']['acceptance'] = {'declaration': {'criteria': [
            {'id': 'native-c1', 'source': self.source, 'description': 'Store BCrypt', 'covers': [old['id']]}]}}
        self.assertNotIn(old['id'], {item['id'] for item in coverage(self.repo, self.work)['missing']})

    def test_duplicate_removal_is_recorded_and_completed_history_unchanged(self):
        first = self.observe('- [ ] Same\n- [ ] Same\n')
        self.work['sdd']['spec_task_scope'] = first['spec_task_scope']
        state = self.observe('- [x] Same\n')
        self.assertTrue(state['ready'], state)
        self.assertEqual(['Same'], state['spec_task_scope'][self.source]['revisions'][-1]['removed'])
        self.work['status'] = 'completed'
        before = copy.deepcopy(self.work)
        state = self.observe('- [x] Different\n')
        self.assertTrue(state['reason'].startswith('BMAD_SPEC_TASK_REMOVED'))
        self.assertEqual(before, self.work)

    def test_final_evidence_rejects_unresolved_revision(self):
        from scripts.native_reports import validate_coverage
        self.seed()
        state = self.observe('- [x] Store BCrypt\n')
        self.work['sdd']['spec_task_scope'] = state['spec_task_scope']
        with self.assertRaisesRegex(ValueError, 'NATIVE_COMPLETION_SCOPE_CHANGE_UNRESOLVED'):
            validate_coverage(self.repo, self.work, [], [], ['sdd_acceptance'])

    def test_final_explicit_revision_mapping_still_requires_passed_criterion_evidence(self):
        from scripts.native_reports import validate_coverage
        self.seed()
        state = self.observe('- [x] Store BCrypt\n')
        self.work['sdd']['spec_task_scope'] = state['spec_task_scope']
        original_id = 'src-' + digest({'path': self.source, 'text': 'Never store password hashes'})[:24]
        self.work['sdd']['acceptance'] = {'declaration': {'criteria': [
            {'id': 'provider-c1', 'source': self.source, 'description': 'Store BCrypt', 'covers': [original_id]}]}}
        with self.assertRaisesRegex(ValueError, 'NATIVE_COMPLETION_CRITERION_EVIDENCE_REQUIRED'):
            validate_coverage(self.repo, self.work, [], [], ['sdd_acceptance'])

    def test_final_explicit_mapping_accepts_existing_passed_native_evidence(self):
        from unittest.mock import patch
        from scripts.native_reports import validate_coverage
        self.seed()
        state = self.observe('- [x] Store BCrypt\n')
        self.work['sdd']['spec_task_scope'] = state['spec_task_scope']
        self.work['id'] = 'work-1'
        original_id = 'src-' + digest({'path': self.source, 'text': 'Never store password hashes'})[:24]
        self.work['sdd']['acceptance'] = {'declaration': {'criteria': [
            {'id': 'provider-c1', 'source': self.source, 'description': 'Store BCrypt', 'covers': [original_id]}]}}
        observation = {'criterion_coverage': [{'criterion_id': 'provider-c1', 'status': 'passed'}],
                       'evidence_types': ['acceptance_result'], 'check_records': [],
                       'identities': {'work_id': 'work-1', 'requirement_sha256': 'req', 'code_snapshot': 'snapshot'},
                       'gate_coverage': ['sdd_acceptance'], 'exit_codes': [], 'commands': []}
        # Receipt provenance is tested by native lifecycle suites; this exercises
        # scope mapping followed by the unchanged native criterion contract.
        with patch('scripts.native_reports.validate_references'), \
                patch('scripts.native_execution.receipt_matches', return_value=True), \
                patch('scripts.lifecycle_contract.inputs', return_value={'code_snapshot': 'snapshot'}):
            result = validate_coverage(self.repo, self.work, [{'path': 'native.json'}], [observation], ['sdd_acceptance'])
        self.assertEqual(['sdd_acceptance'], result)

    def test_unsynced_removal_is_reported_at_final_validation(self):
        from scripts.native_reports import validate_coverage
        self.seed()
        self.observe('- [x] Store BCrypt\n')  # Intentionally do not persist.
        with self.assertRaisesRegex(ValueError, 'NATIVE_COMPLETION_SCOPE_CHANGE_UNRESOLVED'):
            validate_coverage(self.repo, self.work, [], [], ['sdd_acceptance'])

    def test_source_rename_retains_old_scope_and_requires_final_mapping(self):
        from scripts.native_reports import validate_coverage
        old = self.seed()
        new_source = '_bmad-output/renamed.md'
        (self.repo / new_source).write_text('## Tasks & Acceptance\n- [x] Store BCrypt\n')
        self.work['sdd']['route_decision']['primary_artifact'] = new_source
        state = spec_task_state(self.repo, self.work, ['_bmad-output'], _checkbox_tasks)
        self.assertIn(self.source, state['spec_task_scope'])
        self.assertEqual(old[self.source]['descriptions'], state['spec_task_scope'][self.source]['descriptions'])
        with self.assertRaisesRegex(ValueError, 'NATIVE_COMPLETION_SCOPE_CHANGE_UNRESOLVED'):
            validate_coverage(self.repo, self.work, [], [], ['sdd_acceptance'])
