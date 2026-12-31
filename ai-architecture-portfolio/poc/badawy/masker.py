"""PII Masker (Section D.2): masks before any model call or log write. Fails closed in the orchestrator."""

import re

# Order references (BW-123456) are not masked: ownership is enforced by the tool layer (E.1).
PATTERNS = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("EMIRATES_ID", re.compile(r"\b784[-\s]?\d{4}[-\s]?\d{7}[-\s]?\d\b")),
    ("CARD", re.compile(r"\b(?:\d[ -]?){13,16}\b")),
    ("PHONE", re.compile(r"(?:\+971|00971|\b0)[\s-]?5\d(?:[\s-]?\d){7}\b")),
    ("PHONE", re.compile(r"(?:\+971|00971|\b0)[\s-]?[234679](?:[\s-]?\d){7}\b")),
]


def mask(text: str) -> tuple[str, dict[str, int]]:
    """Return masked text and a count per PII type. Placeholders keep the sentence readable."""
    counts: dict[str, int] = {}
    for label, pattern in PATTERNS:
        text, n = pattern.subn(f"[{label}]", text)
        if n:
            counts[label] = counts.get(label, 0) + n
    return text, counts


def contains_pii(text: str) -> bool:
    return any(p.search(text) for _, p in PATTERNS)
