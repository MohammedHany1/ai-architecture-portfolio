# ADR-003: Recommendations use precomputed candidates and a light online re-rank, no LLM in the hot path

- **Status:** Accepted
- **Context:** Recommendations render on every page view under a P95 target of 300 ms. 100,000 MAU generates far more page views than chats.
- **Decision:** An offline job computes candidate items per user segment and item (collaborative filtering plus embeddings). Online, a small re-ranker uses session context and stock. LLMs are used only offline, for example to generate marketing copy, never per request.
- **Alternatives considered:** LLM-generated recommendations per request (latency, cost and hallucinated SKUs).
- **Consequences:** Fresh behaviour appears after the re-rank, not instantly in candidates. Fallback is popularity ranking by category, so the slot is never empty.
