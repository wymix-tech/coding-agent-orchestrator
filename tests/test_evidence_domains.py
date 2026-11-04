"""Snapshot path classifications retain all files and legacy aggregate behavior."""
import unittest

from scripts.evidence_domains import classify_snapshot_paths, changed


class SnapshotDomains(unittest.TestCase):
    def test_instruction_and_sdd_paths_are_classified_without_exclusion(self):
        manifest = [
            {'path': 'AGENTS.md', 'sha256': 'root'},
            {'path': '.agents/AGENTS.md', 'sha256': 'a'},
            {'path': '.pi/extensions/cao.ts', 'sha256': 'b'},
            {'path': '_bmad/step-04-review.md', 'sha256': 'c'},
            {'path': '_bmad-output/spec.md', 'sha256': 'd'},
            {'path': '.orchestrator/config.json', 'sha256': 'e'},
            {'path': 'references/native-lifecycle.md', 'sha256': 'f'},
            {'path': 'src/login.py', 'sha256': 'g'},
        ]
        domains = classify_snapshot_paths(manifest)
        self.assertEqual(8, sum(map(len, domains.values())))
        self.assertIn('AGENTS.md', domains['agent_context'])
        self.assertIn('.agents/AGENTS.md', domains['agent_context'])
        self.assertIn('_bmad/step-04-review.md', domains['native_sdd'])
        self.assertIn('.orchestrator/config.json', domains['cao_runtime'])
        self.assertIn('src/login.py', domains['product'])

    def test_old_aggregate_receipt_does_not_stale_only_for_new_partition_metadata(self):
        product = {'src/login.py': {'sha256': 'same'}}
        old = {'product': product}
        current = {'product': product, 'snapshot_domains': {'product': product}}
        self.assertEqual([], changed(old, current)['changed_domains'])

    def test_new_partition_changes_are_reported_as_evidence_changes(self):
        old = {'product': {'src/login.py': {'sha256': 'a'}},
               'snapshot_domains': {'product': {'src/login.py': {'sha256': 'a'}}}}
        new = {'product': {'src/login.py': {'sha256': 'b'}},
               'snapshot_domains': {'product': {'src/login.py': {'sha256': 'b'}}}}
        diff = changed(old, new)
        self.assertIn('snapshot_domains', diff['changed_domains'])
        self.assertIn('native_completion', diff['affected_evidence'])


if __name__ == '__main__':
    unittest.main()
