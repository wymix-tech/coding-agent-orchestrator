import unittest
from scripts.cli_output import agent_view, json_bytes, AGENT_OUTPUT_BYTES


class ContinuityOutputProjection(unittest.TestCase):
    def test_list_is_lightweight_and_retains_active_work_when_truncated(self):
        rows = [{"id": str(i), "title": "work" * 80, "status": "active", "step": "implement",
                 "execution_profile": "light", "native_route": {"id": "route", "route": "direct-build"},
                 "verification": "pending", "blockers": [], "sdd": {"native_review_history": ["x" * 10000]}}
                for i in range(300)]
        result = agent_view({"ok": True, "active_work": "299", "work_items": rows})
        self.assertLessEqual(json_bytes(result), AGENT_OUTPUT_BYTES)
        self.assertEqual(300, result["work_items_total"])
        self.assertGreater(result["work_items_truncated"], 0)
        self.assertNotIn('--full-json', result['next_commands'][0]['argv'])
        self.assertEqual(['next', '--work', '299'], result['next_commands'][0]['argv'][-3:])
        active = next(row for row in result["work_items"] if row["id"] == "299")
        self.assertNotIn("sdd", active)
        self.assertEqual("299", active["next_commands"][0]["argv"][-1])
