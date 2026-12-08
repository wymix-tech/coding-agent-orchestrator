"""Explicit policy changes preserve historical facts and recover interrupted writes."""
from copy import deepcopy
from unittest.mock import patch

from tests.repair_helpers import RepairCase


class OrchestrationPolicyTests(RepairCase):
    def policy(self):
        from scripts import orchestration_policy
        return orchestration_policy

    def legacy(self):
        from scripts.cao_work_store import load_work, save_work
        wid = self.start()
        work = load_work(self.repo, wid)
        work.pop('orchestration_policy', None)
        work['sdd']['workflow'] = {'unverified': {'allowed': True, 'reason': 'historical gap'}}
        save_work(self.repo, work)
        return work

    def test_absent_policy_does_not_upgrade_history(self):
        work = {'id': 'historical', 'lifecycle_contract': 2}
        self.assertEqual('legacy', self.policy().version(work))
        self.assertFalse(self.policy().enabled(work))
        self.assertNotIn('orchestration_policy', work)
        with self.assertRaisesRegex(ValueError, 'UNSUPPORTED'):
            self.policy().version({'orchestration_policy': 'future'})

    def test_new_work_uses_provider_owned_policy(self):
        import json
        path = self.repo / '.orchestrator/config.json'
        cfg = json.loads(path.read_text())
        cfg.pop('orchestration_policy', None)
        path.write_text(json.dumps(cfg))
        wid = self.start()
        self.assertEqual('provider-owned-v1', self.read_work(wid)['orchestration_policy'])

    def test_preflight_and_cli_check_are_readonly(self):
        work = self.legacy()
        before = {str(p): p.read_bytes() for p in self.repo.rglob('*') if p.is_file()}
        self.assertTrue(self.policy().preflight(self.repo, work)['eligible'])
        rc, out = self.run_cli('orchestration', 'migrate', '--work', work['id'], '--check')
        self.assertEqual(0, rc, out)
        self.assertEqual(before, {str(p): p.read_bytes() for p in self.repo.rglob('*') if p.is_file()})

    def test_migrate_preserves_facts_and_rollback_refuses_progress(self):
        from scripts.cao_work_store import load_work, save_work
        work = self.legacy()
        original = deepcopy(work)
        result = self.policy().migrate(self.repo, work)
        self.assertEqual('migrated', result['status'])
        current = load_work(self.repo, work['id'])
        self.assertEqual(original['sdd'], current['sdd'])
        self.assertEqual(original['lifecycle_contract'], current['lifecycle_contract'])
        current['resume']['summary'] = 'later progress'
        save_work(self.repo, current)
        with self.assertRaisesRegex(ValueError, 'PROGRESS_CHANGED'):
            self.policy().rollback(self.repo, current)

    def test_rollback_and_interrupted_write_reuse_checkpoint(self):
        from scripts.cao_work_store import load_work
        work = self.legacy()
        with patch('scripts.cao_work_store.save_work', side_effect=OSError('interrupted')):
            with self.assertRaises(OSError):
                self.policy().migrate(self.repo, work)
        first = list((self.repo / '.orchestrator/orchestration/migrations').rglob('*.json'))
        self.assertEqual(1, len(first))
        result = self.policy().migrate(self.repo, load_work(self.repo, work['id']))
        self.assertEqual('migrated', result['status'])
        self.assertEqual(first, list((self.repo / '.orchestrator/orchestration/migrations').rglob('*.json')))
        restored = self.policy().rollback(self.repo, load_work(self.repo, work['id']))
        self.assertEqual('rolled_back', restored['status'])
        self.assertFalse(self.policy().enabled(load_work(self.repo, work['id'])))

    def test_completed_work_is_not_migrated(self):
        from scripts.cao_work_store import save_work
        work = self.legacy()
        work['status'] = 'completed'
        save_work(self.repo, work)
        with self.assertRaisesRegex(ValueError, 'ACTIVE_OR_SUSPENDED'):
            self.policy().migrate(self.repo, work)

    def test_migration_after_rollback_uses_the_new_checkpoint(self):
        from scripts.cao_work_store import load_work
        work = self.legacy()
        first = self.policy().migrate(self.repo, work)
        self.policy().rollback(self.repo, load_work(self.repo, work['id']))
        second = self.policy().migrate(self.repo, load_work(self.repo, work['id']))
        self.assertNotEqual(first['journal'], second['journal'])
        rc, out = self.run_cli('orchestration', 'rollback', '--work', work['id'], '--check')
        self.assertEqual(0, rc, out)

    def test_committed_work_with_unsealed_journal_recovers_without_rewriting(self):
        from scripts.cao_work_store import load_work
        work = self.legacy()
        from scripts.state_store import atomic_json
        def fail_seal(path, value):
            if value.get('status') == 'committed':
                raise OSError('seal interrupted')
            return atomic_json(path, value)
        with patch('scripts.orchestration_policy.atomic_json', side_effect=fail_seal):
            with self.assertRaises(OSError):
                self.policy().migrate(self.repo, work)
        committed = load_work(self.repo, work['id'])
        result = self.policy().migrate(self.repo, committed)
        self.assertEqual('unchanged', result['status'])
        self.assertEqual(committed, load_work(self.repo, work['id']))

    def test_suspended_failure_and_pending_run_survive_migration(self):
        from scripts.cao_work_store import load_work, save_work
        from scripts.runtime_store import start_run
        work = self.legacy()
        work['status'] = 'suspended'
        work['verification'] = {'status': 'failed', 'run_id': 'previous-failure', 'results': [{'status': 'failed'}]}
        save_work(self.repo, work)
        start_run(self.repo, work['id'], 'unresolved-run', 'verification', {}, generation=work.get('execution_generation', 0))
        before = deepcopy(load_work(self.repo, work['id']))
        self.policy().migrate(self.repo, before)
        after = load_work(self.repo, work['id'])
        for key in ('status', 'verification', 'sdd', 'requirement', 'resume'):
            self.assertEqual(before[key], after[key])
        from scripts.runtime_conflicts import observations
        self.assertTrue(any(row['id'] == 'unresolved-run' for row in observations(self.repo, after)))
        self.assertEqual('unchanged', self.policy().migrate(self.repo, after)['status'])
