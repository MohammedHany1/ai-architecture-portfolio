# Section A — Framing, Governance & ADRs

## A.1 Context

**Company:** Badawy Wear, a UAE online fashion retailer.
**Scale:** 100,000 monthly active users (MAU), 5,000 orders/day (~0.06 orders/s average, ~0.5/s at peak).
**Languages:** Arabic (Gulf dialect + MSA) and English.
**Hosting:** Microsoft Azure, UAE North (Dubai); see ADR-004 for residency.

**Reconciling the scale figures.** 5,000 orders/day is 150,000 orders/month, or 1.5 orders per MAU. That fits only a loyal, app-first base, so MAU here means *signed-in* shoppers, who visit about 12 times a month and reorder often (fast fashion, free returns). The derived load used throughout this document is:

| Quantity | Derivation | Value |
|---|---|---|
| Sessions/day | 100,000 MAU × 12 visits ÷ 30 | ~40,000 |
| Session conversion | 5,000 orders ÷ 40,000 sessions | **12.5%** (high versus 2–3% typical web retail; reflects signed-in repeat shoppers) |
| Page views/day | 40,000 × 8 | ~320,000 (3.7/s average, ~20/s peak at 5× evening/sale factor) |
| Recommendation calls | 2 slots per page view | ~40 requests/s peak |
| Assistant conversations/day | 2,000 tickets today (40% of orders, G2), plus 50% new demand from easier self-service | ~3,000 (× 4 turns = 12,000 turns, ~0.7 turns/s peak) |

The 12-visit and 12.5% figures are the weakest assumptions in the case and are tracked as a risk. If real analytics show a lower visit rate, conversion falls proportionally and G1's absolute target is restated; the relative uplift target stays.

**AI capabilities in scope**

1. **Real-time personalisation/recommendations** on home, product and cart pages.
2. **Policy & Refund RAG assistant**: multi-turn, bilingual, grounded in return/refund/shipping policy and the customer's own order status.

## A.2 Business goals

| # | Goal | Baseline (assumed) | Target (6 months) | Measured by |
|---|---|---|---|---|
| G1 | Conversion uplift | 12.5% session-to-order (signed-in shoppers; see A.1) | +8% relative (13.5%) | A/B test on recommendation slots |
| G2 | Fewer support tickets | 40% of orders raise a ticket, mostly policy/status questions | -30% policy/status tickets | Tickets per 100 orders |
| G3 | Faster refund handling | 48 h median to first resolution | under 12 h; 60% of policy answers self-served | Median time-to-resolution |

Baselines are assumptions stated for the exercise and should be labelled as such in the final document.

## A.3 Ranked non-functional requirements

| Rank | NFR | Target | Why this rank |
|---|---|---|---|
| 1 | **Privacy & compliance** | No PII to the model beyond what the task needs; UAE PDPL (Federal Decree-Law 45/2021) controls satisfied | Legal exposure; non-negotiable |
| 2 | **Answer correctness / groundedness** | At least 95% grounded on golden set; refund amounts never invented | A wrong refund promise is a financial and trust loss |
| 3 | **Latency** | Recommendations P95 under 300 ms; assistant first token P95 under 1.5 s, full answer P95 under 6 s | Conversion drops with slow pages; chat feels dead after about 2 s |
| 4 | **Availability** | 99.5% for the storefront-facing APIs; AI features degrade gracefully, never block checkout | AI is additive to revenue, not on the critical path |
| 5 | **Cost** | Under USD 0.01 per assistant conversation; under USD 1,500/month total AI spend | Thin retail margins |
| 6 | **Arabic quality** | Equal pass rate on Arabic and English eval sets (within 5 points) | Most users are Arabic-first |
| 7 | **Operability** | One small team can run it; every release gated by evals | Small team, no dedicated MLOps squad |

## A.4 Architecture principles

1. **Governed before clever.** No capability ships without an owner, an eval and a rollback.
2. **Grounded or silent.** The assistant answers only from retrieved policy or read-only order data, otherwise it escalates to a human.
3. **Degrade, never block.** Every AI dependency has a non-AI fallback (popularity ranking, static FAQ, human handoff).
4. **Minimise data by design.** Mask PII before the model, keep prompts and logs free of raw identifiers.
5. **Swap-ready.** Models, vector store and tools sit behind our own interfaces so no vendor is a one-way door.

## A.5 ADR index (full records in `adrs/`)

| ADR | Decision |
|---|---|
| ADR-001 | RAG with a managed hosted LLM (via gateway) rather than fine-tuning |
| ADR-002 | Hybrid retrieval (BM25 + vector) with an Arabic-capable multilingual embedding model |
| ADR-003 | Recommendations: precomputed candidates + lightweight online re-rank, not an LLM in the hot path |
| ADR-004 | Azure UAE North hosting with PII masking and in-country data storage |
| ADR-005 | Read-only tools and a human-approval boundary for any state-changing action |

## A.6 ARB & PDPL compliance checklist

Status key: Done / Planned / Open. The legal items need confirmation by counsel; this is an architecture checklist, not legal advice.

| # | Control | Requirement source | Design response | Status |
|---|---|---|---|---|
| 1 | Lawful basis and explicit consent for personalisation | PDPL consent principle | Consent flag checked before any profile-based recommendation; opt-out gives generic ranking | Planned |
| 2 | Purpose limitation / data minimisation | PDPL | Assistant sees order status and policy only; no address, phone or card data | Planned |
| 3 | PII masking before LLM call | Principle 4 | Presidio-style masking of names, phones, emails; Arabic patterns tested | Planned |
| 4 | Cross-border transfer | PDPL (transfers abroad only to adequate destinations or with safeguards) | All components hosted in UAE North; any model endpoint outside the UAE receives masked text only; legal sign-off open | **Open** |
| 5 | Data subject rights (access, erase, object) | PDPL | Chat logs keyed by pseudonymous ID; erase job covers logs, feedback and eval samples | Planned |
| 6 | Retention | PDPL | Chat logs 90 days, traces 30 days, golden set contains only synthetic or scrubbed data | Planned |
| 7 | Security of processing | PDPL | TLS, Key Vault secrets, managed identities, RBAC, private endpoints | Planned |
| 8 | Breach notification process | PDPL (notify the UAE Data Office and affected users) | Runbook and on-call owner named | Open |
| 9 | Data Protection Officer / ARB owner | PDPL | Named DPO contact and ARB approver per release | Open |
| 10 | Model and prompt change control | ARB | Pinned model versions, ADR + eval gate for every change | Planned |
| 11 | Human oversight | ARB | Refund promises and any write action need human approval | Planned |
| 12 | Transparency | ARB | UI states it is an AI assistant; shows policy source for each answer | Planned |
