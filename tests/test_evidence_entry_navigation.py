"""An unbound capture points to existing checks without modifying native scope."""
import unittest

from tests import test_native_lifecycle_contract as fixtures


class EvidenceEntryNavigationTests(unittest.TestCase):
    def test_unbound_command_returns_runnable_existing_checks_without_writes(self):
        native = fixtures.NativeLifecycle('runTest')
        native.setUp()
        self.addCleanup(native.doCleanups)
        before = native.work()
        rc, result = native.cli('lifecycle', 'execute', '--command', 'mvn -B test',
                                '--report', 'openspec/captured.log')
        self.assertEqual(2, rc, result)
        self.assertTrue(result['next_commands'])
        from scripts.native_execution import validate_command
        for row in result['next_commands']:
            argv = row['argv']
            validate_command(before, argv[argv.index('--command') + 1], native.repo)
            self.assertEqual('openspec/captured.log', argv[argv.index('--report') + 1])
            self.assertEqual(native.wid, argv[argv.index('--work') + 1])
        self.assertEqual(before, native.work())
        self.assertFalse((native.repo / 'openspec/captured.log').exists())
