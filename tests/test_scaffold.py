
import unittest
from unittest.mock import patch, Mock

from agent.core import run_agent, resolve_approval


class AgentInterfaceTest(unittest.TestCase):

    @patch("agent.core.API_KEY", "test-key")
    @patch("agent.core.get_session")
    def test_agent_interface(self, mock_get_session):
        session = Mock()

        session.start.return_value = {
            "status": "completed",
            "message": "Tasks retrieved.",
            "trace": [],
            "pending_action": None
        }

        mock_get_session.return_value = session

        result = run_agent("List tasks")

        self.assertEqual(result["status"], "completed")
        self.assertIn("message", result)
        self.assertIn("trace", result)
        self.assertIn("pending_action", result)

        session.start.assert_called_once_with("List tasks")

    @patch("agent.core.API_KEY", "")
    def test_missing_api_key(self):
        result = run_agent("List tasks")

        self.assertEqual(result["status"], "error")
        self.assertIsNone(result["pending_action"])

    @patch("agent.core.st.session_state", {})
    def test_approval_without_session(self):
        result = resolve_approval("invalid-id", True)

        self.assertEqual(result["status"], "error")
        self.assertIsNone(result["pending_action"])


if __name__ == "__main__":
    unittest.main()
