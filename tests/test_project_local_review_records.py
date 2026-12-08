"""Project-local runtime and informational coordinator review regressions."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import project_installation as installation
from scripts import sdd_review_records as records
from scripts.cao_work_store import save_work, load_work, work_path
from scripts.cao_instructions import install_host_adapter

ROOT = Path(__file__).resolve().parents[1]


class LocalReviewTests(unittest.TestCase):
    def setUp(self):
        identity = patch('scripts.cao_providers.host_session_identity', return_value=None)
        identity.start()
        self.addCleanup(identity.stop)
        self.temporary = tempfile.TemporaryDirectory(prefix='cao project ')
        self.addCleanup(self.temporary.cleanup)
        self.repo = Path(self.temporary.name)
        self.work = {'version': 1, 'id': 'work-1', 'title': 'Example', 'status': 'completed',
                     'requirement': {}, 'sdd': {}, 'execution': {}, 'resume': {}, 'decisions': [], 'blockers': []}
        save_work(self.repo, self.work)

    def cli(self, *args, input=None):
        env = {k: v for k, v in os.environ.items() if k not in {'CAO_HOST', 'PI_SESSION_ID', 'CODEX_THREAD_ID', 'CLAUDE_SESSION_ID', 'CAO_FORWARDED_ROOT'}}
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/cao.py'), *args, '--repo', str(self.repo)],
                                input=input, text=True, capture_output=True, env=env)
        return result, json.loads(result.stdout)

    def announce(self):
        return records.append(self.repo, self.work, {'request_id': 'round-1', 'provider': 'bmad',
            'reviews': [{'key': 'edge', 'name': 'Edge review', 'scope': 'CRUD', 'model': 'arbitrary'}]})

    def test_idempotence_and_same_second_revision_order(self):
        with patch('scripts.sdd_review_records.now', return_value=123):
            first = self.announce()
            self.assertEqual(first, self.announce())
            review = first['reviews'][0]['id']
            a = records.append(self.repo, self.work, {'request_id': 'z-result', 'status': 'completed', 'outcome': 'changes_requested', 'summary': 'fix'}, review=review)
            b = records.append(self.repo, self.work, {'request_id': 'a-result', 'status': 'completed', 'outcome': 'approved', 'summary': 'fixed'}, review=review)
        self.assertEqual(b['supersedes'], a['id'])
        self.assertEqual(records.status(self.repo, self.work)['reviews'][0]['summary'], 'fixed')
        self.assertEqual(len(records.history(self.repo, self.work)), 3)
        self.assertEqual(load_work(self.repo, self.work['id'])['status'], 'completed')

    def test_conflicting_request_does_not_overwrite(self):
        self.announce()
        with self.assertRaisesRegex(ValueError, 'REQUEST_CONFLICT'):
            records.append(self.repo, self.work, {'request_id': 'round-1', 'provider': 'bmad', 'reviews': [{'key': 'edge', 'name': 'Other', 'scope': 'CRUD'}]})
        self.assertEqual(len(records.history(self.repo, self.work)), 1)

    def test_late_failed_result_missing_reference_is_informational(self):
        row = records.append(self.repo, self.work, {'request_id': 'late', 'status': 'failed', 'summary': 'Host failed', 'references': [{'path': 'missing.md'}]}, review='late-review')
        self.assertTrue(row['late_recorded'])
        self.assertEqual(row['references'][0]['availability'], 'unavailable')
        self.assertEqual(row['provenance']['source'], 'manual')
        self.assertFalse(records.status(self.repo, self.work)['blocking'])
        self.assertEqual(records.status(self.repo, self.work)['reviews'][0]['references'][0]['availability'], 'unavailable')

    def test_known_child_cannot_write_coordinator_records(self):
        with patch('scripts.cao_providers.host_session_identity', return_value=('pi', 'child')), patch('scripts.cao_sessions.load_session', return_value={'kind': 'subagent'}):
            with self.assertRaisesRegex(ValueError, 'COORDINATOR_ONLY'):
                self.announce()
        self.assertEqual(records.history(self.repo, self.work), [])

    def test_migration_preserves_original_and_completed_state(self):
        self.work.pop('review_policy', None)
        self.work['sdd'] = {'native_reviews': {'edge': {'id': 'old', 'status': 'running', 'report': 'old.md'}},
                            'native_review_history': [{'layer': 'old-edge', 'review': {'id': 'older', 'status': 'passed'}}]}
        save_work(self.repo, self.work)
        original = work_path(self.repo, self.work['id']).read_bytes()
        self.assertTrue(records.migrate(self.repo, self.work)['changed'])
        self.assertEqual(work_path(self.repo, self.work['id']).read_bytes(), original)
        records.migrate(self.repo, self.work, apply=True)
        self.assertEqual((self.repo / '.orchestrator/backups/review-policy/work-1.json').read_bytes(), original)
        self.assertFalse(records.migrate(self.repo, self.work, apply=True)['changed'])
        self.assertEqual(self.work['status'], 'completed')
        self.assertEqual(len(records.legacy(self.work)), 2)
        self.assertEqual(records.legacy(self.work)[0]['status'], 'historical_incomplete')

    def test_missing_copy_does_not_fall_back_to_development(self):
        process, out = self.cli('status')
        self.assertEqual(process.returncode, 2)
        self.assertIn('PROJECT_CAO_INSTALL_REQUIRED', out['error'])

    def test_install_only_release_files_and_move_project(self):
        preview = installation.install(self.repo)
        self.assertFalse(preview['applied'])
        self.assertFalse((self.repo / installation.LOCAL).exists())
        installation.install(self.repo, apply=True)
        local = self.repo / installation.LOCAL
        self.assertFalse((local / 'tests').exists())
        self.assertFalse((local / '.git').exists())
        self.assertTrue((local / 'scripts/sdd_review_records.py').exists())
        # The forwarded CLI must see code loaded only in the local runtime.
        (local / 'scripts/sdd_review_records.py').write_text((local / 'scripts/sdd_review_records.py').read_text().replace("POLICY = 'coordinator-records-v1'", "POLICY = 'local-proof'"))
        process, out = self.cli('sdd', 'review', 'status', '--work', 'work-1')
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(out['review_policy'], 'local-proof')
        moved = self.repo / 'moved project'
        moved.mkdir()
        shutil.move(str(self.repo / '.agents'), moved / '.agents')
        shutil.move(str(self.repo / '.orchestrator'), moved / '.orchestrator')
        result = subprocess.run([sys.executable, str(moved / installation.LOCAL / 'scripts/cao.py'), 'sdd', 'review', 'status', '--repo', str(moved), '--work', 'work-1'], text=True, capture_output=True, cwd=moved)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)['review_policy'], 'local-proof')

    def test_symlink_install_is_rejected(self):
        target = self.repo / installation.LOCAL
        target.parent.mkdir(parents=True)
        target.symlink_to(ROOT, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'SYMLINK_FORBIDDEN'):
            installation.runtime_root(self.repo)

    def test_missing_runtime_file_is_diagnosed(self):
        installation.install(self.repo, apply=True)
        (self.repo / installation.LOCAL / 'templates/AGENTS.md').unlink()
        with self.assertRaisesRegex(ValueError, 'INSTALL_INCOMPLETE'):
            installation.runtime_root(self.repo)

    def test_corrupt_review_history_is_informational(self):
        self.announce()
        root = records.folder(self.repo, self.work)
        (root / 'broken.json').write_text('{}')
        result = records.status(self.repo, self.work)
        self.assertFalse(result['blocking'])
        self.assertIn('diagnostic', result)

    def test_update_preserves_unknown_reports_conflicts_and_backs_up(self):
        installation.install(self.repo, apply=True)
        root = self.repo / installation.LOCAL
        (root / 'local-note.md').write_text('preserve')
        (root / 'SKILL.md').write_text('local edits')
        preview = installation.install(self.repo)
        self.assertIn('SKILL.md', preview['conflicts'])
        with self.assertRaisesRegex(ValueError, 'INSTALL_CONFLICT'):
            installation.install(self.repo, apply=True)
        result = installation.install(self.repo, apply=True, adopt=True)
        self.assertEqual((root / 'local-note.md').read_text(), 'preserve')
        self.assertEqual((Path(result['backup']) / 'SKILL.md').read_text(), 'local edits')

    def test_failed_install_activation_restores_previous_copy(self):
        installation.install(self.repo, apply=True)
        root = self.repo / installation.LOCAL
        before = (root / installation.MANIFEST).read_bytes()
        original = os.replace
        def fail_activation(source, target):
            if Path(target) == root and Path(source).name.startswith('.cao-stage-'):
                raise OSError('injected activation failure')
            return original(source, target)
        with patch('scripts.project_installation.os.replace', side_effect=fail_activation):
            with self.assertRaisesRegex(OSError, 'activation failure'):
                installation.install(self.repo, apply=True)
        self.assertEqual((root / installation.MANIFEST).read_bytes(), before)
        self.assertEqual(installation.runtime_root(self.repo), root)

    def test_generated_instructions_and_hooks_survive_project_move(self):
        from scripts.cao_instructions import install_project_instruction_templates
        installation.install(self.repo, apply=True)
        for host in ('pi', 'codex', 'claude-code'):
            install_host_adapter(self.repo, host)
            install_project_instruction_templates(self.repo, host)
        for name in ('AGENTS.md', 'CLAUDE.md', '.codex/hooks.json', '.claude/settings.local.json'):
            self.assertNotIn(str(self.repo), (self.repo / name).read_text())
            self.assertIn('.agents/skills/coding-agent-orchestrator', (self.repo / name).read_text())
        moved = self.repo / 'relocated project'
        moved.mkdir()
        for name in ('.agents', '.orchestrator', '.codex', '.claude'):
            shutil.move(str(self.repo / name), moved / name)
        command = json.loads((moved / '.codex/hooks.json').read_text())['hooks']['SessionStart'][0]['hooks'][0]['command']
        result = subprocess.run(command, shell=True, cwd=moved, input='{"event":"session_start","session_id":"moved"}',
            text=True, capture_output=True, env={**os.environ, 'CAO_REPO': str(moved)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.strip(), result.stderr)

    def test_pi_registration_replaces_only_owned_entries(self):
        installation.install(self.repo, apply=True)
        settings = self.repo / '.pi/settings.json'
        settings.parent.mkdir()
        other = 'other-coding-agent-orchestrator-plugin'
        settings.write_text(json.dumps({'packages': [str(ROOT), other, '../.agents/skills/coding-agent-orchestrator'],
            'subagents': {'defaultSubagentOnlyExtensions': [str(ROOT / 'hosts/pi/coding-orchestrator.ts'), '/other/hosts/pi/coding-orchestrator.ts', 'keep.ts']}}))
        install_host_adapter(self.repo, 'pi')
        out = json.loads(settings.read_text())
        self.assertEqual(out['packages'], [other, '../.agents/skills/coding-agent-orchestrator'])
        self.assertEqual(out['subagents']['defaultSubagentOnlyExtensions'], ['/other/hosts/pi/coding-orchestrator.ts', 'keep.ts'])

    def test_install_command_updates_managed_instructions_and_preserves_custom_text(self):
        (self.repo / 'AGENTS.md').write_text('User rule\n<!-- CAO:BEGIN v2 -->\nold\n<!-- CAO:END -->\nUser tail\n')
        process, result = self.cli('project-install', '--apply', '--host', 'pi')
        self.assertEqual(process.returncode, 0, result)
        text = (self.repo / 'AGENTS.md').read_text()
        self.assertTrue(text.startswith('User rule\n'))
        self.assertTrue(text.endswith('User tail\n'))
        self.assertIn('sh .agents/skills/coding-agent-orchestrator/cao', text)
        self.assertNotIn(str(ROOT), text)
        self.assertEqual(result['instructions']['exit_code'], 0)

    def test_early_generated_footer_migrates_once_without_removing_custom_rules(self):
        from scripts.instruction_updates import EARLY_LOCAL_REVIEW_NOTE, update_instructions
        from scripts.cao_instructions import render_project_instruction
        target = self.repo / 'AGENTS.md'
        target.write_text('User rule\n<!-- CAO:BEGIN v2 -->\nold\n<!-- CAO:END -->\n\n'
                          + EARLY_LOCAL_REVIEW_NOTE + '\n\nUser tail\n')
        rendered = {'AGENTS.md': render_project_instruction(ROOT / 'templates/AGENTS.md', 'pi')}
        update_instructions(self.repo, rendered, apply=True)
        text = target.read_text()
        self.assertNotIn(EARLY_LOCAL_REVIEW_NOTE, text)
        self.assertTrue(text.endswith('\n\nUser tail\n'))
        self.assertEqual(update_instructions(self.repo, rendered, apply=True)['files'][0]['status'], 'unchanged')

    def test_user_edited_footer_is_preserved(self):
        from scripts.instruction_updates import EARLY_LOCAL_REVIEW_NOTE, update_instructions
        target = self.repo / 'AGENTS.md'
        custom = EARLY_LOCAL_REVIEW_NOTE + ' Additional project rule.\n'
        target.write_text('<!-- CAO:BEGIN v2 -->\nold\n<!-- CAO:END -->\n\n' + custom)
        update_instructions(self.repo, {'AGENTS.md': '<!-- CAO:BEGIN v2 -->\nnew\n<!-- CAO:END -->\n'}, apply=True)
        self.assertTrue(target.read_text().endswith(custom))

    def test_all_legacy_review_gates_are_informational(self):
        from scripts.cao_path import gate_state
        self.work['path_assessment'] = {'required_gates': ['implementation_review', 'security_review', 'requirements_review', 'tests', 'explicit_human_confirmation']}
        value = gate_state(self.work, False)
        self.assertEqual(value['pending'], ['tests', 'explicit_human_confirmation'])
        self.assertEqual(value['satisfied'], [])
        self.assertIn('implementation_review', value['informational'])

    def test_old_registry_and_review_dependencies_do_not_control_technical_inputs(self):
        from scripts.review_artifacts import outputs
        from scripts.evidence_domains import dependencies
        self.work['sdd'] = {'provider': 'bmad', 'native_review_dependencies': ['../../outside'],
            'native_reviews': {'edge': {'id': 'old', 'layer': 'edge',
                'report_registry': {'version': 999, 'entries': [{'path': '../../outside'}]}}}}
        self.assertIsInstance(outputs(self.repo, self.work), set)
        self.assertEqual(dependencies(self.repo, self.work), {})

    def test_stale_legacy_model_and_bindings_do_not_block(self):
        from scripts.native_obligations import review_state, review_integrity, dispatch_patch_state
        self.work['sdd'] = {'provider': 'bmad', 'native_reviews': {'edge': {'status': 'running', 'model': 'different', 'input_manifest': {'path': 'missing'}}}}
        for state in [review_state(self.repo, self.work, None), review_integrity(self.repo, self.work), dispatch_patch_state(self.repo, self.work, None)]:
            self.assertTrue(state['ready'])
            self.assertNotEqual(state.get('state'), 'passed')

    def test_no_review_layers_or_files_required_for_route(self):
        from scripts.native_contracts import resolve, validate
        root = self.repo / '_bmad/render/test'
        root.mkdir(parents=True)
        (root / 'step-02-plan.md').write_text('Continue step-03-implement.md')
        (root / 'step-03-implement.md').write_text('Implement approved scope')
        contracts = resolve(self.repo, [{'path': '_bmad/render/test/step-02-plan.md'}], 'dispatch')
        self.assertEqual(list(contracts), ['implementation'])
        validate(self.repo, {**contracts, 'review': {'path': 'missing.md', 'sha256': 'old'}, 'layers': []})

    def test_real_cli_announce_record_and_retired_control(self):
        installation.install(self.repo, apply=True)
        metadata = self.repo / 'metadata.json'
        metadata.write_text(json.dumps({'request_id': 'cli', 'provider': 'openspec', 'reviews': [{'key': 'free', 'name': 'Free', 'scope': 'scope'}]}))
        process, out = self.cli('sdd', 'review', 'announce', '--work', 'work-1', '--input', str(metadata))
        self.assertEqual(process.returncode, 0, out)
        metadata.write_text(json.dumps({'request_id': 'cli-result', 'status': 'cancelled', 'summary': 'SDD cancelled'}))
        process, result = self.cli('sdd', 'review', 'record', '--work', 'work-1', '--review', out['reviews'][0]['id'], '--input', str(metadata))
        self.assertEqual(process.returncode, 0, result)
        process, result = self.cli('sdd', 'review', 'prepare', '--work', 'work-1')
        self.assertEqual(process.returncode, 2)
        self.assertEqual(result['error'], 'SDD_REVIEW_EXECUTION_CONTROL_RETIRED')


if __name__ == '__main__':
    unittest.main()

class LocalEntrypointRecoveryTests(unittest.TestCase):
    def test_bootstrap_installs_local_runtime_without_work(self):
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run([sys.executable, str(ROOT / 'scripts/cao.py'), 'bootstrap',
                '--repo', folder, '--host', 'codex'], text=True, capture_output=True)
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            self.assertTrue((Path(folder) / installation.LOCAL / installation.MANIFEST).is_file())
            self.assertFalse(list((Path(folder) / '.orchestrator/work').glob('*.json')))

    def test_new_invocation_can_inherit_forwarded_root(self):
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)
            installation.install(repo, apply=True)
            env = dict(os.environ, CAO_FORWARDED_ROOT=str(repo / installation.LOCAL))
            result = subprocess.run([sys.executable, str(ROOT / 'scripts/cao.py'), 'language', 'show',
                '--repo', folder], text=True, capture_output=True, env=env)
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
