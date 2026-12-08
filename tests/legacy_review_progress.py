# Historical retired CAO review-controller contract; not part of unittest discovery.
"""Shared review phases preserve frozen judgments and never mutate Work."""
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch


class ReviewProgressTests(unittest.TestCase):
    def test_repair_evidence_diagnose_preserves_specific_refresh_instruction(self):
        from scripts.review_guidance import enrich_review_output
        progress = {'phase': 'recovery_required', 'reason': 'NATIVE_REVIEW_STALE',
                    'layers': {}, 'preserve_review': True, 'blocking_details': {
                        'layer': 'a', 'stale_kind': 'repair_evidence',
                        'next': 'Use resolution-draft --refresh; preserve classification.'}}
        with patch('scripts.review_progress.review_progress', return_value=progress):
            result = enrich_review_output({'id': 'w'}, 'diagnose', 'a', {'ok': True}, repo=Path('/tmp'))
        self.assertIn('resolution-draft --refresh', result['next'])
        self.assertIn('--refresh', result['next_commands'][0]['argv'])

    def evaluate(self, records, *, integrity=None, collected=False):
        from scripts.review_progress import review_progress
        work = {'id': 'w', 'sdd': {'native_reviews': records}}
        before = deepcopy(work)
        with patch('scripts.native_obligations.active_layers', return_value=['a', 'b']), \
             patch('scripts.native_obligations.review_integrity', return_value=integrity or {'ready': True}), \
             patch('scripts.review_observation.diagnose', return_value={'completion_ready': collected}), \
             patch('scripts.native_review_navigation.initial_implementation_pending', return_value=False):
            result = review_progress(Path('/tmp'), work)
        self.assertEqual(before, work)
        return result

    def test_phase_table_and_mixed_layers(self):
        for status, collected, expected in [(None, False, 'review_missing'), ('running', False, 'review_running'),
                ('running', True, 'classification_pending'), ('classified', True, 'repair_pending'),
                ('passed', True, 'review_passed')]:
            with self.subTest(status=status):
                records = {name: {'id': name, 'status': status, 'execution_binding': {'host': 'test'}} for name in ('a', 'b')} if status else {}
                result = self.evaluate(records, collected=collected)
                self.assertEqual(expected, result['phase'])
        result = self.evaluate({'a': {'status': 'classified'}, 'b': {'status': 'running'}}, collected=True)
        self.assertEqual('classification_pending', result['phase'])
        self.assertEqual('repair_pending', result['layers']['a']['phase'])

    def test_integrity_failure_precedes_pending_and_retains_reference(self):
        result = self.evaluate({'a': {'status': 'classified'}}, integrity={
            'ready': False, 'reason': 'NATIVE_REVIEW_TRIAGE_STALE', 'layer': 'a', 'file': 'frozen.json'})
        self.assertEqual('recovery_required', result['phase'])
        self.assertEqual('frozen.json', result['blocking_details']['file'])
        self.assertTrue(result['preserve_review'])

    def test_loopback_and_no_submission_validation_in_projection(self):
        self.assertEqual('loopback_required', self.evaluate({'a': {'status': 'classified', 'loopback_required': True}})['phase'])
        records = {name: {'status': 'classified', 'report_registry': {'entries': [
            {'role': 'resolution', 'path': name + '.json'}]}} for name in ('a', 'b')}
        with patch('scripts.review_report_validation.check', side_effect=AssertionError('recursive validation')):
            self.assertEqual('repair_pending', self.evaluate(records)['phase'])
        self.assertEqual('repair_pending', self.evaluate(records)['phase'])

    def test_diagnose_classified_never_recommends_draft(self):
        from scripts.review_guidance import enrich_review_output
        progress = {'phase': 'repair_pending', 'reason': 'NATIVE_REVIEW_REPAIR_REQUIRED',
                    'layers': {'a': {'phase': 'repair_pending'}}, 'preserve_review': True, 'blocking_details': {}}
        with patch('scripts.review_progress.review_progress', return_value=progress):
            result = enrich_review_output({'id': 'w'}, 'diagnose', 'a', {'ok': True, 'completion_ready': True}, repo=Path('/tmp'))
        argv = result['next_commands'][0]['argv']
        self.assertIn('resolution-draft', argv)
        self.assertNotIn('classify', argv)
        self.assertNotIn('draft', argv)

    def test_stale_diagnose_recommends_only_read_only_inspection(self):
        from scripts.review_guidance import enrich_review_output
        progress = {'phase': 'recovery_required', 'reason': 'NATIVE_REVIEW_TRIAGE_STALE',
                    'layers': {}, 'preserve_review': True, 'blocking_details': {'file': 'frozen.json'}}
        with patch('scripts.review_progress.review_progress', return_value=progress):
            result = enrich_review_output({'id': 'w'}, 'diagnose', 'a', {'ok': True, 'completion_ready': True}, repo=Path('/tmp'))
        self.assertEqual('frozen.json', result['blocking_details']['file'])
        for command in result.get('next_commands', []):
            self.assertFalse({'draft', 'classify', '--restart'} & set(command['argv']))

    def test_successful_explicit_check_reports_submit_pending(self):
        from scripts.review_guidance import enrich_review_output
        result = enrich_review_output({'id': 'w'}, 'report-check', 'a', {'ok': True, 'report': 'resolution.json'})
        self.assertEqual('review_submit_pending', result['review_phase'])
        self.assertIn('submit', result['next_commands'][0]['argv'])

    def test_missing_tickets_keep_first_implementation_phase(self):
        from scripts.review_progress import review_progress
        with patch('scripts.native_obligations.active_layers', return_value=['a']), \
             patch('scripts.native_obligations.review_integrity', return_value={'ready': True}), \
             patch('scripts.native_review_navigation.initial_implementation_pending', return_value=True):
            result = review_progress(Path('/tmp'), {'id': 'w', 'sdd': {}})
        self.assertEqual('implementation', result['phase'])
        self.assertFalse(result['ready'])

    def test_failed_diagnose_still_reports_recovery_phase(self):
        from scripts.review_guidance import enrich_review_output
        progress = {'phase': 'recovery_required', 'reason': 'NATIVE_REVIEW_INPUT_MANIFEST_STALE',
                    'layers': {}, 'preserve_review': True, 'blocking_details': {'file': 'manifest.json'}}
        with patch('scripts.review_progress.review_progress', return_value=progress):
            result = enrich_review_output({'id': 'w'}, 'diagnose', 'a', {'ok': False}, repo=Path('/tmp'))
        self.assertEqual('recovery_required', result.get('review_phase'))
        self.assertFalse(result['ok'])

    def test_passed_diagnose_replaces_raw_collection_instruction(self):
        from scripts.review_guidance import enrich_review_output
        progress = {'phase': 'review_passed', 'reason': 'NATIVE_REVIEW_PASSED',
                    'layers': {}, 'preserve_review': True, 'blocking_details': {}}
        with patch('scripts.review_progress.review_progress', return_value=progress):
            result = enrich_review_output({'id': 'w'}, 'diagnose', 'a', {'ok': True, 'next': 'Use review draft'}, repo=Path('/tmp'))
        self.assertNotIn('draft', result['next'])

    def test_recovery_keeps_existing_specific_repair_guidance(self):
        from scripts.review_guidance import enrich_review_output
        specific = 'Preserve the reviewer; use resolution-draft --refresh to repair evidence.'
        progress = {'phase': 'recovery_required', 'reason': 'NATIVE_REVIEW_STALE', 'layers': {},
                    'preserve_review': True, 'blocking_details': {'stale_kind': 'repair_evidence', 'next': specific}}
        with patch('scripts.review_progress.review_progress', return_value=progress):
            result = enrich_review_output({'id': 'w'}, 'diagnose', 'a', {'ok': True}, repo=Path('/tmp'))
        self.assertEqual(specific, result['next'])

    def test_changed_inputs_recovery_does_not_request_frozen_evidence_restore(self):
        from scripts.review_guidance import enrich_review_output
        progress = {'phase': 'recovery_required', 'reason': 'NATIVE_REVIEW_STALE', 'layers': {},
                    'preserve_review': True, 'blocking_details': {'field': 'inputs', 'changed_inputs': ['intent_sha256']}}
        with patch('scripts.review_progress.review_progress', return_value=progress):
            result = enrich_review_output({'id': 'w'}, 'diagnose', 'a', {'ok': True}, repo=Path('/tmp'))
        self.assertIn('changed inputs', result['next'])
        self.assertIn('loopback', result['next'])

    def test_no_required_layers_fails_closed(self):
        from scripts.review_progress import review_progress
        with patch('scripts.native_obligations.active_layers', return_value=[]), \
             patch('scripts.native_obligations.review_integrity', return_value={'ready': True}), \
             patch('scripts.native_review_navigation.initial_implementation_pending', return_value=False):
            result = review_progress(Path('/tmp'), {'id': 'w', 'sdd': {}})
        self.assertFalse(result['ready'])
