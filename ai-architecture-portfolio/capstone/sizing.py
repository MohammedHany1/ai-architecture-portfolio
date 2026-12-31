"""Capacity, latency and cost sizing for Section C. Standard library only.

Every input is an explicit assumption below; change one and re-run:
    python capstone/sizing.py
Prices are indicative list prices, not quotes; verify in the Azure pricing
calculator for UAE North before relying on them.
"""

from dataclasses import dataclass

# ---- Load (Section A.1) ----
MAU = 100_000
VISITS_PER_MAU_MONTH = 12
PAGE_VIEWS_PER_SESSION = 8
RECO_SLOTS_PER_PAGE = 2
PEAK_FACTOR = 5
CONVERSATIONS_PER_DAY = 3_000
TURNS_PER_CONVERSATION = 4
SECONDS_PER_DAY = 86_400

# ---- Prompt token budget per assistant turn ----
PROMPT = {
    "system prompt + rules": 400,
    "pinned facts": 100,
    "rolling summary (cap)": 300,
    "last 4 turns verbatim (cap)": 600,
    "retrieved chunks (5 x 350)": 1_750,
    "tool result": 150,
    "user question": 50,
}
ANSWER_TOKENS = 200
REWRITE_IN, REWRITE_OUT = 800, 40
COMPACT_IN, COMPACT_OUT, COMPACT_EVERY_TURNS = 1_500, 200, 6
QUERY_EMBED_TOKENS = 60

# ---- Indicative prices (USD) ----
PRICE_IN_PER_M = 0.15  # small hosted chat model, input
PRICE_OUT_PER_M = 0.60  # small hosted chat model, output
PRICE_EMBED_PER_M = 0.02
SEMANTIC_RANK_PER_1K = 1.00
SEMANTIC_RANK_FREE = 1_000
INFRA_MONTHLY = {
    "Azure AI Search (Basic, 1 replica)": 75,
    "Azure Cache for Redis (Standard C1)": 100,
    "PostgreSQL Flexible Server (B2ms + storage)": 90,
    "Container Apps (services + jobs)": 200,
    "API Management (Basic v2)": 150,
    "Front Door Standard + WAF policy": 70,
    "Log Analytics / Monitor (~30 GB)": 75,
    "Key Vault, Blob Storage, misc": 20,
}

# ---- Self-hosted comparison: 8B open model with GQA ----
LAYERS, KV_HEADS, HEAD_DIM, BYTES = 32, 8, 128, 2
PARAMS_B = 8
GPU_MEM_GB = 24
GPU_VM_MONTHLY = 2_500  # one 24 GB GPU VM, indicative
GPU_REPLICAS_FOR_HA = 2

# ---- Latency budget, P95 ms per hop ----
OUTPUT_TOKENS_PER_S = 60
ASSISTANT_HOPS = [
    ("Front Door + WAF → API Management", 30),
    ("API Management auth + routing", 20),
    ("PII Masker", 40),
    ("PostgreSQL: load history + facts", 20),
    ("LLM Gateway: query rewrite (small call)", 500),
    ("LLM Gateway: query embedding", 60),
    ("Azure AI Search: hybrid query", 80),
    ("Semantic rerank 20 → 5", 150),
    ("Read-Only Tool Service (parallel with retrieval)", 0),
    ("LLM Gateway overhead", 15),
    ("Model time to first token", 500),
]
GUARD_FINAL_MS = 300
RECO_HOPS = [
    ("Front Door + WAF → API Management", 30),
    ("API Management", 20),
    ("Redis: candidates + stock flags", 10),
    ("Re-rank (CPU)", 30),
    ("Serialise + return", 35),
]


@dataclass
class Load:
    sessions_day: float
    page_views_peak_s: float
    reco_peak_s: float
    turns_day: float
    turns_peak_s: float


def load() -> Load:
    sessions = MAU * VISITS_PER_MAU_MONTH / 30
    pv_avg = sessions * PAGE_VIEWS_PER_SESSION / SECONDS_PER_DAY
    turns = CONVERSATIONS_PER_DAY * TURNS_PER_CONVERSATION
    return Load(
        sessions_day=sessions,
        page_views_peak_s=pv_avg * PEAK_FACTOR,
        reco_peak_s=pv_avg * PEAK_FACTOR * RECO_SLOTS_PER_PAGE,
        turns_day=turns,
        turns_peak_s=turns / SECONDS_PER_DAY * PEAK_FACTOR,
    )


def tokens_per_turn() -> tuple[float, float]:
    tin = sum(PROMPT.values()) + REWRITE_IN + COMPACT_IN / COMPACT_EVERY_TURNS
    tout = ANSWER_TOKENS + REWRITE_OUT + COMPACT_OUT / COMPACT_EVERY_TURNS
    return tin, tout


def cost_per_turn() -> float:
    tin, tout = tokens_per_turn()
    return tin * PRICE_IN_PER_M / 1e6 + tout * PRICE_OUT_PER_M / 1e6 + QUERY_EMBED_TOKENS * PRICE_EMBED_PER_M / 1e6


def kv_bytes_per_token() -> int:
    return 2 * LAYERS * KV_HEADS * HEAD_DIM * BYTES


def main() -> None:
    ld = load()
    tin, tout = tokens_per_turn()
    turns_month = ld.turns_day * 30
    llm_month = cost_per_turn() * turns_month
    rank_month = max(0, turns_month - SEMANTIC_RANK_FREE) / 1000 * SEMANTIC_RANK_PER_1K
    infra = sum(INFRA_MONTHLY.values())
    total = llm_month + rank_month + infra

    print("## Load")
    print(f"sessions/day {ld.sessions_day:,.0f}; page views peak {ld.page_views_peak_s:.1f}/s; "
          f"reco peak {ld.reco_peak_s:.1f}/s; turns/day {ld.turns_day:,.0f}; turns peak {ld.turns_peak_s:.2f}/s")

    print("\n## Prompt budget (main call)")
    for k, v in PROMPT.items():
        print(f"| {k} | {v:,} |")
    print(f"| **total input** | **{sum(PROMPT.values()):,}** |")
    print(f"tokens per turn incl. rewrite + amortised compaction: in {tin:,.0f}, out {tout:,.0f}")

    print("\n## Cost")
    print(f"per turn ${cost_per_turn():.5f}; per conversation ${cost_per_turn() * TURNS_PER_CONVERSATION:.4f}")
    print(f"LLM/month ${llm_month:,.0f}; semantic rank/month ${rank_month:,.0f}; infra/month ${infra:,.0f}; total ${total:,.0f}")

    print("\n## Latency (P95 sum, conservative)")
    ttft = sum(ms for _, ms in ASSISTANT_HOPS)
    gen = ANSWER_TOKENS / OUTPUT_TOKENS_PER_S * 1000
    print(f"assistant first token {ttft:,} ms; generation {gen:,.0f} ms; guard {GUARD_FINAL_MS} ms; "
          f"full answer {ttft + gen + GUARD_FINAL_MS:,.0f} ms")
    print(f"reco {sum(ms for _, ms in RECO_HOPS)} ms")

    print("\n## Self-hosted comparison")
    kv = kv_bytes_per_token()
    ctx = sum(PROMPT.values()) + ANSWER_TOKENS
    concurrent = ld.turns_peak_s * (ttft + gen) / 1000
    weights_gb = PARAMS_B * 1e9 * BYTES / 1e9
    kv_gb = kv * ctx * max(1, round(concurrent + 0.5)) / 1e9
    print(f"KV cache {kv / 1024:.0f} KiB/token; {kv * ctx / 1e6:.0f} MB per request ({ctx:,} tokens)")
    print(f"peak concurrency {concurrent:.1f}; weights {weights_gb:.0f} GB + KV {kv_gb:.1f} GB "
          f"on {GPU_MEM_GB} GB GPU (headroom {GPU_MEM_GB - weights_gb - kv_gb:.1f} GB before runtime overhead)")
    gpu_month = GPU_VM_MONTHLY * GPU_REPLICAS_FOR_HA
    breakeven = gpu_month / cost_per_turn()
    print(f"GPU/month ${gpu_month:,}; break-even {breakeven / 1e6:.1f}M turns/month "
          f"({breakeven / turns_month:.0f}x today's volume)")
    print(f"prefill need {ld.turns_peak_s * tin:,.0f} tok/s; decode need {ld.turns_peak_s * tout:,.0f} tok/s at peak")


if __name__ == "__main__":
    main()
