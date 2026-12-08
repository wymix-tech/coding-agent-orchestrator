"""Provider-owned execution permits native work without process certification."""
import unittest

from tests import test_implementation_handoff as fixtures


class ProviderOwnedExecutionTests(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.ImplementationHandoffTests('runTest')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture = fixture
        self.case = fixture.case
        from scripts.orchestration_policy import migrate
        migrate(self.case.repo, self.case.work())

    def write(self, path='src/auth.py'):
        return self.case.hook('pre_tool', toolName='write', toolCallId='product-edit',
                              input={'path': path, 'content': 'repaired'})

    def test_direct_implementation_without_route_or_step_read(self):
        self.assertEqual('allow', self.write()['decision'])

    def test_finished_launch_without_child_allows_native_repair(self):
        self.assertEqual('allow', self.fixture.launch()['decision'])
        self.case.hook('post_tool', toolName='subagent', toolCallId='launch-1',
                       input={'task': self.fixture.prompt}, isError=False)
        self.assertEqual('allow', self.write()['decision'])
        self.assertFalse((self.case.work()['sdd'].get('workflow', {}).get('unverified') or {}).get('allowed'))

    def test_arbitrary_prompt_model_and_async_transport_are_host_owned(self):
        result = self.fixture.launch(task='Implement the assigned requirement', model='host-model', **{'async': True})
        self.assertEqual('allow', result['decision'])

    def test_missing_baseline_does_not_block_native_test_or_repair(self):
        from scripts.cao_work_store import save_work
        work = self.case.work()
        work.pop('acceptance', None)
        save_work(self.case.repo, work)
        self.assertEqual('allow', self.write()['decision'])
        self.case.hook('post_tool', toolName='write', toolCallId='product-edit', input={'path': 'src/auth.py'})
        out = self.case.hook('pre_tool', toolName='bash', toolCallId='native-test', input={'command': 'python -m unittest'})
        self.assertEqual('allow', out['decision'])

    def test_actual_unfinished_write_conflicts_but_inspection_is_available(self):
        self.assertEqual('allow', self.write()['decision'])
        out = self.case.hook('pre_tool', toolName='edit', toolCallId='second-writer', input={'path': 'src/auth.py', 'newText': 'changed'})
        self.assertEqual('deny', out['decision'])
        self.assertIn('RUNTIME_WRITE_CONFLICT', out['reason'])
        read = self.case.hook('pre_tool', toolName='read', input={'path': 'src/auth.py'})
        self.assertEqual('allow', read['decision'])

    def test_managed_state_is_still_protected(self):
        self.assertEqual('deny', self.write('.orchestrator/index.json')['decision'])

    def test_changed_requirement_needs_explicit_scope_amendment(self):
        work = self.case.work()
        (self.case.repo / work['requirement']['path']).write_text('# changed scope\n')
        result = self.write()
        self.assertEqual('deny', result['decision'])
        self.assertIn('REQUIREMENT_CHANGED', result['reason'])

    def test_native_artifact_writes_respect_pause_and_running_conflicts(self):
        from scripts.cao_work_store import save_work
        self.fixture.launch(**{'async': True})
        result = self.write(self.case.spec)
        self.assertEqual('deny', result['decision'])
        work = self.case.work()
        work['blockers'] = [{'reason': 'user paused'}]
        save_work(self.case.repo, work)
        result = self.write(self.case.spec)
        self.assertEqual('deny', result['decision'])
        self.assertIn('WORK_PAUSED', result['reason'])
