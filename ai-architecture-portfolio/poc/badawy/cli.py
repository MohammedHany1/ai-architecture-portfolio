"""Interactive demo.

    python -m badawy.cli                    # shopper cust_001, mock model unless GEMINI_API_KEY is set
    python -m badawy.cli --customer cust_002
    python -m badawy.cli --list-models      # models your Gemini key can use

Commands: /new  /queue  /approve <id>  /reject <id>  /facts  /audit  /erase  /quit
"""

import argparse
import json
import os
import sys
import urllib.request
from datetime import date

from .gateway import LLMGateway
from .orchestrator import Orchestrator
from .store import Store
from .tools import shopper, support_agent


def list_models() -> None:
    key = os.environ["GEMINI_API_KEY"]
    req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models", headers={"x-goog-api-key": key})
    with urllib.request.urlopen(req, timeout=20) as resp:
        for m in json.load(resp)["models"]:
            if "generateContent" in m.get("supportedGenerationMethods", []):
                print(m["name"].removeprefix("models/"))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdin.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--customer", default="cust_001")
    ap.add_argument("--today", default=os.getenv("BW_TODAY", date.today().isoformat()))
    ap.add_argument("--db", default=":memory:")
    ap.add_argument("--list-models", action="store_true")
    args = ap.parse_args()
    if args.list_models:
        return list_models()

    gateway = LLMGateway.from_env()
    bot = Orchestrator(gateway, Store(args.db), today=date.fromisoformat(args.today))
    user = shopper(args.customer)
    agent = support_agent("sara")
    cid = bot.start(user)
    print(f"Badawy Wear assistant | customer={args.customer} | today={args.today} | model={gateway.primary.name}")
    print("Type a question in English or Arabic. /help for commands.\n")

    while True:
        try:
            text = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        if text.startswith("/"):
            cmd, _, arg = text.partition(" ")
            if cmd == "/quit":
                break
            if cmd == "/new":
                cid = bot.start(user)
                print("(new conversation)")
            elif cmd == "/queue":
                for p in bot.store.pending():
                    print(f"  {p.id}  {p.action} {p.args}  risk={p.risk_tier}\n         why: {p.rationale}")
                print("  (empty)" if not bot.store.pending() else "")
            elif cmd in ("/approve", "/reject"):
                p = bot.store.decide(arg, agent.subject, cmd == "/approve", "demo decision")
                print(f"  {p.id} -> {p.status} by {p.decided_by}")
            elif cmd == "/facts":
                print(" ", bot.store.facts(cid))
            elif cmd == "/audit":
                for a in bot.tools.audit:
                    print(f"  {a.tool}@{a.version} {a.principal} -> {a.outcome} ({a.latency_ms} ms)")
            elif cmd == "/erase":
                bot.store.erase(cid)
                cid = bot.start(user)
                print("(conversation erased: messages, facts and summary deleted)")
            else:
                print(__doc__)
            continue

        r = bot.handle(user, cid, text)
        print(f"bot> {r.text}")
        hops = ", ".join(f"{h} {ms}ms" for h, ms in r.trace)
        print(f"     [{r.behaviour}] sources={r.citations} tools={r.tools} models={r.models} cost=${r.cost_usd:.5f}")
        print(f"     trace: {hops}")
        if r.dropped:
            print(f"     guard dropped: {r.dropped}")
        print()


if __name__ == "__main__":
    main()
