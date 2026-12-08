# Historical retired CAO review-controller contract; not part of unittest discovery.
"""Native finalization and repeated execution preserve successful review identity."""
import json
import unittest
from tests import test_protocol_consistency as fixtures


class LifecycleContinuity(unittest.TestCase):
    def test_done_and_repeated_execution_do_not_restart_passed_review(self):
        from scripts.cao_work_store import load_work, save_work
        from scripts.cao_runtime import config, verification_scripts
        case = fixtures.ProtocolConsistency('runTest')
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.setup_oneshot()
        work = load_work(case.repo, case.wid)
        work['lifecycle_contract'] = 2
        save_work(case.repo, work)
        case.spec.write_text(case.spec.read_text().replace("status: 'done'", "status: 'in-progress'"))
        self.assertEqual(0, case.run_cli('sdd', 'spec', 'bind', '--spec', case.spec.relative_to(case.repo), '--replace')[0])
        report = case.fresh_report()
        status = case.run_cli('sdd', 'review', 'status')[1]
        self.assertEqual('draft', status['next_commands'][0]['argv'][3])
        self.assertNotIn('--source', status['next_commands'][0]['argv'])
        data = json.loads(report.read_text())
        data['findings'][0].update(verdict='low', disposition='patch')
        report.write_text(json.dumps(data))
        def cli(*args):
            rc, out = case.run_cli(*args)
            self.assertEqual(0, rc, out)
            return out
        cli('sdd', 'review', 'classify', '--layer', 'blind-hunter', '--report', report.relative_to(case.repo))
        (case.repo / 'product.py').write_text('value = 2\n')
        from scripts.review_dispatch import bundle_root
        current_work = load_work(case.repo, case.wid)
        run = current_work['sdd']['native_reviews']['blind-hunter']
        custom = (bundle_root(case.repo, current_work, 'blind-hunter', run) / 'final-report.json').relative_to(case.repo).as_posix()
        draft = cli('sdd', 'review', 'resolution-draft', '--layer', 'blind-hunter', '--output', custom)
        self.assertEqual(custom, draft['report'])
        self.assertEqual('report-check', draft['next_commands'][0]['argv'][3])
        target = case.repo / draft['report']
        resolution = json.loads(target.read_text())
        command = verification_scripts(config(case.repo))[0]['command']
        captured = cli('lifecycle', 'execute', '--command', command, '--report', '_bmad-output/test.log')
        self.assertFalse(any('bind' in row['argv'] for row in captured['next_commands']))
        execution = captured['execution']
        rejected, pending = case.run_cli('lifecycle', 'bind', '--report', execution['canonical_report'])
        self.assertEqual(2, rejected)
        self.assertEqual('repair_pending', pending['next_action']['blocker']['review_phase'])
        self.assertTrue(pending['next_commands'])
        from scripts.cao_runtime import sha256_file
        resolution['resolutions'][0].update(explanation='Corrected fixture value', changes=[{
            'path': 'product.py', 'sha256': sha256_file(case.repo / 'product.py'), 'reason': 'Set corrected value'}], verification=[{
            'kind': 'test', 'code_snapshot': resolution['code_snapshot'], 'assertion': 'Fixture test succeeds',
            'observed': 'Native test command passed', 'evidence': [execution['reports'][0]]}])
        from scripts.native_execution import material_inputs, explain_receipt
        stable_product = material_inputs(case.repo, load_work(case.repo, case.wid))['product']
        target.write_text(json.dumps(resolution))
        self.assertEqual(stable_product, material_inputs(case.repo, load_work(case.repo, case.wid))['product'])
        self.assertTrue(explain_receipt(case.repo, load_work(case.repo, case.wid), [execution['reports'][0]])['fresh'])
        cli('sdd', 'review', 'report-check', '--layer', 'blind-hunter', '--report', target.relative_to(case.repo))
        cli('sdd', 'review', 'submit', '--layer', 'blind-hunter', '--report', target.relative_to(case.repo))
        before = load_work(case.repo, case.wid)['sdd']['native_reviews']['blind-hunter']
        self.assertEqual('passed', before['status'])
        preserved = (case.repo / execution['reports'][0]['path']).read_bytes()
        case.spec.write_text(case.spec.read_text().replace("status: 'in-progress'", "status: 'done'") + '\n## Review Triage Log\n- Completed native review and fixes.\n')
        cli('sdd', 'sync')
        bound = cli('sdd', 'spec', 'bind', '--spec', case.spec.relative_to(case.repo), '--replace')
        self.assertEqual('completed', bound['native_sync']['canonical'])
        self.assertNotIn('NATIVE_REVIEW', bound['next_action']['reason'])
        self.assertEqual(bound['next_action']['instruction'], bound['next'])
        for action in (bound['next_action'], cli('--agent-json', 'next')['action']):
            self.assertEqual('input_stale', action['blocker']['freshness']['reason'])
            self.assertIn(case.spec.relative_to(case.repo).as_posix(), action['blocker']['freshness']['changed_paths'])
            self.assertFalse(action['blocker']['freshness']['refresh_code_review'])
            self.assertTrue(any('execute' in row['argv'] and command in row['argv'] for row in action['next_commands']))
        rc, stale = case.run_cli('lifecycle', 'bind', '--report', execution['reports'][0]['path'])
        self.assertEqual(2, rc)
        self.assertEqual('input_stale', stale['freshness']['reason'])
        self.assertIn(case.spec.relative_to(case.repo).as_posix(), stale['freshness']['diagnostics']['changed_paths'])
        replay = next(row['argv'] for row in stale['next_commands'] if 'execute' in row['argv'])
        self.assertNotIn('declare', replay)
        final_execution = cli(*replay[replay.index('lifecycle'):])['execution']
        self.assertNotEqual(execution['reports'][0]['path'], final_execution['reports'][0]['path'])
        self.assertEqual(preserved, (case.repo / execution['reports'][0]['path']).read_bytes())
        cli('sdd', 'review', 'resume', '--layer', 'blind-hunter')
        cli('lifecycle', 'bind', '--report', '_bmad-output/test.log')
        cli('verify')
        after = load_work(case.repo, case.wid)['sdd']['native_reviews']['blind-hunter']
        self.assertEqual(before['id'], after['id'])
        self.assertEqual(before['execution_binding'], after['execution_binding'])
        self.assertEqual('passed', after['status'])

        # A damaged proof requires verification repair, not another reviewer.
        damaged = case.repo / execution['reports'][0]['path']
        damaged.write_text('tampered old proof')
        rc, resume = case.run_cli('sdd', 'review', 'resume', '--layer', 'blind-hunter')
        self.assertEqual(2, rc)
        self.assertEqual('repair_evidence', resume['state']['stale_kind'])
        self.assertIn('resolution-draft', resume['next'])
        repair = cli('sdd', 'review', 'resolution-draft', '--layer', 'blind-hunter', '--refresh')
        repair_path = case.repo / repair['report']
        fresh = json.loads(repair_path.read_text())
        fresh['resolutions'][0]['verification'][0]['evidence'] = [final_execution['reports'][0]]
        repair_path.write_text(json.dumps(fresh))
        cli('sdd', 'review', 'submit', '--layer', 'blind-hunter', '--report', repair_path.relative_to(case.repo))
        repaired = load_work(case.repo, case.wid)['sdd']['native_reviews']['blind-hunter']
        self.assertEqual(before['id'], repaired['id'])
        self.assertEqual('passed', repaired['status'])
