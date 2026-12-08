"""Replay the demo Pi initialization failures through actual CLI/host gates."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from scripts import project_architecture as arch
from scripts.setup_rules import scaffold, validate_identity

CLI = Path(__file__).resolve().parents[1] / 'scripts/cao.py'
INPUT = '.orchestrator/project/architecture-inputs/root.md'


class InitializationRecovery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(('CAO_', 'PI_', 'CLAUDE_', 'CODEX_'))}
        (self.repo / 'openspec').mkdir()
        (self.repo / 'openspec/config.yaml').write_text('context: fixture\n')
        self.call('init')
        proof = self.proof('Java Spring Boot Maven JUnit 5')
        self.call('project', 'context', 'set', '--language', 'Java', '--framework', 'Spring Boot',
                  '--build-tool', 'Maven', '--test-framework', 'JUnit 5',
                  '--source', 'user-specified', '--evidence', proof)

    def call(self, *args, payload=None, expected=0):
        result = subprocess.run([sys.executable, str(CLI), *args, '--repo', str(self.repo)],
                                input=json.dumps(payload) if payload else None,
                                text=True, capture_output=True, env=self.env, timeout=40)
        self.assertEqual(expected, result.returncode, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def event(self, event='pre_tool', **fields):
        return self.call('host-event', '--host', 'pi', payload={
            'event': event, 'session_id': 'initialization', **fields})

    def proof(self, quote):
        self.event('prompt_submit', prompt=quote)
        return next(row['id'] for row in self.call('project', 'inspect')['user_evidence']
                    if row['quote'] == quote)

    def selected(self, label, description, call):
        self.event(tool_name='ask_user_question', tool_call_id=call, tool_input={'questions': [
            {'question': '请选择', 'options': [{'label': label, 'description': description}]}]})
        self.event('post_tool', tool_name='ask_user_question', tool_call_id=call,
                   details={'answers': [{'selectedLabel': label}]})
        return next(row['id'] for row in self.call('project', 'inspect')['user_evidence']
                    if row.get('tool_call_id') == call)

    def draft(self, rule='spring-boot-layered', expected=0):
        return self.call('project', 'architecture', 'draft', '--template', rule,
                         '--variable', 'source_root=src/main/java',
                         '--variable', 'test_root=src/test/java', expected=expected)

    def write_permission(self, target, **fields):
        return self.event(tool_name='write', tool_input={'path': str(target), 'content': 'proposal'}, **fields)

    def test_existing_draft_can_follow_actual_ddd_choice_without_work(self):
        self.draft()
        proof = self.selected('模块化 DDD', 'spring-boot-modular-ddd', 'architecture-choice')
        before = (self.repo / INPUT).read_text()
        error = self.draft('spring-boot-modular-ddd', expected=2)
        self.assertIn('ARCHITECTURE_DRAFT_EXISTS', error['error'])
        self.assertEqual(before, (self.repo / INPUT).read_text())
        permission = self.write_permission(self.repo / INPUT)
        self.assertEqual('allow', permission['decision'], permission)
        text = arch.catalog(self.repo)['spring-boot-modular-ddd']['text']
        text = text.replace('{{scope}}', 'root').replace('{{source_root}}', 'src/main/java')
        text = text.replace('{{test_root}}', 'src/test/java')
        (self.repo / INPUT).write_text(text)
        self.assertTrue(self.call('project', 'architecture', 'validate')['valid'])
        diff = self.call('project', 'architecture', 'diff')
        self.assertIn('spring-boot-modular-ddd', diff['diff'])
        result = self.call('project', 'architecture', 'apply', '--evidence', proof,
                           '--expected-sha256', diff['expected_sha256'])
        self.assertEqual('accepted', result['status'])
        self.assertEqual('spring-boot-modular-ddd', arch.parse((self.repo / result['path']).read_text())['rule_id'])
        self.assertFalse(list((self.repo / '.orchestrator/work').glob('*.json')))
        self.assertEqual('ARCHITECTURE_REVISION_CONFLICT', self.call(
            'project', 'architecture', 'apply', '--evidence', proof,
            '--expected-sha256', diff['expected_sha256'], expected=2)['error'])

    def test_duplicate_draft_names_editable_input_and_recovery_steps(self):
        self.draft()
        error = self.draft('spring-boot-modular-ddd', expected=2)['error']
        for detail in (INPUT, 'edit', 'validate', 'diff', 'apply'):
            self.assertIn(detail, error)

    def test_custom_architecture_input_is_editable_without_work(self):
        target = '.orchestrator/project/architecture/custom/acme.md'
        self.assertEqual('allow', self.write_permission(target)['decision'])

    def test_product_and_accepted_architecture_state_remain_protected(self):
        for target in ('src/main/java/Application.java', '.orchestrator/project/architecture/SKILL.md',
                       '.orchestrator/project/architecture/root/SKILL.md',
                       '.orchestrator/project/architecture/receipts/root.json',
                       '.orchestrator/project/identity/root.json', '.orchestrator/config.json'):
            with self.subTest(target=target):
                self.assertEqual('deny', self.write_permission(target)['decision'])

    def test_mixed_patch_and_child_edits_cannot_borrow_input_permission(self):
        self.draft()
        patch = ('*** Begin Patch\n*** Update File: ' + INPUT + '\n@@\n-old\n+new\n'
                 '*** Add File: src/Product.java\n+class Product {}\n*** End Patch')
        result = self.event(tool_name='apply_patch', tool_input={'patch': patch})
        self.assertEqual('deny', result['decision'])
        self.assertEqual('deny', self.write_permission(INPUT, kind='subagent')['decision'])

    def test_links_directories_and_escape_are_not_architecture_inputs(self):
        self.draft()
        original = self.repo / INPUT
        linked = original.with_name('linked.md')
        linked.symlink_to(original)
        hard = original.with_name('hard.md')
        os.link(original, hard)
        directory = original.with_name('folder.md')
        directory.mkdir()
        for target in (linked, hard, original, directory, '../outside.md'):
            with self.subTest(target=str(target)):
                self.assertFalse(arch.writable_input(self.repo, str(target)))
                self.assertEqual('deny', self.write_permission(target)['decision'])

    def test_unknown_shell_with_input_target_remains_blocked(self):
        result = self.event(tool_name='bash', tool_input={
            'command': 'python3 arbitrary.py > ' + INPUT})
        self.assertEqual('deny', result['decision'])

    def test_shell_substitutions_cannot_hide_other_writes_behind_input(self):
        for tool in ('bash', 'exec_command'):
            for command in ('printf "%s" "$(touch src/Product.java)" > ' + INPUT,
                            'echo "$(touch .orchestrator/config.json)" > ' + INPUT,
                            'echo "`touch src/Product.java`" > ' + INPUT,
                            'echo literal > ' + INPUT):
                with self.subTest(tool=tool, command=command):
                    result = self.event(tool_name=tool, tool_input={'command': command})
                    self.assertEqual('deny', result['decision'], result)

    def test_chinese_maven_display_name_is_saved_and_reused(self):
        name = '企业 OA 系统'
        proof = self.selected(name + '（建议）', '项目名称使用“' + name + '”。', 'name-choice')
        result = self.call('project', 'setup', 'identity', '--rule', 'java-maven',
                           '--field', 'name', '--value', name, '--evidence', proof)
        self.assertEqual(name, result['values']['name'])
        self.assertEqual('group_id', result['next_field'])
        self.event('session_start', reason='reload')
        resumed = self.call('project', 'setup', 'identity', '--rule', 'java-maven')
        self.assertEqual(result['values'], resumed['values'])
        self.assertEqual(proof, resumed['sources']['name']['id'])
        self.assertIn('display', resumed['field_guidance']['name'].lower())

    def test_invalid_interview_field_points_back_to_identity_not_missing_setup(self):
        proof = self.proof('bad/package')
        result = self.call('project', 'setup', 'identity', '--rule', 'java-maven',
                           '--field', 'namespace', '--value', 'bad/package', '--evidence', proof, expected=2)
        self.assertIn('project setup identity', result['next']['instruction'])
        self.assertEqual('.orchestrator/project/identity/root.json', result['diagnostics'][0]['input'])
        self.assertEqual('namespace', result['diagnostics'][0]['field'])
        self.assertFalse((self.repo / '.orchestrator/inputs/project-root/setup.json').exists())


class MavenDisplayNames(unittest.TestCase):
    def identity(self, name):
        return {'name': name, 'group_id': 'com.example', 'artifact_id': 'oa-system',
                'namespace': 'com.example.oa', 'java_version': '21',
                'junit_version': '5.12.2', 'framework_version': '3.5.16'}

    def test_display_name_round_trips_through_both_maven_manifests(self):
        for framework in (None, 'Spring Boot'):
            with self.subTest(framework=framework):
                name = '企业 OA & <员工> 系统'
                raw = scaffold('java-maven', self.identity(name), framework=framework)
                pom = next(row['content'] for row in raw['files'] if row['path'] == 'pom.xml')
                root = ET.fromstring(pom)
                self.assertEqual(name, root.find('{http://maven.apache.org/POM/4.0.0}name').text)
                self.assertFalse(any(name in row['path'] for row in raw['files']))

    def test_backslash_is_display_text_not_a_path(self):
        name = '企业 OA \\ HR'
        raw = scaffold('java-maven', self.identity(name), framework='Spring Boot')
        pom = next(row['content'] for row in raw['files'] if row['path'] == 'pom.xml')
        self.assertEqual(name, ET.fromstring(pom).find('{http://maven.apache.org/POM/4.0.0}name').text)

    def test_names_with_controls_or_surrounding_whitespace_remain_invalid(self):
        for value in (' 企业 OA', '企业 OA ', '\t企业', 'OA\x01', 'OA\ud800', 'OA\ufffe'):
            with self.subTest(value=repr(value)):
                with self.assertRaisesRegex(ValueError, 'PROJECT_IDENTITY_'):
                    validate_identity('java-maven', {'name': value}, partial=True)

    def test_technical_names_keep_existing_validation(self):
        for field in ('artifact_id', 'group_id', 'namespace'):
            with self.subTest(field=field):
                with self.assertRaisesRegex(ValueError, 'PROJECT_IDENTITY_INVALID'):
                    validate_identity('java-maven', {field: '企业 OA'}, partial=True)
        for rule in ('java-gradle', 'node-test', 'python-unittest'):
            with self.subTest(rule=rule):
                with self.assertRaisesRegex(ValueError, 'PROJECT_IDENTITY_INVALID'):
                    validate_identity(rule, {'name': '企业 OA'}, partial=True)
