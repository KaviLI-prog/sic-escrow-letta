import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sic_letta import SicMcpClient, SafetyError, poster_tools, worker_tools  # noqa: E402

FAKE = [sys.executable, os.path.join(os.path.dirname(__file__), "fake_mcp.py")]


def payload(result):
    return json.loads(result["content"][0]["text"])


class TestSicLetta(unittest.TestCase):
    def setUp(self):
        os.environ.pop("SIC_LETTA_ALLOW_WRITES", None)
        os.environ.pop("SIC_RPC_URL", None)
        os.environ.pop("SIC_MAINNET", None)
        self.client = SicMcpClient(command=FAKE)

    def tearDown(self):
        self.client.close()

    def test_read_tool_round_trip(self):
        out = payload(self.client.call("sic_quote", {"amountUsdc": 5}))
        self.assertEqual(out["tool"], "sic_quote")
        self.assertEqual(out["arguments"]["amountUsdc"], 5)

    def test_write_blocked_by_default(self):
        with self.assertRaises(SafetyError):
            self.client.call("sic_post_task", {"spec": "x", "amountUsdc": 1, "deadline": 1})

    def test_cap_enforced_when_writes_on(self):
        os.environ["SIC_LETTA_ALLOW_WRITES"] = "true"
        os.environ["SIC_LETTA_MAX_TASK_USDC"] = "5"
        try:
            with self.assertRaises(SafetyError):
                self.client.call("sic_post_task", {"spec": "x", "amountUsdc": 25, "deadline": 1})
            out = payload(self.client.call("sic_post_task", {"spec": "x", "amountUsdc": 5, "deadline": 1}))
            self.assertEqual(out["status"], "ok")
        finally:
            os.environ.pop("SIC_LETTA_ALLOW_WRITES", None)
            os.environ.pop("SIC_LETTA_MAX_TASK_USDC", None)

    def test_role_split(self):
        poster = {f.__name__ for f in poster_tools(self.client)}
        worker = {f.__name__ for f in worker_tools(self.client)}
        self.assertIn("sic_post_task", poster)
        self.assertNotIn("sic_claim", poster)
        self.assertNotIn("sic_submit", poster)
        self.assertIn("sic_claim", worker)
        self.assertIn("sic_submit", worker)
        self.assertNotIn("sic_post_task", worker)
        self.assertNotIn("sic_accept", worker)


if __name__ == "__main__":
    unittest.main()
