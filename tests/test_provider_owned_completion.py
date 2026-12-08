"""Final acceptance checks outcomes and real receipts, never implementation choreography."""
from copy import deepcopy
import shlex
import sys
import unittest

from tests import test_native_lifecycle_contract as fixtures
from tests import test_project_context_acceptance as project_fixtures


class ProviderOwnedCompletionTests(unittest.TestCase):
    def setUp(self):
        self.native = fixtures.NativeLifecycle('runTest')
        self.native.setUp()
        self.addCleanup(self.native.doCleanups)
        self.repo = self.native.repo
        from scripts.orchestration_policy import migrate
        migrate(self.repo, self.native.work())

    def execute(self, command=None):
        from scripts.cao_runtime import config
        command = command or config(self.repo)['verification']['scripts'][0]['command']
        return self.native.check('lifecycle', 'execute', '--command', command or
            shlex.quote(sys.executable) + ' preparation_suite.py', '--report', 'openspec/final.log')

    def bind(self):
        self.execute()
        self.native.check('lifecycle', 'bind', '--report', 'openspec/final.log')

    def test_missing_child_binding_is_not_completion_obligation(self):
        self.bind()
        self.assertNotIn('native_implementation', self.native.work()['sdd'])
        self.native.check('conformance', 'check')
        self.native.check('verify')
        self.native.check('done')
        self.assertEqual('completed', self.native.work()['status'])

    def test_all_required_missing_evidence_is_reported(self):
        from scripts.lifecycle_contract import prerequisites
        work = self.native.work()
        work['requirement']['sha256'] = '0' * 64
        work['blockers'] = [{'reason': 'user paused'}]
        work['sdd']['route_decision'] = {'required_artifacts': [
            {'path': 'openspec/missing-one.md', 'role': 'spec'},
            {'path': 'openspec/missing-two.md', 'role': 'acceptance'}]}
        report = prerequisites(self.repo, work)
        names = [row['obligation'] for row in report['blockers']]
        self.assertIn('requirement', names)
        self.assertIn('blockers', names)
        self.assertIn('artifact:openspec/missing-one.md', names)
        self.assertIn('artifact:openspec/missing-two.md', names)

    def test_workflow_declaration_needs_no_fabricated_shell_execution(self):
        from scripts.completion_policy import workflow_ready
        from scripts.cao_runtime import sha256_file
        work = self.native.work()
        work['sdd']['workflow'] = {'name': 'native build', 'status': 'completed', 'provider': 'openspec',
            'requirement_sha256': work['requirement']['sha256'], 'artifacts': ['openspec/spec.md'],
            'artifact_hashes': {'openspec/spec.md': sha256_file(self.repo / 'openspec/spec.md')},
            'completion_declaration': {'source': 'coordinator-declaration'}}
        self.assertTrue(workflow_ready(work, self.repo)[0])
        self.assertNotIn('execution', work['sdd']['workflow'])

    def test_unobserved_claim_is_not_a_technical_execution_receipt(self):
        # A historical self-scoped prose report cannot be adopted as a fresh
        # output exclusion in the provider-owned policy.
        self.assertEqual(2, self.native.cli('lifecycle', 'bind', '--report', 'openspec/completion.md')[0])
        rc, out = self.native.cli('conformance', 'check')
        self.assertEqual(2, rc, out)

    def test_latest_failure_cannot_reuse_old_pass(self):
        self.bind()
        from scripts.cao_runtime import config
        (self.repo / 'preparation_suite.py').write_text('raise SystemExit(1)\n')
        rc, _ = self.native.cli('lifecycle', 'execute', '--command',
            config(self.repo)['verification']['scripts'][0]['command'], '--report', 'openspec/failed.log')
        self.assertEqual(2, rc)
        self.assertEqual(2, self.native.cli('verify')[0])

    def test_report_repair_keeps_native_progress(self):
        self.bind()
        before = deepcopy(self.native.work()['sdd']['spec_binding'])
        report = self.repo / self.native.work()['sdd']['completion_evidence']['reports'][0]['path']
        report.write_text('tampered result')
        self.assertEqual(2, self.native.cli('conformance', 'check')[0])
        self.assertEqual(before, self.native.work()['sdd']['spec_binding'])

    def test_missing_native_source_and_changed_product_block_completion(self):
        self.bind()
        (self.repo / 'feature.py').write_text('print("new product")\n')
        self.assertEqual(2, self.native.cli('verify')[0])
        (self.repo / 'openspec/spec.md').unlink()
        self.assertEqual(2, self.native.cli('done')[0])

    def test_each_provider_reads_native_terminal_state_without_step_contracts(self):
        from scripts.native_completion import state
        from scripts.cao_provider_workflows import provider_output_dirs
        work = self.native.work()
        for provider in ('bmad', 'openspec', 'speckit'):
            with self.subTest(provider=provider):
                candidate = deepcopy(work)
                candidate['sdd'] = {'provider': provider}
                root = provider_output_dirs(provider, self.repo)[0]
                path = self.repo / root / ('native-result.md' if provider == 'bmad' else 'changes/fixture/tasks.md')
                path.parent.mkdir(parents=True, exist_ok=True)
                candidate['sdd']['native_ref'] = path.relative_to(self.repo).as_posix()
                for status, ready in (('done', True), ('in-progress', False)):
                    path.write_text(f'---\nstatus: {status}\n---\n# Native result\n' if provider == 'bmad'
                                    else '- [' + ('x' if ready else ' ') + '] Native task\n')
                    self.assertEqual(ready, state(self.repo, candidate)['ready'])


class ProviderOwnedStandardCliTests(unittest.TestCase):
    def test_standard_cli_completion_for_each_provider(self):
        import json
        from scripts.cao_runtime import config
        from scripts.cao_work_store import load_work, save_work
        from scripts.cao_provider_workflows import provider_output_dirs
        for provider in ('bmad', 'openspec', 'speckit'):
            with self.subTest(provider=provider):
                case = project_fixtures.ProjectAcceptanceTests('runTest')
                case.setUp()
                try:
                    if provider == 'bmad':
                        from tests.helpers import provision_bmad
                        provision_bmad(case.repo)
                    elif provider == 'speckit':
                        (case.repo / '.specify').mkdir()
                    path = case.repo / '.orchestrator/config.json'
                    cfg = json.loads(path.read_text())
                    cfg.update(lifecycle_contract=2, orchestration_policy='provider-owned-v1')
                    cfg['sdd']['provider'] = provider
                    path.write_text(json.dumps(cfg))
                    case.background()
                    wid = case.start()
                    case.check('path', 'assess', '--profile', 'standard', '--reason', 'provider-owned delivery')
                    root = provider_output_dirs(provider, case.repo)[0].rstrip('/')
                    source = root + '/native-spec.md' if provider == 'bmad' else root + '/changes/fixture/tasks.md'
                    target = case.repo / source
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text('---\nstatus: done\n---\n# Native delivery\n## Acceptance\n- [x] Preparation behavior passes its real unittest.\n')
                    work = load_work(case.repo, wid)
                    work['sdd']['native_ref'] = source
                    save_work(case.repo, work)
                    case.check('sdd', 'workflow', 'select', '--name', 'native-workflow', '--entrypoint', 'native-workflow')
                    case.check('sdd', 'workflow', 'complete', '--artifact', source,
                               *(['--no-plan'] if provider == 'bmad' else ['--plan', source]))
                    report = root + '/final-checks.json'
                    log = root + '/final-checks.log'
                    case.check('lifecycle', 'report-prepare', '--output', report)
                    command = config(case.repo)['verification']['scripts'][0]['command']
                    case.check('lifecycle', 'execute', '--command', command, '--report', log)
                    case.check('lifecycle', 'report-draft', '--log', log, '--output', report,
                               '--check-id', 'acceptance', '--description', 'Observed native fixture criterion passes', '--gate', 'sdd_acceptance')
                    report_path = case.repo / report
                    payload = json.loads(report_path.read_text())
                    payload['status'] = payload['checks'][0]['status'] = 'passed'
                    report_path.write_text(json.dumps(payload))
                    case.check('lifecycle', 'bind', '--report', report, '--gate', 'sdd_acceptance')
                    case.check('conformance', 'check')
                    case.check('verify')
                    case.check('done')
                    completed = case.work(wid)
                    self.assertEqual('completed', completed['status'])
                    self.assertNotIn('native_implementation', completed['sdd'])
                    self.assertFalse(completed['sdd']['workflow'].get('unverified'))
                finally:
                    case.doCleanups()
