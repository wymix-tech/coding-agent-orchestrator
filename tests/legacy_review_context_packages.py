# Historical retired CAO review-controller contract; not part of unittest discovery.
"""Actual diff-only inputs, claim ordering and immutable native layer prompts."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts.review_packages import layer_prompt, render, guard, observe_reads, prompt_matches
from scripts.review_changes import capture_baseline, unified_diff, freeze


NATIVE = '''# Step 4
## RULES
- Language: Chinese.
## INSTRUCTIONS
### Review
#### Blind (`blind-hunter`)
Launch a context-free subagent with this prompt:

Review only `{diff_file}`.
#### Edge (`edge-case-hunter`)
Launch a context-free subagent with this prompt:

Read `{diff_file}`. Trace product code before claims_file: {claims_file}
#### Gap (`verification-gap`)
Launch a context-free subagent with this prompt:

Review `{diff_file}` and relevant tests.
### Classify
Coordinator only.
'''


class ContextPackages(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        from scripts.state_store import atomic_json
        atomic_json(self.repo / '.orchestrator/delegation-adapters.json', [{
            'version': 1, 'plugin': 'fixture-batch', 'tool': 'subagent', 'match': {'workflow': None},
            'tasks_path': 'tasks', 'prompt_field': 'task', 'agent_field': 'agent',
            'blocking_path': 'async', 'blocking_value': False, 'forbidden_task_fields': ['async', 'worktree']}])
        (self.repo / 'src').mkdir()
        (self.repo / 'src/app.py').write_text('answer = 42\n')
        source = self.repo / '_bmad/step-04-review.md'
        source.parent.mkdir()
        source.write_text(NATIVE)
        self.instructions = '_bmad/step-04-review.md'
        (self.repo / '_bmad-output').mkdir()
        (self.repo / '_bmad-output/spec.md').write_text('SECRET CLAIMS')
        self.work = {'id': 'work-1', 'sdd': {'route_decision': {'primary_artifact': '_bmad-output/spec.md'}, 'native_reviews': {}}}
        self.manifest = {'files': [{'path': 'src/app.py'}], 'changes': [{'status': 'A', 'path': 'src/app.py'}], 'baseline': {'kind': 'work_start'}}

    def package(self, layer):
        run = {'id': 'review-1', 'layer': layer, 'input_sha256': 'sha', 'execution_binding': {'session_id': 'child'}}
        self.work['sdd']['native_reviews'][layer] = run
        with patch('scripts.review_changes.unified_diff', return_value='--- /dev/null\n+++ b/src/app.py\n+answer = 42\n'):
            output = render(self.repo, self.work, run, self.instructions, self.manifest)
        return run, output, {'id': 'child', 'review_ticket': {'layer': layer}}

    def rewrite_policy(self, run, update):
        import json
        path = self.repo / run['context_package']['path']
        value = json.loads(path.read_text())
        update(value)
        path.write_text(json.dumps(value))
        run['context_package']['sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()

    def test_native_prompt_without_placeholder_receives_complete_layer_input_contract(self):
        source = self.repo / self.instructions
        source.write_text(NATIVE.replace('Review only `{diff_file}`.', 'Inspect the current working tree.'))
        run, output, session = self.package('blind-hunter')
        prompt = (self.repo / output['prompt_file']).read_text()
        self.assertIn(output['diff_file'], prompt)
        self.assertIn('Required content reads', prompt)
        self.assertIn('working tree', prompt)
        self.assertIn('frozen diff', prompt)
        self.assertNotIn('src/app.py', prompt)
        self.assertNotIn('_bmad-output/spec.md', prompt)
        self.assertIsNone(guard(self.repo, self.work, session, self.event(output['diff_file'])))

    def test_gap_appendix_lists_frozen_products_and_allowed_search_roots(self):
        _, output, _ = self.package('verification-gap')
        prompt = (self.repo / output['prompt_file']).read_text()
        self.assertIn('src/app.py', prompt)
        self.assertIn('Allowed search roots', prompt)
        self.assertIn('`src`', prompt)
        self.assertNotIn('_bmad-output/spec.md', prompt)

    def test_launch_preflight_rejects_unreachable_required_input(self):
        from scripts.review_packages import launch_payload, launch_guard
        run, output, _ = self.package('blind-hunter')
        run['status'] = 'running'
        run.pop('execution_binding')
        self.work['sdd']['native_reviews']['_contract'] = {'layers': ['blind-hunter']}
        self.rewrite_policy(run, lambda value: value['allowed'].remove(output['diff_file']))
        with self.assertRaisesRegex(ValueError, 'CONTEXT_PREFLIGHT.*changes.diff.*authorized'):
            launch_payload(self.repo, self.work)
        raw = {'toolName': 'subagent', 'input': {'tasks': [{'task': (self.repo / output['prompt_file']).read_text()}], 'async': False}}
        self.assertIn('CONTEXT_PREFLIGHT', launch_guard(self.repo, self.work, raw))

    def test_launch_preflight_rejects_inconsistent_prompt_hash_and_impossible_phase(self):
        from scripts.review_packages import launch_payload
        for update, expected in ((lambda value: value.update(prompt_sha256='wrong'), 'prompt_sha256'),
                                 (lambda value: value['required_phases'].append('claims_content_observed'), 'claims_content_observed')):
            run, _, _ = self.package('blind-hunter')
            run['status'] = 'running'
            run.pop('execution_binding')
            self.work['sdd']['native_reviews']['_contract'] = {'layers': ['blind-hunter']}
            self.rewrite_policy(run, update)
            with self.assertRaisesRegex(ValueError, 'CONTEXT_PREFLIGHT.*' + expected):
                launch_payload(self.repo, self.work)

    def test_launch_preflight_rejects_missing_products_and_unknown_required_phases(self):
        from scripts.review_packages import launch_payload
        run, _, _ = self.package('verification-gap')
        run['status'] = 'running'
        run.pop('execution_binding')
        self.work['sdd']['native_reviews']['_contract'] = {'layers': ['verification-gap']}
        (self.repo / 'src/app.py').unlink()
        with self.assertRaisesRegex(ValueError, 'CONTEXT_PREFLIGHT.*src/app.py.*missing'):
            launch_payload(self.repo, self.work)
        (self.repo / 'src/app.py').write_text('answer = 42\n')
        self.rewrite_policy(run, lambda value: value['required_phases'].append('unsupported_phase'))
        with self.assertRaisesRegex(ValueError, 'CONTEXT_PREFLIGHT.*unsupported_phase'):
            launch_payload(self.repo, self.work)

    def test_launch_preflight_retains_legacy_package_without_required_read_fields(self):
        from scripts.review_packages import launch_payload
        run, output, _ = self.package('blind-hunter')
        run['status'] = 'running'
        run.pop('execution_binding')
        self.work['sdd']['native_reviews']['_contract'] = {'layers': ['blind-hunter']}
        prompt_path = self.repo / output['prompt_file']
        original = prompt_path.read_text().split('## CAO frozen input contract')[0].rstrip() + '\n'
        prompt_path.write_text(original)
        sha = hashlib.sha256(prompt_path.read_bytes()).hexdigest()
        def legacy(value):
            value['version'] = 1
            value.pop('required_reads')
            value.pop('required_phases')
            value['prompt_sha256'] = sha
            value['files'][value['prompt']] = sha
        self.rewrite_policy(run, legacy)
        self.assertEqual(original, launch_payload(self.repo, self.work)['tasks'][0]['task'])
        self.assertEqual(original, prompt_path.read_text())

    def test_launch_preflight_names_changed_input(self):
        from scripts.review_packages import preflight
        run, output, _ = self.package('blind-hunter')
        (self.repo / output['diff_file']).write_text('tampered')
        with self.assertRaisesRegex(ValueError, 'CONTEXT_PREFLIGHT.*CONTEXT_INPUT_CHANGED.*changes.diff'):
            preflight(self.repo, run)

    def test_launch_payload_contains_exact_frozen_prompts_in_one_batch(self):
        from scripts.review_packages import launch_payload, launch_guard
        layers = ['blind-hunter', 'edge-case-hunter', 'verification-gap']
        originals = []
        for layer in layers:
            run, output, _ = self.package(layer)
            run['status'] = 'running'
            run.pop('execution_binding')
            originals.append((self.repo / output['prompt_file']).read_text())
        self.work['sdd']['native_reviews']['_contract'] = {'layers': layers}
        payload = launch_payload(self.repo, self.work)
        payload['async'] = False
        self.assertEqual(originals, [task['task'] for task in payload['tasks']])
        self.assertIsNone(launch_guard(self.repo, self.work, {'toolName': 'subagent', 'input': payload}))

    def test_partial_launch_preserves_bound_layers(self):
        from scripts.review_packages import launch_payload
        layers = ['blind-hunter', 'edge-case-hunter', 'verification-gap']
        for layer in layers:
            run, _, _ = self.package(layer)
            run['status'] = 'running'
            if layer != 'blind-hunter':
                run.pop('execution_binding')
        self.work['sdd']['native_reviews']['_contract'] = {'layers': layers}
        self.assertEqual(2, len(launch_payload(self.repo, self.work)['tasks']))

    def test_workflow_requires_plugin_adapter_instead_of_assuming_pi_schema(self):
        from scripts.review_packages import launch_guard
        _, output, _ = self.package('blind-hunter')
        prompt = (self.repo / output['prompt_file']).read_text()
        for payload in [{'workflow': 'parallel', 'args': {'tasks': [{'task': prompt}]}},
                        {'workflow': 'custom-other-plugin', 'async': False, 'task': prompt}]:
            self.assertIn('PLUGIN_ADAPTER_REQUIRED', launch_guard(self.repo, self.work, {'toolName': 'subagent', 'input': payload}))

    def event(self, path, tool='read'):
        return {'toolName': tool, 'input': {'path': path}}

    def test_blind_prompt_and_guard_do_not_expose_spec_or_other_layers(self):
        run, output, session = self.package('blind-hunter')
        prompt = (self.repo / output['prompt_file']).read_text()
        self.assertNotIn('claims', prompt)
        self.assertNotIn('verification-gap', prompt)
        self.assertNotIn('Coordinator only', prompt)
        self.assertTrue(prompt_matches(self.repo, run, prompt))
        self.assertFalse(prompt_matches(self.repo, run, 'generic full review'))
        self.assertIsNone(guard(self.repo, self.work, session, self.event(output['diff_file'])))
        for path in ('_bmad-output/spec.md', 'src/app.py', self.instructions):
            self.assertIn('FORBIDDEN', guard(self.repo, self.work, session, self.event(path)))
        self.assertIn('UNSUPPORTED', guard(self.repo, self.work, session, {'toolName': 'bash', 'input': {'command': 'python inspect.py'}}))

    def test_edge_claims_open_only_after_observed_diff_and_product_reads(self):
        run, output, session = self.package('edge-case-hunter')
        claim = self.event('_bmad-output/spec.md')
        self.assertIn('FORBIDDEN', guard(self.repo, self.work, session, claim))
        with patch('scripts.cao_sessions.save_session'):
            observe_reads(self.repo, self.work, session, self.event(output['diff_file']))
            self.assertIsNone(guard(self.repo, self.work, session, claim))

    def test_edge_claims_open_after_diff_and_required_claim_input_is_tracked(self):
        run, output, session = self.package('edge-case-hunter')
        from scripts.review_packages import policy
        frozen = policy(self.repo, run)
        self.assertIn('_bmad-output/spec.md', frozen['required_reads'])
        with patch('scripts.cao_sessions.save_session'):
            observe_reads(self.repo, self.work, session, self.event(output['diff_file']))
            self.assertIsNone(guard(self.repo, self.work, session, self.event('_bmad-output/spec.md')))

    def test_scoped_product_search_is_allowed_but_repository_root_search_is_denied(self):
        run, output, session = self.package('verification-gap')
        from scripts.review_packages import policy
        self.assertIn('src', policy(self.repo, run)['product_search_roots'])
        with patch('scripts.cao_sessions.save_session'):
            observe_reads(self.repo, self.work, session, self.event(output['diff_file']))
            self.assertIsNone(guard(self.repo, self.work, session, self.event('src', 'grep')))
            self.assertIn('FORBIDDEN', guard(self.repo, self.work, session, self.event('.', 'grep')))

    def test_required_reads_block_collection_but_optional_denials_do_not(self):
        from scripts.review_packages import require_collected
        from scripts.review_observation import record_output, ticket
        run, output, session = self.package('edge-case-hunter')
        run['status'] = 'running'
        session['review_ticket'] = ticket(run, run['layer'])
        self.work['sdd']['native_reviews']['_contract'] = {'layers': ['edge-case-hunter']}
        with patch('scripts.cao_sessions.load_session', return_value=session), patch('scripts.cao_sessions.save_session'):
            observe_reads(self.repo, self.work, session, self.event(output['diff_file']))
            observe_reads(self.repo, self.work, session, self.event('src/app.py'))
            record_output(self.repo, self.work, run, session, {'event_id': 'before-claims'}, message='[]')
            with self.assertRaisesRegex(ValueError, 'REQUIRED_INPUT_MISSING'):
                require_collected(self.repo, self.work)
            observe_reads(self.repo, self.work, session, self.event('_bmad-output/spec.md'))
            record_output(self.repo, self.work, run, session, {'event_id': 'after-claims'}, message='[]')
            self.assertIsNone(require_collected(self.repo, self.work))

    def test_gap_review_requires_product_content_observation(self):
        from scripts.review_packages import require_collected
        from scripts.review_observation import record_output, ticket
        run, output, session = self.package('verification-gap')
        run['status'] = 'running'
        session['review_ticket'] = ticket(run, run['layer'])
        self.work['sdd']['native_reviews']['_contract'] = {'layers': ['verification-gap']}
        with patch('scripts.cao_sessions.load_session', return_value=session), patch('scripts.cao_sessions.save_session'):
            observe_reads(self.repo, self.work, session, self.event(output['diff_file']))
            record_output(self.repo, self.work, run, session, {'event_id': 'before-product'}, message='[]')
            with self.assertRaisesRegex(ValueError, 'product_content_observed'):
                require_collected(self.repo, self.work)
            observe_reads(self.repo, self.work, session, self.event('src', 'ls'))
            with self.assertRaisesRegex(ValueError, 'product_content_observed'):
                require_collected(self.repo, self.work)
            observe_reads(self.repo, self.work, session, self.event('src/app.py', 'read'))
            record_output(self.repo, self.work, run, session, {'event_id': 'after-product'}, message='[]')
            self.assertIsNone(require_collected(self.repo, self.work))

    def test_filename_only_search_does_not_observe_diff_or_unlock_claims(self):
        _, output, session = self.package('edge-case-hunter')
        events = [
            {'toolName': 'bash', 'input': {'command': program + ' ' + flag + ' answer ' + output['diff_file']}}
            for program in ('rg', 'grep') for flag in ('-l', '--files-with-matches')]
        events.extend({'toolName': 'grep', 'input': {'path': output['diff_file'], 'pattern': 'answer',
                                                   'output_mode': mode}}
                      for mode in ('files_with_matches', 'count'))
        with patch('scripts.cao_sessions.save_session'):
            for event in events:
                with self.subTest(event=event):
                    self.assertIsNone(guard(self.repo, self.work, session, event))
                    observe_reads(self.repo, self.work, session, event)
                    self.assertNotIn(output['diff_file'], session.get('review_read_paths', []))
                    self.assertNotIn('diff_content_observed', session.get('review_completed_phases', []))
                    self.assertIn('FORBIDDEN', guard(self.repo, self.work, session, self.event('_bmad-output/spec.md')))
            observe_reads(self.repo, self.work, session,
                          {'toolName': 'bash', 'input': {'command': 'rg -n answer ' + output['diff_file']}})
            self.assertIn('diff_content_observed', session['review_completed_phases'])
            self.assertIsNone(guard(self.repo, self.work, session, self.event('_bmad-output/spec.md')))

    def test_filename_only_product_search_does_not_complete_gap_content_phase(self):
        _, output, session = self.package('verification-gap')
        with patch('scripts.cao_sessions.save_session'):
            observe_reads(self.repo, self.work, session, self.event(output['diff_file']))
            for flag in ('-l', '--files-with-matches'):
                event = {'toolName': 'bash', 'input': {'command': 'rg ' + flag + ' answer src'}}
                self.assertIsNone(guard(self.repo, self.work, session, event))
                observe_reads(self.repo, self.work, session, event)
                self.assertNotIn('product_content_observed', session['review_completed_phases'])
            observe_reads(self.repo, self.work, session,
                          {'toolName': 'bash', 'input': {'command': 'rg -n answer src'}})
            self.assertIn('product_content_observed', session['review_completed_phases'])

    def test_wc_does_not_count_as_observed_required_content(self):
        from scripts.review_packages import require_collected
        run, output, session = self.package('blind-hunter')
        run['status'] = 'running'
        session.update(review_output_sha256='observed-final', review_completed_phases=['final_output_observed'])
        self.work['sdd']['native_reviews']['_contract'] = {'layers': ['blind-hunter']}
        with patch('scripts.cao_sessions.load_session', return_value=session), patch('scripts.cao_sessions.save_session'):
            observe_reads(self.repo, self.work, session,
                          {'toolName': 'bash', 'input': {'command': 'wc -l ' + output['diff_file']}})
            with self.assertRaisesRegex(ValueError, 'REQUIRED_INPUT_MISSING'):
                require_collected(self.repo, self.work)

    def test_diagnose_lists_exact_missing_inputs_and_phases(self):
        from scripts.review_observation import diagnose
        run, output, session = self.package('edge-case-hunter')
        with patch('scripts.cao_sessions.load_session', return_value=session):
            detail = diagnose(self.repo, self.work, run['layer'])
        self.assertIn('_bmad-output/spec.md', detail['missing_required_reads'])
        self.assertIn('claims_content_observed', detail['missing_required_phases'])
        self.assertFalse(detail['completion_ready'])
        self.assertIn('complete required reads', detail['next'].lower())

    def test_context_input_tampering_blocks_review(self):
        run, output, session = self.package('blind-hunter')
        (self.repo / output['diff_file']).write_text('different changes')
        with self.assertRaisesRegex(ValueError, 'CONTEXT_INPUT_CHANGED'):
            guard(self.repo, self.work, session, self.event(output['diff_file']))

    def test_no_vcs_diff_preserves_before_and_after_bytes(self):
        manifest = {'baseline': {'kind': 'work_start', 'reference': {'path': 'baseline.json'}},
                    'changes': [{'status': 'M', 'path': 'src/app.py', 'before': {'sha256': hashlib.sha256(b'answer = 1\n').hexdigest()}}]}
        (self.repo / 'old.bin').write_bytes(b'answer = 1\n')
        import json
        (self.repo / 'baseline.json').write_text(json.dumps({'bodies': {'src/app.py': 'old.bin'}}))
        diff = unified_diff(self.repo, self.work, manifest)
        self.assertIn('-answer = 1', diff)
        self.assertIn('+answer = 42', diff)
        (self.repo / 'old.bin').write_text('tampered')
        with self.assertRaisesRegex(ValueError, 'BASELINE_STALE'):
            unified_diff(self.repo, self.work, manifest)

    def test_launch_requires_exact_prompt_explicit_blocking_mode_and_valid_arguments(self):
        from scripts.review_packages import launch_guard
        run, output, session = self.package('blind-hunter')
        run.pop('execution_binding')  # A launch is for an unbound ticket.
        run['status'] = 'running'
        task = (self.repo / output['prompt_file']).read_text()
        raw = {'toolName': 'subagent', 'input': {'tasks': [{'task': task}], 'async': False}}
        self.assertIsNone(launch_guard(self.repo, self.work, raw))
        raw['input'].pop('async')
        self.assertIn('SYNCHRONOUS_REQUIRED', launch_guard(self.repo, self.work, raw))
        raw['input']['async'] = False
        raw['input']['tasks'][0]['worktree'] = True
        self.assertIn('ARGUMENT_INVALID', launch_guard(self.repo, self.work, raw))
        raw['input']['tasks'][0].pop('worktree')
        raw['input']['tasks'][0]['task'] += '\nRead SPEC and previous findings first.'
        self.assertIn('PACKAGE_REQUIRED', launch_guard(self.repo, self.work, raw))

    def test_shell_inspectors_cannot_execute_or_read_hidden_secondary_inputs(self):
        run, output, session = self.package('blind-hunter')
        for command in ("sed -n 'r _bmad-output/spec.md' " + output['diff_file'],
                        'rg --pre python pattern ' + output['diff_file'],
                        'find src -exec python inspect.py {} +'):
            reason = guard(self.repo, self.work, session, {'toolName': 'bash', 'input': {'command': command}})
            self.assertIn('UNSUPPORTED', reason)
        self.assertIsNone(guard(self.repo, self.work, session, {'toolName': 'bash', 'input': {'command': 'cat ' + output['diff_file']}}))

    def test_missing_newline_and_hash_only_legacy_baseline_are_explicit(self):
        import json
        (self.repo / 'src/app.py').write_text('answer = 42')
        (self.repo / 'baseline.json').write_text(json.dumps({'files': [{'path': 'src/app.py', 'sha256': 'old'}]}))
        manifest = {'baseline': {'kind': 'work_start', 'reference': {'path': 'baseline.json'}},
                    'changes': [{'status': 'M', 'path': 'src/app.py'}]}
        diff = unified_diff(self.repo, self.work, manifest)
        self.assertIn('baseline unavailable', diff)
        self.assertIn('No newline at end of file', diff)
        self.assertIn('+answer = 42', diff)
