"""Regression coverage for shell argv boundaries and concrete writer scopes."""
import tempfile
import unittest
from pathlib import Path

from scripts.cao_tool_policy import tool_effect, write_targets_protected_state
from scripts.runtime_host import _effect_details
from scripts.runtime_conflicts import evaluate


class ShellScopeRegressions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name).resolve()

    def shell(self, command):
        return {'toolName': 'bash', 'input': {'command': command}}

    def test_quoted_control_command_is_not_a_path(self):
        raw = self.shell('cao lifecycle execute --command \'export PATH="$JAVA_HOME/bin:$PATH"; mvn -B test\' --report report.log')
        self.assertEqual([], tool_effect(raw, self.repo)['targets'])

    def test_wrapper_execution_is_unknown_not_a_protected_edit(self):
        raw = self.shell('python3 .orchestrator/scripts/verification/root/check-123.py')
        self.assertEqual([], write_targets_protected_state(self.repo, raw))
        self.assertEqual('unknown', tool_effect(raw, self.repo)['effect'])

    def test_external_scopes_distinguish_writers_and_preserve_unknown(self):
        first = _effect_details(self.repo, self.shell('printf x > /private/tmp/review-one.json'))
        second = _effect_details(self.repo, self.shell('printf x > /private/tmp/review-two.json'))
        row = dict(first, state='running', may_write=True)
        self.assertTrue(evaluate([row], operation='write', targets=[], write_scope=second['write_scope'])['ready'])
        self.assertFalse(evaluate([row], operation='write', targets=[], write_scope=first['write_scope'])['ready'])
        self.assertFalse(evaluate([dict(row, write_scope=None, targets=None)], operation='write', targets=[], write_scope=second['write_scope'])['ready'])

    def test_mixed_unknown_writer_remains_unknown(self):
        details = _effect_details(self.repo, self.shell('printf x > /private/tmp/review-one.json; arbitrary-writer'))
        self.assertTrue(details['write_scope']['unknown'])

    def test_exact_session_command_reaches_write_permission(self):
        from scripts.cao_runtime import sha256_file
        from scripts.runtime_conflicts import write_permission
        requirement = self.repo / 'requirement.md'
        requirement.write_text('approved')
        work = {'id': 'A', 'status': 'active', 'requirement': {
            'path': 'requirement.md', 'sha256': sha256_file(requirement)}}
        command = ('sh .agents/skills/coding-agent-orchestrator/cao lifecycle execute '
                   '--work 003-requirement---2026-11-11-e4dc4013 '
                   '--command \'export JAVA_HOME=$(/usr/libexec/java_home -v 17); '
                   'export PATH="$JAVA_HOME/bin:$PATH"; mvn -B test\' '
                   '--report _bmad-output/implementation-artifacts/user-login-native-test.log')
        self.assertTrue(write_permission(self.repo, work, self.shell(command))['ready'])

    def test_persisted_external_scope_survives_observation_projection(self):
        from scripts.runtime_host import observe
        from scripts.runtime_conflicts import observations
        work = {'id': 'A'}
        raw = dict(self.shell('printf x > /private/tmp/review-one.json'), toolCallId='one')
        self.assertIsNone(observe(self.repo, work, raw, 'pi', 'main', 'pre_tool', {'decision': 'allow'}))
        rows = observations(self.repo, work)
        second = _effect_details(self.repo, self.shell('printf x > /private/tmp/review-two.json'))
        self.assertEqual(1, len(rows))
        self.assertTrue(rows[0]['write_scope']['external'])
        self.assertTrue(evaluate(rows, operation='write', targets=[], write_scope=second['write_scope'])['ready'])
        same = _effect_details(self.repo, raw)
        self.assertFalse(evaluate(rows, operation='write', targets=[], write_scope=same['write_scope'])['ready'])

    def test_external_ancestor_and_alias_overlap(self):
        directory = Path(self.tmp.name) / 'outside'
        directory.mkdir()
        alias = self.repo / 'external-alias'
        # Use an external sibling, so repository membership is unambiguous.
        with tempfile.TemporaryDirectory() as outside:
            alias.symlink_to(outside, target_is_directory=True)
            first = _effect_details(self.repo, self.shell(f'mkdir {outside}/nested'))
            nested = _effect_details(self.repo, self.shell('touch external-alias/nested/result.json'))
            row = dict(first, state='running', may_write=True)
            self.assertFalse(evaluate([row], operation='write', targets=[], write_scope=nested['write_scope'])['ready'])

    def test_legacy_repository_targets_still_overlap_and_validate(self):
        row = {'targets': ['src'], 'state': 'running', 'may_write': True}
        self.assertFalse(evaluate([row], operation='write', targets=['src/main.py'])['ready'])
        self.assertTrue(evaluate([row], operation='write', targets=['docs/readme.md'])['ready'])
        with self.assertRaisesRegex(ValueError, 'RUNTIME_CONFLICT_PATH_INVALID'):
            evaluate([], operation='write', targets=['invalid:path'])

    def test_redirects_chains_and_symlinks_keep_state_protection(self):
        (self.repo / '.orchestrator').mkdir()
        (self.repo / 'alias').symlink_to(self.repo / '.orchestrator', target_is_directory=True)
        for command in ['python3 wrapper.py > .orchestrator/state.json', 'python3 wrapper.py; touch alias/state.json']:
            self.assertTrue(write_targets_protected_state(self.repo, self.shell(command)))
