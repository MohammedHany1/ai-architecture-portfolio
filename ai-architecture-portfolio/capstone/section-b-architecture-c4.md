# Section B — End-to-End Architecture & C4 Diagrams

All three views are generated from one component list in `diagrams/generate_diagrams.py`, which fails if a name is defined but unused. Each view therefore uses the same names, and sub-steps appear as detail lines inside the component that owns them. Editable `.drawio`, `.svg` and `.png` files are in `diagrams/`.

Colour key: blue = service we build, green = data store, red = security control, purple = offline job, grey = external system, dark blue = person.

## B.1 C1 System Context (`diagrams/c1-context`)

A **Shopper** (Arabic or English) uses the **Badawy Storefront (Web/App)**. The storefront calls the **Badawy AI Platform** for recommendations and the policy & refund assistant, and sends click events to it. The platform:

- reads order status from the **Order & Customer System** through read-only lookups;
- ingests policy text from the **Policy CMS**;
- sends masked prompts to **Azure OpenAI (hosted LLM)** deployed in UAE North;
- hands escalations and refund proposals to a **Support Agent**, who approves or rejects them.

## B.2 C2 Service Deployment (`diagrams/c2-deployment`)

Services run as Azure Container Apps in UAE North inside one VNet, and reach data stores through private endpoints. **Front Door + WAF** is Azure's global edge, which terminates TLS and filters attacks before traffic reaches the region.

| Path | Route |
|---|---|
| Recommendations (hot path) | Front Door + WAF → API Management → **Reco Service** → Redis Cache. The orchestrator is not on this path, which keeps P95 under 300 ms. |
| Assistant | Front Door + WAF → API Management → **AI Orchestrator**, which calls PII Masker, PostgreSQL (chat history), Retrieval Service (→ Azure AI Search), Read-Only Tool Service (→ Order & Customer System), LLM Gateway (→ Azure OpenAI) and Output Guard, in that order. |
| Refund proposal | AI Orchestrator → Approval Queue (HITL) → Support Agent. The Read-Only Tool Service never writes (ADR-005). |
| Offline | Policy CMS → **Ingestion Job** → Azure AI Search + Blob Storage (policy corpus). **Candidate Builder** → Redis Cache. Both run as Container Apps Jobs. |
| Cross-cutting | Key Vault (secrets through managed identity) and Azure Monitor + Eval Store (traces, metrics, feedback) are used by every service. Their edges are omitted for readability. |

## B.3 C3 Dual-Path (`diagrams/c3-dual-path`)

**Offline path:** decoupled from users and allowed to be slow.

- *Policy ingestion* runs on each Policy CMS change. The Ingestion Job parses, cleans and chunks the text, tags metadata and embeds the chunks with a pinned embedding model through the LLM Gateway. It then writes a new versioned index to Azure AI Search and a snapshot to Blob Storage, so a bad ingest can roll back to the previous index alias.
- *Recommendation candidates* are built hourly. The Candidate Builder turns order and click events into top-N candidates per segment and item, and writes them to Redis Cache.

**Online path:** per request, with a latency budget.

| Step | Component | Action |
|---|---|---|
| 1 | Shopper → PII Masker | Question arrives; names, phones, emails and order references are masked |
| 2 | PII Masker → AI Orchestrator | Masked text |
| 3 | AI Orchestrator ↔ PostgreSQL | Load chat history and compact it (Section C) |
| 4 | AI Orchestrator → Retrieval Service | Rewritten standalone query; hybrid search on Azure AI Search, rerank 20 → 5 |
| 5 | AI Orchestrator → Read-Only Tool Service | Order status and refund eligibility, only when the intent needs them |
| 6 | AI Orchestrator → LLM Gateway | Grounded prompt to the pinned model; traces and cost go to Azure Monitor + Eval Store |
| 7 | AI Orchestrator → Output Guard | Draft is checked for grounding, policy and PII leakage |
| 8 | Output Guard → Shopper | Answer with policy sources, or a handoff to a Support Agent |

*Recommendations online:* a page view calls the Reco Service, which reads candidates from Redis Cache and re-ranks them by session and stock.

### Where each C3 step lives in C2

| C3 step (detail line) | C2 container |
|---|---|
| Parse, clean, chunk, metadata, embed | Ingestion Job |
| Features, collaborative filtering, top-N | Candidate Builder |
| History load, compaction, query rewrite, prompt assembly | AI Orchestrator |
| BM25 + vector, rerank | Retrieval Service (Azure AI Search semantic ranker) |
| Model pinning, fallback model, cost tracking | LLM Gateway |

## B.4 Day-1 over-engineering check

Load assumptions come from Section C sizing.

| Candidate | Day-1 decision | Reason |
|---|---|---|
| Multi-agent orchestration | **Cut** | One orchestrator with fixed steps is enough; agents arrive in Round 2 behind the hooks in Section E |
| Kubernetes (AKS) | **Cut**, use Container Apps | Peak load is tens of requests/s; scale-to-zero jobs and no cluster to operate |
| Self-hosted GPU LLM | **Cut** | Hosted model is cheaper at this volume (Section C) |
| Separate vector database | **Cut**, use Azure AI Search | Hybrid search and semantic rerank in one managed service |
| Streaming feature store | **Cut**, hourly batch | Session freshness is handled by the online re-rank |
| LLM in the recommendation path | **Cut** | ADR-003 |
| Separate microservice per C3 step | **Cut** | Steps are modules inside the containers listed above |
| Hybrid retrieval + rerank | **Keep** | Exact terms and Arabic dialects need it (ADR-002) |
| PII Masker, Output Guard | **Keep** | PDPL and safety controls (Section A) |
| LLM Gateway | **Keep**, thin | Pinning, fallback and cost logging, and the Round 2 hook |
| Approval Queue (HITL) | **Keep**, simple table + agent screen | Refund proposals need human approval (ADR-005) |
