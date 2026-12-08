"""Native unresolved-detail warnings are evidence for review, not new gates."""
import tempfile
import unittest
from pathlib import Path

from scripts import native_route
from tests import test_native_route_sync as fixtures


class SpecReadinessDiagnostics(unittest.TestCase):
    def test_unresolved_frozen_matrix_has_line_diagnostic_without_changing_spec(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            spec = repo / 'spec.md'
            text = ("---\nroute: dispatch\n---\n<frozen-after-approval>\n## Intent\n管理用户。\n"
                    '| Duplicate | 具体标识待确认 | 按确认后的业务规则拒绝 |\n</frozen-after-approval>\n')
            spec.write_text(text)
            result = native_route.validate_artifact_context(repo, spec)
            self.assertTrue(result)
            self.assertEqual('NATIVE_SPEC_UNRESOLVED_DETAIL', result[0]['code'])
            self.assertEqual('warning', result[0]['severity'])
            self.assertEqual(7, result[0]['line'])
            self.assertEqual('spec.md', result[0]['path'])
            self.assertEqual(text, spec.read_text())
            self.assertNotIn('ready', result[0])

    def test_fences_comments_inline_examples_and_non_spec_documents_do_not_trigger(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            spec = repo / 'spec.md'
            spec.write_text('---\nroute: dispatch\n---\n<frozen-after-approval>\n## Intent\n'
                            '<!-- 待确认：注释示例 -->\n```text\n字段待确认\n```\n'
                            '状态值为 `待确认` 时显示该字符串。\n</frozen-after-approval>\n')
            self.assertEqual([], native_route.validate_artifact_context(repo, spec))
            spec.write_text('# Generic documentation\n## Intent\n待确认示例，不是原生 Spec。\n')
            self.assertEqual([], native_route.validate_artifact_context(repo, spec))

    def test_native_routes_and_approval_expose_warning_without_waiving_existing_gates(self):
        case = fixtures.RouteSync()
        case.setUp()
        self.addCleanup(case.doCleanups)
        path = case.repo / case.spec
        path.write_text(path.read_text().replace('用户配置文件登录。', '用户配置文件登录；唯一标识待确认。'))
        proposed = case.propose()
        self.assertTrue(any(row['code'] == 'NATIVE_SPEC_UNRESOLVED_DETAIL' for row in proposed['diagnostics']))
        checked = case.run_cli('sdd', 'route', 'check', '--declaration', 'route.json')
        self.assertTrue(checked['ok'])
        self.assertTrue(checked['diagnostics'])
        state = case.run_cli('sdd', 'route', 'show')['state']
        self.assertEqual('NATIVE_SPEC_APPROVAL_REQUIRED', state['reason'])
        self.assertTrue(state['diagnostics'])
        approval = case.run_cli('sdd', 'approval', 'request')
        self.assertTrue(approval['diagnostics'])
        case.hook('prompt_submit', prompt='批准并继续')
        state = case.run_cli('sdd', 'route', 'show')['state']
        self.assertTrue(state['ready'], state)
        self.assertTrue(state['diagnostics'])
        self.assertEqual('allow', case.product_write()['decision'])

    def test_open_questions_remain_a_hard_native_clarification_gate(self):
        case = fixtures.RouteSync()
        case.setUp()
        self.addCleanup(case.doCleanups)
        path = case.repo / case.spec
        path.write_text(path.read_text() + '\n## Open Questions\n1. Which unique user identifier?\n')
        case.propose()
        out = case.run_cli('sdd', 'approval', 'request', expected=2)
        self.assertEqual('NATIVE_SPEC_CLARIFICATION_REQUIRED', out['error'])
