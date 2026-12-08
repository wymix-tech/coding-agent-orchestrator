"""An observed child role alone is not an implementation handoff."""
import json
import unittest

from scripts import cao
from tests import test_native_route_sync as fixtures


class ImplementationHandoffTests(unittest.TestCase):
    def setUp(self):
        self.case = fixtures.RouteSync()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.source = '_bmad/render/bmad-build/step-03-implement.md'
        self.template = ('Read {spec_file} fully and implement it — the spec is the sole source of truth. '
                         'Load every file listed in its frontmatter `context:` before you start.\n\n'
                         'When done, report what you changed, how you verified it, and anything left incomplete or risky.')
        self.instructions = ('# Implement\nLaunch a subagent with no prior conversation context, with this prompt:\n\n'
                             + '\n'.join('> ' + line if line else '>' for line in self.template.splitlines()) + '\n')
        self.case.write(self.source, self.instructions)
        self.case.write('_bmad/render/bmad-build/step-04-review.md',
                        '#### Blind (`blind-hunter`)\nFollow step-05-present.md\n')
        self.case.write('_bmad/render/bmad-build/step-05-present.md', 'Finalize the native workflow.\n')
        self.prompt = self.template.replace('{spec_file}', str(self.case.repo / self.case.spec))

    def prepare(self, *, read=True):
        self.case.propose()
        self.case.approve()
        spec = self.case.repo / self.case.spec
        spec.write_text(spec.read_text().replace("status: 'draft'", "status: 'in-progress'\nbaseline_commit: NO_VCS"))
        if read:
            self.read_step()

    def read_step(self):
        return self.case.hook('post_tool', toolName='read', input={'path': self.source},
                              content=[{'type': 'text', 'text': self.instructions}])

    def launch(self, call='launch-1', **changes):
        payload = {'agent': 'worker', 'task': self.prompt, 'cwd': str(self.case.repo),
                   'worktree': False, 'async': False, **changes}
        return self.case.hook('pre_tool', toolName='subagent', toolCallId=call, input=payload)

    def child(self, event, child='child-1', parent='primary-fixture', **fields):
        return self.case.run_cli('host-event', '--host', 'pi', raw={
            'event': event, 'kind': 'subagent', 'subagent_id': child, 'session_id': child,
            'parent_session_id': parent, **fields})

    def start_child(self, child='child-1', parent='primary-fixture', prompt=None):
        self.child('subagent_start', child, parent)
        return self.child('prompt_submit', child, parent, prompt_is_context=True,
                          prompt='Task: ' + (self.prompt if prompt is None else prompt))

    def write(self, child='child-1', parent='primary-fixture'):
        return self.child('pre_tool', child, parent, toolName='write', toolCallId='write-' + child,
                          host_tools=['read', 'write', 'bash'], input={'path': 'src/auth.py', 'content': 'implementation'})

    def test_route_before_read_is_required_and_dispatch_is_not_product_write(self):
        self.read_step()  # No accepted route yet: this must not become preparation.
        self.prepare(read=False)
        rejected = self.launch()
        self.assertEqual('deny', rejected['decision'], rejected)
        self.assertIn('HANDOFF', rejected['reason'])
        self.read_step()
        accepted = self.launch()
        self.assertEqual('allow', accepted['decision'], accepted)
        self.assertNotIn('native_implementation', self.case.work()['sdd'])
        started = self.start_child()
        self.assertIn('CAO_IMPLEMENTATION_BOUND', started['additional_context'])
        self.assertIn('do not run coordinator bootstrap', started['additional_context'])
        self.assertEqual('allow', self.write()['decision'])

    def test_host_owned_review_can_retry_without_ticket_or_metadata(self):
        self.prepare()
        for call in ('review-1', 'review-retry'):
            out = self.case.hook('pre_tool', toolName='subagent', toolCallId=call,
                input={'agent': 'my-reviewer', 'task': 'Review implementation freely',
                       'model': 'host-choice', 'async': True})
            self.assertEqual(out['decision'], 'allow', out)
        self.assertNotIn('native_reviews', self.case.work()['sdd'])

    def test_finished_implementation_does_not_block_coordinator_review_repairs(self):
        self.prepare()
        self.assertEqual(self.launch()['decision'], 'allow')
        self.start_child()
        self.child('subagent_stop')
        self.case.hook('post_tool', toolName='subagent', toolCallId='launch-1',
                       input={'task': self.prompt}, isError=False)
        out = self.case.hook('pre_tool', toolName='write', toolCallId='review-repair',
            input={'path': 'src/auth.py', 'content': 'repaired by SDD'})
        self.assertEqual(out['decision'], 'allow', out)
        evidence = self.case.work()['sdd']['native_implementation']
        self.assertEqual('child-1', evidence['session_id'])
        self.assertEqual('launch-1', evidence['launch_call_id'])
        self.assertEqual('subagent', evidence['mode'])
        self.assertNotIn('execution', self.case.work()['sdd']['workflow'])

    def test_child_without_observed_dispatch_cannot_self_authorize_by_reading_step(self):
        self.prepare()
        self.start_child()
        self.child('post_tool', toolName='read', input={'path': self.source},
                   content=[{'type': 'text', 'text': self.instructions}])
        result = self.write()
        self.assertEqual('deny', result['decision'], result)
        self.assertIn('CHILD_UNBOUND', result['reason'])

    def test_accepted_route_does_not_exempt_manifests_or_tests_from_child_binding(self):
        self.prepare()
        self.start_child()
        for path in ('pom.xml', 'tests/test_auth.py'):
            with self.subTest(path=path):
                result = self.child('pre_tool', toolName='write', input={'path': path, 'content': 'changed'})
                self.assertEqual('deny', result['decision'], result)
                self.assertIn('CHILD_UNBOUND', result['reason'])

    def test_wrong_task_or_parent_cannot_take_an_observed_dispatch(self):
        self.prepare()
        self.assertEqual('allow', self.launch()['decision'])
        self.start_child('wrong-task', prompt=self.prompt + '\nAdd unrelated features.')
        self.assertEqual('deny', self.write('wrong-task')['decision'])
        self.case.run_cli('host-event', '--host', 'pi', raw={'event': 'session_start', 'session_id': 'other-parent'})
        self.start_child('wrong-parent', parent='other-parent')
        self.assertEqual('deny', self.write('wrong-parent', 'other-parent')['decision'])
        self.start_child()
        self.assertEqual('allow', self.write()['decision'])

    def test_duplicate_events_are_idempotent_but_second_child_and_writer_are_rejected(self):
        self.prepare()
        self.assertEqual('allow', self.launch()['decision'])
        self.assertEqual('allow', self.launch()['decision'])
        self.start_child()
        self.start_child()
        self.assertEqual('allow', self.write()['decision'])
        self.start_child('child-2')
        self.assertEqual('deny', self.write('child-2')['decision'])
        self.assertEqual('deny', self.launch('launch-2')['decision'])
        self.assertEqual('deny', self.case.product_write()['decision'])

    def test_failed_launch_result_does_not_prove_child_has_stopped(self):
        self.prepare()
        self.assertEqual('allow', self.launch()['decision'])
        self.start_child()
        self.case.hook('post_tool', toolName='subagent', toolCallId='launch-1', isError=True)
        rejected = self.launch('launch-2')
        self.assertEqual('deny', rejected['decision'], rejected)
        self.assertIn('RUN_UNRESOLVED', rejected['reason'])
        self.child('subagent_stop', reason='quit')
        self.assertEqual('allow', self.launch('launch-2')['decision'])
        self.start_child('child-2')
        self.assertEqual('allow', self.write('child-2')['decision'])
        self.assertEqual('deny', self.write()['decision'])

    def test_child_shutdown_does_not_resolve_an_unfinished_write(self):
        self.prepare()
        self.assertEqual('allow', self.launch()['decision'])
        self.start_child()
        self.assertEqual('allow', self.write()['decision'])
        self.case.hook('post_tool', toolName='subagent', toolCallId='launch-1', isError=True)
        self.child('subagent_stop', reason='quit')
        result = self.launch('launch-2')
        self.assertEqual('deny', result['decision'], result)
        self.assertIn('EFFECT_UNRESOLVED', result['reason'])

    def test_closed_launch_and_restarted_old_child_cannot_reacquire_writer_rights(self):
        self.prepare()
        self.assertEqual('allow', self.launch()['decision'])
        self.start_child()
        self.case.hook('post_tool', toolName='subagent', toolCallId='launch-1', isError=True)
        self.child('subagent_stop', reason='quit')
        self.assertEqual('deny', self.launch()['decision'])
        self.start_child()
        self.assertEqual('deny', self.write()['decision'])

    def inspect_launch(self, *, expected=0, **changes):
        evidence = {'host': 'pi', 'session_id': 'primary-fixture', 'tool_call_id': 'launch-1',
                    'resolution': 'observed-stopped', 'observations': 'Checked plugin run state and partial files; no live child remains.', **changes}
        self.case.write('inspection.json', json.dumps(evidence))
        return self.case.run_cli('runtime', 'settle-launch', '--host', 'pi', '--session', 'primary-fixture',
                                 '--call', 'launch-1', '--evidence', 'inspection.json',
                                 '--resolution', 'observed-stopped', '--reason', 'explicit inspection', expected=expected)

    def test_unobserved_child_launch_has_an_explicit_audited_recovery_exit(self):
        self.prepare()
        self.assertEqual('allow', self.launch()['decision'])
        self.case.hook('post_tool', toolName='subagent', toolCallId='launch-1', isError=True)
        self.assertEqual('deny', self.launch('launch-2')['decision'])
        inspected = self.inspect_launch()
        self.assertEqual('agent_declaration', inspected['resolution']['source'])
        wrong = self.inspect_launch(expected=2, tool_call_id='different-call')
        self.assertIn('IDENTITY_MISMATCH', wrong['error'])
        self.assertEqual('already_inspected', self.inspect_launch()['status'])
        self.assertNotIn('native_implementation', self.case.work()['sdd'])
        self.assertEqual('allow', self.launch('launch-2')['decision'])

    def test_inspection_cannot_claim_a_known_active_child_stopped(self):
        self.prepare()
        self.assertEqual('allow', self.launch()['decision'])
        self.start_child()
        self.case.hook('post_tool', toolName='subagent', toolCallId='launch-1', isError=True)
        rejected = self.inspect_launch(expected=2)
        self.assertIn('CHILD_ACTIVE', rejected['error'])
        self.assertEqual('deny', self.launch('launch-2')['decision'])

    def test_same_native_ids_on_another_host_do_not_transfer_preparation(self):
        self.prepare()
        self.case.run_cli('host-event', '--host', 'codex', raw={
            'event': 'session_start', 'session_id': 'primary-fixture'})
        self.case.run_cli('host-event', '--host', 'codex', raw={
            'event': 'post_tool', 'session_id': 'primary-fixture', 'toolName': 'read',
            'input': {'path': self.source}, 'content': [{'type': 'text', 'text': self.instructions}]})
        self.assertEqual('deny', self.launch()['decision'])
        self.read_step()
        self.assertEqual('allow', self.launch()['decision'])

    def test_native_fallback_without_subagent_capability_remains_available(self):
        self.prepare()
        result = self.case.hook('pre_tool', toolName='write', host_tools=['read', 'write'],
                                input={'path': 'src/auth.py', 'content': 'fallback'})
        self.assertEqual('allow', result['decision'], result)
        self.assertEqual('fallback', self.case.work()['sdd']['native_implementation']['mode'])

    def test_pending_dispatch_fences_an_earlier_direct_fallback_writer(self):
        self.prepare()
        first = self.case.hook('pre_tool', toolName='write', host_tools=['read', 'write'],
                               input={'path': 'src/auth.py', 'content': 'fallback'})
        self.assertEqual('allow', first['decision'])
        self.assertEqual('allow', self.launch()['decision'])
        result = self.case.hook('pre_tool', toolName='write', host_tools=['read', 'write'],
                                input={'path': 'src/auth.py', 'content': 'parallel fallback'})
        self.assertEqual('deny', result['decision'], result)

    def test_old_route_or_intent_binding_is_never_reused(self):
        self.prepare()
        self.assertEqual('allow', self.launch()['decision'])
        self.start_child()
        self.assertEqual('allow', self.write()['decision'])
        spec = self.case.repo / self.case.spec
        spec.write_text(spec.read_text().replace('用户配置文件登录。', '用户配置文件登录，并修改已批准的意图。'))
        self.assertEqual('deny', self.write()['decision'])

    def test_unobserved_parent_and_partial_step_read_cannot_launch(self):
        self.prepare(read=False)
        self.case.hook('post_tool', toolName='read', input={'path': self.source},
                       content=[{'type': 'text', 'text': self.instructions[:30]}])
        self.assertEqual('deny', self.launch()['decision'])
        self.read_step()
        parent = cao.load_session(self.case.repo, 'primary-fixture', host='pi')
        cao.end_session(self.case.repo, parent['host_session_id'], 'pi', reason='quit')
        self.assertEqual('deny', self.launch()['decision'])

    def test_forked_or_background_dispatch_is_not_a_context_free_handoff(self):
        self.prepare()
        for changes in ({'context': 'fork'}, {'async': True}, {'worktree': True},
                        {'workflow': 'parallel'}, {'agent': 'oracle'}):
            with self.subTest(changes=changes):
                self.assertEqual('deny', self.launch(**changes)['decision'])
