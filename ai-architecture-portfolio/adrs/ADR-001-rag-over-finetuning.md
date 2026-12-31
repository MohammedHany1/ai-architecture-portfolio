# ADR-001: RAG with a hosted LLM behind a gateway, not fine-tuning

- **Status:** Accepted
- **Context:** Refund and shipping policies change monthly, must be cited, and the team is small. Volume is about 5,000 orders/day, so conversations are modest.
- **Decision:** Use retrieval-augmented generation over a versioned policy corpus, calling a hosted LLM through an internal LLM Gateway.
- **Alternatives considered:** Fine-tuning (stale on every policy change, no citations, needs training data and ops); self-hosted open model (GPU cost and ops not justified at this volume).
- **Consequences:** Policy updates need only re-ingestion. We depend on the vendor's availability and mitigate it with the gateway fallback model and a static FAQ fallback. Quality depends on retrieval, so retrieval has its own evals.
- **Revisit when:** Volume passes the point where self-hosting is cheaper (see Section C sizing).
