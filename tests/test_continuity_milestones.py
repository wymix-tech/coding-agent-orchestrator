"""Coordinator checkpoints remain declarations and can be retried safely."""
import unittest
from tests.repair_helpers import RepairCase


class MilestoneTests(RepairCase):
    def setUp(self):
        super().setUp()
        self.wid = self.start()
        from scripts.orchestration_policy import migrate
        from scripts.cao_work_store import load_work
        migrate(self.repo, load_work(self.repo, self.wid))

    def test_retry_does_not_duplicate_completed_notes(self):
        args = ('checkpoint', '--event-id', 'checkpoint-1', '--summary', 'Implementation done',
                '--completed', 'Native unit implemented', '--next', 'Continue native review')
        rc, out = self.run_cli(*args)
        self.assertEqual(0, rc, out)
        before = self.read_work(self.wid)
        self.assertEqual(0, self.run_cli(*args)[0])
        self.assertEqual(before, self.read_work(self.wid))
        from scripts.runtime_store import work_events
        event = next(row for row in work_events(self.repo, self.wid) if row.get('event_id') == 'checkpoint-1')
        self.assertEqual('coordinator-declaration', event['source'])
        self.assertEqual(self.wid, event['work_id'])
        self.assertIn('generation', event)
        self.assertNotIn('session_id', event)
        self.assertIsNone(self.read_work(self.wid)['verification'])

    def test_reusing_identity_with_other_content_is_rejected(self):
        self.assertEqual(0, self.run_cli('checkpoint', '--event-id', 'same', '--summary', 'one')[0])
        rc, out = self.run_cli('checkpoint', '--event-id', 'same', '--summary', 'two')
        self.assertEqual(2, rc, out)
        self.assertIn('CONFLICT', out['error'])

    def test_review_input_accepts_stdin(self):
        rc, out = self.run_cli('sdd', 'review', 'announce', '--input', '-', payload={
            'request_id': 'review-stdin', 'provider': 'bmad',
            'reviews': [{'key': 'native', 'name': 'Native review', 'scope': 'Current changes'}]})
        self.assertEqual(0, rc, out)
        self.assertFalse(out.get('blocking', False))

    def test_stdin_transport_rejects_empty_invalid_json_and_preserves_reference_scope(self):
        import json
        import subprocess
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tests.repair_helpers import ROOT
        for raw in ('', '{invalid'):
            with self.subTest(raw=raw):
                result = subprocess.run([sys.executable, str(ROOT / 'scripts/cao.py'),
                    'sdd', 'review', 'announce', '--input', '-', '--repo', str(self.repo)],
                    input=raw, text=True, capture_output=True, timeout=30)
                self.assertEqual(2, result.returncode, result.stdout + result.stderr)
                self.assertIn('JSON_INPUT_INVALID', json.loads(result.stdout)['error'])
        outside_temp = TemporaryDirectory(dir=self.repo.parent)
        self.addCleanup(outside_temp.cleanup)
        outside = Path(outside_temp.name) / 'outside-review.txt'
        outside.write_text('External review reference must remain unavailable.')
        rc, out = self.run_cli('sdd', 'review', 'announce', '--input', '-', payload={
            'request_id': 'outside-reference', 'provider': 'bmad',
            'reviews': [{'key': 'native', 'name': 'Native review', 'scope': 'Current changes'}]})
        self.assertEqual(0, rc, out)
        review = out['reviews'][0]['id']
        rc, out = self.run_cli('sdd', 'review', 'record', '--review', review, '--input', '-', payload={
            'request_id': 'outside-result', 'status': 'completed', 'summary': 'Native review completed',
            'references': [{'path': str(outside)}]})
        self.assertEqual(0, rc, out)
        self.assertEqual('unavailable', out['references'][0]['availability'])
        self.assertNotIn('sha256', out['references'][0])

    def test_recovery_pack_has_progress_and_uncertainty(self):
        self.assertEqual(0, self.run_cli('checkpoint', '--summary', 'Implementation done',
                                      '--next', 'Continue native review')[0])
        rc, out = self.run_cli('resume', '--work', self.wid, '--check', '--full-json')
        self.assertEqual(0, rc, out)
        view = out['recovery']['continuity']
        self.assertEqual('Implementation done', view['summary'])
        self.assertIn('next_native_action', view)
        self.assertIn('uncertain_calls', view)

    def test_interrupted_checkpoint_is_retried_without_repeating_business_notes(self):
        from unittest.mock import patch
        from scripts.cao_cli import build_parser
        from scripts.cao_work_commands import cmd_checkpoint
        args = build_parser().parse_args(['checkpoint', '--repo', str(self.repo), '--event-id', 'retry',
                                         '--completed', 'Native work done'])
        from contextlib import redirect_stdout
        from io import StringIO
        output = StringIO()
        with patch('scripts.cao_work_store._append_lifecycle_event', side_effect=OSError('recording interrupted')):
            with redirect_stdout(output):
                self.assertEqual(2, cmd_checkpoint(args))
        self.assertIn('CHECKPOINT_RECORDING_FAILED', output.getvalue())
        rc, out = self.run_cli('checkpoint', '--event-id', 'retry', '--completed', 'Native work done')
        self.assertEqual(0, rc, out)
        self.assertEqual(['Native work done'], self.read_work(self.wid)['resume']['completed'])

    def test_inspection_accepts_stdin_and_validates_matching_identity(self):
        from scripts.runtime_host import observe
        from scripts.cao_work_store import load_work
        raw = {'toolName': 'write', 'toolCallId': 'unfinished', 'input': {'path': 'src/auth.py'}}
        observe(self.repo, load_work(self.repo, self.wid), raw, 'pi', 'primary', 'pre_tool', {'decision': 'allow'})
        payload = {'host': 'pi', 'session_id': 'primary', 'tool_call_id': 'unfinished',
                   'resolution': 'observed-stopped', 'observations': 'Checked files and process status.'}
        rc, out = self.run_cli('runtime', 'settle-effect', '--host', 'pi', '--session', 'primary',
            '--call', 'unfinished', '--resolution', 'observed-stopped', '--reason', 'inspected', '--evidence', '-', payload=payload)
        self.assertEqual(0, rc, out)

    def test_handoff_keeps_common_record_identity_and_declaration_source(self):
        rc, out = self.run_cli('handoff', '--reason', 'task transfer')
        self.assertEqual(0, rc, out)
        handoff = out['handoff']
        self.assertEqual(self.wid, handoff['work_id'])
        self.assertEqual('coordinator-declaration', handoff['source'])
        for key in ('event_id', 'generation', 'occurred_at', 'references'):
            self.assertIn(key, handoff)

    def test_agent_checkpoint_output_does_not_expand_full_history(self):
        from scripts.cao_work_store import load_work, save_work
        from scripts.cli_output import AGENT_OUTPUT_BYTES, json_bytes
        work = load_work(self.repo, self.wid)
        work['sdd']['native_review_history'] = [{'summary': 'historical data ' * 2000}] * 30
        save_work(self.repo, work)
        rc, out = self.run_cli('checkpoint', '--summary', 'Continue native work', '--agent-json')
        self.assertEqual(0, rc, out)
        self.assertTrue(out['event_id'])
        self.assertLessEqual(json_bytes(out), AGENT_OUTPUT_BYTES)


class ProviderContinuationTests(unittest.TestCase):
    def test_provider_owned_compaction_continues_native_action_without_bmad_reason(self):
        from tests.test_session_continuation import ContinuationTests
        from scripts.session_continuation import suggest
        work, session, action, raw = ContinuationTests().state()
        work['orchestration_policy'] = 'provider-owned-v1'
        action.update(reason='NATIVE_WORKFLOW_CONTINUE')
        session['compacted_turn_id'] = session['user_turn_id']
        self.assertIsNotNone(suggest(work, session, action, raw, runtime_ready=True))
