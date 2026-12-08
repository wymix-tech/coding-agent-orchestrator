"""Verification setup does not exempt test files from review gates."""
import argparse
import contextlib
import io
import json
import unittest
from unittest.mock import patch

from scripts.cao_tool_policy import verification_scaffold_write
from tests import test_protocol_consistency as fixtures


class ReviewScaffoldScope(unittest.TestCase):
    def setUp(self):
        self.case = fixtures.ProtocolConsistency('runTest')
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.setup_oneshot()
        self.report = self.case.fresh_report()
        value = json.loads(self.report.read_text())
        value['findings'][0].update(verdict='low', disposition='patch')
        self.report.write_text(json.dumps(value))
        rc, out = self.case.run_cli('sdd', 'review', 'classify', '--layer', 'blind-hunter',
                                    '--report', self.report.relative_to(self.case.repo))
        self.assertEqual(0, rc, out)

    def write(self, path=None, command=None):
        payload = {'event': 'pre_tool', 'session_id': 'scope-coordinator',
                   'tool_name': 'bash' if command else 'write',
                   'tool_input': {'command': command} if command else {'path': path, 'content': 'test'}}
        from scripts.cao_host_events import host_event
        stream = io.StringIO()
        with patch('sys.stdin', io.StringIO(json.dumps(payload))), contextlib.redirect_stdout(stream):
            rc = host_event(argparse.Namespace(repo=str(self.case.repo), host='pi'))
        self.assertEqual(0, rc, stream.getvalue())
        return json.loads(stream.getvalue())

    def stale(self):
        value = json.loads(self.report.read_text())
        value['findings'][0]['evidence'] = 'Changed after classification'
        self.report.write_text(json.dumps(value))

    def test_stale_classification_blocks_tests_and_product_equally(self):
        self.stale()
        for path in ('tests/test_product.py', 'tests/product.test.js', 'tests/ProductTest.java', 'product.py'):
            with self.subTest(path=path):
                out = self.write(path)
                self.assertEqual('deny', out['decision'], out)
                self.assertIn('NATIVE_REVIEW_TRIAGE_STALE', out['reason'])

    def test_intact_classification_allows_test_repairs(self):
        self.assertEqual('allow', self.write('tests/test_product.py')['decision'])

    def test_unclassified_review_blocks_test_writes(self):
        from scripts.cao_work_store import load_work, save_work
        work = load_work(self.case.repo, self.case.wid)
        work['sdd']['native_reviews']['blind-hunter']['status'] = 'collected'
        save_work(self.case.repo, work)
        self.assertEqual('deny', self.write('tests/test_product.py')['decision'])

    def test_loopback_blocks_test_repairs(self):
        from scripts.cao_work_store import load_work, save_work
        work = load_work(self.case.repo, self.case.wid)
        work['sdd']['native_reviews']['blind-hunter']['loopback_required'] = True
        save_work(self.case.repo, work)
        out = self.write('tests/test_product.py')
        self.assertEqual('deny', out['decision'])
        self.assertIn('NATIVE_REVIEW_LOOPBACK_REQUIRED', out['reason'])

    def test_setup_exception_cannot_bypass_stale_review(self):
        self.stale()
        with patch('scripts.cao_host_events.verification_baseline_state', return_value={
                'ready': False, 'reason': 'VERIFICATION_BASELINE_REQUIRED', 'next': 'configure'}):
            out = self.write('tests/test_product.py')
            self.assertEqual('deny', out['decision'])
            self.assertIn('NATIVE_REVIEW_TRIAGE_STALE', out['reason'])

    def test_baseline_missing_still_allows_real_test_setup(self):
        with patch('scripts.cao_host_events.verification_baseline_state', return_value={
                'ready': False, 'reason': 'VERIFICATION_BASELINE_REQUIRED', 'next': 'configure'}):
            self.assertEqual('allow', self.write('tests/test_product.py')['decision'])

    def test_mixed_targets_cannot_bypass_missing_baseline(self):
        with patch('scripts.cao_host_events.verification_baseline_state', return_value={
                'ready': False, 'reason': 'VERIFICATION_BASELINE_REQUIRED', 'next': 'configure'}):
            out = self.write(command='touch tests/test_product.py product.py')
            self.assertEqual('deny', out['decision'])
            self.assertIn('VERIFICATION_BASELINE_REQUIRED', out['reason'])

    def test_unknown_shell_is_not_scaffold(self):
        self.assertFalse(verification_scaffold_write(self.case.repo, {
            'tool_name': 'bash', 'tool_input': {'command': 'mystery tests/test_product.py'}}))

    def test_symlink_escape_is_not_scaffold(self):
        (self.case.repo / 'tests').mkdir(exist_ok=True)
        (self.case.repo / 'tests' / 'escape').symlink_to(self.case.repo.parent, target_is_directory=True)
        self.assertFalse(verification_scaffold_write(self.case.repo, {
            'tool_name': 'write', 'tool_input': {'path': 'tests/escape/product.py'}}))
