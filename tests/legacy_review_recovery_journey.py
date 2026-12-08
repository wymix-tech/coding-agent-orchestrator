# Historical retired CAO review-controller contract; not part of unittest discovery.
"""Replay the observed repair/finalize journey through public CLI commands."""
import hashlib
import json
import shlex
import unittest

from tests import test_protocol_consistency as fixtures


class ReviewRecoveryJourney(unittest.TestCase):
    def test_semantic_report_updates_finish_without_restarting_reviewer(self):
        from scripts.cao_work_store import load_work, save_work
        from scripts.cao_runtime import config, verification_scripts
        from scripts.cli_output import agent_view, json_bytes, AGENT_OUTPUT_BYTES
        case = fixtures.ProtocolConsistency('runTest')
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.setup_oneshot()
        work = load_work(case.repo, case.wid)
        work['lifecycle_contract'] = 2
        save_work(case.repo, work)
        case.spec.write_text(case.spec.read_text().replace("status: 'done'", "status: 'in-progress'"))

        def cli(*args):
            rc, result = case.run_cli(*args)
            self.assertEqual(0, rc, result)
            self.assertLessEqual(json_bytes(agent_view(result)), AGENT_OUTPUT_BYTES)
            return result

        def update(report, fields):
            # Inline data needs no file write while the classification gate is closed.
            patch = json.dumps({'expected_sha256': hashlib.sha256(report.read_bytes()).hexdigest(), **fields})
            args = ['sdd', 'review', 'report-update', '--layer', 'blind-hunter',
                    '--report', str(report.relative_to(case.repo)), '--patch-json', patch]
            from scripts.review_guidance import launcher_argv
            rc, gate = case.run_cli('host-event', '--host', 'pi', payload={
                'event': 'pre_tool', 'session_id': 'semantic-author', 'toolName': 'bash',
                'input': {'command': shlex.join(launcher_argv() + args)}})
            self.assertEqual(0, rc, gate)
            self.assertEqual('allow', gate['decision'], gate)
            return cli(*args)

        cli('sdd', 'spec', 'bind', '--spec', case.spec.relative_to(case.repo), '--replace')
        report = case.fresh_report()
        initial = load_work(case.repo, case.wid)['sdd']['native_reviews']['blind-hunter']
        data = json.loads(report.read_text())
        fid = data['findings'][0]['id']
        update(report, {'findings': [{'id': fid, 'verdict': 'low', 'disposition': 'patch',
                                     'evidence': 'Fixture value needs correction.'}]})
        cli('sdd', 'review', 'classify', '--layer', 'blind-hunter', '--report', report.relative_to(case.repo))
        (case.repo / 'product.py').write_text('value = 2\n')
        drafted = cli('sdd', 'review', 'resolution-draft', '--layer', 'blind-hunter')
        resolution = case.repo / drafted['report']
        self.assertEqual(hashlib.sha256(resolution.read_bytes()).hexdigest(), drafted['sha256'])
        command = verification_scripts(config(case.repo))[0]['command']
        checked = cli('lifecycle', 'execute', '--command', command, '--report', '_bmad-output/journey.log')
        self.assertFalse(any('bind' in row['argv'] for row in checked['next_commands']))
        update(resolution, {'resolutions': [{
            'id': fid, 'explanation': 'Corrected fixture value.',
            'changes': [{'path': 'product.py', 'reason': 'Use the corrected value.'}],
            'verification': [{'kind': 'test', 'assertion': 'Fixture command succeeds.',
                              'observed': 'Exit code zero.', 'execution_id': checked['execution']['run_id']}]}]})
        validated = cli('sdd', 'review', 'report-check', '--layer', 'blind-hunter', '--report', drafted['report'])
        self.assertEqual('review_submit_pending', validated['review_phase'])
        cli('sdd', 'review', 'submit', '--layer', 'blind-hunter', '--report', drafted['report'])
        case.spec.write_text(case.spec.read_text().replace("status: 'in-progress'", "status: 'done'"))
        cli('sdd', 'sync')
        bound = cli('sdd', 'spec', 'bind', '--spec', case.spec.relative_to(case.repo), '--replace')
        freshness = bound['next_action']['blocker']['freshness']
        self.assertFalse(freshness['refresh_code_review'])
        replay = next(row['argv'] for row in freshness['next_commands'] if 'execute' in row['argv'])
        execution = cli(*replay[replay.index('lifecycle'):])
        binding = next(row['argv'] for row in execution['next_commands'] if 'bind' in row['argv'])
        cli(*binding[binding.index('lifecycle'):])
        cli('verify')
        closed = cli('done')
        self.assertEqual('completed', closed['status'])
        final = load_work(case.repo, case.wid)['sdd']['native_reviews']['blind-hunter']
        self.assertEqual(initial['id'], final['id'])
        self.assertEqual(initial['execution_binding'], final['execution_binding'])
        self.assertEqual('passed', final['status'])
