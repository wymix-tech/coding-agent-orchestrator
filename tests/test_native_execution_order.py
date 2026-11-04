"""Execution chronology cannot hide a new failure behind an older success."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.native_execution import receipts, receipt_matches


class NativeExecutionOrder(unittest.TestCase):
    def test_legacy_mixed_precision_cannot_admit_old_host_pass_after_cli_failure(self):
        with tempfile.TemporaryDirectory() as name:
            repo = Path(name)
            (repo / 'pass.log').write_text('old host pass')
            ref = {'path': 'pass.log', 'sha256': hashlib.sha256((repo / 'pass.log').read_bytes()).hexdigest()}
            common = {'inputs': {'code_snapshot': 'same'}, 'domains': {}, 'generation': 0}
            work = {'execution_generation': 0, 'sdd': {
                'native_host_executions': [{**common, 'run_id': 'old-host-pass', 'status': 'passed', 'at': 100.1, 'reports': [ref]}],
                'completion_executions': [{**common, 'run_id': 'new-cli-failure', 'status': 'failed', 'at': 100}]}}
            self.assertEqual('new-cli-failure', receipts(work)[-1]['run_id'])
            with patch('scripts.lifecycle_contract.inputs', return_value=common['inputs']), patch('scripts.native_execution.material_inputs', return_value={}):
                self.assertFalse(receipt_matches(repo, work, [ref]))

    def test_sequences_order_both_transports_despite_clock_precision_or_rollback(self):
        from scripts.native_execution import next_observation_sequence
        work = {'sdd': {'completion_executions': [
            {'run_id': 'legacy', 'status': 'failed', 'at': 1000},
            {'run_id': 'cli-pass', 'status': 'passed', 'at': 900, 'observation_sequence': 2}],
            'native_host_executions': [
                {'run_id': 'host-failure', 'status': 'failed', 'at': 2000, 'observation_sequence': 1}]}}
        self.assertEqual(['legacy', 'host-failure', 'cli-pass'], [row['run_id'] for row in receipts(work)])
        self.assertEqual(3, next_observation_sequence(work))
        work['sdd']['native_host_executions'].append({'run_id': 'host-running', 'status': 'running', 'at': 1, 'observation_sequence': 3})
        self.assertEqual('host-running', receipts(work)[-1]['run_id'])
        self.assertEqual(4, next_observation_sequence(work))

    def test_host_start_uses_shared_sequence_and_duplicate_start_preserves_it(self):
        from scripts.native_host_execution import observe
        with tempfile.TemporaryDirectory() as name:
            repo = Path(name)
            work = {'id': 'w', 'status': 'active', 'lifecycle_contract': 2, 'sdd': {
                'provider': 'openspec', 'completion_executions': [
                    {'run_id': 'prior-cli', 'status': 'passed', 'at': 100, 'observation_sequence': 7}]}}
            session = {'host_session_id': 'host'}
            raw = {'toolName': 'bash', 'input': {'command': 'python tests.py'}}
            with patch('scripts.native_host_execution.call_key', return_value='host-check'), \
                    patch('scripts.native_execution.validate_command'), \
                    patch('scripts.native_execution.material_inputs', return_value={}), \
                    patch('scripts.lifecycle_contract.inputs', return_value={}), \
                    patch('scripts.cao_provider_workflows.provider_output_dirs', return_value=['openspec']), \
                    patch('scripts.cao_work_store.save_work'):
                observe(repo, work, session, raw, 'pi', 'pre_tool', 'allow')
                row = work['sdd']['native_host_executions'][0]
                self.assertEqual(8, row['observation_sequence'])
                observe(repo, work, session, raw, 'pi', 'pre_tool', 'allow')
                self.assertEqual([row], work['sdd']['native_host_executions'])

    def test_inflight_execution_cannot_be_hidden_by_a_later_completed_pass(self):
        work = {'sdd': {'completion_executions': [
            {'run_id': 'still-running', 'status': 'running', 'observation_sequence': 1},
            {'run_id': 'completed-pass', 'status': 'passed', 'observation_sequence': 2}]}}
        self.assertEqual('still-running', receipts(work)[-1]['run_id'])

    def test_host_result_advances_sequence_after_other_transport_completion(self):
        from scripts.native_host_execution import observe
        with tempfile.TemporaryDirectory() as name:
            row = {'run_id': 'old-start', 'status': 'running', 'observation_sequence': 1}
            work = {'id': 'w', 'status': 'active', 'lifecycle_contract': 2, 'sdd': {
                'provider': 'openspec', 'completion_executions': [
                    {'run_id': 'later-pass', 'status': 'passed', 'observation_sequence': 2}],
                'native_host_executions': [row]}}
            raw = {'toolName': 'bash', 'input': {'command': 'test'}}
            with patch('scripts.native_host_execution.call_key', return_value='old-start'), \
                    patch('scripts.cao_work_store.save_work'), patch('scripts.cao_work_store.queue_event'):
                observe(Path(name), work, {'host_session_id': 'host'}, raw, 'pi', 'post_tool', 'allow')
                self.assertEqual('unavailable', row['status'])
                self.assertGreater(row['observation_sequence'], 2)
                self.assertEqual('old-start', receipts(work)[-1]['run_id'])

    def test_duplicate_sequence_and_legacy_ties_conservatively_block(self):
        for sequence in (None, 4):
            rows = [{'run_id': 'failed', 'status': 'unavailable', 'at': 100},
                    {'run_id': 'passed', 'status': 'passed', 'at': 100.9}]
            if sequence is not None:
                for row in rows:
                    row['observation_sequence'] = sequence
            work = {'sdd': {'completion_executions': rows}}
            self.assertEqual('failed', receipts(work)[-1]['run_id'])
