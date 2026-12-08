"""The removed controller is a diagnostic surface, never a second review workflow."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.project_installation import install

ROOT = Path(__file__).resolve().parents[1]


class RetiredReviewCommands(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repo = Path(temporary.name)
        install(self.repo, apply=True)
        self.env = dict(os.environ)
        for key in ('CAO_HOST', 'PI_SESSION_ID', 'CODEX_THREAD_ID', 'CLAUDE_SESSION_ID', 'CAO_FORWARDED_ROOT'):
            self.env.pop(key, None)

    def invoke(self, *args, payload=None):
        process = subprocess.run([sys.executable, str(ROOT / 'scripts/cao.py'), *args, '--repo', str(self.repo)],
                                 input=json.dumps(payload) if payload else None, capture_output=True,
                                 text=True, env=self.env, timeout=30)
        self.assertTrue(process.stdout, process.stderr)
        return process.returncode, json.loads(process.stdout)

    def test_all_retired_controls_accept_old_arguments_only_to_explain_retirement(self):
        actions = ('begin', 'attach', 'submit', 'classify', 'resolve', 'prepare', 'launch', 'findings',
                   'import', 'check', 'draft', 'classify-batch', 'loopback', 'recover', 'resume',
                   'resolution-draft', 'report-check', 'report-prepare', 'report-update', 'amend')
        before = {p.relative_to(self.repo).as_posix(): p.read_bytes()
                  for p in (self.repo / '.orchestrator').rglob('*') if p.is_file()}
        for action in actions:
            with self.subTest(action=action):
                code, out = self.invoke('sdd', 'review', action, '--work', 'old-work', '--layer', 'edge',
                                        '--instructions', 'missing.md', '--model', 'arbitrary', '--report', 'missing.json')
                self.assertEqual(code, 2, out)
                self.assertEqual(out['error'], 'SDD_REVIEW_EXECUTION_CONTROL_RETIRED')
                self.assertIn('record', str(out))
        after = {p.relative_to(self.repo).as_posix(): p.read_bytes()
                 for p in (self.repo / '.orchestrator').rglob('*') if p.is_file()}
        self.assertEqual(before, after)

    def test_review_delegation_needs_no_coordinator_ticket_or_agent_contract(self):
        # No active Work, observed coordinator, model or CAO adapter manifest is
        # needed to let a Host choose its own reviewer task and retry it.
        for task in ('Review with any Host supported model', 'Review again after the Host rejected concurrency'):
            code, out = self.invoke('host-event', '--host', 'pi', payload={
                'event': 'pre_tool', 'session_id': 'unregistered-parent', 'toolName': 'subagent',
                'input': {'agent': 'custom-reviewer', 'task': task, 'async': True}})
            self.assertEqual(code, 0, out)
            self.assertEqual(out['decision'], 'allow', out)
        self.assertFalse((self.repo / '.orchestrator/review-records').exists())
        self.assertFalse((self.repo / '.orchestrator/review-bundles').exists())
