"""Visible choices bind to exact questions; architecture is not a setup rule."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts.project_context import ROOT
from scripts.project_sources import observe_question, user_evidence
from scripts import project_architecture as arch, setup_navigation


class ProjectChoiceContract(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)

    def question(self, questions, *, host='pi', session='s', call='choice'):
        observe_question(self.repo, {'toolName': 'ask_user_question', 'toolCallId': call,
                         'input': {'questions': questions}}, 'pre_tool', host, session)

    def answer(self, answers, *, host='pi', session='s', call='choice', **fields):
        observe_question(self.repo, {'toolName': 'ask_user_question', 'toolCallId': call,
                         'details': {'answers': answers}, **fields}, 'post_tool', host, session)

    def evidence(self):
        return [json.loads(path.read_text()) for path in (self.repo / ROOT / 'evidence').glob('user-*.json')]

    def test_same_label_in_different_questions_uses_exact_question(self):
        self.question([
            {'question': '架构风格？', 'options': [{'label': '确认', 'description': 'spring-boot-modular-ddd'}]},
            {'question': '持久化？', 'options': [{'label': '确认', 'description': 'H2'}]},
        ])
        self.answer([{'question': '架构风格？', 'selectedLabel': '确认'},
                     {'question': '持久化？', 'selectedLabel': '确认'}])
        records = self.evidence()
        self.assertEqual(2, len(records))
        architecture = next(row for row in records if row.get('question_index') == 0)
        storage = next(row for row in records if row.get('question_index') == 1)
        user_evidence(self.repo, architecture['id'], {'architecture': 'spring-boot-modular-ddd'})
        user_evidence(self.repo, storage['id'], {'storage': 'H2'})
        self.assertNotIn('H2', architecture['quote'])
        self.assertEqual('choice', architecture['tool_call_id'])

    def test_ambiguous_label_or_conflicting_question_identity_never_enriches_reply(self):
        self.question([
            {'question': 'First?', 'options': [{'label': 'Confirm', 'description': 'Java'}]},
            {'question': 'Second?', 'options': [{'label': 'Confirm', 'description': 'Python'}]},
        ])
        self.answer([{'selectedLabel': 'Confirm'},
                     {'question': 'First?', 'questionIndex': 1, 'selectedLabel': 'Confirm'}])
        for row in self.evidence():
            self.assertEqual('Confirm', row['quote'])
            with self.assertRaisesRegex(ValueError, 'FIELD_NOT_COVERED'):
                user_evidence(self.repo, row['id'], {'language': 'Python'})

    def test_colliding_tool_ids_on_foreign_host_cannot_replace_question_inputs(self):
        self.question([{'question': 'Stack?', 'options': [{'label': 'Confirm', 'description': 'Java'}]}])
        self.question([{'question': 'Stack?', 'options': [{'label': 'Confirm', 'description': 'Python'}]}], host='codex')
        self.answer([{'selectedLabel': 'Confirm'}])
        row = next(row for row in self.evidence() if row['host'] == 'pi')
        self.assertIn('Java', row['quote'])
        self.assertNotIn('Python', row['quote'])

    def test_unselected_options_and_failed_answers_do_not_authorize_stack(self):
        self.question([{'question': 'Stack?', 'options': [
            {'label': 'Java', 'description': 'Use Java and Maven'},
            {'label': 'Python', 'description': 'Use Python and uv'}]}])
        self.answer([{'selectedLabel': 'Java'}], is_error=True)
        self.assertEqual([], self.evidence())
        self.answer([{'selectedLabel': 'Java'}])
        row = self.evidence()[0]
        with self.assertRaisesRegex(ValueError, 'FIELD_NOT_COVERED'):
            user_evidence(self.repo, row['id'], {'language': 'Python'})

    def test_catalog_options_include_the_actual_rule_id(self):
        for rid, row in arch.catalog(self.repo).items():
            option = row.get('question_option') or {}
            self.assertIn(rid, option.get('description', ''), rid)
            self.assertTrue(option.get('label'), rid)

    def context(self, *, build='Maven', language='Java'):
        return {'scopes': {'root': {'paths': ['.'], 'technology': {
            'language': {'value': language, 'status': 'accepted'},
            'build_tool': {'value': build, 'status': 'accepted'},
            'test_framework': {'value': 'JUnit 5', 'status': 'accepted'},
            'framework': {'value': 'Spring Boot', 'status': 'accepted'}}}}}

    def test_missing_architecture_navigation_names_compatible_setup_rule(self):
        context = self.context()
        with patch.object(arch, 'load_context', return_value=context), \
             patch.object(setup_navigation, 'load_context', return_value=context):
            result = arch.state(self.repo, ['root'], required=True)
        self.assertIn('--rule java-maven', result['next'])
        self.assertNotIn('--rule spring-boot-modular-ddd', result['next'])

    def test_invalid_architecture_as_identity_rule_has_concrete_recovery(self):
        from scripts.project_recovery import setup_recovery
        args = SimpleNamespace(scope='root', rule='spring-boot-modular-ddd', setup_action='identity')
        with patch('scripts.project_context.load_context', return_value=self.context()), \
             patch.object(setup_navigation, 'load_context', return_value=self.context()):
            result = setup_recovery(self.repo, args, 'PROJECT_SETUP_EXPLICIT_PLAN_REQUIRED')
        self.assertIn('--rule java-maven', result['next']['instruction'])
        self.assertNotIn('without --rule', result['next']['instruction'])

    def test_unmatched_accepted_toolchain_is_not_silently_replaced(self):
        context = self.context(build='Bazel')
        with patch.object(arch, 'load_context', return_value=context), \
             patch.object(setup_navigation, 'load_context', return_value=context):
            result = arch.state(self.repo, ['root'], required=True)
        self.assertNotIn('--rule java-maven', result['next'])
        self.assertIn('explicit', result['next'])
