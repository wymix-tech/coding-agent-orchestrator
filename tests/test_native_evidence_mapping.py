"""Native result mapping is read-only and cannot manufacture execution evidence."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


class NativeMappingTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name).resolve()
        self.work = {'id': 'work-1', 'sdd': {'provider': 'bmad'}, 'requirement': {'sha256': 'a' * 64}}

    def source(self, provider, content):
        from scripts.cao_provider_workflows import provider_output_dirs
        self.work['sdd']['provider'] = provider
        name = provider_output_dirs(provider, self.repo)[0].rstrip('/') + '/result.json'
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return name, path

    def test_unknown_prose_stays_unknown_and_unchanged(self):
        from scripts.native_evidence_mapping import map_source
        for provider in ('bmad', 'openspec', 'speckit'):
            with self.subTest(provider=provider):
                name, path = self.source(provider, json.dumps({'notes': 'Work continues; no terminal result declared.'}))
                before = path.read_bytes()
                mapped = map_source(self.repo, self.work, name)
                self.assertEqual('unknown', mapped['declared_outcome'])
                self.assertEqual(before, path.read_bytes())
                self.assertNotIn('execution', mapped)

    def test_nested_result_mapping_preserves_original_bytes(self):
        from scripts.native_evidence_mapping import map_source
        for provider in ('bmad', 'openspec', 'speckit'):
            with self.subTest(provider=provider):
                name, path = self.source(provider, json.dumps({'delivery': {'state': 'passed', 'work': 'work-1'}, 'registration': 'passed'}))
                before = path.read_bytes()
                mapped = map_source(self.repo, self.work, name, declaration={
                    'outcome': '/delivery/state', 'identities': {'work_id': '/delivery/work'},
                    'checks': [{'id': 'registration', 'description': 'Native registration acceptance',
                                'status': '/registration', 'gates': ['sdd_acceptance'], 'evidence': []}]})
                self.assertEqual('passed', mapped['declared_outcome'])
                self.assertEqual('work-1', mapped['identity']['values']['work_id'])
                self.assertEqual(before, path.read_bytes())

    def test_mapping_cannot_override_wrong_work_or_native_failure(self):
        from scripts.native_evidence_mapping import map_source
        name, _ = self.source('bmad', json.dumps({'work_id': 'other', 'result': 'passed', 'nested': 'passed'}))
        with self.assertRaisesRegex(ValueError, 'SCOPE|IDENTITY'):
            map_source(self.repo, self.work, name, declaration={'outcome': '/nested'})
        name, _ = self.source('bmad', json.dumps({'status': 'failed', 'nested': 'passed'}))
        with self.assertRaisesRegex(ValueError, 'NOT_PASSED|CONFLICT'):
            map_source(self.repo, self.work, name, declaration={'outcome': '/nested'})

    def test_outside_paths_and_symlink_sources_are_rejected(self):
        from scripts.native_evidence_mapping import map_source
        with self.assertRaises(ValueError):
            map_source(self.repo, self.work, '../outside.md')
        name, path = self.source('bmad', '{"status":"passed"}')
        link = path.with_name('linked.json')
        link.symlink_to(path)
        with self.assertRaises(ValueError):
            map_source(self.repo, self.work, link.relative_to(self.repo).as_posix())

    def test_mapping_requires_real_pointers_and_source_hash_matches(self):
        from scripts.native_evidence_mapping import map_source
        name, _ = self.source('bmad', '{"status":"passed"}')
        for mapping in ({'outcome': 'passed'}, {'source_sha256': '0' * 64, 'outcome': '/status'}):
            with self.subTest(mapping=mapping), self.assertRaises(ValueError):
                map_source(self.repo, self.work, name, declaration=mapping)

    def test_custom_result_cannot_hide_failed_canonical_metadata_or_array_identity(self):
        from scripts.native_evidence_mapping import map_source
        for body, mapping in [({'status': 'failed', 'result': {'state': 'passed'}}, {'outcome': '/result/state'}),
                              ([{'work_id': 'other', 'status': 'passed', 'result': {'state': 'passed'}}], {'outcome': '/0/result/state'}),
                              ({'result': {'state': 'passed'}, 'tests': {'failures': 1}}, {'outcome': '/result/state'})]:
            name, _ = self.source('bmad', json.dumps(body))
            with self.subTest(body=body), self.assertRaises(ValueError):
                map_source(self.repo, self.work, name, declaration=mapping)

    def test_mapping_retains_explicit_native_criterion_coverage(self):
        from scripts.native_evidence_mapping import map_source
        self.work['sdd']['acceptance'] = {'declaration': {'criteria': [{'id': 'AC-1'}]}}
        name, _ = self.source('bmad', '{"delivery":"passed","registration":"passed"}')
        result = map_source(self.repo, self.work, name, declaration={'outcome': '/delivery', 'checks': [{
            'id': 'registration', 'description': 'Native criterion', 'status': '/registration',
            'criterion_id': 'AC-1', 'gates': ['sdd_acceptance'], 'evidence': []}]})
        self.assertEqual('AC-1', result['normalized']['criterion_coverage'][0]['criterion_id'])
