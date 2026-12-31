# Section C — Data, Context Engineering & Capacity Sizing

Every figure in C.4–C.6 comes from `capstone/sizing.py` (standard library only; run `python capstone/sizing.py`). Prices are indicative list prices to be verified in the Azure pricing calculator for UAE North; they are not quotes.

## C.1 Corpus, chunking and metadata

**Corpus.** About 40 policy documents in Arabic and English: returns, refunds, exchanges, shipping (UAE and GCC), payment and cash on delivery, promotions terms, size guide and loyalty. They total roughly 150 pages and change a few times a month, with spikes before sales.

**Chunking rules**

| Rule | Value | Why |
|---|---|---|
| Split on | Document structure: heading, then numbered clause | Refund rules are clause-shaped; a clause cut in half changes its meaning |
| Target size | 300–400 tokens, hard cap 500 | Five chunks fit the 1,750-token retrieval budget |
| Overlap | None between clauses; 15% only inside long prose sections | Overlap duplicates conditions and confuses citation |
| Never split | Tables (fee tables, timelines), conditional lists ("if… unless…") | Splitting a table loses the row/column relationship |
| Languages | Arabic and English chunked separately, linked by the same `policy_id` + `section_id` | The answer cites the user's language; parity is evaluated |
| Normalisation (Arabic) | Unify alef/ya/ta marbuta variants for BM25 only; keep original text for display | Improves keyword recall without altering quoted policy |

**Metadata on every chunk:** `policy_id`, `section_id`, `lang`, `version`, `effective_from`, `effective_to`, `market` (AE / GCC), `category`, `customer_segment`, `source_url`, `content_hash`, `embedding_model`, `index_version`.

Retrieval always filters on `lang`, `market` and `effective_from <= today < effective_to`. A policy published today for next week's sale therefore cannot answer early, and an expired one cannot answer late.

## C.2 Metadata sync and model pinning

**Sync between Policy CMS and index** (the offline path in C3):

1. **Trigger.** A CMS publish webhook starts the Ingestion Job. A nightly reconciliation job compares CMS document IDs and hashes with the index and repairs any drift.
2. **Incremental.** `content_hash` per chunk; unchanged chunks keep their vectors, so a typical edit re-embeds only a few chunks.
3. **Deletes.** Sections removed in the CMS are deleted from the index in the same run. No orphan chunk can answer.
4. **Blue/green index.** A full rebuild writes `policies-v{n+1}`, runs the retrieval smoke evals (Section D), then swaps the alias. The previous index and Blob snapshot are kept for one-click rollback.
5. **Freshness SLO.** Policy change is live within 15 minutes of publish (P95); alert at 60 minutes.

**Model pinning**

| Asset | Pin | Rule |
|---|---|---|
| Chat model | Azure OpenAI small model (GPT-4o-mini class), explicit version, auto-upgrade **off** | Upgrades go through the eval gate as a new ADR |
| Embedding model | One multilingual embedding model, explicit version | Stored in index metadata; the Retrieval Service refuses to query an index whose `embedding_model` differs from its own; a change means a full re-index |
| Prompts | `prompt_id@semver` in git | Logged with every response |
| Reranker | Azure AI Search semantic ranker | Managed and **cannot** be pinned; covered by a weekly retrieval eval and drift alert (Section D) |

Model and region availability in UAE North is an assumption to verify at build time (ADR-004).

## C.3 Multi-turn SQL history and hybrid compaction

**Schema (PostgreSQL, in UAE North; text is stored masked)**

```sql
CREATE TABLE conversations (
  id               uuid PRIMARY KEY,
  customer_pseudo  text NOT NULL,          -- pseudonymous ID, never email/phone
  lang             text NOT NULL,          -- ar | en
  status           text NOT NULL,          -- open | handed_off | closed
  summary          text,                   -- rolling summary of older turns
  summary_upto     int  DEFAULT 0,         -- last turn included in summary
  started_at       timestamptz NOT NULL,
  retain_until     timestamptz NOT NULL    -- started_at + 90 days (Section A)
);

CREATE TABLE messages (
  conversation_id  uuid REFERENCES conversations(id) ON DELETE CASCADE,
  turn_no          int  NOT NULL,
  role             text NOT NULL,          -- user | assistant | tool
  content_masked   text NOT NULL,
  tokens           int  NOT NULL,
  chunk_ids        text[],                 -- citations, not chunk text
  model            text, prompt_version text, latency_ms int,
  PRIMARY KEY (conversation_id, turn_no, role)
);

CREATE TABLE pinned_facts (
  conversation_id  uuid REFERENCES conversations(id) ON DELETE CASCADE,
  key              text NOT NULL,          -- order_ref, item, reason, eligibility
  value            text NOT NULL,
  source_turn      int  NOT NULL,
  PRIMARY KEY (conversation_id, key)
);
```

**Hybrid compaction:** three layers, each with a token cap from the prompt budget (C.4).

| Layer | Content | Cap | Compacted? |
|---|---|---|---|
| Pinned facts | Order reference token, item, return reason, eligibility result | 100 | Never; overwritten only by newer facts |
| Recent window | Last 4 turns verbatim | 600 | Rolls forward |
| Rolling summary | Older turns summarised by the same small model | 300 | Re-summarised |

- **Trigger:** history beyond the window exceeds 600 tokens, or every 6 turns.
- **Off the hot path:** compaction runs after the answer is sent, so it adds no user latency. If it fails, the next turn simply carries one more verbatim turn and retries.
- **Retrieved chunks are not stored in history**, only their IDs. Each turn retrieves fresh, so a policy change mid-conversation is picked up.
- **Query rewrite:** turn 2 onwards, the pinned facts, summary and recent window produce one standalone query ("can I return it?" becomes "return eligibility for sale dress, order delivered 3 days ago"). Turn 1 skips the rewrite and saves about 500 ms.
- **Erasure:** deleting `conversations` cascades; the summary is in the same row, so no derived copy survives (PDPL rights, Section A).

## C.4 Prompt token budget (main call)

| Slot | Tokens |
|---|---|
| System prompt + rules | 400 |
| Pinned facts | 100 |
| Rolling summary (cap) | 300 |
| Last 4 turns verbatim (cap) | 600 |
| Retrieved chunks (5 × 350) | 1,750 |
| Tool result | 150 |
| User question | 50 |
| **Total input** | **3,350** |
| Answer (cap) | 200 |

Per turn, including the query rewrite and amortised compaction: **4,400 input and 273 output tokens.**

## C.5 Hop-by-hop P95 latency budget

**Policy & Refund assistant.** Targets: first token 1.5 s, full answer 6 s.

| # | Hop | P95 (ms) |
|---|---|---|
| 1 | Front Door + WAF → API Management | 30 |
| 2 | API Management auth + routing | 20 |
| 3 | PII Masker | 40 |
| 4 | PostgreSQL: load history + facts | 20 |
| 5 | LLM Gateway: query rewrite (skipped on turn 1) | 500 |
| 6 | LLM Gateway: query embedding | 60 |
| 7 | Azure AI Search: hybrid query | 80 |
| 8 | Semantic rerank 20 → 5 | 150 |
| 9 | Read-Only Tool Service (runs in parallel with 6–8) | 0 added |
| 10 | LLM Gateway overhead | 15 |
| 11 | Model time to first token | 500 |
| | **First token** | **1,415** (target 1,500) |
| 12 | Generate 200 tokens at 60 tokens/s | 3,333 |
| 13 | Output Guard final check | 300 |
| | **Full answer** | **5,048** (target 6,000) |

Summing per-hop P95s overstates the end-to-end P95, so this budget is conservative. **Streaming with a guard:** the answer streams sentence by sentence, and each sentence passes a fast PII and blocked-term check (about 10 ms) before display. Refund eligibility and amounts are never free text: they are rendered from the tool result into a fixed template, so the model cannot invent a refund amount.

**If the budget is breached:** drop the rewrite for short questions, then cut retrieval to 4 chunks, then cap the answer at 150 tokens. Each step is a gateway or orchestrator setting, not a code change.

**Recommendations.** Target P95 300 ms.

| Hop | P95 (ms) |
|---|---|
| Front Door + WAF → API Management | 30 |
| API Management | 20 |
| Redis Cache: candidates + stock flags | 10 |
| Re-rank (CPU) | 30 |
| Serialise + return | 35 |
| **Total** | **125** (175 ms headroom) |

## C.6 Outage fallbacks

| Failure | Detection | Fallback | User sees |
|---|---|---|---|
| Azure OpenAI 429 / 5xx / timeout | LLM Gateway; circuit opens after 5 failures in 30 s | 1 retry with jitter (≤1 s) → secondary deployment → retrieval-only mode | Top policy section quoted verbatim with its source, plus "talk to an agent" |
| Azure AI Search down | Retrieval Service health check | Cached answers to the top 50 questions in Redis Cache | FAQ answer or handoff |
| Order & Customer System / Read-Only Tool Service down | Tool timeout 800 ms | Answer the policy part only | "I can't check your order right now", plus a link to the orders page |
| PostgreSQL down | Orchestrator | Stateless single-turn mode; nothing persisted | Works, but forgets earlier turns |
| PII Masker down | Orchestrator | **Fail closed**: no model call | Handoff to a Support Agent |
| Output Guard down | Orchestrator | **Fail closed**: retrieval-only mode | Quoted policy section |
| Redis Cache down (Reco) | Reco Service | Popularity list per category, shipped as static JSON with the storefront and refreshed hourly | Slot never empty |
| Candidate Builder job fails | Job alert | Keep last good candidates (TTL 48 h) | Slightly stale recommendations |
| Ingestion Job fails | Job alert + freshness SLO | Keep the current index alias | Previous policy version until fixed; critical policy changes also post a banner |
| UAE North region outage | Azure status + synthetic probes | AI features off; storefront and checkout unaffected (Principle 3) | Static FAQ page and human support; AI recovery target 4 h |

A secondary model deployment outside the UAE would receive masked text only and needs the legal sign-off already open in the Section A checklist (item 4). Until then, the secondary deployment is a second deployment in UAE North with separate quota.

## C.7 CPU, GPU, KV-cache and cost sizing

**Load** (Section A.1): about 40,000 sessions/day; 18.5 page views/s and **37 recommendation requests/s** at peak; 12,000 assistant turns/day and **0.69 turns/s** at peak.

**CPU (Container Apps)**

| Service | Work per request | Peak need | Allocation |
|---|---|---|---|
| Reco Service | ~10 ms CPU re-rank | 37 rps × 10 ms ≈ 0.4 vCPU | 2 replicas × 0.5 vCPU (HA), scale to 4 on CPU > 60% |
| AI Orchestrator | I/O-bound; 0.69 turns/s × ~5 s ≈ 3.5 in flight | Under 0.25 vCPU | 2 × 0.5 vCPU, 1 GiB |
| PII Masker | ~30 ms (regex + small NER model, Arabic + English) | Under 0.1 vCPU | 2 × 0.5 vCPU, 2 GiB (model in memory) |
| Retrieval Service, Read-Only Tool Service, LLM Gateway, Output Guard | Thin I/O wrappers | Negligible | 1–2 × 0.25 vCPU each |
| Ingestion Job, Candidate Builder | Batch | — | 1 vCPU / 2 GiB, run to completion |

**GPU: none on Day 1** (ADR-001). The sizing below checks that decision and sets the revisit trigger.

*Self-hosted comparison:* an 8B open model with grouped-query attention (32 layers, 8 KV heads, head dimension 128, fp16).

| Item | Calculation | Result |
|---|---|---|
| KV cache per token | 2 (K,V) × 32 layers × 8 heads × 128 dims × 2 bytes | **128 KiB** |
| KV per request | 128 KiB × 3,550 tokens (prompt + answer) | **465 MB** |
| Peak concurrency | 0.69 turns/s × 4.7 s | 3.3 → plan for 4 |
| GPU memory | 16 GB weights + 4 × 465 MB KV = 17.9 GB on a 24 GB GPU | ~6 GB headroom before runtime overhead; one GPU fits |
| Throughput need | Prefill 3,056 tokens/s, decode 190 tokens/s at peak | Within one modern 24 GB GPU with continuous batching (to benchmark) |
| Cost | 2 GPU VMs for HA × ~$2,500 | **~$5,000/month**, versus ~$300/month hosted tokens |
| Break-even | $5,000 ÷ $0.00083 per turn | **6.1M turns/month, 17× today's volume** |

ADR-001 revisit trigger: sustained volume above about 5M turns/month, or a data-residency ruling that forbids the hosted model.

**Monthly cost (indicative, USD)**

| Item | Basis | $/month |
|---|---|---|
| LLM tokens | 360,000 turns × $0.00083 (4,400 in / 273 out at $0.15 / $0.60 per 1M) | 297 |
| Semantic rerank | 359,000 billable queries × $1 per 1,000 | 359 |
| Azure AI Search (Basic) | 1 replica | 75 |
| Azure Cache for Redis (Standard C1) | — | 100 |
| PostgreSQL Flexible Server | B2ms + storage | 90 |
| Container Apps | Services + jobs | 200 |
| API Management (Basic v2) | — | 150 |
| Front Door Standard + WAF | — | 70 |
| Azure Monitor / Log Analytics | ~30 GB | 75 |
| Key Vault, Blob Storage, misc | — | 20 |
| **Total** | | **~1,436** (NFR target < 1,500) |

**Unit cost:** $0.0033 per assistant conversation (NFR target under $0.01).

**Cost levers if the total breaches $1,500:**
- Rerank only when the top hybrid scores are close; this skips about half of rerank calls and saves ~$180.
- Cache answers to repeated first-turn questions.
- Trim retrieved chunks from 5 to 4.

Sensitivity: the semantic rerank is the largest variable line and scales with assistant turns, not with orders.
