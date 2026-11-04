"""Gate evidence and actual command capture regressions from the Pi session."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts.native_reports import read, validate_coverage
from scripts.native_execution import validate_command
from scripts.native_validation import literal


class EvidenceRoles(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        self.work = {'id': 'work-1', 'requirement': {'sha256': 'req'}, 'sdd': {'provider': 'bmad'}}
        self.path = self.repo / 'result.json'

    def coverage(self, gates, observed=False):
        with patch('scripts.lifecycle_contract.inputs', return_value={'code_snapshot': 'snapshot'}):
            parsed = read(self.repo, self.work, self.path)
        with patch('scripts.native_execution.receipt_matches', return_value=observed), patch('scripts.lifecycle_contract.inputs', return_value={'code_snapshot': 'snapshot'}):
            return validate_coverage(self.repo, self.work, [{'path': 'result.json', 'sha256': 'sha'}], [parsed], gates)

    def test_done_spec_is_not_test_or_acceptance_evidence(self):
        self.path = self.repo / 'spec.md'
        self.path.write_text("---\nstatus: 'done'\n---\n## Verification\n- mvn test expected success\n")
        with self.assertRaisesRegex(ValueError, 'CHECK_EVIDENCE_REQUIRED'):
            self.coverage(['verification', 'sdd_acceptance', 'security_verification'])

    def test_tests_do_not_automatically_satisfy_security(self):
        self.path = self.repo / 'maven.log'
        self.path.write_text('Tests run: 21, Failures: 0, Errors: 0\nBUILD SUCCESS\n')
        with self.assertRaisesRegex(ValueError, 'EXECUTION_SOURCE_REQUIRED'):
            self.coverage(['verification'])
        self.assertEqual(['verification'], self.coverage(['verification'], observed=True))
        with self.assertRaisesRegex(ValueError, 'GATE_EVIDENCE_REQUIRED'):
            self.coverage(['security_verification'], observed=True)

    def test_manual_native_checks_need_scope_and_per_gate_evidence(self):
        payload = {'evidence_type': 'acceptance_result', 'work_id': 'work-1', 'requirement_sha256': 'req', 'code_snapshot': 'snapshot',
                   'status': 'passed', 'checks': [{'id': 'auth-1', 'description': 'Unauthorized request is rejected',
                     'status': 'passed', 'evidence': [{'path': 'http.log', 'sha256': __import__('hashlib').sha256(b'HTTP 401').hexdigest()}], 'gates': ['sdd_acceptance', 'security_verification']}]}
        (self.repo / 'http.log').write_text('HTTP 401')
        self.path.write_text(json.dumps(payload))
        self.assertIn('security_verification', self.coverage(['sdd_acceptance', 'security_verification'], observed=True))
        payload['checks'][0].pop('evidence')
        self.path.write_text(json.dumps(payload))
        with self.assertRaisesRegex(ValueError, 'REFERENCE_REQUIRED'):
            self.coverage(['security_verification'])

    def test_actual_silent_execution_can_prove_verification(self):
        self.path = self.repo / 'compile.log'
        self.path.write_text('')
        row = read(self.repo, self.work, self.path, execution={'command': 'mvn compile', 'exit_code': 0})
        self.assertEqual(['execution_result'], row['evidence_types'])
        with patch('scripts.native_execution.receipt_matches', return_value=True), patch('scripts.lifecycle_contract.inputs', return_value={'code_snapshot': 'snapshot'}):
            self.assertEqual(['verification'], validate_coverage(self.repo, self.work, [{}], [row], ['verification']))

    def test_project_check_can_be_executed_without_workflow_command_match(self):
        with patch('scripts.cao_runtime.config', return_value={'verification': {'scripts': [{'command': 'mvn -B test'}]}}), patch('scripts.native_validation.commands', return_value=[]):
            validate_command(self.work, 'mvn -B test', self.repo)
            with self.assertRaisesRegex(ValueError, 'UNBOUND'):
                validate_command(self.work, 'cat old.log', self.repo)

    def test_native_declaration_is_literal_and_rejects_shell_reconstruction(self):
        self.assertTrue(literal('Run `mvn -B test`.', 'mvn -B test'))
        self.assertFalse(literal('mvn test && cat old.log', 'mvn test && cat old.log'))
        self.assertFalse(literal('mvn -B test', 'mvn test'))

    def test_declared_report_replay_or_inline_output_is_not_native_execution(self):
        from scripts.native_validation import execution_command
        for command in ('cat old.log', 'env cat old.log', 'echo passed', 'python -c "print(123)"', 'bash -lc "cat old.log"'):
            self.assertFalse(execution_command(command), command)
        self.assertTrue(execution_command('mvn -B test'))
        self.assertTrue(execution_command('bash .orchestrator/scripts/verification/native.sh'))


class ReferenceValidation(unittest.TestCase):
    def test_missing_tampered_and_unobserved_references(self):
        from scripts.native_reports import validate_references
        import hashlib
        with tempfile.TemporaryDirectory() as root:
            repo = Path(root)
            ref = {'path': 'test.log', 'sha256': hashlib.sha256(b'passed').hexdigest()}
            observation = {'check_records': [{'gates': ['integration_verification'], 'evidence': [ref]}]}
            with self.assertRaisesRegex(ValueError, 'REFERENCE_MISSING'):
                validate_references(repo, {}, observation)
            (repo / 'test.log').write_text('tampered')
            with self.assertRaisesRegex(ValueError, 'REFERENCE_CHANGED'):
                validate_references(repo, {}, observation)
            (repo / 'test.log').write_text('passed')
            with patch('scripts.native_execution.receipt_matches', return_value=False):
                with self.assertRaisesRegex(ValueError, 'REFERENCE_EXECUTION_REQUIRED'):
                    validate_references(repo, {}, observation)
            with patch('scripts.native_execution.receipt_matches', return_value=True):
                validate_references(repo, {}, observation)

class SessionStatistics(unittest.TestCase):
    def test_maven_class_rows_and_aggregate_count_once(self):
        with tempfile.TemporaryDirectory() as root:
            repo = Path(root)
            path = repo / 'maven.log'
            path.write_text('[INFO] Tests run: 12, Failures: 0, Errors: 0 - in FirstTest\n[INFO] Tests run: 22, Failures: 0, Errors: 0 - in SecondTest\n[INFO] Tests run: 34, Failures: 0, Errors: 0\nBUILD SUCCESS\n')
            result = read(repo, {'id': 'w', 'requirement': {'sha256': 'r'}, 'sdd': {'provider': 'bmad'}}, path)
            self.assertEqual(34, result['checks_observed'])

    def test_bound_spec_command_discovery_invalidates_on_source_change(self):
        import hashlib
        from scripts.native_validation import commands
        with tempfile.TemporaryDirectory() as root:
            repo = Path(root)
            path = repo / 'spec.md'
            path.write_text('Validate using `mvn test`. Never run `npm publish`.')
            work = {'requirement': {'sha256': 'req'}, 'sdd': {'spec_binding': {'requirement_sha256': 'req', 'spec': {'path': 'spec.md', 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}}}}
            self.assertEqual(['mvn test'], commands(repo, work))
            path.write_text('Changed `mvn test`.')
            self.assertEqual([], commands(repo, work))

class ReviewRegression(unittest.TestCase):
    def test_arbitrary_file_cannot_cover_acceptance_or_other_gates(self):
        from scripts.native_reports import validate_references
        import hashlib
        with tempfile.TemporaryDirectory() as root:
            repo = Path(root)
            (repo / 'old.log').write_text('unrelated')
            for gate in ['sdd_acceptance', 'targeted_verification', 'compatibility_verification', 'data_verification']:
                observation = {'check_records': [{'gates': [gate], 'evidence': [{'path': 'old.log', 'sha256': hashlib.sha256(b'unrelated').hexdigest()}]}]}
                with patch('scripts.native_execution.receipt_matches', return_value=False):
                    with self.assertRaisesRegex(ValueError, 'REFERENCE_EXECUTION_REQUIRED'):
                        validate_references(repo, {}, observation)
                with patch('scripts.native_execution.receipt_matches', return_value=True):
                    validate_references(repo, {}, observation)

    def test_acceptance_rows_do_not_imply_verification(self):
        with tempfile.TemporaryDirectory() as root:
            repo = Path(root)
            p = repo / 'acceptance.json'
            p.write_text(json.dumps({'status': 'passed', 'evidence_type': 'acceptance_result', 'checks': [{'id': 'one', 'description': 'one', 'status': 'passed', 'evidence': 'example', 'gates': ['sdd_acceptance']}]}))
            row = read(repo, {'id': 'w', 'requirement': {'sha256': 'r'}, 'sdd': {'provider': 'bmad'}}, p)
            self.assertEqual(['sdd_acceptance'], row['gate_coverage'])

    def test_each_acceptance_criterion_needs_a_mapped_check_even_when_evidence_is_shared(self):
        import hashlib
        from scripts.native_reports import validate_coverage
        criteria = [
            {'id': 'login-rejects-invalid', 'source': 'spec.md', 'kind': 'requirement', 'description': 'Reject invalid credentials'},
            {'id': 'login-rotates-session', 'source': 'spec.md', 'kind': 'requirement', 'description': 'Rotate session after login'},
        ]
        work = {'id': 'work-1', 'requirement': {'sha256': 'req'}, 'sdd': {'provider': 'bmad', 'acceptance': {'declaration': {'criteria': criteria}}}}
        with tempfile.TemporaryDirectory() as root:
            repo = Path(root)
            path = repo / 'result.json'
            (repo / 'shared.log').write_text('HTTP 401; session rotated')
            evidence = [{'path': 'shared.log', 'sha256': hashlib.sha256(b'HTTP 401; session rotated').hexdigest()}]
            path.write_text(json.dumps({'evidence_type': 'acceptance_result', 'work_id': 'work-1',
            'requirement_sha256': 'req', 'code_snapshot': 'snapshot', 'status': 'passed',
            'checks': [{'id': 'login-rejects-invalid', 'description': '401 and session rotation',
                        'status': 'passed', 'evidence': evidence, 'gates': ['sdd_acceptance']}] }))
            with patch('scripts.lifecycle_contract.inputs', return_value={'code_snapshot': 'snapshot'}):
                parsed = read(repo, work, path)
            with patch('scripts.native_execution.receipt_matches', return_value=True), patch('scripts.lifecycle_contract.inputs', return_value={'code_snapshot': 'snapshot'}):
                with self.assertRaisesRegex(ValueError, 'login-rejects-invalid'):
                    validate_coverage(repo, work, [{'path': 'result.json', 'sha256': 'sha'}], [parsed], ['sdd_acceptance'])
            payload = json.loads(path.read_text())
            payload['checks'][0]['criterion_id'] = 'login-rejects-invalid'
            payload['checks'][0]['id'] = 'login-check'
            payload['checks'].append({'id': 'session-check', 'criterion_id': 'login-rotates-session', 'description': 'Session rotates',
                                  'status': 'passed', 'evidence': evidence, 'gates': ['sdd_acceptance']})
            path.write_text(json.dumps(payload))
            with patch('scripts.lifecycle_contract.inputs', return_value={'code_snapshot': 'snapshot'}):
                parsed = read(repo, work, path)
            with patch('scripts.native_execution.receipt_matches', return_value=True), patch('scripts.lifecycle_contract.inputs', return_value={'code_snapshot': 'snapshot'}):
                self.assertEqual(['sdd_acceptance'], validate_coverage(repo, work, [{'path': 'result.json', 'sha256': 'sha'}], [parsed], ['sdd_acceptance']))
            self.assertEqual({'login-rejects-invalid', 'login-rotates-session'}, {row['criterion_id'] for row in parsed['criterion_coverage']})

    def test_modern_maven_class_rows_do_not_double_count(self):
        with tempfile.TemporaryDirectory() as root:
            repo = Path(root)
            p = repo / 'test.log'
            p.write_text('Tests run: 34, Failures: 0, Errors: 0, Time elapsed: 1 s -- in Test\nTests run: 34, Failures: 0, Errors: 0\nBUILD SUCCESS\n')
            self.assertEqual(34, read(repo, {'id': 'w', 'requirement': {'sha256': 'r'}, 'sdd': {'provider': 'bmad'}}, p)['checks_observed'])

    def test_inline_and_fenced_pytest_commands_are_discovered(self):
        from scripts.native_validation import command_candidates, native_check
        import shlex
        text = 'Run `pytest`.\n```sh\npython -m pytest tests\n```\n'
        candidates = command_candidates(text)
        self.assertEqual(['pytest', 'python -m pytest tests'], candidates)
        self.assertTrue(all(native_check(shlex.split(c)) for c in candidates))

    def test_java_runtime_probe_reports_mismatch_without_changing_runtime(self):
        from scripts.java_runtime import observe
        context = {'scopes': {'root': {'technology': {'language': {'value': 'Java', 'status': 'accepted'}},
                                       'versions': {'language': '17'}}}}
        completed = __import__('subprocess').CompletedProcess(['java', '-version'], 0, '', 'openjdk version "27.0.1" 2026-10-01')
        with patch('scripts.java_runtime.subprocess.run', return_value=completed) as run:
            result = observe(Path('/repo'), context, ['root'])
        self.assertEqual('mismatch', result['status'])
        self.assertEqual('17', result['expected_major'])
        self.assertEqual('27', result['actual_major'])
        self.assertIn('toolchain', result['next'])
        self.assertEqual(['java', '-version'], run.call_args.args[0])

    def test_java_runtime_probe_is_absent_for_non_java_scopes(self):
        from scripts.java_runtime import observe
        self.assertIsNone(observe(Path('/repo'), {'scopes': {'root': {'technology': {'language': {'value': 'Python'}}}}}, ['root']))

    def test_missing_selected_java_runtime_keeps_expected_version_visible(self):
        from scripts.java_runtime import observe
        context = {'scopes': {'root': {'technology': {'language': {'value': 'Java'}}, 'versions': {'language': '17'}}}}
        with patch('scripts.java_runtime.subprocess.run', side_effect=FileNotFoundError('java')):
            result = observe(Path('/repo'), context, ['root'])
        self.assertEqual('unavailable', result['status'])
        self.assertEqual('17', result['expected_major'])

    def test_project_readiness_surfaces_java_mismatch_as_specific_blocker(self):
        from scripts.verification_probe import project_state
        context = {'scopes': {'root': {'paths': ['.'], 'technology': {}}}}
        standard = {'version': 'accepted'}
        record = {'status': 'blocked', 'standard': standard,
                  'java_runtime': {'status': 'mismatch', 'expected_major': '17', 'actual_major': '27',
                                   'next': 'Select JDK 17 or configure an explicit toolchain.'}}
        with patch('scripts.project_context.load_context', return_value=context), \
             patch('scripts.project_context.selected_scopes', return_value=['root']), \
             patch('scripts.verification_probe.project_standard', return_value=standard), \
             patch('scripts.verification_probe.read_project_result', return_value=record), \
             patch('scripts.verification_probe.certification', return_value=None):
            result = project_state(Path('/repo'), ['root'])
        self.assertEqual('PROJECT_JAVA_RUNTIME_MISMATCH', result['reason'])
        self.assertEqual('27', result['java_runtime']['actual_major'])
        self.assertIn('JDK 17', result['next'])
