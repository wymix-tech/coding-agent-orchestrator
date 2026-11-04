"""Plugin contracts are explicit, schema-specific, and never session authority."""
import contextlib
import io
import json
import unittest
from argparse import Namespace
from copy import deepcopy
from unittest.mock import patch
from tests import test_review_context_packages as context_packages
from scripts.delegation_adapters import command, normalize, validate, REGISTRY
from scripts.review_packages import launch_guard
from scripts.state_store import atomic_json


class DelegationAdapters(unittest.TestCase):
    def setUp(self):
        self.fixture = context_packages.ContextPackages('runTest')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.repo, self.work = self.fixture.repo, self.fixture.work
        run, output, _ = self.fixture.package('blind-hunter')
        run.update(status='running')
        run.pop('execution_binding')
        self.work['sdd']['native_reviews']['_contract'] = {'layers': ['blind-hunter']}
        self.prompt = (self.repo / output['prompt_file']).read_text()

    def call(self, action, **kw):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), patch('scripts.cao_work_store.resolve_work', return_value=self.work):
            command(Namespace(repo=str(self.repo), delegation_action=action, work=None, **kw))
        return json.loads(out.getvalue())

    def test_transport_launch_rejects_required_input_missing_from_authorization(self):
        run = self.work['sdd']['native_reviews']['blind-hunter']
        self.fixture.rewrite_policy(run, lambda value: value['allowed'].remove(value['diff']))
        with self.assertRaisesRegex(ValueError, 'CONTEXT_PREFLIGHT.*changes.diff.*authorized'):
            self.call('launch', plugin='fixture-batch', agent='reviewer')
        self.assertNotIn('execution_binding', run)

    def test_registration_input_options_are_required_and_mutually_exclusive(self):
        from scripts.cao_cli import build_parser
        parser = build_parser()
        contract = '{"version":1}'
        args = parser.parse_args(['delegation', 'register', '--manifest-json', contract])
        self.assertEqual(contract, args.manifest_json)
        self.assertIsNone(args.manifest)
        for extra in ([], ['--manifest', 'adapter.json', '--manifest-json', contract]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                parser.parse_args(['delegation', 'register', *extra])
            self.assertEqual(2, error.exception.code)
        self.assertEqual('schema', parser.parse_args(['delegation', 'schema']).delegation_action)
        validated = parser.parse_args(['delegation', 'validate', '--manifest-json', contract])
        self.assertEqual(contract, validated.manifest_json)

    def test_public_schema_and_validate_are_read_only_and_actionable(self):
        before = (self.repo / REGISTRY).read_bytes()
        schema = self.call('schema')
        self.assertIn('max_calls_per_turn', schema['optional_fields'])
        self.assertIn('task_mode', schema['required_fields'])
        row = {'version': 1, 'plugin': 'schema-fixture', 'tool': 'subagent',
               'match': {'agent': 'reviewer'}, 'task_mode': 'single',
               'prompt_field': 'task', 'agent_field': 'agent',
               'blocking_path': 'async', 'blocking_value': False}
        result = self.call('validate', manifest_json=json.dumps(row))
        self.assertTrue(result['ok'])
        self.assertEqual(32, result['effective']['max_calls_per_turn'])
        self.assertEqual('cao_safety_default', result['effective']['limit_source'])
        self.assertEqual(before, (self.repo / REGISTRY).read_bytes())

    def test_inline_registration_requires_no_manifest_file(self):
        atomic_json(self.repo / REGISTRY, [])
        row = {'version': 1, 'plugin': 'single-inline', 'tool': 'subagent',
               'match': {'agent': 'reviewer'}, 'task_mode': 'single',
               'prompt_field': 'task', 'agent_field': 'agent',
               'blocking_path': 'async', 'blocking_value': False}
        output = self.call('register', manifest_json=json.dumps(row))
        self.assertEqual(row, output['adapter'])
        launch = self.call('launch', plugin=row['plugin'], agent='reviewer')
        self.assertEqual(self.prompt, launch['input']['task'])
        self.assertFalse((self.repo / 'manifest.json').exists())
        before = (self.repo / REGISTRY).read_bytes()
        with self.assertRaises(ValueError):
            self.call('register', manifest_json='{"version": 2}')
        self.assertEqual(before, (self.repo / REGISTRY).read_bytes())

    def test_two_explicit_plugins_roundtrip_launch_guard_and_result_mapping(self):
        rows = [
            {'version': 1, 'plugin': 'fixture-a', 'tool': 'subagent', 'match': {'workflow': 'parallel'},
             'tasks_path': 'args.tasks', 'prompt_field': 'task', 'agent_field': 'agent',
             'blocking_path': 'async', 'blocking_value': False},
            {'version': 1, 'plugin': 'fixture-b', 'tool': 'delegate_jobs', 'match': {'operation': 'dispatch'},
             'tasks_path': 'jobs', 'prompt_field': 'message.text', 'agent_field': 'worker.name',
             'blocking_path': 'execution.mode', 'blocking_value': 'wait',
             'result_fields': {'run_id': 'job.handle', 'session_id': 'observer.session'}},
        ]
        for row in rows:
            (self.repo / 'manifest.json').write_text(json.dumps(row))
            self.call('register', manifest='manifest.json')
        for row in rows:
            output = self.call('launch', plugin=row['plugin'], agent='reviewer')
            event = {'toolName': output['tool'], 'input': output['input']}
            self.assertIsNone(launch_guard(self.repo, self.work, event))
            self.assertEqual([{'task': self.prompt}], normalize(self.repo, output['tool'], output['input']))
            from scripts.delegation_adapters import put
            put(output['input'], row['blocking_path'], True)
            self.assertIn('SYNCHRONOUS_REQUIRED', launch_guard(self.repo, self.work, event))
        (self.repo / 'result.json').write_text(json.dumps({'job': {'handle': 'plugin-run'}, 'observer': {'session': 'observed-session'}}))
        decoded = self.call('decode', plugin='fixture-b', result='result.json')
        self.assertEqual({'run_id': 'plugin-run', 'session_id': 'observed-session'}, decoded['identities'])
        self.assertNotIn('execution_binding', self.work['sdd']['native_reviews']['blind-hunter'])

    def test_no_implicit_pi_transport_or_nonreview_plugin_interference(self):
        (self.repo / REGISTRY).unlink()
        raw = {'toolName': 'subagent', 'input': {'tasks': [{'task': self.prompt}], 'async': False}}
        self.assertIn('ADAPTER_REQUIRED', launch_guard(self.repo, self.work, raw))
        raw['input'] = {'action': 'status', 'id': 'run'}
        self.assertIsNone(launch_guard(self.repo, self.work, raw))
        self.assertIsNone(launch_guard(self.repo, self.work, {'toolName': 'write', 'input': {'content': self.prompt}}))

    def test_single_request_plugin_does_not_require_batch_or_workflow(self):
        atomic_json(self.repo / REGISTRY, [])
        row = {'version': 1, 'plugin': 'single-fixture', 'tool': 'subagent',
               'match': {'agent': 'reviewer'}, 'task_mode': 'single',
               'prompt_field': 'task', 'agent_field': 'agent',
               'blocking_path': 'async', 'blocking_value': False}
        (self.repo / 'manifest.json').write_text(json.dumps(row))
        self.call('register', manifest='manifest.json')
        launch = self.call('launch', plugin='single-fixture', agent='reviewer')
        self.assertEqual(self.prompt, launch['requests'][0]['task'])
        self.assertNotIn('workflow', launch['input'])
        self.assertNotIn('tasks', launch['input'])
        self.assertIsNone(launch_guard(self.repo, self.work, {'toolName': 'subagent', 'input': launch['input']}))

    def test_single_call_schedule_respects_per_turn_limit_and_guard(self):
        atomic_json(self.repo / REGISTRY, [])
        row = {'version': 1, 'plugin': 'single-scheduled', 'tool': 'subagent',
               'match': {'agent': 'reviewer'}, 'task_mode': 'single',
               'prompt_field': 'task', 'agent_field': 'agent',
               'blocking_path': 'async', 'blocking_value': False,
               'max_calls_per_turn': 1}
        self.call('register', manifest_json=json.dumps(row))
        launch = self.call('launch', plugin=row['plugin'], agent='reviewer')
        self.assertEqual('serial', launch['schedule']['mode'])
        self.assertEqual(1, launch['schedule']['max_calls_per_turn'])
        self.assertEqual('cao_configured_adapter', launch['schedule']['limit_source'])
        self.assertEqual(len(launch['requests']), launch['schedule']['request_count'])
        session = {'id': 'coordinator', 'review_launch_calls': 0}
        event = {'toolName': 'subagent', 'input': launch['requests'][0]}
        with patch('scripts.cao_sessions.save_session'):
            self.assertIsNone(launch_guard(self.repo, self.work, event, session=session))
            self.assertEqual(1, session['review_launch_calls'])
            self.assertIn('CALL_LIMIT', launch_guard(self.repo, self.work, event, session=session))

    def test_call_limit_is_validated_and_absent_limit_remains_optional(self):
        row = {'version': 1, 'plugin': 'limit-check', 'tool': 'subagent',
               'match': {'agent': 'reviewer'}, 'task_mode': 'single',
               'prompt_field': 'task', 'agent_field': 'agent',
               'blocking_path': 'async', 'blocking_value': False}
        self.assertNotIn('max_calls_per_turn', validate(row))
        for value in (0, -1, 33, True, '2'):
            with self.assertRaises(ValueError):
                validate({**row, 'max_calls_per_turn': value})

    def event(self, prompt=None):
        return {'toolName': 'subagent', 'input': {'tasks': [{'task': prompt or self.prompt}], 'async': False}}

    def new_ticket(self, layer='blind-hunter', run_id='review-2'):
        from scripts.review_packages import render
        run, _, _ = self.fixture.package(layer)
        run.update(id=run_id, status='running')
        run.pop('execution_binding')
        with patch('scripts.review_changes.unified_diff', return_value='frozen diff'):
            output = render(self.repo, self.work, run, self.fixture.instructions, self.fixture.manifest)
        return (self.repo / output['prompt_file']).read_text()

    def test_default_budget_allows_new_layers_and_restarted_tickets(self):
        launch = self.call('launch', plugin='fixture-batch', agent='reviewer')
        self.assertEqual(32, launch['schedule']['max_calls_per_turn'])
        self.assertEqual('cao_safety_default', launch['schedule']['limit_source'])
        session = {'id': 'coordinator'}
        with patch('scripts.cao_sessions.save_session'):
            self.assertIsNone(launch_guard(self.repo, self.work, self.event(), session=session))
            for layer in ('verification-gap', 'blind-hunter'):
                self.assertIsNone(launch_guard(self.repo, self.work, self.event(self.new_ticket(layer)), session=session))
        self.assertEqual(3, session['review_launch_calls'])
        self.assertNotIn('execution_binding', self.work['sdd']['native_reviews']['blind-hunter'])

    def test_duplicate_ticket_survives_prompt_reset_and_adapter_change(self):
        session = {'id': 'coordinator'}
        with patch('scripts.cao_sessions.save_session'):
            self.assertIsNone(launch_guard(self.repo, self.work, self.event(), session=session))
            session['review_launch_calls'] = 0
            rows = json.loads((self.repo / REGISTRY).read_text())
            rows[0]['plugin'] = 'replacement'
            atomic_json(self.repo / REGISTRY, rows)
            before = deepcopy(session)
            self.assertIn('DUPLICATE', launch_guard(self.repo, self.work, self.event(), session=session) or '')
            self.assertEqual(before, session)

    def test_duplicate_tickets_in_batch_do_not_spend_budget(self):
        session = {'id': 'coordinator'}
        event = self.event()
        event['input']['tasks'] *= 2
        with patch('scripts.cao_sessions.save_session'):
            self.assertIn('DUPLICATE', launch_guard(self.repo, self.work, event, session=session) or '')
        self.assertEqual({'id': 'coordinator'}, session)

    def test_explicit_budget_still_applies_to_restarted_ticket(self):
        rows = json.loads((self.repo / REGISTRY).read_text())
        rows[0]['max_calls_per_turn'] = 1
        atomic_json(self.repo / REGISTRY, rows)
        session = {'id': 'coordinator'}
        with patch('scripts.cao_sessions.save_session'):
            self.assertIsNone(launch_guard(self.repo, self.work, self.event(), session=session))
            before = deepcopy(session)
            error = launch_guard(self.repo, self.work, self.event(self.new_ticket()), session=session)
            self.assertIn('CALL_LIMIT', error)
            self.assertIn('CAO configured adapter', error)
            self.assertEqual(before, session)

    def test_stale_frozen_prompt_cannot_spend_budget(self):
        session = {'id': 'coordinator'}
        run = self.work['sdd']['native_reviews']['blind-hunter']
        for field in ('id', 'input_sha256', 'layer'):
            old = run[field]
            run[field] = 'changed'
            with patch('scripts.cao_sessions.save_session'):
                self.assertIn('TASK_MISMATCH', launch_guard(self.repo, self.work, self.event(), session=session) or '')
            self.assertEqual({'id': 'coordinator'}, session)
            run[field] = old

    def test_duplicate_identity_ignores_extra_legacy_ticket_metadata(self):
        run = self.work['sdd']['native_reviews']['blind-hunter']
        run.pop('context_package')
        ticket = {'run_id': run['id'], 'layer': run['layer'], 'input_sha256': run['input_sha256']}
        session = {'id': 'coordinator'}
        with patch('scripts.cao_sessions.save_session'):
            self.assertIsNone(launch_guard(self.repo, self.work, self.event('CAO_REVIEW_TICKET ' + json.dumps(ticket)), session=session))
            before = deepcopy(session)
            ticket['metadata'] = 'changed'
            error = launch_guard(self.repo, self.work, self.event('CAO_REVIEW_TICKET ' + json.dumps(ticket)), session=session)
            self.assertIn('DUPLICATE', error or '')
            self.assertEqual(before, session)

    def test_dry_run_checks_launch_without_reserving_budget(self):
        import inspect
        self.assertIn('reserve', inspect.signature(launch_guard).parameters)
        session = {'id': 'coordinator'}
        with patch('scripts.cao_sessions.save_session') as save:
            self.assertIsNone(launch_guard(self.repo, self.work, self.event(), session=session, reserve=False))
            self.assertEqual({'id': 'coordinator'}, session)
            save.assert_not_called()
            self.assertIsNone(launch_guard(self.repo, self.work, self.event(), session=session))
            before = deepcopy(session)
            self.assertIn('DUPLICATE', launch_guard(self.repo, self.work, self.event(), session=session, reserve=False))
            self.assertEqual(before, session)
        session = {'id': 'coordinator', 'review_launch_calls': 32}
        self.assertIn('CALL_LIMIT', launch_guard(self.repo, self.work, self.event(), session=session, reserve=False))

    def test_bound_ticket_cannot_relaunch_in_new_coordinator(self):
        run = self.work['sdd']['native_reviews']['blind-hunter']
        run['execution_binding'] = {'session_id': 'existing-reviewer'}
        session = {'id': 'new-coordinator'}
        with patch('scripts.cao_sessions.save_session') as save:
            self.assertIn('DUPLICATE', launch_guard(self.repo, self.work, self.event(), session=session) or '')
        self.assertEqual({'id': 'new-coordinator'}, session)
        save.assert_not_called()

    def test_mixed_review_and_unmarked_batch_is_rejected(self):
        event = self.event()
        event['input']['tasks'].append({'task': 'unmarked task'})
        session = {'id': 'coordinator'}
        with patch('scripts.cao_sessions.save_session') as save:
            self.assertIn('TASK_MISMATCH', launch_guard(self.repo, self.work, event, session=session) or '')
        self.assertEqual({'id': 'coordinator'}, session)
        save.assert_not_called()

    def test_review_launch_request_identifies_custom_content_prompt(self):
        from scripts import review_packages
        self.assertTrue(hasattr(review_packages, 'review_launch_request'))
        row = {'version': 1, 'plugin': 'content-fixture', 'tool': 'delegate_content',
               'match': {'agent': 'reviewer'}, 'task_mode': 'single',
               'prompt_field': 'content', 'agent_field': 'agent',
               'blocking_path': 'async', 'blocking_value': False}
        atomic_json(self.repo / REGISTRY, [row])
        event = {'toolName': 'delegate_content', 'input': {'agent': 'reviewer', 'async': False, 'content': self.prompt}}
        self.assertIsNone(launch_guard(self.repo, self.work, event))
        self.assertTrue(review_packages.review_launch_request(self.repo, event))
        event['input']['content'] = 'ordinary content'
        self.assertFalse(review_packages.review_launch_request(self.repo, event))

    def test_nonrunning_run_cannot_spend_budget(self):
        session = {'id': 'coordinator'}
        run = self.work['sdd']['native_reviews']['blind-hunter']
        for status in ('classified', 'passed', 'failed'):
            run['status'] = status
            with patch('scripts.cao_sessions.save_session') as save:
                self.assertIn('NATIVE_REVIEW_STALE', launch_guard(self.repo, self.work, self.event(), session=session) or '')
                self.assertEqual({'id': 'coordinator'}, session)
                save.assert_not_called()

    def test_prior_coordinator_reservation_prevents_unbound_ticket_replay(self):
        session = {'id': 'new-coordinator'}
        old = {'id': 'old-coordinator', 'review_launch_reservations': [{
            'work_id': self.work['id'], 'layer': 'blind-hunter', 'run_id': 'review-1', 'input_sha256': 'sha'}]}
        with patch('scripts.cao_sessions.list_sessions', return_value=[old]), patch('scripts.cao_sessions.save_session') as save:
            self.assertIn('DUPLICATE', launch_guard(self.repo, self.work, self.event(), session=session) or '')
            self.assertEqual({'id': 'new-coordinator'}, session)
            save.assert_not_called()

    def test_real_review_inputs_drift_is_rejected_before_quota(self):
        from tests.test_review_launch_host_policy import ReviewLaunchHostPolicy
        case = ReviewLaunchHostPolicy('runTest')
        case.setUp()
        self.addCleanup(case.doCleanups)
        from scripts.native_obligations import review_inputs
        from scripts.cao_snapshot import code_snapshot
        run, work, repo = case.run, case.work, case.case.repo
        session = {'id': 'coordinator', 'review_launch_calls': 32}
        event = {'toolName': 'review_plugin', 'input': {'agent': 'reviewer', 'async': False, 'content': case.prompt}}
        product = repo / 'product.py'
        old = product.read_text()
        product.write_text(old + '\n# changed after ticket creation\n')
        with patch('scripts.cao_sessions.save_session') as save:
            error = launch_guard(repo, work, event, session=session)
            self.assertIn('NATIVE_REVIEW_STALE', error or '')
            self.assertIn('code_snapshot', error or '')
            self.assertEqual({'id': 'coordinator', 'review_launch_calls': 32}, session)
            save.assert_not_called()
        product.write_text(old)
        # Native intent and instruction hashes are also part of review_inputs.
        current = review_inputs(repo, work, code_snapshot)
        for field in ('intent_sha256', 'instructions'):
            prior = run['inputs'][field]
            run['inputs'][field] = 'old input'
            with patch('scripts.cao_sessions.save_session') as save:
                error = launch_guard(repo, work, event, session=session)
                self.assertIn('NATIVE_REVIEW_STALE', error or '')
                self.assertIn(field, error or '')
                save.assert_not_called()
            run['inputs'][field] = prior
        self.assertEqual(current, run['inputs'])

    def test_default_safety_cap_rejects_without_mutation(self):
        session = {'id': 'coordinator', 'review_launch_calls': 32}
        before = deepcopy(session)
        with patch('scripts.cao_sessions.save_session') as save:
            error = launch_guard(self.repo, self.work, self.event(), session=session)
        self.assertIn('CALL_LIMIT', error)
        self.assertIn('CAO safety default', error)
        self.assertIn('limit_source=cao_safety_default', error)
        self.assertEqual(before, session)
        save.assert_not_called()

    def test_preparing_requests_never_reserves_or_binds_tickets(self):
        run = self.work['sdd']['native_reviews']['blind-hunter']
        before = deepcopy(run)
        with patch('scripts.cao_sessions.save_session') as save:
            self.call('launch', plugin='fixture-batch', agent='reviewer')
            self.call('launch', plugin='fixture-batch', agent='reviewer')
        self.assertEqual(before, run)
        save.assert_not_called()

    def test_invalid_batch_does_not_reserve_earlier_valid_ticket(self):
        event = self.event()
        event['input']['tasks'].append({'task': self.prompt + ' changed'})
        session = {'id': 'coordinator'}
        with patch('scripts.cao_sessions.save_session') as save:
            self.assertIn('PROMPT_PACKAGE_REQUIRED', launch_guard(self.repo, self.work, event, session=session))
        self.assertEqual({'id': 'coordinator'}, session)
        save.assert_not_called()

    def test_ticket_text_in_search_or_parent_message_is_not_delegation(self):
        for tool, payload in [('grep', {'pattern': 'CAO_REVIEW_TICKET'}),
                              ('contact_supervisor', {'message': self.prompt, 'reason': 'progress_update'})]:
            self.assertIsNone(launch_guard(self.repo, self.work, {'toolName': tool, 'input': payload}))

    def test_forbidden_task_field_is_rejected_even_when_null(self):
        raw = {'toolName': 'subagent', 'input': {'tasks': [{'task': self.prompt, 'async': None}], 'async': False}}
        self.assertIn('ARGUMENT_INVALID', launch_guard(self.repo, self.work, raw))

    def test_ambiguous_and_invalid_contracts_rejected(self):
        rows = json.loads((self.repo / REGISTRY).read_text())
        rows.append({**deepcopy(rows[0]), 'plugin': 'other'})
        atomic_json(self.repo / REGISTRY, rows)
        with self.assertRaisesRegex(ValueError, 'AMBIGUOUS'):
            normalize(self.repo, 'subagent', {'tasks': [{'task': self.prompt}], 'async': False})
        for changes in ({'result_fields': []}, {'match': {'mode': []}}, {'blocking_value': 0}):
            with self.assertRaises(ValueError):
                validate({**rows[0], **changes})
