"""UI tests for app.py using Streamlit's AppTest (no browser needed).

All tests run in demo mode (TASKPILOT_UI_DEMO=1), so they check the UI flow only.
They never import the real agent and never call the Gemini API.
"""
import os
import unittest
from unittest import mock

from streamlit.testing.v1 import AppTest

from frontend import demo_agent

try:  # the real agent exists once feature/agent is merged
    import agent.core as real_agent
except Exception:
    real_agent = None
REAL_SESSION_KEY = getattr(real_agent, "SESSION_KEY", None)

APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app.py")


class FrontendTest(unittest.TestCase):
    def setUp(self):
        self.old_demo = os.environ.get("TASKPILOT_UI_DEMO")
        os.environ["TASKPILOT_UI_DEMO"] = "1"

    def tearDown(self):
        if self.old_demo is None:
            os.environ.pop("TASKPILOT_UI_DEMO", None)
        else:
            os.environ["TASKPILOT_UI_DEMO"] = self.old_demo

    def run_task(self, text):
        at = AppTest.from_file(APP, default_timeout=30).run()
        at.text_area(key="request_input").input(text).run()
        at.button(key="run_button").click().run()
        self.assertFalse(at.exception)
        return at

    def decision_button(self, at, prefix):
        return next(b for b in at.button if b.key and b.key.startswith(prefix))

    def test_read_only_task_completes_without_approval(self):
        at = self.run_task("Show my pending tasks ordered by deadline.")
        self.assertEqual(at.session_state["workflow"]["last"]["status"], "completed")
        self.assertFalse([b for b in at.button if b.key and b.key.startswith("approve_")])

    def test_write_waits_for_approval_then_runs(self):
        at = self.run_task("Add a task: Finish SWE015 report, deadline 2026-12-06")
        self.assertEqual(at.session_state["workflow"]["last"]["status"], "awaiting_approval")
        self.assertTrue(at.button(key="run_button").disabled)  # no new task while waiting
        self.decision_button(at, "approve_").click().run()
        self.assertFalse(at.exception)
        workflow = at.session_state["workflow"]
        self.assertEqual(workflow["last"]["status"], "completed")
        self.assertEqual(workflow["seen"][-1]["status"], "ok")
        self.assertEqual(len(at.session_state["history"]), 1)

    def test_reject_does_not_execute(self):
        at = self.run_task("Delete the task 'Prepare presentation'.")
        self.decision_button(at, "reject_").click().run()
        self.assertFalse(at.exception)
        workflow = at.session_state["workflow"]
        self.assertEqual(workflow["seen"][-1]["status"], "rejected")
        self.assertIn("Nothing was changed", workflow["last"]["message"])

    def test_tool_error_is_shown_not_crashed(self):
        at = self.run_task("Make the tool fail on purpose")
        self.assertEqual(at.session_state["workflow"]["last"]["status"], "error")
        self.assertTrue(at.error)

    def test_agent_exception_is_shown_not_crashed(self):
        with mock.patch("frontend.demo_agent.run_agent", side_effect=RuntimeError("boom")):
            at = self.run_task("List tasks")
        self.assertEqual(at.session_state["workflow"]["last"]["status"], "error")
        self.assertIn("RuntimeError", at.session_state["workflow"]["last"]["message"])

    def test_preview_and_tokens_are_shown(self):
        result = {
            "status": "awaiting_approval", "message": "Please approve or reject delete_task.",
            "trace": [{"tool": "delete_task", "arguments": {"task_id": 2},
                       "result_summary": "Human approval is required.",
                       "status": "awaiting_approval", "elapsed_ms": 1}],
            "pending_action": {"action_id": "abc", "tool": "delete_task",
                               "arguments": {"task_id": 2}},
            "preview": {"id": 2, "title": "Prepare presentation"},
            "usage": {"total_tokens": 1234},
        }
        with mock.patch("frontend.demo_agent.run_agent", return_value=result):
            at = self.run_task("Delete task 2")
        self.assertIn("Current data that will change", [c.value for c in at.caption])
        self.assertIn("Tokens used", [m.label for m in at.metric])

    def test_clear_session_resets_agent_and_drops_pending_approval(self):
        at = self.run_task("Delete the task 'Prepare presentation'.")
        old_id = at.session_state["workflow"]["last"]["pending_action"]["action_id"]
        self.assertIn(old_id, at.session_state[demo_agent.SESSION_KEY])

        at.button(key="clear_session").click().run()
        self.assertFalse(at.exception)
        self.assertIsNone(at.session_state["workflow"])
        self.assertNotIn(demo_agent.SESSION_KEY, at.session_state)  # agent session gone
        self.assertFalse(at.button(key="run_button").disabled)

        # A new request starts a fresh agent session; the old approval is not there.
        at.text_area(key="request_input").input("Add a task: Gym").run()
        at.button(key="run_button").click().run()
        new_id = at.session_state["workflow"]["last"]["pending_action"]["action_id"]
        self.assertEqual(set(at.session_state[demo_agent.SESSION_KEY]), {new_id})

    @unittest.skipUnless(REAL_SESSION_KEY, "real agent (agent.core.SESSION_KEY) not merged yet")
    def test_clear_session_resets_real_agent_session(self):
        os.environ["TASKPILOT_UI_DEMO"] = "0"
        at = AppTest.from_file(APP, default_timeout=30)
        at.session_state[REAL_SESSION_KEY] = "old agent session with a pending approval"
        at.run()
        at.button(key="clear_session").click().run()
        self.assertFalse(at.exception)
        self.assertNotIn(REAL_SESSION_KEY, at.session_state)  # no Gemini call is made


if __name__ == "__main__":
    unittest.main()
