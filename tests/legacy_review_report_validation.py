# Historical retired CAO review-controller contract; not part of unittest discovery.
"""Repair drafts preserve judgments and expose the same validation as submission."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import review_diagnostics, review_resolution


class ReportProtocolTests(unittest.TestCase):
    def setUp(self):
        # Resolve caller imports before tests patch native review_inputs.
        from scripts import review_dispatch
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repo = Path(temporary.name)
        self.enterContext(patch('scripts.native_obligations.require_repair_integrity'))
        self.finding = {'id': 'finding-1', 'content_sha256': 'content', 'verdict': 'high',
                        'disposition': 'patch', 'evidence': 'classification rationale'}
        self.run = {'layer': 'gap', 'id': 'run-1', 'status': 'classified', 'input_sha256': 'input',
                    'reviewer': {'mode': 'subagent', 'session_id': 'child', 'model': 'model'},
                    'findings': [self.finding], 'triage_hashes': {'raw.json': 'hash'}}
        self.work = {'id': 'work-1', 'sdd': {'native_reviews': {'gap': self.run}}}

    def test_draft_file_contains_manual_and_execution_examples_without_claiming_repairs(self):
        changed = {'path': 'design.md', 'sha256': hashlib.sha256(b'actual corrected design').hexdigest()}
        (self.repo / changed['path']).write_text('actual corrected design')
        with patch('scripts.native_obligations.review_inputs', return_value={'code_snapshot': 'snapshot'}), \
             patch('scripts.review_dispatch.bundle_root', return_value=self.repo), \
             patch('scripts.review_changes.inventory', return_value=('snapshot', [changed])):
            result = review_resolution.draft(self.repo, self.work, 'gap')
        report = json.loads((self.repo / result['report']).read_text())
        examples = report['repair_guidance']['verification_examples']
        self.assertEqual({'test', 'static', 'manual'}, set(examples))
        self.assertEqual([changed], examples['manual']['evidence'])
        self.assertEqual('snapshot', examples['manual']['code_snapshot'])
        self.assertIn('native execution', report['repair_guidance']['instruction'])
        self.assertEqual([], report['resolutions'][0]['verification'])
        self.assertEqual([], report['resolutions'][0]['changes'])
        self.assertEqual(examples, result['verification_examples'])

    def test_examples_only_reuse_fresh_observed_execution_references(self):
        ref = {'path': 'native.log', 'sha256': 'captured-hash'}
        execution = {'run_id': 'native', 'status': 'passed', 'reports': [ref]}
        for fresh in (False, True):
            with self.subTest(fresh=fresh), \
                 patch('scripts.native_obligations.review_inputs', return_value={'code_snapshot': 'snapshot'}), \
                 patch('scripts.review_dispatch.bundle_root', return_value=self.repo), \
                 patch('scripts.review_changes.inventory', return_value=('snapshot', [])), \
                 patch('scripts.native_execution.receipts', return_value=[execution]), \
                 patch('scripts.native_execution.explain_receipt', return_value={'fresh': fresh}):
                result = review_resolution.draft(self.repo, self.work, 'gap')
            evidence = result['verification_examples']['test']['evidence']
            self.assertEqual(fresh, evidence == [ref])
            self.assertEqual(result['verification_examples']['test']['evidence'], result['verification_examples']['static']['evidence'])

    def test_oneshot_draft_is_complete_and_repeat_preserves_explanation(self):
        (self.repo / 'raw.json').write_text('[]')
        with patch('scripts.native_obligations.review_inputs', return_value={'code_snapshot': 'snapshot'}), \
             patch('scripts.review_dispatch.bundle_root', return_value=self.repo), \
             patch('scripts.review_changes.inventory', return_value=('snapshot', [])):
            result = review_resolution.draft(self.repo, self.work, 'gap')
            report = json.loads((self.repo / result['report']).read_text())
            self.assertEqual('input', report.get('input_sha256'))
            self.assertEqual('raw.json', report.get('findings_file'))
            self.assertEqual(self.run['reviewer'], report.get('reviewer'))
            self.assertEqual('classification rationale', report['findings'][0]['evidence'])
            self.assertTrue(report['findings'][0]['resolved'])
            self.assertIn('submit --layer gap --report resolution.json', result['submit_command'])
            report['resolutions'][0]['explanation'] = 'Keep my repair explanation'
            (self.repo / 'resolution.json').write_text(json.dumps(report))
            review_resolution.draft(self.repo, self.work, 'gap')
            self.assertEqual('Keep my repair explanation', json.loads((self.repo / 'resolution.json').read_text())['resolutions'][0]['explanation'])

    def test_schema_aggregates_exact_changed_hash_and_verification_fields(self):
        report = {'resolutions': [{'id': 'finding-1', 'content_sha256': 'content',
                  'changes': [{'path': 'code.py', 'after_sha256': 'wrong', 'reason': 'fix'}],
                  'verification': [{'kind': 'manual', 'code_snapshot': 'snapshot', 'assertion': '', 'observed': '', 'evidence': []}]}]}
        with self.assertRaises(review_diagnostics.ReviewValidationError) as raised:
            review_diagnostics.resolution_schema(report)
        fields = {row['field'] for row in raised.exception.diagnostics}
        self.assertIn('$.resolutions[0].changes[0].sha256', fields)
        self.assertIn('$.resolutions[0].changes[0].after_sha256', fields)
        self.assertIn('$.resolutions[0].verification[0].assertion', fields)
        self.assertTrue(all(row['finding_id'] == 'finding-1' and row['stage'] == 'resolution' and row['next'] for row in raised.exception.diagnostics))

    def test_classification_difference_names_actual_evidence(self):
        report = {'findings': copy.deepcopy(self.run['findings'])}
        report['findings'][0]['evidence'] = 'repair explanation put in wrong place'
        with self.assertRaises(review_diagnostics.ReviewValidationError) as raised:
            review_diagnostics.validate_frozen_findings(self.run, report)
        diagnostic = raised.exception.diagnostics[0]
        self.assertEqual('$.findings[0].evidence', diagnostic['field'])
        self.assertEqual('classification rationale', diagnostic['expected'])
        self.assertEqual('repair explanation put in wrong place', diagnostic['actual'])

    def test_changed_triage_file_has_distinct_hash_diagnostic(self):
        (self.repo / 'raw.json').write_text('[]')
        with self.assertRaises(review_diagnostics.ReviewValidationError) as raised:
            review_diagnostics.validate_triage_hashes(self.repo, self.run)
        diagnostic = raised.exception.diagnostics[0]
        self.assertEqual('NATIVE_REVIEW_TRIAGE_FILE_CHANGED', diagnostic['code'])
        self.assertEqual(hashlib.sha256(b'[]').hexdigest(), diagnostic['actual'])

    def test_readonly_checker_uses_submission_without_changing_work(self):
        from scripts.review_report_validation import check
        (self.repo / 'report.json').write_text(json.dumps({'run_id': 'run-1', 'input_sha256': 'input',
            'reviewer': self.run['reviewer'], 'findings_file': 'raw.json', 'findings': self.run['findings']}))
        before = copy.deepcopy(self.work)
        def submit(repo, work, layer, report, snapshot):
            work['sdd']['native_reviews'][layer]['status'] = 'passed'
            return work['sdd']['native_reviews'][layer]
        with patch('scripts.review_dispatch.bundle_root', return_value=self.repo), \
             patch('scripts.native_obligations.submit_review', side_effect=submit):
            result = check(self.repo, self.work, 'gap', 'report.json')
        self.assertTrue(result['ok'])
        self.assertEqual(before, self.work)

    def test_report_check_cli_has_report_argument(self):
        from scripts.cao_cli import build_parser
        args = build_parser().parse_args(['sdd', 'review', 'report-check', '--layer', 'gap', '--report', 'repair.json'])
        self.assertEqual('repair.json', args.report)

    def test_passed_review_can_draft_evidence_repair(self):
        self.run['status'] = 'passed'
        with patch('scripts.native_obligations.review_inputs', return_value={'code_snapshot': 'snapshot'}), \
             patch('scripts.review_dispatch.bundle_root', return_value=self.repo), \
             patch('scripts.review_changes.inventory', return_value=('snapshot', [])):
            result = review_resolution.draft(self.repo, self.work, 'gap')
        self.assertTrue(result['ok'])
        self.assertEqual('passed', self.run['status'])

    def test_passed_bound_report_is_preserved_when_drafting_refresh(self):
        self.run['status'] = 'passed'
        (self.repo / 'resolution.json').write_text('{"old": true}')
        self.run['evidence_hashes'] = {'resolution.json': hashlib.sha256((self.repo / 'resolution.json').read_bytes()).hexdigest()}
        with patch('scripts.native_obligations.review_inputs', return_value={'code_snapshot': 'snapshot'}), \
             patch('scripts.review_dispatch.bundle_root', return_value=self.repo), \
             patch('scripts.review_changes.inventory', return_value=('snapshot', [])):
            result = review_resolution.draft(self.repo, self.work, 'gap')
        self.assertEqual('resolution-refresh.json', result['report'])
        self.assertEqual('{"old": true}', (self.repo / 'resolution.json').read_text())

    def test_report_shape_aggregates_repair_and_metadata_errors(self):
        report = {'resolutions': [{'id': 'finding-1', 'content_sha256': 'content', 'changes': [], 'verification': []}]}
        with self.assertRaises(review_diagnostics.ReviewValidationError) as raised:
            review_diagnostics.report_shape(report, dispatch=False)
        fields = {row['field'] for row in raised.exception.diagnostics}
        self.assertIn('$.reviewer', fields)
        self.assertIn('$.resolutions[0].changes', fields)

    def test_frozen_findings_type_error_has_field_diagnostic(self):
        with self.assertRaises(review_diagnostics.ReviewValidationError) as raised:
            review_diagnostics.validate_frozen_findings(self.run, {'findings': 'wrong'})
        self.assertEqual('$.findings', raised.exception.diagnostics[0]['field'])

    def test_generated_refresh_and_event_outputs_have_exact_bundle_scope(self):
        from scripts.review_artifacts import outputs
        root = self.repo / 'bundle'
        root.mkdir()
        accepted = ['original-message-' + 'a' * 24 + '.txt', 'message-findings-' + 'a' * 24 + '.md',
                    'recovered-original-message-' + 'b' * 64 + '.txt', 'recovered-findings-' + 'b' * 64 + '.md',
                    'resolution-refresh.json', 'resolution-refresh-2.json', 'resolution-refresh-10.json']
        unknown = ['product.py', 'original-message-hello.txt', 'resolution-refresh-1.json']
        for name in accepted + unknown:
            (root / name).write_text('fixture')
        other = self.repo / 'other'
        other.mkdir()
        (other / 'resolution-refresh.json').write_text('fixture')
        self.work['sdd']['provider'] = 'bmad'
        self.run['layer'] = 'gap'
        with patch('scripts.review_dispatch.bundle_root', return_value=root):
            generated = outputs(self.repo, self.work)
        for name in accepted:
            self.assertIn('bundle/' + name, generated)
        for name in unknown:
            self.assertNotIn('bundle/' + name, generated)
        self.assertNotIn('other/resolution-refresh.json', generated)
        from scripts.cao_snapshot import code_snapshot
        manifest = []
        code_snapshot(self.repo, generated, manifest=manifest)
        inputs = {row['path'] for row in manifest}
        self.assertIn('bundle/product.py', inputs)
        self.assertIn('other/resolution-refresh.json', inputs)
        for name in accepted:
            self.assertNotIn('bundle/' + name, inputs)
