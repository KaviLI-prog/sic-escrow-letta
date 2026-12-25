import copy
import unittest

from sic_letta.verify import AuditLog, canonical_hash, plan_poster_action, redact


class TestVerify(unittest.TestCase):
    def test_canonical_hash_ignores_key_order(self):
        self.assertEqual(canonical_hash({"a": 1, "b": [2, 3]}),
                         canonical_hash({"b": [2, 3], "a": 1}))
        self.assertNotEqual(canonical_hash({"a": 1}), canonical_hash({"a": 2}))

    def test_accept_only_on_exact_match(self):
        h = canonical_hash("deliverable v1")
        self.assertEqual(plan_poster_action(h, h)["action"], "accept")
        self.assertEqual(plan_poster_action(h, "0x" + h.upper())["action"], "accept")

    def test_mismatch_disputes_and_missing_waits(self):
        h = canonical_hash("deliverable v1")
        self.assertEqual(plan_poster_action(h, canonical_hash("other"))["action"], "dispute")
        self.assertEqual(plan_poster_action(h, None, status="Assigned")["action"], "wait")
        self.assertEqual(plan_poster_action("", h)["action"], "wait")

    def test_audit_chain_detects_tampering(self):
        log = AuditLog()
        log.append("sic_post_task", {"amountUsdc": 25})
        log.append("plan", plan_poster_action(canonical_hash("x"), canonical_hash("x")))
        self.assertTrue(log.verify_chain())
        forged = copy.deepcopy(log)
        forged.entries[0]["detail"]["amountUsdc"] = 100
        self.assertFalse(forged.verify_chain())

    def test_redact_private_key_shaped_values(self):
        key = "0x" + "ab" * 32
        self.assertEqual(redact({"k": key, "note": f"key is {key} ok"}),
                         {"k": "[redacted]", "note": "key is [redacted] ok"})
        log = AuditLog()
        entry = log.append("call", {"signerKey": key})
        self.assertNotIn("ab" * 32, str(entry))


if __name__ == "__main__":
    unittest.main()
