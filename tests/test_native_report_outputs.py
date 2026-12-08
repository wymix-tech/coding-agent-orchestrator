"""Derived evidence revisions never rewrite native artifacts or product inputs."""
import json
import unittest
from tests import test_native_lifecycle_contract as fixtures


class NativeReportOutputTests(unittest.TestCase):
    def setUp(self):
        self.native = fixtures.NativeLifecycle('runTest')
        self.native.setUp()
        self.addCleanup(self.native.doCleanups)
        self.repo = self.native.repo
        from scripts.orchestration_policy import migrate
        migrate(self.repo, self.native.work())

    def execute(self):
        from scripts.cao_runtime import config
        self.native.check('lifecycle', 'execute', '--command', config(self.repo)['verification']['scripts'][0]['command'],
                          '--report', 'openspec/managed.log')

    def test_managed_draft_and_immutable_revision_do_not_change_code_snapshot(self):
        from scripts.lifecycle_contract import inputs
        self.execute()
        before = inputs(self.repo, self.native.work())['code_snapshot']
        draft = self.native.check('lifecycle', 'report-draft', '--log', 'openspec/managed.log')
        self.assertTrue(draft['report'].startswith('.orchestrator/evidence/'))
        original = (self.repo / draft['report']).read_bytes()
        rc, result = self.native.fixture.cli('lifecycle', 'report-record', '--draft', draft['report'], '--input', '-', payload={
            'checks': [{'id': item['id'], 'status': 'passed'} for item in draft['draft']['checks']]})
        self.assertEqual(0, rc, result)
        self.assertNotEqual(draft['report'], result['report'])
        self.assertEqual(original, (self.repo / draft['report']).read_bytes())
        self.assertEqual(before, inputs(self.repo, self.native.work())['code_snapshot'])
        self.native.check('lifecycle', 'bind', '--report', result['report'])
        self.native.check('verify')
        self.native.check('done')

    def test_product_and_provider_runtime_configuration_remain_inputs(self):
        from scripts.lifecycle_contract import inputs
        from scripts.cao_work_store import save_work
        path = self.repo / 'openspec/runtime-config.yaml'
        path.write_text('enabled: true\n')
        work = self.native.work()
        work['sdd']['workflow'] = {'artifacts': ['openspec/runtime-config.yaml']}
        save_work(self.repo, work)
        before = inputs(self.repo, self.native.work())['code_snapshot']
        path.write_text('enabled: false\n')
        self.assertNotEqual(before, inputs(self.repo, self.native.work())['code_snapshot'])

    def test_binding_native_field_mapping_preserves_bytes_and_real_receipt_requirement(self):
        source = self.repo / 'openspec/provider-result.json'
        source.write_text(json.dumps({'delivery': {'state': 'passed'}, 'acceptance': {'registration': 'passed'}}))
        original = source.read_bytes()
        from scripts.cao_work_store import save_work
        work = self.native.work()
        # Retained criterion metadata from an older Work does not cause a
        # separate executor run; native receipt mapping must still cover it.
        from scripts.sdd_acceptance_policy import normalize_declaration
        work['sdd']['acceptance'] = {'declaration': normalize_declaration({
            'spec': 'openspec/spec.md', 'criteria': [{'id': 'AC-1', 'source': 'openspec/spec.md',
                'kind': 'requirement', 'description': 'Native registration acceptance'}],
            'executor': {'mode': 'command', 'entrypoint': 'python preparation_suite.py'}, 'outputs': []})}
        work['path_assessment']['required_gates'].append('sdd_acceptance')
        save_work(self.repo, work)
        self.execute()
        from scripts.native_execution import receipts
        reference = receipts(self.native.work())[-1]['reports'][0]
        mapping = {'outcome': '/delivery/state', 'checks': [{'id': 'registration',
            'description': 'Original native registration criterion', 'status': '/acceptance/registration',
            'criterion_id': 'AC-1', 'gates': ['sdd_acceptance'], 'evidence': [reference]}]}
        rc, result = self.native.fixture.cli('lifecycle', 'bind', '--report', 'openspec/provider-result.json',
                                          '--mapping', '-', payload=mapping)
        self.assertEqual(0, rc, result)
        self.assertEqual(original, source.read_bytes())
        self.native.check('conformance', 'check')
        self.native.check('verify')
        self.native.check('done')

    def test_unknown_native_format_is_not_promoted_to_success(self):
        path = self.repo / 'openspec/unknown.json'
        path.write_text('{"result":{"message":"complete-ish"}}')
        rc, result = self.native.fixture.cli('lifecycle', 'bind', '--report', 'openspec/unknown.json',
            '--mapping', '-', payload={'outcome': '/result/message'})
        self.assertEqual(2, rc, result)

    def test_real_success_receipt_cannot_override_failed_source_or_wrong_work(self):
        bodies = [({'status': 'failed', 'result': {'state': 'passed'}, 'acceptance': 'passed'}, '/result/state', '/acceptance'),
                  ([{'work_id': 'other', 'status': 'passed', 'result': {'state': 'passed'}, 'acceptance': 'passed'}], '/0/result/state', '/0/acceptance')]
        for index, (body, _, _) in enumerate(bodies):
            (self.repo / f'openspec/rejected-{index}.json').write_text(json.dumps(body))
        self.execute()
        from scripts.native_execution import receipts
        reference = receipts(self.native.work())[-1]['reports'][0]
        for index, (_, outcome, check) in enumerate(bodies):
            with self.subTest(index=index):
                mapping = {'outcome': outcome, 'checks': [{'id': 'native', 'description': 'Native criterion',
                    'status': check, 'gates': ['verification'], 'evidence': [reference]}]}
                rc, result = self.native.fixture.cli('lifecycle', 'bind', '--report', f'openspec/rejected-{index}.json',
                                                  '--mapping', '-', payload=mapping)
                self.assertEqual(2, rc, result)
                self.assertEqual('active', self.native.work()['status'])

    def test_revision_cannot_replace_receipts_or_hide_source_changes(self):
        self.execute()
        draft = self.native.check('lifecycle', 'report-draft', '--log', 'openspec/managed.log')
        rc, _ = self.native.fixture.cli('lifecycle', 'report-record', '--draft', draft['report'], '--input', '-',
                                       payload={'code_snapshot': 'forged', 'checks': []})
        self.assertEqual(2, rc)

        (self.repo / 'feature.py').write_text('print("changed")\n')
        rc, _ = self.native.fixture.cli('lifecycle', 'report-record', '--draft', draft['report'], '--input', '-',
                                       payload={'checks': [{'id': item['id'], 'status': 'passed'} for item in draft['draft']['checks']]})
        self.assertEqual(2, rc)

    def test_managed_path_requires_own_registry_and_rejects_symlink_redirection(self):
        from scripts.derived_evidence import resolve
        from scripts.cao_work_store import save_work
        work = self.native.work()
        name = f'.orchestrator/evidence/{work["id"]}/0/event-' + 'a' * 32 + '.json'
        with self.assertRaisesRegex(ValueError, 'UNREGISTERED'):
            resolve(self.repo, work, name)
        work['sdd']['derived_evidence_outputs'] = [name]
        target = self.repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(self.repo / 'openspec/spec.md')
        with self.assertRaisesRegex(ValueError, 'SYMLINK'):
            resolve(self.repo, work, name)

    def test_standard_receipt_navigation_prepares_all_native_check_judgments(self):
        self.execute()
        from scripts.native_execution import receipts, execution_guidance
        work = self.native.work()
        work['path_assessment']['required_gates'].append('sdd_acceptance')
        commands = execution_guidance(self.repo, work, receipts(work)[-1], fresh=True, readiness={'ready': True})
        self.assertIn('report-draft', commands[0]['argv'])

    def mapping_fixture(self):
        path = self.repo / 'openspec/retry-map.json'
        path.write_text('{"delivery":{"main":"passed","alternate":"passed"},"check":"passed"}')
        self.execute()
        from scripts.native_execution import receipts
        reference = receipts(self.native.work())[-1]['reports'][0]
        return {'outcome': '/delivery/main', 'checks': [{'id': 'native', 'description': 'Native criterion',
            'status': '/check', 'gates': ['verification'], 'evidence': [reference]}]}

    def test_corrected_stdin_mapping_can_recover_paused_report_retries(self):
        mapping = self.mapping_fixture()
        for _ in range(3):
            rc, _ = self.native.fixture.cli('lifecycle', 'bind', '--report', 'openspec/retry-map.json', '--mapping', '-',
                                           payload={**mapping, 'outcome': '/missing'})
            self.assertEqual(2, rc)
        rc, result = self.native.fixture.cli('lifecycle', 'bind', '--report', 'openspec/retry-map.json', '--mapping', '-', payload=mapping)
        self.assertEqual(0, rc, result)

    def test_semantic_mapping_change_is_recorded_even_when_result_matches(self):
        mapping = self.mapping_fixture()
        for outcome in ('/delivery/main', '/delivery/alternate'):
            rc, result = self.native.fixture.cli('lifecycle', 'bind', '--report', 'openspec/retry-map.json', '--mapping', '-',
                                               payload={**mapping, 'outcome': outcome})
            self.assertEqual(0, rc, result)
        saved = self.native.work()['sdd']['completion_evidence']['report_mappings']['openspec/retry-map.json']
        self.assertEqual('/delivery/alternate', saved['outcome'])

    def test_mapping_cannot_replace_corrupt_original_reference(self):
        source = self.repo / 'openspec/corrupt.json'
        source.write_text(json.dumps({'status': 'passed', 'checks': [{'id': 'original',
            'description': 'Native criterion', 'status': 'passed', 'gates': ['verification'],
            'evidence': [{'path': 'openspec/spec.md', 'sha256': '0' * 64}]}]}))
        self.execute()
        from scripts.native_execution import receipts
        reference = receipts(self.native.work())[-1]['reports'][0]
        rc, result = self.native.fixture.cli('lifecycle', 'bind', '--report', 'openspec/corrupt.json',
            '--mapping', '-', payload={'outcome': '/status', 'checks': [{'id': 'replacement',
                'description': 'Mapped criterion', 'status': '/status', 'gates': ['verification'], 'evidence': [reference]}]})
        self.assertEqual(2, rc, result)
        self.assertIn('REFERENCE_CHANGED', result['error'])

    def test_managed_report_covers_declared_acceptance_criteria(self):
        from scripts.cao_work_store import save_work
        from scripts.sdd_acceptance_policy import normalize_declaration
        work = self.native.work()
        work['sdd']['acceptance'] = {'declaration': normalize_declaration({
            'spec': 'openspec/spec.md', 'criteria': [{'id': 'AC-1', 'source': 'openspec/spec.md',
                'kind': 'requirement', 'description': 'Native registration acceptance'}],
            'executor': {'mode': 'command', 'entrypoint': 'python preparation_suite.py'}, 'outputs': []})}
        work['path_assessment']['required_gates'].append('sdd_acceptance')
        save_work(self.repo, work)
        self.test_managed_draft_and_immutable_revision_do_not_change_code_snapshot()
