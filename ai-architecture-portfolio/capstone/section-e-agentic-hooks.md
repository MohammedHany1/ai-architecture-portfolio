# Section E — Agentic-Ready Extension Hooks (Prep for Round 2)

Day 1 has no agent: the AI Orchestrator runs fixed steps (C3). Three seams let a Round 2 agent plug in without rework. The PoC (`poc/`) implements all three.

| Seam | Day 1 user | Round 2 user |
|---|---|---|
| Tool registry + read-only contracts | Orchestrator calls tools in fixed order | Agent planner chooses tools |
| LLM Gateway | Rewrite, answer, compaction, judge | Planner and tool-calling loops |
| State + HITL approval hooks | Refund proposals to the Approval Queue | Paused agent runs waiting for a human |

## E.1 Read-only tool contracts with RBAC

Every tool is registered with a contract. The registry, not the model, enforces it.

```python
@dataclass(frozen=True)
class ToolContract:
    name: str                 # "get_order_status"
    version: str              # "1.0.0" (semver; breaking change = new major)
    side_effect: Literal["none", "proposal", "write"]   # Day 1: only "none"
    scopes: frozenset[str]    # caller must hold all of these
    input_schema: dict        # JSON Schema; validated before the call
    output_schema: dict       # JSON Schema; validated after the call
    returns_pii: bool         # if True, output goes through the PII Masker
    timeout_ms: int           # 800 for OMS lookups (C.6)
    requires_approval: bool   # True for any "write" tool (Round 2)
```

**Day-1 tools**

| Tool | Input | Output | Scopes | Side effect |
|---|---|---|---|---|
| `search_policy` | `query`, `lang` | Chunks with `section_id`, `version`, text | `policy:read` | none |
| `get_order_status` | `order_ref` | Status, ship and delivery dates, items (no address or payment) | `orders:read:own` | none |
| `get_refund_eligibility` | `order_ref`, `item_sku`, `reason` | `eligible`, `refund_amount_aed`, `deadline`, `rule_section_id` | `orders:read:own`, `policy:read` | none |

**RBAC model**

| Principal | Scopes | Rule |
|---|---|---|
| Shopper (via the assistant) | `policy:read`, `orders:read:own` | `customer_pseudo` comes from the auth token; the tool checks that the order belongs to it. The model **cannot** pass a customer ID |
| Support Agent | `policy:read`, `orders:read:queue`, `approvals:decide` | Only orders in the agent's queue |
| AI Orchestrator (managed identity) | Delegated only | Effective scopes = the user's scopes ∩ the tool's scopes. The service has no standing access to customer data |
| Round 2 agent | Same delegated model | The registry adds `max_calls_per_run` and denies any tool not on the run's allow-list |

**Enforcement order on every call:**
1. Scope check.
2. Input schema validation.
3. Ownership check, using the token's identity.
4. Call with timeout.
5. Output schema validation.
6. PII masking if `returns_pii`.
7. Audit log entry: tool, version, principal, latency, outcome.

Contract tests in CI fail on any schema drift.

## E.2 LLM Gateway abstraction

Callers name a **route**, never a model. The gateway maps each route to a pinned deployment, a fallback, a token budget and a prompt version.

```python
class LLMGateway(Protocol):
    def complete(self, req: LLMRequest) -> LLMResponse: ...

@dataclass
class LLMRequest:
    route: str                       # "assistant.answer" | "assistant.rewrite" | "assistant.compact" | "eval.judge"
    messages: list[Message]
    tools: list[ToolContract] = ()   # unused Day 1; Round 2 tool calling
    response_schema: dict | None = None
    max_output_tokens: int | None = None   # capped by the route budget
    trace_id: str = ""

@dataclass
class LLMResponse:
    text: str
    tool_calls: list[ToolCall]       # normalised across providers
    model: str                       # the pinned model that actually answered
    route: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_ms: int
    fallback_used: bool
```

**Route table (configuration, not code)**

| Route | Primary | Fallback | Max output | Temperature |
|---|---|---|---|---|
| `assistant.answer` | Small chat model, pinned version | Second deployment → retrieval-only | 200 | 0.2 |
| `assistant.rewrite` | Small chat model | Skip the rewrite and use the raw query | 60 | 0 |
| `assistant.compact` | Small chat model | Keep one more verbatim turn | 250 | 0 |
| `eval.judge` | Different model family (D.4) | None; the eval run fails | 300 | 0 |
| `agent.plan` (Round 2) | To be decided through an ADR | — | — | — |

**Gateway responsibilities:**
- Version pinning.
- Retry and circuit breaker (C.6).
- Per-route token and cost budgets.
- A per-conversation spend cap (T8).
- Provider adapters (Azure OpenAI, Gemini for the PoC, a mock for tests).
- Normalised tool-call format.
- Traces to Azure Monitor + Eval Store.

Swapping a model means changing one route entry and passing the D.5 gates (Principle 5).

## E.3 State and HITL approval hooks

**Conversation state** is already persisted in PostgreSQL (C.3). Round 2 adds an `agent_runs` table, so a run can pause for a human and resume later without holding a process open.

```sql
CREATE TABLE agent_runs (
  id              uuid PRIMARY KEY,
  conversation_id uuid REFERENCES conversations(id),
  status          text,     -- running | awaiting_approval | completed | failed | cancelled
  step            int,
  checkpoint      jsonb,    -- plan, tool results so far (masked)
  budget_left_usd numeric,
  updated_at      timestamptz
);
```

**Approval proposal.** Day 1 uses it for refund proposals. Round 2 uses it for every `write` tool.

```python
@dataclass
class Proposal:
    id: str
    idempotency_key: str            # same proposal is never executed twice
    action: str                     # "issue_refund"
    args: dict                      # {"order_ref": "...", "amount_aed": 149.0}
    rationale: str                  # model-written, shown to the agent
    evidence: list[str]             # chunk IDs + tool call IDs
    risk_tier: Literal["low", "medium", "high"]   # by amount and customer history
    status: Literal["pending", "approved", "rejected", "expired"] = "pending"
    decided_by: str | None = None
    decision_reason: str | None = None
```

**Hook points.** The orchestrator emits these events now; Round 2 adds policies to them.

| Hook | Day 1 behaviour | Round 2 extension |
|---|---|---|
| `before_tool_call(principal, tool, args)` | RBAC + schema checks (E.1) | Allow-list per run, step budget |
| `after_tool_call(result)` | Mask + audit | Add the result to the checkpoint |
| `on_proposal(proposal)` | Write to the Approval Queue; the user is told "a colleague will confirm" | Pause the run (`awaiting_approval`), checkpoint it |
| `on_decision(proposal, decision)` | Notify the user | Resume the run from the checkpoint, or end it |
| `before_response(draft)` | Output Guard (D.2) | Same, plus a step-count cap |

**Approval rules:**
- Proposals expire after 48 hours.
- `high` risk (over AED 1,000, or the customer's third refund in 30 days) needs two approvers.
- An approved proposal executes through a separate, non-LLM service using its idempotency key. The model never holds write credentials.

## E.4 What Round 2 changes and what it reuses

| Unchanged | Added in Round 2 |
|---|---|
| Tool registry, RBAC, audit, PII Masker, Output Guard | Planner loop on the `agent.plan` route, with a max-steps cap and a per-run budget |
| LLM Gateway and route table | Write tools (`create_return_label`, `issue_refund`) with `requires_approval=True` |
| Approval Queue and Proposal schema | `agent_runs` checkpointing with pause and resume |
| Golden set and release gates | Agent eval set: task success, tool-choice accuracy, unnecessary steps, unsafe-action attempts = 0 |

Adding the agent needs a new ADR, a passing D.5 gate set and an ARB review. No existing contract changes.
