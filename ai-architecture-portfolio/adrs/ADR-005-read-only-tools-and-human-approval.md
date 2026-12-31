# ADR-005: Read-only tools and a human approval boundary for state changes

- **Status:** Accepted
- **Context:** The assistant must answer "where is my order?" and "am I eligible for a refund?". Issuing refunds changes money and must not be an LLM decision. A Round 2 agentic layer will extend this.
- **Decision:** Tools are read-only (`get_order_status`, `get_refund_eligibility`) with per-role scopes and a schema contract. Any write action (issue refund, change order) is only a *proposal* placed in a human approval queue with a full audit trail.
- **Alternatives considered:** Autonomous refunds under a value threshold (deferred until eval and fraud evidence exists).
- **Consequences:** Refund handling time improves through instant eligibility answers and prefilled cases, not automatic payout. The same contracts are reused by the agentic layer without rework.
