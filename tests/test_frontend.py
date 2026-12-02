"""UI tests for app.py using Streamlit's AppTest (no browser needed).

Most tests use demo mode (TASKPILOT_UI_DEMO=1), so they check the UI flow only,
not the LLM agent.
"""
import os
import unittest

from streamlit.testing.v1 import AppTest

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

    def test_real_agent_placeholder_does_not_crash(self):
        os.environ["TASKPILOT_UI_DEMO"] = "0"
        at = self.run_task("List tasks")
        self.assertIn(at.session_state["workflow"]["last"]["status"],
                      {"not_implemented", "completed", "awaiting_approval", "error"})


if __name__ == "__main__":
    unittest.main()
