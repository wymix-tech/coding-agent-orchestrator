# Historical retired CAO review-controller contract; not part of unittest discovery.
"""Semantic report updates preserve source identity and execution authority."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.review_report_editing import update


class ReportEditing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name).resolve()
        self.run = {'id': 'run', 'layer': 'code', 'status': 'classified', 'input_sha256': 'input',
                    'findings': [{'id': 'F1', 'disposition': 'patch', 'content_sha256': 'content'}]}
        self.work = {'id': 'work', 'sdd': {'native_reviews': {'code': self.run}}}
        self.source = self.repo / 'raw.json'
        self.source.write_text('[{"id":"F1"}]')
        self.path = self.repo / 'resolution.json'
        self.report = {'run_id': 'run', 'input_sha256': 'input', 'findings_file': 'raw.json',
                       'source_sha256': self.sha(self.source), 'findings': self.run['findings'],
                       'code_snapshot': 'old', 'resolutions': [{'id': 'F1', 'content_sha256': 'content',
                       'explanation': '', 'changes': [], 'verification': []}]}
        self.path.write_text(json.dumps(self.report))
        self.patch = self.repo / 'patch.json'
        self.product = self.repo / "special ' 中文.py"
        self.product.write_text('fixed')
        self.receipt = {'run_id': 'exec1', 'status': 'passed', 'reports': [{'path': 'output.txt', 'sha256': 'output'}]}
        self.work['sdd']['completion_executions'] = [self.receipt]
        patches = [patch('scripts.review_report_registry.assert_registered', return_value='resolution.json'),
                   patch('scripts.review_report_registry._target', return_value=self.path),
                   patch('scripts.review_report_registry._protect'),
                   patch('scripts.native_obligations.validate_reviewer'),
                   patch('scripts.review_observation.validate_source'),
                   patch('scripts.review_observation.validate_source_event'),
                   patch('scripts.native_obligations.require_repair_integrity'),
                   patch('scripts.native_obligations.review_inputs', return_value={'code_snapshot': 'current'}),
                   patch('scripts.review_changes.inventory', return_value=('current', [{'path': self.product.name, 'sha256': self.sha(self.product)}]))]
        for mock in patches:
            mock.start()
            self.addCleanup(mock.stop)

    def sha(self, path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def apply(self, **values):
        self.patch.write_text(json.dumps({'expected_sha256': self.sha(self.path), **values}))
        return update(self.repo, self.work, 'code', 'resolution.json', 'patch.json')

    def test_manual_change_hashes_are_generated_and_incomplete_draft_is_not_passed(self):
        result = self.apply(resolutions=[{'id': 'F1', 'changes': [{'path': self.product.name, 'reason': 'fix'}],
            'verification': [{'kind': 'manual', 'assertion': 'safe', 'observed': 'inspected', 'path': self.product.name}]}])
        report = json.loads(self.path.read_text())
        row = report['resolutions'][0]
        self.assertEqual(self.sha(self.product), row['changes'][0]['sha256'])
        self.assertEqual(self.sha(self.product), row['verification'][0]['evidence'][0]['sha256'])
        self.assertEqual('current', report['code_snapshot'])
        self.assertEqual('draft', result['status'])
        self.assertEqual('classified', self.run['status'])
        self.assertEqual(self.source.read_bytes(), b'[{"id":"F1"}]')

    def test_unknown_fields_ids_and_mechanical_injection_are_atomic(self):
        for values in ({'source': {}}, {'findings': [{'id': 'F1', 'content_sha256': 'fake'}]},
                       {'resolutions': [{'id': 'other'}]},
                       {'resolutions': [{'id': 'F1', 'changes': [{'path': self.product.name, 'reason': 'fix', 'sha256': 'fake'}]}]}):
            with self.subTest(values=values):
                before = self.path.read_bytes()
                with self.assertRaises(ValueError):
                    self.apply(**values)
                self.assertEqual(before, self.path.read_bytes())

    def test_malformed_semantic_types_return_field_diagnostics(self):
        self.run['status'] = 'running'
        for key in ('verdict', 'disposition'):
            with self.subTest(field=key):
                with self.assertRaises(ValueError) as raised:
                    self.apply(findings=[{'id': 'F1', key: []}])
                self.assertEqual('$.findings[0].' + key, raised.exception.diagnostics[0]['field'])
        self.run['status'] = 'classified'
        with self.assertRaises(ValueError) as raised:
            self.apply(resolutions=[{'id': 'F1', 'verification': [{'kind': []}]}])
        self.assertEqual('$.resolutions[0].verification[0].kind', raised.exception.diagnostics[0]['field'])

    def test_stale_version_and_tampered_source_are_rejected(self):
        before = self.path.read_bytes()
        self.patch.write_text(json.dumps({'expected_sha256': 'wrong'}))
        with self.assertRaisesRegex(ValueError, 'VERSION_CONFLICT'):
            update(self.repo, self.work, 'code', 'resolution.json', 'patch.json')
        self.source.write_text('[]')
        with self.assertRaisesRegex(ValueError, 'SOURCE'):
            self.apply()
        self.assertEqual(before, self.path.read_bytes())

    def test_execution_must_belong_to_current_work_and_be_fresh(self):
        check = {'kind': 'test', 'assertion': 'safe', 'observed': 'passed', 'execution_id': 'other-work'}
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, 'EXECUTION'):
            self.apply(resolutions=[{'id': 'F1', 'verification': [check]}])
        check['execution_id'] = 'exec1'
        with patch('scripts.native_execution.explain_receipt', return_value={'fresh': False}):
            with self.assertRaisesRegex(ValueError, 'EXECUTION'):
                self.apply(resolutions=[{'id': 'F1', 'verification': [check]}])
        self.assertEqual(before, self.path.read_bytes())
        with patch('scripts.native_execution.explain_receipt', return_value={'fresh': True}):
            self.apply(resolutions=[{'id': 'F1', 'verification': [check]}])
        self.assertEqual(self.receipt['reports'], json.loads(self.path.read_text())['resolutions'][0]['verification'][0]['evidence'])

    def test_frozen_classification_cannot_be_edited_or_laundered(self):
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, 'CLASSIFICATION'):
            self.apply(findings=[{'id': 'F1', 'disposition': 'reject'}])
        self.report['findings'] = [{'id': 'F1', 'disposition': 'reject', 'content_sha256': 'content'}]
        self.path.write_text(json.dumps(self.report))
        with self.assertRaisesRegex(ValueError, 'TRIAGE_STALE'):
            self.apply()

    def test_deleted_product_uses_original_hash_and_never_requires_existing_file(self):
        (self.repo / 'manifest.json').write_text(json.dumps({'files': [{'path': 'deleted.py', 'sha256': 'original'}]}))
        self.run['input_manifest'] = {'path': 'manifest.json'}
        self.apply(resolutions=[{'id': 'F1', 'changes': [{'path': 'deleted.py', 'reason': 'remove unsafe path'}]}])
        self.assertEqual({'path': 'deleted.py', 'deleted': True, 'previous_sha256': 'original', 'reason': 'remove unsafe path'},
                         json.loads(self.path.read_text())['resolutions'][0]['changes'][0])

    def test_concurrent_semantic_updates_compare_version_under_lock(self):
        from concurrent.futures import ThreadPoolExecutor
        self.patch.write_text(json.dumps({'expected_sha256': self.sha(self.path),
                                         'resolutions': [{'id': 'F1', 'explanation': 'updated'}]}))
        def attempt():
            try:
                return update(self.repo, self.work, 'code', 'resolution.json', 'patch.json')['ok']
            except ValueError as exc:
                return str(exc)
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: attempt(), range(2)))
        self.assertEqual(1, results.count(True))
        self.assertTrue(any('VERSION_CONFLICT' in str(result) for result in results))

    def test_tampered_resolution_content_cannot_be_refreshed(self):
        self.report['resolutions'][0]['content_sha256'] = 'tampered'
        self.path.write_text(json.dumps(self.report))
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, 'CONTENT_MISMATCH'):
            self.apply(resolutions=[{'id': 'F1', 'explanation': 'refresh'}])
        self.assertEqual(before, self.path.read_bytes())

    def test_running_triage_accepts_semantics_and_preserves_source(self):
        self.run['status'] = 'running'
        self.report.pop('resolutions')
        self.path.write_text(json.dumps(self.report))
        self.apply(findings=[{'id': 'F1', 'verdict': 'false', 'disposition': 'reject', 'evidence': 'reproduced counterexample'}])
        report = json.loads(self.path.read_text())
        self.assertEqual('false', report['findings'][0]['verdict'])
        self.assertEqual('content', report['findings'][0]['content_sha256'])
        self.assertEqual(self.sha(self.source), report['source_sha256'])

    def test_cli_exposes_semantic_update_and_amend_patch_arguments(self):
        from scripts.cao_cli import build_parser
        for action in ('report-update', 'amend'):
            args = build_parser().parse_args(['sdd', 'review', action, '--layer', 'code',
                                             '--report', 'report.json', '--patch-file', 'patch.json'])
            self.assertEqual('patch.json', args.patch_file)

    def test_failed_execution_and_implicit_manual_evidence_are_rejected(self):
        self.receipt['status'] = 'failed'
        before = self.path.read_bytes()
        for check in ({'kind': 'static', 'execution_id': 'exec1', 'assertion': 'safe', 'observed': 'passed'},
                      {'kind': 'manual', 'assertion': 'safe', 'observed': 'looked fine'}):
            with self.subTest(check=check), self.assertRaises(ValueError):
                self.apply(resolutions=[{'id': 'F1', 'verification': [check]}])
            self.assertEqual(before, self.path.read_bytes())

    def test_untouched_assertion_is_stale_after_product_change(self):
        self.report['resolutions'][0]['verification'] = [{'kind': 'manual', 'code_snapshot': 'old', 'assertion': 'old'}]
        self.path.write_text(json.dumps(self.report))
        self.apply(resolutions=[{'id': 'F1', 'explanation': 'still working'}])
        self.assertTrue(json.loads(self.path.read_text())['resolutions'][0]['verification'][0]['stale'])


if __name__ == '__main__':
    unittest.main()
