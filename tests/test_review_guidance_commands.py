"""Recovery commands use real outputs and preserve argument boundaries."""
import unittest
from unittest.mock import patch


class ReviewGuidanceCommands(unittest.TestCase):
    def historical_repair_draft_returns_check_before_route_submit(self):
        from scripts.review_guidance import review_commands
        with patch('scripts.cao_instructions.cao_invocation', return_value={
                'command': '/tmp/CAO install/cao', 'path': '/tmp/CAO install/cao', 'executable_bit': True}):
            commands = review_commands('resolution-draft', 'blind-hunter', report='reports/final report.json', route='oneshot')
        self.assertEqual('/tmp/CAO install/cao', commands[0]['argv'][0])
        self.assertEqual('report-check', commands[0]['argv'][3])
        self.assertEqual('submit', commands[1]['argv'][3])
        self.assertEqual('reports/final report.json', commands[0]['argv'][-1])
        self.assertEqual('reports/final report.json', commands[1]['argv'][-1])
        self.assertEqual('resolve', review_commands('resolution-draft', 'gap', report='report.json', route='dispatch')[1]['argv'][3])

    def historical_collected_source_is_drafted_without_guessing_or_copying_paths(self):
        from scripts.review_guidance import review_commands
        command = review_commands('diagnose', 'blind-hunter')[0]
        self.assertEqual(['sdd', 'review', 'draft', '--layer', 'blind-hunter'], command['argv'][-5:])
        self.assertNotIn('--source', command['argv'])
        self.assertNotIn('restart', command['argv'])

    def historical_no_submit_is_suggested_without_an_exact_report(self):
        from scripts.review_guidance import review_commands
        self.assertEqual([], review_commands('resolution-draft', 'layer'))

    def historical_retry_records_preserve_structured_execution_explanation(self):
        import json
        from argparse import Namespace
        from pathlib import Path
        from scripts.review_diagnostics import failure
        captured = []
        error = ValueError('NATIVE_REVIEW_RESOLUTION_EXECUTION_REQUIRED')
        error.receipt_explanation = {'reason': 'input_stale', 'changed_paths': ['spec.md']}
        error.next_commands = [{'argv': ['cao', 'lifecycle', 'executions'], 'purpose': 'Inspect the known execution.'}]
        work = {'id': 'w', 'sdd': {'native_reviews': {'code': {'input_sha256': 'input'}}}}
        with patch('scripts.runtime_store.safe_path', return_value=Path('/tmp/retry.json')), \
                patch('scripts.runtime_store.read_record', return_value={}), \
                patch('scripts.review_diagnostics.request_identity', return_value='request'), \
                patch('scripts.runtime_store.write_record', side_effect=lambda path, payload, **kw: captured.append(json.loads(json.dumps(payload)))):
            failure(Path('/tmp'), work, Namespace(layer='code', review_action='submit'), error)
        self.assertEqual('input_stale', captured[0]['response']['freshness']['reason'])
        self.assertEqual(['--work', 'w'], captured[0]['response']['next_commands'][0]['argv'][-2:])

    def test_completion_pause_preserves_freshness_and_commands(self):
        from scripts.completion_repairs import record, response
        error = ValueError('NATIVE_COMPLETION_EVIDENCE_STALE')
        error.receipt_explanation = {'reason': 'input_stale'}
        error.next_commands = [{'argv': ['cao', 'lifecycle', 'execute'], 'purpose': 'Replay existing check.'}]
        work = {'id': 'w', 'sdd': {}}
        with patch('scripts.completion_repairs.signature', return_value=('identity', {'log': 'hash'})), \
                patch('scripts.cao_work_store.save_work'), patch('scripts.cao_work_store.queue_event'):
            record(None, work, ['log'], error)
            row = record(None, work, ['log'], error)
        result = response(row)
        self.assertTrue(row['paused'])
        self.assertEqual('input_stale', result['freshness']['reason'])
        self.assertEqual(error.next_commands, result['next_commands'])

    def historical_adoption_result_survives_unavailable_advisory_context(self):
        from pathlib import Path
        from scripts.review_guidance import enrich_review_output
        output = {'ok': True, 'boundary_changed': True, 'report': 'report.json',
                  'registration': {'role': 'resolution'}}
        with patch('scripts.native_execution.receipts', return_value=[{'reports': [{'path': 'old.log'}]}]), \
                patch('scripts.native_execution.explain_receipt', side_effect=ValueError('CONTEXT_STALE')):
            result = enrich_review_output({'id': 'work'}, 'report-prepare', 'layer', output, repo=Path('/tmp'))
        self.assertTrue(result['ok'])
        self.assertEqual('CONTEXT_STALE', result['guidance_error'])
        self.assertEqual(['next', '--work', 'work'], result['next_commands'][0]['argv'][-3:])
