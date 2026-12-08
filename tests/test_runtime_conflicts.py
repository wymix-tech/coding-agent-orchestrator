"""Runtime conflicts are facts about writers, not provider implementation rules."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class RuntimeConflictTests(unittest.TestCase):
    def row(self, **changes):
        return {'id': 'call-1', 'work_id': 'A', 'generation': 1, 'state': 'outcome_unknown',
                'may_write': True, 'targets': None, 'source': 'host', **changes}

    def evaluate(self, rows, operation='write', targets=None):
        from scripts.runtime_conflicts import evaluate
        return evaluate(rows, operation=operation, targets=['src/auth.py'] if targets is None else targets)

    def test_read_and_pause_remain_available_during_unknown_write(self):
        for operation in ('read', 'checkpoint', 'pause'):
            self.assertTrue(self.evaluate([self.row()], operation)['ready'])
        for operation in ('write', 'activate', 'seal'):
            self.assertFalse(self.evaluate([self.row()], operation)['ready'])

    def test_finished_and_readonly_do_not_reserve_writer(self):
        for row in (self.row(state='finished'), self.row(may_write=False, state='running')):
            self.assertTrue(self.evaluate([row])['ready'])

    def test_only_overlapping_targets_block_writes(self):
        self.assertTrue(self.evaluate([self.row(targets=['docs/'])])['ready'])
        for target in ('src', './src/auth.py', 'src/../src/auth.py'):
            self.assertFalse(self.evaluate([self.row(targets=[target])])['ready'])
        self.assertFalse(self.evaluate([self.row(targets=['src'])], targets=[])['ready'])
        self.assertTrue(self.evaluate([self.row(targets=[])])['ready'])

    def test_invalid_operations_and_escaping_paths_are_rejected(self):
        with self.assertRaises(ValueError):
            self.evaluate([], operation='anything')
        with self.assertRaises(ValueError):
            self.evaluate([self.row(targets=['../outside'])])

    def test_sync_return_does_not_require_child_but_async_stays_unknown(self):
        from scripts.runtime_conflicts import observations
        from scripts.runtime_host import observe
        with TemporaryDirectory() as folder:
            repo = Path(folder).resolve()
            work = {'id': 'A', 'execution_generation': 1}
            for asynchronous in (False, True):
                raw = {'toolName': 'subagent', 'toolCallId': 'async' if asynchronous else 'sync',
                       'input': {'task': 'Implement freely', 'async': asynchronous}}
                observe(repo, work, raw, 'pi', 'primary', 'pre_tool', {'decision': 'allow'})
                observe(repo, work, raw, 'pi', 'primary', 'post_tool', {'decision': 'allow'})
            rows = observations(repo, work)
            self.assertEqual('finished', next(r for r in rows if r['id'].endswith(':sync'))['state'])
            self.assertEqual('outcome_unknown', next(r for r in rows if r['id'].endswith(':async'))['state'])
            self.assertFalse(self.evaluate(rows)['ready'])

    def test_independent_running_fact_outlives_parent_return(self):
        rows = [self.row(state='finished'), self.row(id='background', state='running')]
        result = self.evaluate(rows)
        self.assertEqual(['background'], [r['id'] for r in result['conflicts']])

    def test_async_launch_result_stays_inspectable_until_explicit_settlement(self):
        from scripts.runtime_host import observe
        from scripts.host_effects import effects
        from scripts.runtime_store import observation
        from scripts.runtime_conflicts import observations
        with TemporaryDirectory() as folder:
            repo = Path(folder).resolve()
            work = {'id': 'A'}
            raw = {'toolName': 'subagent', 'toolCallId': 'async', 'input': {'async': True, 'task': 'work'}}
            for event in ('pre_tool', 'post_tool'):
                observe(repo, work, raw, 'pi', 'primary', event, {'decision': 'allow'})
            self.assertEqual(1, len(effects(repo, 'A', pending_only=True)))
            observation(repo, 'A', 'settled', {'event': 'tool.effect.settled', 'host': 'pi',
                'session_id': 'primary', 'tool_call_id': 'async', 'occurred_at': 9999999999,
                'source': 'agent_declaration'})
            self.assertEqual([], effects(repo, 'A', pending_only=True))
            self.assertTrue(self.evaluate(observations(repo, work))['ready'])

    def test_policy_generation_change_does_not_dispose_unknown_execution(self):
        from scripts.runtime_store import start_run
        from scripts.runtime_conflicts import observations
        with TemporaryDirectory() as folder:
            repo = Path(folder).resolve()
            start_run(repo, 'A', 'old-run', 'verification', {'generation': 1})
            work = {'id': 'A', 'execution_generation': 2,
                    'verification': {'run_id': 'new-run', 'status': 'pending'}}
            self.assertFalse(self.evaluate(observations(repo, work), operation='seal')['ready'])

    def test_child_does_not_hide_an_async_sibling(self):
        from scripts.runtime_host import observe
        from scripts.runtime_conflicts import state
        with TemporaryDirectory() as folder:
            repo = Path(folder).resolve()
            work = {'id': 'A'}
            for call, asynchronous in (('own-call', False), ('sibling', True)):
                raw = {'toolName': 'subagent', 'toolCallId': call, 'input': {'async': asynchronous, 'task': 'work'}}
                observe(repo, work, raw, 'pi', 'parent', 'pre_tool', {'decision': 'allow'})
            child = {'kind': 'subagent', 'host': 'pi', 'parent_session_id': 'parent', 'parent_tool_call_id': 'own-call'}
            result = state(repo, work, operation='write', targets=['src/auth.py'], session=child)
            self.assertFalse(result['ready'])
            self.assertEqual(['pi:parent:sibling'], [r['id'] for r in result['conflicts']])

    def test_same_call_identity_on_other_host_remains_a_conflict(self):
        from scripts.runtime_host import observe
        from scripts.runtime_conflicts import state
        with TemporaryDirectory() as folder:
            repo = Path(folder).resolve()
            work = {'id': 'A'}
            raw = {'toolName': 'subagent', 'toolCallId': 'call-1', 'input': {'task': 'work'}}
            for host in ('pi', 'codex'):
                observe(repo, work, raw, host, 'parent', 'pre_tool', {'decision': 'allow'})
            session = {'kind': 'subagent', 'host': 'pi', 'parent_session_id': 'parent', 'parent_tool_call_id': 'call-1'}
            result = state(repo, work, operation='write', targets=['src/auth.py'], session=session)
            self.assertFalse(result['ready'])
            self.assertEqual(['codex:parent:call-1'], [r['id'] for r in result['conflicts']])

    def test_partial_write_is_visible_without_inventing_host_call_identity(self):
        from scripts.runtime_host import observe
        from scripts.runtime_conflicts import observations
        with TemporaryDirectory() as folder:
            repo = Path(folder).resolve()
            work = {'id': 'A', 'orchestration_policy': 'provider-owned-v1'}
            raw = {'toolName': 'write', 'runtime_state': 'running', 'input': {'path': 'src/auth.py', 'content': 'x'}}
            observe(repo, work, raw, 'pi', 'primary', 'pre_tool', {'decision': 'allow'})
            rows = observations(repo, work)
            self.assertEqual(1, len(rows))
            self.assertFalse(self.evaluate(rows)['ready'])
            self.assertIsNone(rows[0]['tool_call_id'])

    def test_diagnostic_opt_out_preserves_minimal_writer_accounting(self):
        import json
        from scripts.runtime_host import observe
        from scripts.runtime_conflicts import observations
        with TemporaryDirectory() as folder:
            repo = Path(folder).resolve()
            (repo / '.orchestrator').mkdir()
            (repo / '.orchestrator/config.json').write_text(json.dumps({'runtime': {'host_observation': 'off'}}))
            work = {'id': 'A', 'orchestration_policy': 'provider-owned-v1'}
            raw = {'toolName': 'write', 'toolCallId': 'write-1', 'input': {'path': 'src/auth.py', 'content': 'x'}}
            observe(repo, work, raw, 'pi', 'primary', 'pre_tool', {'decision': 'allow'})
            self.assertFalse(self.evaluate(observations(repo, work))['ready'])

    def test_partial_observation_can_be_settled_by_its_recorded_event_identity(self):
        import json
        from types import SimpleNamespace
        from scripts.runtime_host import observe
        from scripts.host_effects import effects
        from scripts.effect_resolution import settle
        from scripts.cao_work_store import save_work
        with TemporaryDirectory() as folder:
            repo = Path(folder).resolve()
            work = {'id': 'A', 'title': 'partial writer', 'status': 'active', 'sdd': {},
                    'requirement': {'path': 'requirement.md'}, 'lifecycle_contract': 1}
            save_work(repo, work)
            raw = {'toolName': 'write', 'input': {'path': 'src/auth.py'}}
            observe(repo, work, raw, 'pi', 'primary', 'pre_tool', {'decision': 'allow'})
            row = effects(repo, 'A', pending_only=True)[0]
            event = row['event_id']
            inspection = {'host': 'pi', 'session_id': 'primary', 'observation_event_id': event,
                          'resolution': 'observed-stopped', 'observations': 'Checked actual files and no process remains.'}
            (repo / 'inspection.json').write_text(json.dumps(inspection))
            args = SimpleNamespace(host='pi', session='primary', call=None, observation_event=event,
                                   resolution='observed-stopped', reason='actual inspection', evidence='inspection.json')
            self.assertTrue(settle(repo, work, args)['ok'])
            self.assertEqual([], effects(repo, 'A', pending_only=True))

    def test_later_explicit_host_shutdown_updates_async_liveness(self):
        from scripts.runtime_host import observe
        from scripts.runtime_conflicts import observations
        with TemporaryDirectory() as folder:
            repo = Path(folder).resolve()
            work = {'id': 'A', 'orchestration_policy': 'provider-owned-v1'}
            raw = {'toolName': 'subagent', 'toolCallId': 'async', 'input': {'async': True, 'task': 'work'}}
            observe(repo, work, raw, 'pi', 'primary', 'pre_tool', {'decision': 'allow'})
            for status in ('running', 'finished'):
                observe(repo, work, {**raw, 'runtime_state': status}, 'pi', 'primary', 'post_tool', {'decision': 'allow'})
            self.assertTrue(self.evaluate(observations(repo, work))['ready'])

    def test_optional_diagnostic_failure_preserves_admitted_writer(self):
        from unittest.mock import patch
        from scripts.runtime_host import observe
        from scripts.runtime_conflicts import observations
        with TemporaryDirectory() as folder:
            repo = Path(folder).resolve()
            work = {'id': 'A', 'orchestration_policy': 'provider-owned-v1'}
            raw = {'toolName': 'write', 'toolCallId': 'write-1', 'input': {'path': 'src/auth.py'}}
            result = {'decision': 'allow'}
            with patch('scripts.runtime_host._put', side_effect=OSError('diagnostic quota exhausted')):
                observe(repo, work, raw, 'pi', 'primary', 'pre_tool', result)
            self.assertEqual('allow', result['decision'])
            self.assertFalse(self.evaluate(observations(repo, work))['ready'])
            observe(repo, work, raw, 'pi', 'primary', 'post_tool', {'decision': 'allow'})
            self.assertTrue(self.evaluate(observations(repo, work))['ready'])
