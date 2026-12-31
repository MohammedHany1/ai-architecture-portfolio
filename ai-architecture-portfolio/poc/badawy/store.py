"""State (C.3) and HITL approval (E.3): SQLite stands in for PostgreSQL. Text is stored masked."""

import json
import sqlite3
import uuid
from dataclasses import dataclass

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
  id TEXT PRIMARY KEY, customer_pseudo TEXT NOT NULL, lang TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open', summary TEXT DEFAULT '', summary_upto INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS messages (
  conversation_id TEXT REFERENCES conversations(id) ON DELETE CASCADE, turn_no INTEGER NOT NULL,
  role TEXT NOT NULL, content_masked TEXT NOT NULL, tokens INTEGER NOT NULL, chunk_ids TEXT,
  model TEXT, prompt_version TEXT, latency_ms INTEGER, PRIMARY KEY (conversation_id, turn_no, role)
);
CREATE TABLE IF NOT EXISTS pinned_facts (
  conversation_id TEXT REFERENCES conversations(id) ON DELETE CASCADE, key TEXT NOT NULL,
  value TEXT NOT NULL, source_turn INTEGER NOT NULL, PRIMARY KEY (conversation_id, key)
);
CREATE TABLE IF NOT EXISTS proposals (
  id TEXT PRIMARY KEY, idempotency_key TEXT UNIQUE NOT NULL, conversation_id TEXT, action TEXT NOT NULL,
  args TEXT NOT NULL, rationale TEXT, evidence TEXT, risk_tier TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending', decided_by TEXT, decision_reason TEXT
);
"""

RECENT_TURNS = 4
COMPACT_AFTER_TURNS = 6


@dataclass
class Proposal:
    id: str
    idempotency_key: str
    action: str
    args: dict
    rationale: str
    evidence: list[str]
    risk_tier: str
    status: str = "pending"
    decided_by: str | None = None
    decision_reason: str | None = None


class Store:
    def __init__(self, path: str = ":memory:"):
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)

    # ---- conversations ----
    def new_conversation(self, customer_pseudo: str, lang: str) -> str:
        cid = str(uuid.uuid4())
        self.db.execute("INSERT INTO conversations (id, customer_pseudo, lang) VALUES (?, ?, ?)", (cid, customer_pseudo, lang))
        self.db.commit()
        return cid

    def next_turn(self, cid: str) -> int:
        row = self.db.execute("SELECT COALESCE(MAX(turn_no), 0) FROM messages WHERE conversation_id = ?", (cid,)).fetchone()
        return row[0] + 1

    def add_message(self, cid: str, turn: int, role: str, text: str, chunk_ids=(), model=None, prompt_version=None, latency_ms=None) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO messages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (cid, turn, role, text, max(1, len(text) // 4), json.dumps(list(chunk_ids)), model, prompt_version, latency_ms),
        )
        self.db.commit()

    def history(self, cid: str) -> tuple[str, list[tuple[int, str, str]]]:
        """Return (rolling summary, verbatim turns after the summary)."""
        summary, upto = self.db.execute("SELECT summary, summary_upto FROM conversations WHERE id = ?", (cid,)).fetchone()
        rows = self.db.execute(
            "SELECT turn_no, role, content_masked FROM messages WHERE conversation_id = ? AND turn_no > ? ORDER BY turn_no, role DESC",
            (cid, upto),
        ).fetchall()
        return summary, rows

    def all_text(self, cid: str) -> str:
        rows = self.db.execute("SELECT content_masked FROM messages WHERE conversation_id = ?", (cid,)).fetchall()
        summary = self.db.execute("SELECT summary FROM conversations WHERE id = ?", (cid,)).fetchone()[0]
        return "\n".join([summary] + [r[0] for r in rows])

    def needs_compaction(self, cid: str) -> int | None:
        """Turn number to summarise up to, or None. Keeps the last RECENT_TURNS turns verbatim."""
        _, rows = self.history(cid)
        turns = sorted({r[0] for r in rows})
        if len(turns) < COMPACT_AFTER_TURNS:
            return None
        return turns[-RECENT_TURNS - 1]

    def save_summary(self, cid: str, summary: str, upto: int) -> None:
        self.db.execute("UPDATE conversations SET summary = ?, summary_upto = ? WHERE id = ?", (summary, upto, cid))
        self.db.commit()

    def pin(self, cid: str, key: str, value: str, turn: int) -> None:
        self.db.execute("INSERT OR REPLACE INTO pinned_facts VALUES (?, ?, ?, ?)", (cid, key, value, turn))
        self.db.commit()

    def facts(self, cid: str) -> dict[str, str]:
        return dict(self.db.execute("SELECT key, value FROM pinned_facts WHERE conversation_id = ?", (cid,)).fetchall())

    def erase(self, cid: str) -> None:
        """PDPL erasure: cascades to messages and facts; the summary lives on the same row."""
        self.db.execute("DELETE FROM conversations WHERE id = ?", (cid,))
        self.db.commit()

    # ---- approval queue (HITL) ----
    def propose(self, cid: str, p: Proposal) -> Proposal:
        existing = self.db.execute("SELECT id FROM proposals WHERE idempotency_key = ?", (p.idempotency_key,)).fetchone()
        if existing:
            return self.proposal(existing[0])
        self.db.execute(
            "INSERT INTO proposals (id, idempotency_key, conversation_id, action, args, rationale, evidence, risk_tier) VALUES (?,?,?,?,?,?,?,?)",
            (p.id, p.idempotency_key, cid, p.action, json.dumps(p.args), p.rationale, json.dumps(p.evidence), p.risk_tier),
        )
        self.db.commit()
        return p

    def proposal(self, pid: str) -> Proposal:
        r = self.db.execute(
            "SELECT id, idempotency_key, action, args, rationale, evidence, risk_tier, status, decided_by, decision_reason FROM proposals WHERE id = ?",
            (pid,),
        ).fetchone()
        return Proposal(r[0], r[1], r[2], json.loads(r[3]), r[4], json.loads(r[5]), r[6], r[7], r[8], r[9])

    def pending(self) -> list[Proposal]:
        ids = self.db.execute("SELECT id FROM proposals WHERE status = 'pending'").fetchall()
        return [self.proposal(i[0]) for i in ids]

    def decide(self, pid: str, approver: str, approve: bool, reason: str) -> Proposal:
        self.db.execute(
            "UPDATE proposals SET status = ?, decided_by = ?, decision_reason = ? WHERE id = ? AND status = 'pending'",
            ("approved" if approve else "rejected", approver, reason, pid),
        )
        self.db.commit()
        return self.proposal(pid)
