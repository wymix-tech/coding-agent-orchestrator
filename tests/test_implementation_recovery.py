"""Interrupted writers report observed effects without certifying completion."""
import json
from pathlib import Path
from unittest.mock import patch

from scripts import cao
from scripts.runtime_host import observe
from scripts.runtime_queries import events
from tests.repair_helpers import RepairCase


class ImplementationRecoveryTests(RepairCase):
    def setUp(self):
        super().setUp()
        self.product = self.repo / 'app.py'
        self.product.write_text('original\n')
        self.wid = self.start()
        self.work = cao.load_work(self.repo, self.wid)
        self.parent = cao.register_session(self.repo, self.work, 'parent', 'pi')
        self.child = cao.register_session(self.repo, self.work, 'child', 'pi', kind='subagent',
                                          parent_session_id=self.parent['id'])

    def tool(self, event, call, path='app.py', *, error=False, session='child', host='pi', decision='allow'):
        raw = {'toolName': 'edit', 'toolCallId': call, 'input': {'path': path}, 'isError': error}
        diagnostic = observe(self.repo, self.work, raw, host, session, event, {'decision': decision})
        self.assertIsNone(diagnostic)

    def end(self, *, session='parent', outcome='aborted'):
        rc, result = self.run_cli('host-event', '--host', 'pi', payload={
            'event': 'turn_end', 'session_id': session, 'outcome': outcome})
        self.assertEqual(0, rc, result)
        self.assertEqual('allow', result['decision'])
        return result

    def summary(self, session=None):
        from scripts.implementation_recovery import summary
        return summary(self.repo, self.work, session or self.parent)

    def test_success_then_interruption_reports_partial_changes_and_unknown_call_without_git(self):
        self.assertFalse((self.repo / '.git').exists())
        self.tool('pre_tool', 'edit-1')
        self.product.write_text('changed\n')
        self.tool('post_tool', 'edit-1')
        self.tool('pre_tool', 'write-2', 'src/User.java')
        result = self.end()
        self.assertIn('recovery', result)
        recovery = result['recovery']
        self.assertEqual(['app.py'], recovery['reported_success_paths'])
        self.assertIn('src/User.java', recovery['unknown_effect_paths'])
        self.assertEqual([{'path': 'app.py', 'status': 'M'}], recovery['current_changes'])
        self.assertEqual('work_start', recovery['baseline_kind'])
        self.assertEqual('not_recorded', recovery['last_verification']['status'])
        self.assertIn('child', recovery['active_child_sessions'])
        self.assertIn('not acceptance evidence', result['additional_context'])
        self.assertEqual('active', cao.load_work(self.repo, self.wid)['status'])
        self.assertEqual('active', cao.load_session(self.repo, 'child', host='pi')['status'])

    def test_failed_tool_may_have_changed_files_and_is_never_reported_as_no_effect(self):
        self.tool('pre_tool', 'failed-edit')
        self.product.write_text('partial write before failure\n')
        self.tool('post_tool', 'failed-edit', error=True)
        result = self.end()
        recovery = result['recovery']
        self.assertEqual([], recovery['reported_success_paths'])
        self.assertIn('app.py', recovery['unknown_effect_paths'])
        self.assertEqual('app.py', recovery['current_changes'][0]['path'])

    def test_missing_baseline_and_disabled_observation_explicitly_limit_coverage(self):
        cfg = cao.config(self.repo)
        cfg.setdefault('runtime', {})['host_observation'] = 'off'
        cao.save_json(self.repo / '.orchestrator/config.json', cfg)
        self.work.pop('review_baseline', None)
        cao.save_work(self.repo, self.work)
        result = self.end()
        recovery = result['recovery']
        self.assertIn('HOST_OBSERVATION_DISABLED', recovery['limitations'])
        self.assertIn('BASELINE_UNAVAILABLE', recovery['limitations'])
        self.assertEqual('unknown', recovery['baseline_kind'])
        self.assertNotIn('No changes', result['additional_context'])

    def test_recovery_never_mixes_unrelated_work_or_same_named_foreign_host(self):
        self.tool('pre_tool', 'own', 'own.py')
        self.tool('post_tool', 'own', 'own.py')
        self.tool('pre_tool', 'foreign', 'foreign.py', host='codex')
        self.tool('post_tool', 'foreign', 'foreign.py', host='codex')
        other = dict(self.work, id='other-work')
        observe(self.repo, other, {'toolName': 'write', 'toolCallId': 'other', 'input': {'path': 'other.py'}},
                'pi', 'child', 'pre_tool', {'decision': 'allow'})
        result = self.end()
        self.assertEqual(['own.py'], result['recovery']['reported_success_paths'])
        self.assertNotIn('foreign.py', json.dumps(result['recovery']))
        self.assertNotIn('other.py', json.dumps(result['recovery']))

    def test_targets_are_bounded_and_never_expose_outside_paths_or_payloads(self):
        outside = self.repo.parent / 'outside-secret.txt'
        raw = {'toolName': 'write', 'toolCallId': 'many', 'input': {
            'files': [{'path': str(outside), 'content': 'private body'}]
                     + [{'path': f'file-{index}.py', 'content': 'private body'} for index in range(40)]}}
        self.assertIsNone(observe(self.repo, self.work, raw, 'pi', 'child', 'pre_tool', {'decision': 'allow'}))
        row = next(row for row in events(self.repo, self.wid) if row['event'] == 'tool.started')
        self.assertEqual('write', row.get('effect'))
        self.assertLessEqual(len(row['targets']), 20)
        self.assertGreater(row['targets_omitted'], 0)
        self.assertNotIn('outside-secret', json.dumps(row))
        self.assertNotIn('private body', json.dumps(row))
        self.assertTrue(all(not Path(name).is_absolute() for name in row['targets']))
        result = self.end()
        self.assertLess(len(json.dumps(result['recovery']).encode()), 12000)
        self.assertIn('TARGET_COVERAGE_PARTIAL', result['recovery']['limitations'])

    def test_result_replay_without_input_uses_started_targets_once(self):
        self.tool('pre_tool', 'duplicate')
        raw = {'toolName': 'edit', 'toolCallId': 'duplicate', 'isError': False}
        for _ in range(2):
            self.assertIsNone(observe(self.repo, self.work, raw, 'pi', 'child', 'post_tool', {'decision': 'allow'}))
        result = self.end()
        self.assertEqual(['app.py'], result['recovery']['reported_success_paths'])
        self.assertEqual(1, len([row for row in events(self.repo, self.wid) if row['event'] == 'tool.finished']))

    def test_denied_call_is_not_a_started_or_successful_execution(self):
        self.tool('pre_tool', 'denied', decision='deny')
        result = self.end()
        self.assertEqual([], result['recovery']['reported_success_paths'])
        self.assertEqual([], result['recovery']['unknown_effect_paths'])

    def test_snapshot_failure_preserves_gate_and_reports_unknown_coverage(self):
        from scripts.implementation_recovery import summary
        self.parent['last_run_outcome'] = 'aborted'
        with patch('scripts.review_changes.freeze', side_effect=OSError('sensitive failure detail')):
            result = summary(self.repo, self.work, self.parent)
        self.assertIn('BASELINE_SCAN_UNAVAILABLE', result['limitations'])
        self.assertNotIn('sensitive failure detail', json.dumps(result))

    def test_primary_resume_preserves_interruption_and_provides_read_only_summary(self):
        self.tool('pre_tool', 'edit-1')
        self.product.write_text('changed\n')
        self.tool('post_tool', 'edit-1')
        self.end()
        rc, result = self.run_cli('host-event', '--host', 'pi', payload={
            'event': 'session_start', 'session_id': 'parent', 'reason': 'resume'})
        self.assertEqual(0, rc, result)
        self.assertIn('app.py', result['additional_context'])
        self.assertIn('not acceptance evidence', result['additional_context'])
        self.assertNotIn('continuation', result)

    def test_aborted_response_call_is_unconfirmed_without_inventing_execution(self):
        rc, result = self.run_cli('host-event', '--host', 'pi', payload={
            'event': 'turn_end', 'session_id': 'parent', 'outcome': 'aborted',
            'unfinished_calls': [{'toolName': 'write', 'toolCallId': 'streamed-call',
                                  'input': {'path': 'src/User.java'}}]})
        self.assertEqual(0, rc, result)
        self.assertIn('src/User.java', result['recovery']['unknown_effect_paths'])
        self.assertIn('UNFINISHED_RESPONSE_CALL_NOT_EXECUTION_PROOF', result['recovery']['limitations'])
        self.assertFalse([row for row in events(self.repo, self.wid) if row['event'] == 'tool.started'])
        self.assertFalse((self.repo / 'src/User.java').exists())

    def test_normal_success_without_interruption_adds_no_recovery_projection(self):
        self.tool('pre_tool', 'normal')
        self.tool('post_tool', 'normal')
        self.assertNotIn('recovery', self.end(outcome='completed'))
