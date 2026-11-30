import unittest
from agent.core import run_agent

class ScaffoldTest(unittest.TestCase):
    def test_placeholder_does_not_claim_success(self):
        self.assertEqual(run_agent("List tasks")["status"], "not_implemented")

if __name__ == "__main__":
    unittest.main()
