"""LLM Gateway (Section E.2): callers name a route, never a model.

Adapters: Gemini (REST, free tier), Groq (OpenAI-compatible, used for a different-family judge) and a
deterministic Mock so the PoC and evals run with no key. Standard library only.
"""

import json
import os
import random
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Protocol

from .text import tokens

PRICE_IN_PER_M, PRICE_OUT_PER_M = 0.15, 0.60  # indicative, same as capstone/sizing.py


@dataclass
class Message:
    role: str  # "system" | "user" | "assistant"
    content: str


@dataclass
class LLMRequest:
    route: str
    messages: list[Message]
    response_schema: dict | None = None
    max_output_tokens: int | None = None
    trace_id: str = ""


@dataclass
class LLMResponse:
    text: str
    model: str
    route: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_ms: int
    fallback_used: bool = False


@dataclass(frozen=True)
class Route:
    max_output_tokens: int
    temperature: float
    prompt_version: str


ROUTES = {
    "assistant.answer": Route(300, 0.2, "answer@1.2.0"),
    "assistant.rewrite": Route(80, 0.0, "rewrite@1.0.0"),
    "assistant.compact": Route(250, 0.0, "compact@1.0.0"),
    "eval.judge": Route(400, 0.0, "judge@1.1.0"),
}


class GatewayUnavailable(Exception):
    pass


class Adapter(Protocol):
    name: str

    def generate(self, req: LLMRequest, route: Route) -> tuple[str, int, int]: ...


def _post(url: str, body: dict, headers: dict, timeout: float = 25) -> dict:
    data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(request, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class GeminiAdapter:
    def __init__(self, model: str, api_key: str):
        self.model, self._key, self.name = model, api_key, f"gemini:{model}"

    def generate(self, req: LLMRequest, route: Route) -> tuple[str, int, int]:
        system = "\n".join(m.content for m in req.messages if m.role == "system")
        contents = [
            {"role": "model" if m.role == "assistant" else "user", "parts": [{"text": m.content}]}
            for m in req.messages if m.role != "system"
        ]
        config = {"temperature": route.temperature, "maxOutputTokens": req.max_output_tokens or route.max_output_tokens}
        if "flash" in self.model:
            config["thinkingConfig"] = {"thinkingBudget": 0}
        if req.response_schema:
            config["responseMimeType"] = "application/json"
        body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents, "generationConfig": config}
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        try:
            out = _post(url, body, {"x-goog-api-key": self._key})
        except urllib.error.HTTPError as err:
            if err.code == 400 and "thinkingConfig" in config:  # model without thinking control
                config.pop("thinkingConfig")
                out = _post(url, body, {"x-goog-api-key": self._key})
            else:
                raise
        parts = out.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts).strip()
        usage = out.get("usageMetadata", {})
        return text, usage.get("promptTokenCount", 0), usage.get("candidatesTokenCount", 0)


class GroqAdapter:
    def __init__(self, model: str, api_key: str):
        self.model, self._key, self.name = model, api_key, f"groq:{model}"

    def generate(self, req: LLMRequest, route: Route) -> tuple[str, int, int]:
        body = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in req.messages],
            "temperature": route.temperature,
            "max_tokens": req.max_output_tokens or route.max_output_tokens,
        }
        if req.response_schema:
            body["response_format"] = {"type": "json_object"}
        out = _post("https://api.groq.com/openai/v1/chat/completions", body, {"Authorization": f"Bearer {self._key}"})
        usage = out.get("usage", {})
        return out["choices"][0]["message"]["content"].strip(), usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)


class MockAdapter:
    """Deterministic stand-in. It quotes the best-matching context block, so answers stay grounded."""

    name = "mock:extractive@1"

    def generate(self, req: LLMRequest, route: Route) -> tuple[str, int, int]:
        prompt = req.messages[-1].content
        text = {
            "assistant.answer": self._answer,
            "assistant.rewrite": self._rewrite,
            "assistant.compact": self._compact,
        }.get(req.route, lambda p: "")(prompt)
        return text, len(prompt) // 4, len(text) // 4

    @staticmethod
    def _section(prompt: str, name: str) -> str:
        m = re.search(rf"^{name}:\n(.*?)(?=^[A-Z]+:\n|\Z)", prompt, re.S | re.M)
        return m.group(1).strip() if m else ""

    def _answer(self, prompt: str) -> str:
        question = set(tokens(self._section(prompt, "QUESTION")))
        blocks = re.findall(r"^\[([\w-]+)\] (.+)$", self._section(prompt, "CONTEXT"), re.M)
        if not blocks:
            return "NO_ANSWER"
        sid, text = max(blocks, key=lambda b: len(question & set(tokens(b[1]))))
        sentences = re.split(r"(?<=[.!؟?])\s+", text)
        return " ".join(f"{s} [{sid}]" for s in sentences[:2])

    def _rewrite(self, prompt: str) -> str:
        facts = self._section(prompt, "FACTS").replace("\n", " ")
        return f"{self._section(prompt, 'QUESTION')} {facts}".strip()

    def _compact(self, prompt: str) -> str:
        lines = [ln for ln in self._section(prompt, "TURNS").splitlines() if ln.startswith("user:")]
        return " | ".join(ln[5:].strip()[:80] for ln in lines)[:600]


@dataclass
class _Breaker:
    failures: list[float] = field(default_factory=list)
    open_until: float = 0.0

    def allow(self) -> bool:
        return time.monotonic() >= self.open_until

    def record_failure(self) -> None:
        now = time.monotonic()
        self.failures = [t for t in self.failures if now - t < 30] + [now]
        if len(self.failures) >= 5:
            self.open_until = now + 30


class LLMGateway:
    def __init__(self, primary: Adapter, secondary: Adapter | None = None, judge: Adapter | None = None):
        self.primary, self.secondary, self.judge = primary, secondary, judge
        self.breaker = _Breaker()
        self.calls: list[LLMResponse] = []

    @classmethod
    def from_env(cls) -> "LLMGateway":
        gemini_key = os.getenv("GEMINI_API_KEY")
        groq_key = os.getenv("GROQ_API_KEY")
        model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        primary: Adapter = GeminiAdapter(model, gemini_key) if gemini_key else MockAdapter()
        fallback_model = os.getenv("GEMINI_FALLBACK_MODEL")
        secondary = GeminiAdapter(fallback_model, gemini_key) if gemini_key and fallback_model else None
        judge = None
        if groq_key:
            judge = GroqAdapter(os.getenv("GROQ_JUDGE_MODEL", "llama-3.3-70b-versatile"), groq_key)
        elif gemini_key:
            judge = GeminiAdapter(os.getenv("GEMINI_JUDGE_MODEL", model), gemini_key)
        return cls(primary, secondary, judge)

    def complete(self, req: LLMRequest) -> LLMResponse:
        route = ROUTES[req.route]
        chain = [self.judge] if req.route == "eval.judge" else [self.primary, self.secondary]
        chain = [a for a in chain if a is not None]
        if not chain:
            raise GatewayUnavailable(f"no adapter for {req.route}")
        for i, adapter in enumerate(chain):
            if i == 0 and adapter is self.primary and not self.breaker.allow():
                continue
            for attempt in range(2):  # one retry with jitter (C.6)
                start = time.perf_counter()
                try:
                    text, tin, tout = adapter.generate(req, route)
                except (urllib.error.URLError, TimeoutError, KeyError, IndexError, json.JSONDecodeError):
                    if adapter is self.primary:
                        self.breaker.record_failure()
                    if attempt == 0:
                        time.sleep(0.2 + random.random() * 0.5)
                    continue
                resp = LLMResponse(
                    text=text, model=adapter.name, route=req.route, input_tokens=tin, output_tokens=tout,
                    cost_usd=tin * PRICE_IN_PER_M / 1e6 + tout * PRICE_OUT_PER_M / 1e6,
                    latency_ms=int((time.perf_counter() - start) * 1000), fallback_used=i > 0,
                )
                self.calls.append(resp)
                return resp
        raise GatewayUnavailable(f"all adapters failed for {req.route}")
