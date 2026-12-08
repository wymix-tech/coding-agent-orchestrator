# Historical retired CAO review-controller contract; not part of unittest discovery.
"""Explicit classification revisions retain the independent evidence chain."""
import copy
import hashlib
import json
from tests import legacy_review_round_integrity as rounds
from tests.repair_helpers import RepairCase


class ReviewAmendment(RepairCase):
    setup_oneshot = rounds.RoundIntegrity.setup_oneshot
    fresh_report = rounds.RoundIntegrity.fresh_report
    running = rounds.RoundIntegrity.running
    classify = rounds.RoundIntegrity.classify
    def fixture(self):
        report = self.running()
        self.classify('blind-hunter', report)
        work = self.read_work(self.wid)
        patch = {'expected_sha256': hashlib.sha256(report.read_bytes()).hexdigest(),
                 'expected_revision': 1, 'reason': 'Original check misunderstood source',
                 'evidence': ['product.py'],
                 'findings': [{'id': work['sdd']['native_reviews']['blind-hunter']['findings'][0]['id'],
                               'verdict': 'low', 'disposition': 'patch', 'evidence': 'Inspected actual source'}]}
        evidence = self.repo / 'product.py'
        evidence.write_text('value = 1\n')
        # Repair edits may differ from the review snapshot.
        path = self.repo / 'amendment.json'
        path.write_text(json.dumps(patch))
        return work, report, path

    def test_amendment_preserves_original_and_run_identity(self):
        from scripts.review_amendment import amend
        work, report, patch = self.fixture()
        old = copy.deepcopy(work['sdd']['native_reviews']['blind-hunter'])
        raw = report.read_bytes()
        result = amend(self.repo, work, 'blind-hunter', str(report), str(patch))
        run = work['sdd']['native_reviews']['blind-hunter']
        self.assertEqual(2, result['revision'])
        self.assertEqual(raw, report.read_bytes())
        for key in ('id', 'inputs', 'input_sha256', 'reviewer', 'execution_binding'):
            self.assertEqual(old.get(key), run.get(key))
        self.assertEqual('patch', run['findings'][0]['disposition'])
        self.assertIn(str(report.relative_to(self.repo)), run['triage_hashes'])
        self.assertTrue((self.repo / result['report']).is_file())
        from scripts.native_obligations import review_integrity
        self.assertTrue(review_integrity(self.repo, work)['ready'])

    def test_invalid_amendment_never_mutates_state_or_files(self):
        from scripts.review_amendment import amend
        original_work, report, patch = self.fixture()
        original_patch = json.loads(patch.read_text())
        for change in ({'expected_sha256': 'wrong'}, {'expected_revision': 7}, {'reason': ''},
                       {'evidence': []}, {'unknown': True},
                       {'findings': [{'id': 'missing', 'verdict': 'low'}]},
                       {'findings': [{'id': 'x', 'raw': 'rewritten'}]}):
            with self.subTest(change=change):
                work = copy.deepcopy(original_work)
                payload = copy.deepcopy(original_patch)
                payload.update(change)
                patch.write_text(json.dumps(payload))
                before = copy.deepcopy(work)
                files = {str(p): p.read_bytes() for p in report.parent.iterdir() if p.is_file()}
                with self.assertRaises(ValueError):
                    amend(self.repo, work, 'blind-hunter', str(report), str(patch))
                self.assertEqual(before, work)
                self.assertEqual(files, {str(p): p.read_bytes() for p in report.parent.iterdir() if p.is_file()})

    def test_passed_and_tampered_triage_rejected(self):
        from scripts.review_amendment import amend
        work, report, patch = self.fixture()
        work['sdd']['native_reviews']['blind-hunter']['status'] = 'passed'
        with self.assertRaisesRegex(ValueError, 'AMENDMENT_CLASSIFIED_REQUIRED'):
            amend(self.repo, work, 'blind-hunter', str(report), str(patch))
        work['sdd']['native_reviews']['blind-hunter']['status'] = 'classified'
        report.write_text(report.read_text() + ' ')
        with self.assertRaisesRegex(ValueError, 'TRIAGE_STALE'):
            amend(self.repo, work, 'blind-hunter', str(report), str(patch))

    def test_repair_only_restart_requires_reason_and_retains_ticket(self):
        work, report, patch = self.fixture()
        original = work['sdd']['native_reviews']['blind-hunter']['id']
        args = ('sdd', 'review', 'begin', '--restart', '--layer', 'blind-hunter',
                '--instructions', '_bmad/render/cao-fixture/step-oneshot.md', '--model', 'fixture-model')
        rc, out = self.run_cli(*args)
        self.assertEqual(2, rc, out)
        self.assertEqual('NATIVE_REVIEW_EVIDENCE_RECOVERY_REQUIRED', out['error'])
        self.assertEqual(original, self.read_work(self.wid)['sdd']['native_reviews']['blind-hunter']['id'])
        self.assertTrue(out.get('next_commands'), out)
        rc, out = self.run_cli(*args, '--restart-reason', 'Independent reassessment after repaired algorithm')
        self.assertEqual(0, rc, out)
        self.assertNotEqual(original, out['review']['id'])
        history = self.read_work(self.wid)['sdd']['native_review_history']
        self.assertTrue(any(row['review']['id'] == original and row['replacement_reason'] == 'Independent reassessment after repaired algorithm' for row in history))

    def test_resolution_refresh_reconciles_revision_and_keeps_unaffected_repairs(self):
        from scripts.review_amendment import amend
        from scripts.review_resolution import draft
        work, report, patch = self.fixture()
        first = draft(self.repo, work, 'blind-hunter')
        path = self.repo / first['report']
        value = json.loads(path.read_text())
        # A separate, unaffected record demonstrates that reconciliation is local.
        value['resolutions'] = [{'id': 'unaffected', 'explanation': 'Keep this authored work'},
                                {'id': value['findings'][0]['id'], 'explanation': 'Invalidated assertion'}]
        path.write_text(json.dumps(value))
        amended = amend(self.repo, work, 'blind-hunter', str(report), str(patch))
        draft(self.repo, work, 'blind-hunter', refresh=True)
        refreshed = json.loads(path.read_text())
        self.assertEqual(amended['revision'], refreshed['judgment_revision'])
        self.assertEqual('patch', refreshed['findings'][0]['disposition'])
        self.assertEqual('Keep this authored work', refreshed['resolutions'][0]['explanation'])
        affected = next(row for row in refreshed['resolutions'] if row['id'] == refreshed['findings'][0]['id'])
        self.assertEqual([], affected['verification'])
        self.assertEqual([], affected['changes'])
        affected['explanation'] = 'New explicit repair'
        path.write_text(json.dumps(refreshed))
        draft(self.repo, work, 'blind-hunter', refresh=True)
        self.assertEqual('New explicit repair', json.loads(path.read_text())['resolutions'][1]['explanation'])

    def test_repeated_revision_checks_current_report_and_retains_history(self):
        from scripts.review_amendment import amend
        work, report, patch = self.fixture()
        first = amend(self.repo, work, 'blind-hunter', str(report), str(patch))
        original = copy.deepcopy(work)
        with self.assertRaisesRegex(ValueError, 'VERSION_CONFLICT'):
            amend(self.repo, work, 'blind-hunter', str(report), str(patch))
        self.assertEqual(original, work)
        revised = self.repo / first['report']
        payload = json.loads(patch.read_text())
        payload.update(expected_sha256=hashlib.sha256(revised.read_bytes()).hexdigest(), expected_revision=2)
        payload['findings'][0].update(verdict='false', disposition='reject', evidence='Verified counterexample')
        patch.write_text(json.dumps(payload))
        second = amend(self.repo, work, 'blind-hunter', str(revised), str(patch))
        self.assertEqual(3, second['revision'])
        self.assertEqual(2, len(work['sdd']['native_reviews']['blind-hunter']['judgment_history']))
        self.assertTrue(revised.is_file())

    def test_cli_amend_uses_transaction_and_refresh_guidance(self):
        work, report, patch = self.fixture()
        rc, out = self.run_cli('sdd', 'review', 'amend', '--layer', 'blind-hunter',
                               '--report', report.relative_to(self.repo), '--patch-file', patch.relative_to(self.repo))
        self.assertEqual(0, rc, out)
        self.assertEqual(2, out['revision'])
        saved = self.read_work(self.wid)['sdd']['native_reviews']['blind-hunter']
        self.assertEqual(2, saved['judgment_revision'])

    def test_refreshed_amendment_can_be_completed_with_semantic_update(self):
        work, report, patch = self.fixture()
        def cli(*args):
            rc, result = self.run_cli(*args)
            self.assertEqual(0, rc, result)
            return result
        drafted = cli('sdd', 'review', 'resolution-draft', '--layer', 'blind-hunter')
        cli('sdd', 'review', 'amend', '--layer', 'blind-hunter',
            '--report', report.relative_to(self.repo), '--patch-file', patch.relative_to(self.repo))
        cli('sdd', 'review', 'resolution-draft', '--layer', 'blind-hunter', '--refresh')
        target = self.repo / drafted['report']
        (self.repo / 'product.py').write_text('value = 42\n')
        fid = json.loads(target.read_text())['findings'][0]['id']
        update = self.repo / '.orchestrator' / 'update.json'
        update.write_text(json.dumps({'expected_sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
            'resolutions': [{'id': fid, 'explanation': 'Corrected value',
                'changes': [{'path': 'product.py', 'reason': 'Correct value'}],
                'verification': [{'kind': 'manual', 'path': 'product.py',
                    'assertion': 'Value is 42', 'observed': 'Inspected assignment to 42'}]}]}))
        cli('sdd', 'review', 'report-update', '--layer', 'blind-hunter',
            '--report', drafted['report'], '--patch-file', update.relative_to(self.repo))
        cli('sdd', 'review', 'report-check', '--layer', 'blind-hunter', '--report', drafted['report'])
        cli('sdd', 'review', 'submit', '--layer', 'blind-hunter', '--report', drafted['report'])
