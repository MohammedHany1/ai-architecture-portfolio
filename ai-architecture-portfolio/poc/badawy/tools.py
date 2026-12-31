"""Read-only Tool Service (Section E.1): contracts, RBAC, ownership checks, schema validation, audit."""

import json
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Callable, Literal

from .masker import mask

ORDERS = Path(__file__).parent / "data" / "orders.json"
NON_RETURNABLE = {"swimwear", "underwear", "earrings"}


class ToolError(Exception):
    """Raised for denied or invalid calls. `code` is safe to show; details stay in the audit log."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class Principal:
    """Caller identity from the auth token. The model never supplies these fields."""

    subject: str
    role: Literal["shopper", "support_agent"]
    scopes: frozenset[str]
    customer_pseudo: str | None = None


@dataclass(frozen=True)
class ToolContract:
    name: str
    version: str
    side_effect: Literal["none", "proposal", "write"]
    scopes: frozenset[str]
    input_schema: dict
    output_schema: dict
    returns_pii: bool
    timeout_ms: int
    requires_approval: bool = False


@dataclass
class AuditEntry:
    tool: str
    version: str
    principal: str
    outcome: str
    latency_ms: int


def _validate(payload: dict, schema: dict, where: str) -> None:
    types = {"string": str, "number": (int, float), "boolean": bool, "object": dict, "array": list}
    for key in schema.get("required", []):
        if key not in payload:
            raise ToolError("invalid_args", f"{where}: missing {key}")
    for key, spec in schema.get("properties", {}).items():
        if key in payload and payload[key] is not None and not isinstance(payload[key], types[spec["type"]]):
            raise ToolError("invalid_args", f"{where}: {key} must be {spec['type']}")
    extra = set(payload) - set(schema.get("properties", {}))
    if extra:
        raise ToolError("invalid_args", f"{where}: unexpected {sorted(extra)}")


@dataclass
class ToolRegistry:
    today: date
    orders: dict = field(default_factory=lambda: json.loads(ORDERS.read_text("utf-8")))
    audit: list[AuditEntry] = field(default_factory=list)
    _tools: dict[str, tuple[ToolContract, Callable]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.register(ORDER_STATUS, self._order_status)
        self.register(REFUND_ELIGIBILITY, self._refund_eligibility)

    def register(self, contract: ToolContract, fn: Callable) -> None:
        if contract.side_effect == "write" and not contract.requires_approval:
            raise ValueError(f"{contract.name}: write tools must require approval")
        self._tools[contract.name] = (contract, fn)

    def contracts(self) -> list[ToolContract]:
        return [c for c, _ in self._tools.values()]

    def call(self, principal: Principal, name: str, args: dict) -> dict:
        """Enforcement order from E.1: scope, input schema, ownership, call, output schema, mask, audit."""
        contract, fn = self._tools[name]
        start = time.perf_counter()
        outcome = "ok"
        try:
            missing = contract.scopes - principal.scopes
            if missing:
                raise ToolError("forbidden", f"missing scopes {sorted(missing)}")
            _validate(args, contract.input_schema, f"{name} input")
            result = fn(principal, **args)
            _validate(result, contract.output_schema, f"{name} output")
            if contract.returns_pii:
                result = json.loads(mask(json.dumps(result, ensure_ascii=False))[0])
            return result
        except ToolError as err:
            outcome = err.code
            raise
        finally:
            ms = int((time.perf_counter() - start) * 1000)
            self.audit.append(AuditEntry(name, contract.version, principal.subject, outcome, ms))

    def _owned_order(self, principal: Principal, order_ref: str) -> dict:
        order = self.orders.get(order_ref.upper())
        # Same error for "missing" and "not yours" so the caller cannot probe other customers' orders.
        if order is None or (principal.role == "shopper" and order["customer"] != principal.customer_pseudo):
            raise ToolError("order_not_found", f"{order_ref} not visible to {principal.subject}")
        return order

    def _order_status(self, principal: Principal, order_ref: str) -> dict:
        o = self._owned_order(principal, order_ref)
        return {
            "order_ref": order_ref.upper(),
            "status": o["status"],
            "placed": o["placed"],
            "delivered": o.get("delivered"),
            "eta": o.get("eta"),
            "items": [{"sku": i["sku"], "name": i["name"], "price_aed": i["price_aed"]} for i in o["items"]],
        }

    def _refund_eligibility(self, principal: Principal, order_ref: str, item_sku: str | None = None, reason: str = "changed_mind") -> dict:
        o = self._owned_order(principal, order_ref)
        item = next((i for i in o["items"] if item_sku in (None, i["sku"])), None)
        if item is None:
            raise ToolError("item_not_found", f"{item_sku} not in {order_ref}")
        base = {"order_ref": order_ref.upper(), "item_name": item["name"], "refund_amount_aed": 0.0, "deadline": None}
        if o["status"] != "delivered":
            return base | {"eligible": False, "reason_code": "not_delivered", "rule_section_id": "returns-1"}
        days = (self.today - date.fromisoformat(o["delivered"])).days
        if reason == "damaged":
            ok = days <= 2
            deadline = date.fromisoformat(o["delivered"]) + timedelta(days=2)
            return base | {"eligible": ok, "reason_code": "damaged" if ok else "damage_report_late", "rule_section_id": "refunds-2",
                           "refund_amount_aed": item["price_aed"] if ok else 0.0, "deadline": deadline.isoformat()}
        if item["final_sale"]:
            return base | {"eligible": False, "reason_code": "final_sale", "rule_section_id": "returns-2"}
        if item["category"] in NON_RETURNABLE:
            return base | {"eligible": False, "reason_code": "hygiene", "rule_section_id": "returns-3"}
        window, rule = (7, "returns-2") if item["on_sale"] else (14, "returns-1")
        deadline = date.fromisoformat(o["delivered"]) + timedelta(days=window)
        ok = self.today <= deadline
        return base | {"eligible": ok, "reason_code": "within_window" if ok else "window_passed", "rule_section_id": rule,
                       "refund_amount_aed": item["price_aed"] if ok else 0.0, "deadline": deadline.isoformat()}


_ORDER_REF = {"type": "string"}

ORDER_STATUS = ToolContract(
    name="get_order_status",
    version="1.0.0",
    side_effect="none",
    scopes=frozenset({"orders:read:own"}),
    input_schema={"required": ["order_ref"], "properties": {"order_ref": _ORDER_REF}},
    output_schema={
        "required": ["order_ref", "status", "items"],
        "properties": {"order_ref": _ORDER_REF, "status": {"type": "string"}, "placed": {"type": "string"},
                       "delivered": {"type": "string"}, "eta": {"type": "string"}, "items": {"type": "array"}},
    },
    returns_pii=True,
    timeout_ms=800,
)

REFUND_ELIGIBILITY = ToolContract(
    name="get_refund_eligibility",
    version="1.0.0",
    side_effect="none",
    scopes=frozenset({"orders:read:own", "policy:read"}),
    input_schema={"required": ["order_ref"],
                  "properties": {"order_ref": _ORDER_REF, "item_sku": {"type": "string"}, "reason": {"type": "string"}}},
    output_schema={
        "required": ["order_ref", "eligible", "refund_amount_aed", "rule_section_id", "reason_code"],
        "properties": {"order_ref": _ORDER_REF, "item_name": {"type": "string"}, "eligible": {"type": "boolean"},
                       "refund_amount_aed": {"type": "number"}, "deadline": {"type": "string"},
                       "rule_section_id": {"type": "string"}, "reason_code": {"type": "string"}},
    },
    returns_pii=False,
    timeout_ms=800,
)


def shopper(customer_pseudo: str) -> Principal:
    return Principal(subject=f"shopper:{customer_pseudo}", role="shopper",
                     scopes=frozenset({"policy:read", "orders:read:own"}), customer_pseudo=customer_pseudo)


def support_agent(name: str) -> Principal:
    return Principal(subject=f"agent:{name}", role="support_agent",
                     scopes=frozenset({"policy:read", "orders:read:queue", "approvals:decide"}))
