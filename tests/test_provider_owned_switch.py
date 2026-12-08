"""Switching relies on actual writer conflicts, not active session labels."""
from tests.repair_helpers import RepairCase


class ProviderSwitchTests(RepairCase):
    def setUp(self):
        super().setUp()
        self.wid = self.start()
        from scripts.orchestration_policy import migrate
        from scripts.cao_work_store import load_work
        migrate(self.repo, load_work(self.repo, self.wid))
        self.target = self.repo / '.orchestrator/requirements/other.md'
        self.target.write_text('# Other request\nIndependent task\n')
        rc, out = self.run_cli('start', '--defer', '--requirement', str(self.target))
        self.assertEqual(0, rc, out)
        self.other = out['work_item']['id']

    def test_active_child_label_without_running_writer_does_not_lock_switch(self):
        from scripts.cao_sessions import register_session
        from scripts.cao_work_store import load_work
        register_session(self.repo, load_work(self.repo, self.wid), 'readonly-review', 'pi', kind='subagent')
        rc, out = self.run_cli('switch', '--to', self.other)
        self.assertEqual(0, rc, out)
        self.assertEqual(0, self.run_cli('switch', '--to', self.wid)[0])

    def test_async_writer_blocks_activation_and_late_results_stay_with_original(self):
        from scripts.runtime_host import observe
        from scripts.cao_work_store import load_work, save_work
        from scripts.runtime_queries import events
        work = load_work(self.repo, self.wid)
        work['execution_generation'] = 17
        save_work(self.repo, work)
        other = load_work(self.repo, self.other)
        other.update(orchestration_policy='provider-owned-v1', execution_generation=2)
        save_work(self.repo, other)
        original_generation = work['execution_generation']
        raw = {'toolName': 'subagent', 'toolCallId': 'writer', 'input': {'async': True, 'task': 'implementation'}}
        observe(self.repo, work, raw, 'pi', 'primary', 'pre_tool', {'decision': 'allow'})
        observe(self.repo, work, raw, 'pi', 'primary', 'post_tool', {'decision': 'allow'})
        self.assertEqual(2, self.run_cli('switch', '--to', self.other)[0])
        observe(self.repo, work, {**raw, 'runtime_state': 'finished'}, 'pi', 'primary', 'post_tool', {'decision': 'allow'})
        self.assertEqual(0, self.run_cli('switch', '--to', self.other)[0])
        observe(self.repo, load_work(self.repo, self.other), {**raw, 'runtime_state': 'outcome_unknown'},
                'pi', 'primary', 'post_tool', {'decision': 'allow'})
        self.assertFalse([r for r in events(self.repo, self.other) if r.get('tool_call_id') == 'writer'])
        self.assertTrue(all(r['generation'] == original_generation for r in events(self.repo, self.wid)
                            if r.get('tool_call_id') == 'writer' and r.get('event') == 'tool.finished'))

    def test_checkpoint_names_are_isolated_between_tasks(self):
        self.assertEqual(0, self.run_cli('checkpoint', '--event-id', 'checkpoint-1', '--completed', 'A done')[0])
        self.assertEqual(0, self.run_cli('switch', '--to', self.other)[0])
        args = ('checkpoint', '--event-id', 'checkpoint-1', '--completed', 'B done')
        self.assertEqual(0, self.run_cli(*args)[0])
        before = self.read_work(self.other)
        self.assertEqual(0, self.run_cli(*args)[0])
        self.assertEqual(before, self.read_work(self.other))

    def prompt(self, text, turn):
        from scripts.cao_sessions import load_session
        rc, out = self.run_cli('host-event', '--host', 'pi', payload={
            'event': 'prompt_submit', 'session_id': 'primary', 'user_turn_id': turn, 'prompt': text})
        self.assertEqual(0, rc, out)
        return load_session(self.repo, 'primary', 'pi')['latest_user_source']

    def test_pause_is_durable_before_session_update_and_query_does_not_resume(self):
        from unittest.mock import patch
        from scripts.cao_work_store import load_work
        from scripts.session_continuation import declare_intent
        from scripts.runtime_conflicts import write_permission
        source = self.prompt('Pause this task', 'pause-turn')
        original_summary = self.read_work(self.wid)['resume']['summary']
        with patch('scripts.cao_sessions.save_session', side_effect=OSError('session update interrupted')):
            with self.assertRaises(OSError):
                declare_intent(self.repo, load_work(self.repo, self.wid), ('pi', 'primary'), source, 'pause')
        work = load_work(self.repo, self.wid)
        self.assertIn('pause', work)
        self.assertEqual(original_summary, work['resume']['summary'])
        self.assertFalse(write_permission(self.repo, work, {'toolName': 'write', 'input': {'path': 'src/auth.py'}})['ready'])
        source = self.prompt('What is the status?', 'query-turn')
        declare_intent(self.repo, load_work(self.repo, self.wid), ('pi', 'primary'), source, 'query')
        self.assertIn('pause', self.read_work(self.wid))
        source = self.prompt('Continue the task', 'continue-turn')
        declare_intent(self.repo, load_work(self.repo, self.wid), ('pi', 'primary'), source, 'execute')
        self.assertNotIn('pause', self.read_work(self.wid))

    def test_compact_pause_and_task_roundtrip_preserve_native_progress(self):
        from scripts.cao_work_store import load_work
        from scripts.session_continuation import declare_intent
        from scripts.runtime_host import observe
        self.run_cli('checkpoint', '--summary', 'Native implementation complete; review next', '--next', 'Continue native review')
        original = self.read_work(self.wid)
        source = self.prompt('Continue the approved task', 'execute-turn')
        declare_intent(self.repo, load_work(self.repo, self.wid), ('pi', 'primary'), source, 'execute')
        rc, out = self.run_cli('host-event', '--host', 'pi', payload={
            'event': 'after_compact', 'session_id': 'primary', 'user_turn_id': 'execute-turn'})
        self.assertEqual(0, rc, out)
        work = load_work(self.repo, self.wid)
        raw = {'toolName': 'subagent', 'toolCallId': 'native-run', 'input': {'async': True, 'task': 'Continue native work'}}
        observe(self.repo, work, raw, 'pi', 'primary', 'pre_tool', {'decision': 'allow'})
        source = self.prompt('Pause', 'pause-turn')
        declare_intent(self.repo, load_work(self.repo, self.wid), ('pi', 'primary'), source, 'pause')
        self.assertEqual(2, self.run_cli('switch', '--to', self.other)[0])
        observe(self.repo, load_work(self.repo, self.wid), {**raw, 'runtime_state': 'finished'},
                'pi', 'primary', 'post_tool', {'decision': 'allow'})
        self.assertEqual(0, self.run_cli('switch', '--to', self.other)[0])
        self.assertEqual(0, self.run_cli('switch', '--to', self.wid)[0])
        current = self.read_work(self.wid)
        self.assertEqual(original['requirement'], current['requirement'])
        self.assertEqual(original['resume']['summary'], current['resume']['summary'])
        self.assertIn('pause', current)
        source = self.prompt('Continue', 'resume-turn')
        declare_intent(self.repo, load_work(self.repo, self.wid), ('pi', 'primary'), source, 'execute')
        self.assertNotIn('pause', self.read_work(self.wid))

    def test_resolving_runtime_uncertainty_does_not_invent_product_changes(self):
        from scripts.runtime_host import observe
        from scripts.cao_work_store import load_work
        from scripts.cao_sessions import create_handoff
        from scripts.recovery_plan import plan
        work = load_work(self.repo, self.wid)
        raw = {'toolName': 'subagent', 'toolCallId': 'pending', 'input': {'async': True, 'task': 'native work'}}
        observe(self.repo, work, raw, 'pi', 'primary', 'pre_tool', {'decision': 'allow'})
        create_handoff(self.repo, work, None, None, reason='interrupted')
        observe(self.repo, work, {**raw, 'runtime_state': 'finished'}, 'pi', 'primary', 'post_tool', {'decision': 'allow'})
        recovery = plan(self.repo, load_work(self.repo, self.wid))
        self.assertFalse(recovery['unresolved_runs'])
        self.assertNotIn('uncertain_calls', recovery['changed_domains'])
        self.assertNotIn('refresh affected', recovery['next'])

    def test_late_unknown_writer_blocks_other_work_and_reactivation(self):
        from scripts.cao_work_store import load_work
        from scripts.runtime_conflicts import write_permission, state
        from scripts.work_operations import preview
        self.test_async_writer_blocks_activation_and_late_results_stay_with_original()
        other = load_work(self.repo, self.other)
        self.assertFalse(write_permission(self.repo, other, {'toolName': 'write', 'input': {'path': 'src/auth.py'}})['ready'])
        self.assertFalse(state(self.repo, other, operation='seal')['ready'])
        self.assertFalse(preview(self.repo, self.wid)['ready'])
        self.assertEqual(2, self.run_cli('switch', '--to', self.wid)[0])

    def test_unfinished_read_does_not_block_activation(self):
        from scripts.runtime_host import observe
        from scripts.cao_work_store import load_work
        observe(self.repo, load_work(self.repo, self.wid),
                {'toolName': 'read_file', 'toolCallId': 'read', 'input': {'path': 'src/auth.py'}},
                'pi', 'primary', 'pre_tool', {'decision': 'allow'})
        rc, out = self.run_cli('switch', '--to', self.other)
        self.assertEqual(0, rc, out)
