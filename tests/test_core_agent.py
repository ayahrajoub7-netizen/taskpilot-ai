"""Offline unit tests for TaskPilot AI's core agent.
Run from the repository root: python -m unittest discover -s tests -p test_core_agent.py -v
Gemini and the dispatcher are mocked; no API calls or database writes occur.
"""
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock, patch

from google.genai import types
from agent.core import AgentSession

SCHEMAS = [
    {"name": "get_task", "description": "Get a task by ID", "parameters": {
        "type": "object", "properties": {"task_id": {"type": "integer"}},
        "required": ["task_id"]}},
    {"name": "delete_task", "description": "Request approved deletion", "parameters": {
        "type": "object", "properties": {"task_id": {"type": "integer"}},
        "required": ["task_id"]}},
]
TASK = {"id": 7, "title": "Test task", "priority": "low", "status": "pending"}
PENDING = {"action_id": "test-action", "tool": "delete_task", "arguments": {"task_id": 7}}


def model_reply(text=None, tool=None):
    calls = []
    if tool:
        call = types.FunctionCall(name=tool, args={"task_id": 7})
        calls = [call]
        parts = [types.Part(function_call=call)]
    else:
        parts = [types.Part.from_text(text=text or "Done")]
    return SimpleNamespace(
        candidates=[SimpleNamespace(content=types.Content(role="model", parts=parts))],
        function_calls=calls,
        text=text,
        usage_metadata=None,
    )


def outcome(status, result=None):
    return {"ok": True, "data": {"status": status, "result": result}, "error": None}


class CoreAgentTests(unittest.TestCase):
    def setUp(self):
        for target, kwargs in [
            ("agent.core.ToolDispatcher", {"side_effect": lambda: Mock()}),
            ("agent.core.get_tool_schemas", {"return_value": deepcopy(SCHEMAS)}),
            ("agent.core.genai.Client", {}),
            ("agent.core.time.sleep", {}),
        ]:
            patcher = patch(target, **kwargs)
            mock = patcher.start()
            self.addCleanup(patcher.stop)
            if target == "agent.core.genai.Client":
                self.client = mock.return_value
        self.agent = AgentSession()
        self.generate = self.client.models.generate_content
        self.dispatcher = self.agent.dispatcher

    def request_delete(self):
        self.generate.side_effect = None
        self.generate.return_value = model_reply(tool="delete_task")
        self.dispatcher.dispatch.return_value = {
            "ok": True, "data": {"status": "awaiting_approval",
            "pending_action": deepcopy(PENDING), "preview": deepcopy(TASK)}, "error": None,
        }
        result = self.agent.start("Delete task 7")
        self.assertEqual(result["status"], "awaiting_approval")
        self.assertEqual(result["pending_action"], PENDING)
        self.dispatcher.resolve_approval.assert_not_called()
        return result

    def test_read_tool_and_final_response(self):
        self.generate.side_effect = [model_reply(tool="get_task"), model_reply("Task 7 found.")]
        self.dispatcher.dispatch.return_value = {"ok": True, "data": deepcopy(TASK), "error": None}
        result = self.agent.start("Get task 7")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["message"], "Task 7 found.")
        self.dispatcher.dispatch.assert_called_once_with("get_task", {"task_id": 7})
        self.assertEqual(result["trace"][0]["status"], "success")

    def test_retry_recovers(self):
        self.generate.side_effect = [RuntimeError("Cannot send a request, as the client has been closed."), model_reply("Recovered")]
        result = self.agent.start("List tasks")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(self.generate.call_count, 2)
        self.dispatcher.dispatch.assert_not_called()

    def test_retry_exhaustion(self):
        self.generate.side_effect = RuntimeError("Cannot send a request, as the client has been closed.")
        result = self.agent.start("List tasks")
        self.assertEqual(result["status"], "error")
        self.assertEqual(self.generate.call_count, 3)
        self.assertEqual(result["trace"], [])
        self.dispatcher.dispatch.assert_not_called()

    def test_invalid_id_preserves_pending_action(self):
        self.request_delete()
        result = self.agent.approve("wrong-id", True)
        self.assertEqual(result["status"], "awaiting_approval")
        self.assertEqual(result["pending_action"], PENDING)
        self.dispatcher.resolve_approval.assert_not_called()

    def test_rejection_and_replay(self):
        self.request_delete()
        self.dispatcher.resolve_approval.return_value = outcome("rejected")
        result = self.agent.approve(PENDING["action_id"], False)
        self.assertEqual(result["trace"][-1]["status"], "rejected")
        self.assertIsNone(result["pending_action"])
        replay = self.agent.approve(PENDING["action_id"], True)
        self.assertEqual(replay["status"], "error")
        self.dispatcher.resolve_approval.assert_called_once_with(PENDING["action_id"], False)

    def test_session_isolation(self):
        self.request_delete()
        other = AgentSession()
        self.assertIsNot(self.dispatcher, other.dispatcher)
        result = other.approve(PENDING["action_id"], True)
        self.assertEqual(result["status"], "error")
        other.dispatcher.resolve_approval.assert_not_called()
        self.dispatcher.resolve_approval.assert_not_called()

    def test_expired_approval_response(self):
        self.request_delete()
        self.dispatcher.resolve_approval.return_value = {
            "ok": False, "data": None, "error": {"code": "expired", "message": "Approval expired."},
        }
        result = self.agent.approve(PENDING["action_id"], True)
        self.assertEqual(result["status"], "error")
        self.assertIsNone(result["pending_action"])
        self.assertEqual(result["trace"][-1]["status"], "error")

    def test_approval_continuation(self):
        self.request_delete()
        self.dispatcher.resolve_approval.return_value = outcome("completed", {"deleted_task_id": 7})
        self.generate.return_value = model_reply("Task deleted.")
        result = self.agent.approve(PENDING["action_id"], True)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["trace"][-1]["status"], "approved")
        self.assertIsNone(result["pending_action"])
        self.dispatcher.resolve_approval.assert_called_once_with(PENDING["action_id"], True)
        self.dispatcher.dispatch.assert_called_once()
        self.assertEqual(self.generate.call_count, 2)

    def test_failure_after_write_does_not_repeat_write(self):
        self.request_delete()
        self.dispatcher.resolve_approval.return_value = outcome("completed", {"deleted_task_id": 7})
        self.generate.side_effect = RuntimeError("Cannot send a request, as the client has been closed.")
        result = self.agent.approve(PENDING["action_id"], True)
        self.assertEqual(result["status"], "error")
        self.assertIn("delete_task", result["message"])
        self.assertEqual(result["trace"][-1]["status"], "approved")
        self.dispatcher.resolve_approval.assert_called_once_with(PENDING["action_id"], True)
        self.dispatcher.dispatch.assert_called_once()
        self.assertEqual(self.generate.call_count, 4)


if __name__ == "__main__":
    unittest.main()
