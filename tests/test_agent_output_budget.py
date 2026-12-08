"""Agent responses remain valid UTF-8 JSON within the transport budget."""
import copy
import json
import unittest
from scripts.cli_output import agent_view


class AgentBudget(unittest.TestCase):
    def encoded(self, value):
        return json.dumps(value, ensure_ascii=False).encode('utf-8') + b'\n'

    def test_large_responses_preserve_navigation_and_evidence_identity(self):
        manifest = {f'路径/{i}/' + '长' * 90: {'sha256': 'a' * 64} for i in range(1200)}
        for kind in ('bind', 'execute', 'status', 'next'):
            with self.subTest(kind=kind):
                raw = {'operation': kind, 'ok': False, 'error': 'BLOCKED', 'exit_code': 2,
                       'work_id': 'W1', 'run_id': 'R1', 'layer': 'review',
                       'phase': 'repair_pending', 'reason': 'CHECK_REQUIRED', 'fresh': False,
                       'next_commands': [{'argv': ['cao', 'sdd', 'review', 'report-check', '--report', '中文 文件.json']}],
                       'evidence': {'id': 'E1', 'reports': ['canonical/report.json'],
                                    'inputs': manifest, 'domains': {'product': manifest},
                                    'provenance': {'details': ['说明' * 1000] * 100}},
                       'details': ['说明' * 1000] * 100}
                original = copy.deepcopy(raw)
                result = agent_view(raw)
                self.assertLessEqual(len(self.encoded(result)), 24 * 1024)
                self.assertEqual(result, json.loads(self.encoded(result)))
                for key in ('ok', 'error', 'exit_code', 'work_id', 'run_id', 'layer', 'phase', 'reason', 'fresh', 'next_commands'):
                    self.assertEqual(raw[key], result[key])
                self.assertEqual('E1', result['evidence']['id'])
                self.assertEqual(['canonical/report.json'], result['evidence']['reports'])
                self.assertEqual(original, raw)

    def test_oversized_non_active_status_keeps_its_nested_work_identity(self):
        result = agent_view({'ok': True, 'work': {'work_item': {'id': 'suspended-work'},
                            'next': {'command': 'x' * 50000}}})
        self.assertEqual(['next', '--work', 'suspended-work'], result['next_commands'][0]['argv'][-3:])
        self.assertEqual('suspended-work', result['work_id'])
        self.assertNotIn('--full-json', result['next_commands'][0]['argv'])

    def test_oversized_command_is_replaced_whole_with_inspect(self):
        raw = {'ok': False, 'error': 'BLOCKED', 'work_id': 'W1', 'next_commands': [{'argv': ['cao', 'x' * 30000]}]}
        result = agent_view(raw)
        self.assertLessEqual(len(self.encoded(result)), 24 * 1024)
        self.assertFalse(result['ok'])
        self.assertTrue(result['presentation']['oversized'])
        self.assertEqual(['next', '--work', 'W1'], result['next_commands'][0]['argv'][-3:])
        self.assertNotIn('--full-json', result['next_commands'][0]['argv'])

    def test_large_blocker_keeps_reason_and_short_repair_command(self):
        commands = [{'argv': ['cao', 'sdd', 'review', 'resolution-draft', '--layer', 'code', '--work', 'W1']}]
        result = agent_view({'ok': False, 'error': 'BLOCKED', 'work_id': 'W1',
                             'next_commands': commands, 'blocking_details': {
                                 'changed_paths': ['long/' + str(n) + 'x' * 160 for n in range(200)],
                                 'reason': 'NATIVE_REVIEW_STALE'}})
        self.assertLessEqual(len(self.encoded(result)), 24 * 1024)
        self.assertEqual(commands, result['next_commands'])
        self.assertEqual('NATIVE_REVIEW_STALE', result['blocking_details']['reason'])

    def test_oversized_error_retains_error_code(self):
        result = agent_view({'ok': False, 'error': 'NATIVE_REVIEW_STALE: ' + 'details' * 5000})
        self.assertFalse(result['ok'])
        self.assertTrue(result.get('error', '').startswith('NATIVE_REVIEW_STALE'))
        self.assertLessEqual(len(self.encoded(result)), 24 * 1024)

    def test_manifest_has_count_digest_sample_and_inspect(self):
        result = agent_view({'inputs': {str(i): 'hash' for i in range(100)}})
        self.assertEqual(100, result['inputs']['count'])
        self.assertEqual(64, len(result['inputs']['digest']))
        self.assertLessEqual(len(result['inputs']['sample']), 3)
        self.assertIn('--full-json', result['inputs']['inspect'])


class OutputModes(unittest.TestCase):
    def invoke(self, flags, environment='agent', command='status'):
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        from scripts import cao_cli
        raw = {'ok': False, 'error': 'BLOCKED', 'inputs': {str(i): 'x' for i in range(100)}}
        def handler(args):
            print(json.dumps(raw))
            return 2
        output = StringIO()
        name = 'cmd_status' if command == 'status' else 'host_event'
        with patch.object(cao_cli, name, handler), patch.dict('os.environ', {'CAO_OUTPUT_MODE': environment}), redirect_stdout(output):
            code = cao_cli.main(flags + [command])
        return code, json.loads(output.getvalue()), raw

    def test_inherited_agent_mode_and_error_exit(self):
        code, result, _ = self.invoke([])
        self.assertEqual(2, code)
        self.assertFalse(result['ok'])
        self.assertEqual('agent', result['presentation']['mode'])

    def test_explicit_flags_override_inherited_mode(self):
        for flags in (['--full-json'], ['--compact-json'], ['--full-json', '--agent-json']):
            with self.subTest(flags=flags):
                _, result, raw = self.invoke(flags)
                self.assertEqual(raw, result)
        _, result, _ = self.invoke(['--agent-json'], environment='full')
        self.assertEqual('agent', result['presentation']['mode'])

    def test_host_protocol_is_not_projected(self):
        _, result, raw = self.invoke([], command='host-event')
        self.assertEqual(raw, result)
