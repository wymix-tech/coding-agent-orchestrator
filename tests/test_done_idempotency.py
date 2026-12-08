"""Repeated completion acknowledges the stored terminal result without writes."""
import contextlib
import io
import json
from unittest import mock

from repair_helpers import RepairCase
from scripts import cao_work_commands as commands
from scripts.cao_work_store import load_work, save_work


class DoneIdempotencyTests(RepairCase):
    def completed_work(self):
        wid = self.start()
        work = load_work(self.repo, wid)
        work.update(status="completed", completed_at="2026-11-11T07:18:00Z",
                    completion_result={"ready": True, "reason": "original result"})
        work["execution"]["step"] = "done"
        save_work(self.repo, work)
        return wid, work

    def invoke(self, wid=None):
        args = type("Args", (), {"repo": str(self.repo), "work": wid})()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            rc = commands.cmd_done(args)
        return rc, json.loads(output.getvalue())

    def snapshot(self):
        return {str(p.relative_to(self.repo)): p.read_bytes()
                for p in (self.repo / ".orchestrator").rglob("*") if p.is_file()}

    def test_repeat_returns_original_result_without_writes_or_revalidation(self):
        wid, work = self.completed_work()
        # Even a stale index must not cause repeat completion to recover projections.
        (self.repo / ".orchestrator/index.json").write_text('{}')
        before = self.snapshot()
        with mock.patch.object(commands, "completion_status", return_value={"ready": False, "reason": "work status is completed"}) as completion, \
                mock.patch.object(commands, "sdd_transition", return_value=None) as transition, \
                mock.patch.object(commands, "observe_plan_scope") as observe, \
                mock.patch("scripts.runtime_store.record_denial", side_effect=lambda repo, work, command, result: result) as denial, \
                mock.patch("scripts.project_commands.finish_change") as finish, \
                mock.patch("scripts.project_knowledge.collect_nonblocking", return_value={}) as knowledge:
            rc, result = self.invoke(wid)
        self.assertEqual(rc, 0, result)
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "already_completed")
        self.assertEqual(result["completed_at"], work["completed_at"])
        self.assertEqual(result["completion_result"], work["completion_result"])
        self.assertEqual(result["work_item"]["id"], wid)
        self.assertEqual(self.snapshot(), before)
        for call in (completion, transition, observe, denial, finish, knowledge):
            call.assert_not_called()

    def test_no_active_work_does_not_guess_completed_work(self):
        self.completed_work()
        rc, result = self.invoke()
        self.assertEqual(rc, 2, result)
        self.assertEqual(result["error"], "COMPLETION_BLOCKED")

    def test_transition_race_returns_winner_result_without_duplicate_close(self):
        wid = self.start()
        winner = {"ready": True, "reason": "other completion"}
        def transition(repo, state, work_id):
            work = load_work(repo, work_id)
            work.update(status="completed", completed_at="winner time", completion_result=winner)
            save_work(repo, work)
            return None
        with mock.patch.object(commands, "completion_status", return_value={"ready": True}) as completion, \
                mock.patch.object(commands, "observe_plan_scope"), \
                mock.patch.object(commands, "sdd_transition", side_effect=transition), \
                mock.patch("scripts.project_commands.finish_change") as finish, \
                mock.patch("scripts.project_knowledge.collect_nonblocking", return_value={}) as knowledge, \
                mock.patch.object(commands, "queue_event") as event:
            rc, result = self.invoke(wid)
        self.assertEqual(rc, 0, result)
        self.assertEqual(result["status"], "already_completed")
        self.assertEqual(result["completion_result"], winner)
        self.assertEqual(result["completed_at"], "winner time")
        self.assertEqual(completion.call_count, 1)
        finish.assert_not_called()
        knowledge.assert_not_called()
        event.assert_not_called()

    def test_completed_continuity_prioritizes_terminal_result_over_stale_cursor(self):
        from scripts.continuity_view import view
        wid, work = self.completed_work()
        work['resume'].update(summary='Still implementing', next_native_action={'command': 'cao done'},
                              pending=['run tests'])
        result = view(work)
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['completed_at'], work['completed_at'])
        self.assertEqual(result['completion_result'], work['completion_result'])
        self.assertEqual(result['next_native_action']['command'], 'none')
        self.assertIn('completed', result['summary'].lower())
        self.assertIn('reopen', result['summary'].lower())
