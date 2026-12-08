# Historical retired CAO review-controller contract; not part of unittest discovery.
"""Report identities exclude exact declared outputs without hiding other inputs."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.review_artifacts import outputs
from scripts.review_report_registry import register, assert_registered


class ReportRegistry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        subprocess.run(['git', 'init', '-q', str(self.repo)], check=True)
        self.run = {'id': 'run', 'layer': 'code', 'report_registry_version': 1}
        self.work = {'id': 'work', 'sdd': {'provider': 'bmad', 'native_reviews': {'code': self.run}}}
        from scripts.review_dispatch import bundle_root
        self.root = bundle_root(self.repo, self.work, 'code', self.run)
        self.root.mkdir(parents=True)
        self.target = self.root / 'final-report.json'
        self.name = self.target.relative_to(self.repo).as_posix()

    def test_declared_custom_output_has_stable_precise_boundary(self):
        register(self.repo, self.work, 'code', self.name, 'resolution', source='resolution-draft')
        self.assertIn(self.name, outputs(self.repo, self.work))
        self.target.write_text('{}')
        self.assertEqual(self.name, assert_registered(self.repo, self.work, 'code', self.name))
        self.assertNotIn((self.root / 'unknown.json').relative_to(self.repo).as_posix(), outputs(self.repo, self.work))

    def test_unregistered_rejected_without_mutation(self):
        self.target.write_text('{}')
        before = json.dumps(self.work)
        with self.assertRaisesRegex(ValueError, 'REPORT_UNREGISTERED'):
            assert_registered(self.repo, self.work, 'code', self.name)
        with self.assertRaisesRegex(ValueError, 'REPORT_EXISTS'):
            register(self.repo, self.work, 'code', self.name, 'resolution', source='resolution-draft')
        self.assertEqual(before, json.dumps(self.work))

    def test_tracked_frozen_and_symlink_targets_rejected(self):
        self.target.write_text('{}')
        subprocess.run(['git', 'add', self.name], cwd=self.repo, check=True)
        with self.assertRaisesRegex(ValueError, 'tracked input'):
            register(self.repo, self.work, 'code', self.name, 'resolution', source='report-prepare', adopt=True)
        self.run['triage_hashes'] = {self.name: 'old'}
        with self.assertRaisesRegex(ValueError, 'frozen evidence'):
            register(self.repo, self.work, 'code', self.name, 'resolution', source='report-prepare', adopt=True)
        link = self.root / 'link.json'
        link.symlink_to(self.target)
        with self.assertRaisesRegex(ValueError, 'symlink'):
            register(self.repo, self.work, 'code', str(link), 'resolution', source='report-prepare', adopt=True)

    def test_new_ticket_never_implicitly_adopts_arbitrary_frozen_custom_file(self):
        self.run['evidence_hashes'] = {self.name: 'old'}
        with self.assertRaisesRegex(ValueError, 'REPORT_UNREGISTERED'):
            assert_registered(self.repo, self.work, 'code', self.name)

    def test_registered_edits_preserve_product_snapshot_unknown_json_remains_input(self):
        from scripts.cao_snapshot import code_snapshot
        before = code_snapshot(self.repo, outputs(self.repo, self.work))
        register(self.repo, self.work, 'code', self.name, 'resolution', source='resolution-draft')
        self.assertEqual(before, code_snapshot(self.repo, outputs(self.repo, self.work)))
        for text in ('{}', '{"repair": "complete"}'):
            self.target.write_text(text)
            self.assertEqual(before, code_snapshot(self.repo, outputs(self.repo, self.work)))
        (self.root / 'config.json').write_text('{"enabled": true}')
        self.assertNotEqual(before, code_snapshot(self.repo, outputs(self.repo, self.work)))

    def test_report_check_rejects_before_reading_or_mutating_custom_report(self):
        from scripts.review_report_validation import check
        self.target.write_text('not json')
        before = json.dumps(self.work)
        result = check(self.repo, self.work, 'code', self.name)
        self.assertEqual('NATIVE_REVIEW_REPORT_UNREGISTERED', result['error'])
        self.assertEqual(before, json.dumps(self.work))

    def test_adoption_preserves_bytes_records_prior_hash_and_changes_boundary_once(self):
        import hashlib
        from scripts.review_report_registry import prepare
        from scripts.cao_snapshot import code_snapshot
        self.run.update(status='classified', input_sha256='input', task_binding_version=1, findings=[])
        report = {'run_id': 'run', 'input_sha256': 'input', 'reviewer': {'mode': 'subagent', 'session_id': 'child', 'model': 'model'},
                  'findings_file': 'raw.json', 'source_sha256': hashlib.sha256(b'[]').hexdigest(), 'findings': [], 'resolved_ids': [], 'resolutions': []}
        (self.repo / 'raw.json').write_text('[]')
        self.target.write_text(json.dumps(report))
        before_bytes = self.target.read_bytes()
        before_snapshot = code_snapshot(self.repo, outputs(self.repo, self.work))
        with patch('scripts.native_obligations.validate_reviewer'), \
             patch('scripts.review_observation.validate_source'), \
             patch('scripts.review_observation.validate_source_event'):
            result = prepare(self.repo, self.work, 'code', self.name, adopt=True)
        self.assertTrue(result['refresh_required'])
        self.assertEqual(hashlib.sha256(before_bytes).hexdigest(), result['registration']['previous_sha256'])
        self.assertEqual(before_bytes, self.target.read_bytes())
        after_snapshot = code_snapshot(self.repo, outputs(self.repo, self.work))
        self.assertNotEqual(before_snapshot, after_snapshot)
        self.target.write_text('{"editing": true}')
        self.assertEqual(after_snapshot, code_snapshot(self.repo, outputs(self.repo, self.work)))

    def test_legacy_source_cannot_be_newly_adopted_without_observation(self):
        from scripts.review_report_registry import prepare
        self.run.update(input_sha256='input')
        self.target.write_text(json.dumps({'run_id': 'run', 'input_sha256': 'input', 'findings_file': 'raw.json'}))
        with patch('scripts.native_obligations.validate_reviewer'):
            with self.assertRaisesRegex(ValueError, 'OUTPUT_UNOBSERVED'):
                prepare(self.repo, self.work, 'code', self.name, adopt=True)

    def test_declared_rule_command_and_dependency_inputs_cannot_be_outputs(self):
        cases = [({'rules': {'files': ['_bmad-output/cao-reviews/**/final-*.json']}}, {}),
                 ({'verification': {'scripts': [{'command': 'python ' + self.name}]}}, {}),
                 ({}, {'native_execution_dependencies': [self.name]}),
                 ({}, {'native_review_dependencies': [self.name]})]
        for cfg, declared in cases:
            with self.subTest(cfg=cfg, declared=declared), patch('scripts.cao_runtime.config', return_value=cfg):
                self.work['sdd'].update(declared)
                try:
                    with self.assertRaisesRegex(ValueError, 'REPORT_PATH_FORBIDDEN'):
                        register(self.repo, self.work, 'code', self.name, 'resolution', source='resolution-draft')
                finally:
                    for key in declared:
                        self.work['sdd'].pop(key)

    def test_corrupt_registry_cannot_hide_rule_input_or_reserved_evidence(self):
        register(self.repo, self.work, 'code', self.name, 'resolution', source='resolution-draft')
        with patch('scripts.cao_runtime.config', return_value={'rules': {'files': [self.name]}}):
            with self.assertRaisesRegex(ValueError, 'REPORT_PATH_FORBIDDEN'):
                outputs(self.repo, self.work)
        row = self.run['report_registry']['entries'][0]
        row['path'] = (self.root / 'findings.json').relative_to(self.repo).as_posix()
        with self.assertRaisesRegex(ValueError, 'REPORT_PATH_FORBIDDEN'):
            outputs(self.repo, self.work)

    def test_corrupt_registry_cannot_exempt_another_frozen_json_input(self):
        import hashlib
        register(self.repo, self.work, 'code', self.name, 'resolution', source='resolution-draft')
        other = self.root / 'verification.json'
        other.write_text('{"result": "verification evidence"}')
        name = other.relative_to(self.repo).as_posix()
        self.run['evidence_hashes'] = {name: hashlib.sha256(other.read_bytes()).hexdigest()}
        self.run['report_registry']['entries'][0]['path'] = name
        with self.assertRaisesRegex(ValueError, 'REPORT_REGISTRY_INVALID'):
            outputs(self.repo, self.work)

    def test_frozen_report_corruption_or_history_missing_file_preserves_output_identity(self):
        register(self.repo, self.work, 'code', self.name, 'resolution', source='resolution-draft')
        self.run['evidence_hashes'] = {self.name: 'frozen-hash'}
        self.target.write_text('corrupted JSON')
        self.assertIn(self.name, outputs(self.repo, self.work))
        self.run.update(status='passed', inputs={})
        from scripts.native_obligations import review_integrity
        with patch('scripts.native_obligations.active_layers', return_value=['code']), \
             patch('scripts.native_obligations.validate_reviewer'):
            integrity = review_integrity(self.repo, self.work, inputs={})
        self.assertEqual('NATIVE_REVIEW_STALE', integrity['reason'])
        self.assertEqual('repair_evidence', integrity['stale_kind'])
        self.target.unlink()
        self.work['sdd']['native_reviews'] = {}
        self.work['sdd']['native_review_history'] = [{'review': self.run}]
        self.assertIn(self.name, outputs(self.repo, self.work))

    def test_strict_default_names_require_registration_legacy_names_keep_boundary(self):
        from scripts.cao_snapshot import code_snapshot
        target = self.root / 'resolution.json'
        target.write_text('{}')
        name = target.relative_to(self.repo).as_posix()
        self.assertNotIn(name, outputs(self.repo, self.work))
        with self.assertRaisesRegex(ValueError, 'REPORT_UNREGISTERED'):
            assert_registered(self.repo, self.work, 'code', name)
        self.run.pop('report_registry_version')
        self.assertIn(name, outputs(self.repo, self.work))
        self.run['report_registry_version'] = 1
        target.unlink()
        register(self.repo, self.work, 'code', name, 'resolution', source='resolution-draft')
        target.write_text('{}')
        self.assertIn(name, outputs(self.repo, self.work))

    def test_legacy_custom_refresh_prefix_still_requires_explicit_adoption(self):
        self.run.pop('report_registry_version')
        target = self.root / 'resolution-refresh-business.json'
        target.write_text('{}')
        name = target.relative_to(self.repo).as_posix()
        self.assertNotIn(name, outputs(self.repo, self.work))
        with self.assertRaisesRegex(ValueError, 'REPORT_EXISTS'):
            register(self.repo, self.work, 'code', name, 'resolution', source='resolution-draft')
