import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from badawy.gateway import LLMGateway  # noqa: E402
from badawy.guard import guard_answer  # noqa: E402
from badawy.orchestrator import Orchestrator  # noqa: E402
from badawy.retrieval import PolicyIndex  # noqa: E402
from badawy.store import Store  # noqa: E402
from badawy.tools import ORDER_STATUS, ToolContract, ToolError, ToolRegistry, shopper, support_agent  # noqa: E402

TODAY = date(2026, 12, 31)


class FailingAdapter:
    name = "failing"

    def generate(self, req, route):
        raise TimeoutError("provider down")


class ToolContractTests(unittest.TestCase):
    def test_missing_scope_is_denied_and_audited(self):
        reg = ToolRegistry(today=TODAY)
        with self.assertRaises(ToolError) as ctx:
            reg.call(support_agent("sara"), "get_refund_eligibility", {"order_ref": "BW-100231"})
        self.assertEqual(ctx.exception.code, "forbidden")
        self.assertEqual(reg.audit[-1].outcome, "forbidden")

    def test_unexpected_argument_rejected(self):
        reg = ToolRegistry(today=TODAY)
        with self.assertRaises(ToolError):
            reg.call(shopper("cust_001"), "get_order_status", {"order_ref": "BW-100231", "customer": "cust_002"})

    def test_write_tool_must_require_approval(self):
        reg = ToolRegistry(today=TODAY)
        write = ToolContract(**{**ORDER_STATUS.__dict__, "name": "issue_refund", "side_effect": "write"})
        with self.assertRaises(ValueError):
            reg.register(write, lambda *a, **k: {})


class GuardTests(unittest.TestCase):
    def test_drops_uncited_and_ungrounded_numbers(self):
        sources = {"returns-1": "You can return most items within 14 days of delivery."}
        answer = "You have 14 days. [returns-1] Sale items get 60 days. [returns-1] Refunds are instant."
        out = guard_answer(answer, sources)
        self.assertEqual(out.text, "You have 14 days. [returns-1]")
        self.assertEqual(len(out.dropped), 2)

    def test_rejects_citation_to_unretrieved_section(self):
        out = guard_answer("Delivery is free. [shipping-1]", {"returns-1": "..."})
        self.assertEqual(out.text, "")


class ResilienceTests(unittest.TestCase):
    def test_model_outage_falls_back_to_retrieval_only(self):
        bot = Orchestrator(LLMGateway(FailingAdapter()), Store(), today=TODAY)
        user = shopper("cust_001")
        r = bot.handle(user, bot.start(user), "How long do I have to return a dress?")
        self.assertEqual(r.behaviour, "fallback")
        self.assertIn("14", r.text)

    def test_embedding_model_mismatch_refused(self):
        with self.assertRaises(ValueError):
            PolicyIndex(embedding_model="other-model@2")

    def test_erase_removes_messages_facts_and_summary(self):
        store = Store()
        bot = Orchestrator(LLMGateway.from_env(), store, today=TODAY)
        user = shopper("cust_001")
        cid = bot.start(user)
        bot.handle(user, cid, "Can I return order BW-100231?")
        store.erase(cid)
        self.assertEqual(store.db.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 0)
        self.assertEqual(store.facts(cid), {})


if __name__ == "__main__":
    unittest.main()
