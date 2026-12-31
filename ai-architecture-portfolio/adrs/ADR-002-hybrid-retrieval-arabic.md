# ADR-002: Hybrid retrieval with a multilingual Arabic-capable embedding model

- **Status:** Accepted
- **Context:** Queries mix Arabic dialect, MSA and English, and contain exact tokens (order IDs, "14 days", product codes) that pure vector search handles poorly.
- **Decision:** Combine BM25 keyword search and vector search, fuse with reciprocal rank fusion, then rerank the top 20 to 5. Use one pinned multilingual embedding model for both languages. Policy text is stored in Arabic and English with a shared `policy_id` metadata key.
- **Alternatives considered:** Vector only (misses exact terms); separate per-language indexes (doubles ops, breaks code-switched queries).
- **Consequences:** Slightly more latency (about 30 to 50 ms) and two indexes to keep in sync. Changing the embedding model requires a full re-index, so the model version is pinned and recorded in index metadata.
