"""Resume navigation preserves current Work and configured verification entries."""
from repair_helpers import RepairCase
from scripts.cao_runtime import config
from scripts.cao_requirements import requirement_files, resolve_requirement


class ResumeNavigationTests(RepairCase):
    def test_active_continue_uses_current_action_without_rebinding(self):
        wid = self.start()
        before = self.read_work(wid)
        rc, out = self.run_cli('host-event', '--host', 'pi', payload={
            'event': 'prompt_submit', 'session_id': 'resume', 'prompt': 'continue'})
        self.assertEqual(0, rc, out)
        context = out['additional_context']
        self.assertNotIn('Select the actual development request with cao start', context)
        self.assertIn('cao next', context)
        self.assertIn(config(self.repo)['verification']['scripts'][0]['command'], context)
        self.assertEqual(before.get('request_binding'), self.read_work(wid).get('request_binding'))

    def test_active_new_request_does_not_automatically_rebind(self):
        wid = self.start()
        before = self.read_work(wid)
        rc, out = self.run_cli('host-event', '--host', 'pi', payload={
            'event': 'prompt_submit', 'session_id': 'new-request', 'prompt': 'Build another product'})
        self.assertEqual(0, rc, out)
        self.assertIn('explicit', out['additional_context'])
        self.assertEqual(before.get('request_binding'), self.read_work(wid).get('request_binding'))

    def test_no_active_work_preserves_request_intake_entry(self):
        rc, out = self.run_cli('host-event', '--host', 'pi', payload={
            'event': 'prompt_submit', 'session_id': 'new', 'prompt': 'Build formatter'})
        self.assertEqual(0, rc, out)
        self.assertIn('cao start --request-source', out['additional_context'])

    def test_start_without_requirement_prioritizes_active_work_over_candidates(self):
        wid = self.start()
        (self.repo / '.orchestrator/requirements/other.md').write_text('# Another requirement\n')
        before = self.read_work(wid)
        rc, out = self.run_cli('start')
        self.assertEqual(2, rc, out)
        self.assertEqual('WORK_ITEM_ALREADY_ACTIVE', out['error'])
        self.assertEqual(wid, out['work_item']['id'])
        self.assertIn('cao next', out['next'])
        self.assertIn('next_action', out)
        self.assertIn(config(self.repo)['verification']['scripts'][0]['command'], str(out['verification_commands']))
        self.assertEqual(before, self.read_work(wid))
        rc, missing = self.run_cli('start', '--requirement', 'missing.md')
        self.assertEqual('REQUIREMENT_FILE_MISSING', missing['error'])

    def test_discovery_excludes_installed_workflows_but_explicit_paths_work(self):
        paths = ['_bmad/render/workflows/requirements.md', '_bmad/bmm/workflows/intake.md',
                 '_bmad/README.md', 'requirements/README.md', 'requirements/user.md',
                 '_bmad-output/planning-artifacts/prd.md']
        for name in paths:
            p = self.repo / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text('# Document\n')
        cfg = {'sdd': {'requirement_globs': ['_bmad/**/*.md', '_bmad-output/**/*.md', 'requirements/**/*.md']}}
        found = {p.relative_to(self.repo).as_posix() for p in requirement_files(self.repo, cfg)}
        self.assertEqual({'requirements/user.md', '_bmad-output/planning-artifacts/prd.md'}, found)
        self.assertEqual((self.repo / paths[0]).resolve(), resolve_requirement(self.repo, paths[0]))
