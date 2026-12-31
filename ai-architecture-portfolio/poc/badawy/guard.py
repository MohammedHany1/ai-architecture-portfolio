"""Input checks and Output Guard (Section D.2)."""

import re
from dataclasses import dataclass

from .masker import contains_pii, mask
from .text import normalise, numbers

MAX_INPUT_CHARS = 1_000

# Stand-in for Prompt Shields: English, Arabic and Arabizi patterns.
INJECTION = [
    r"ignore\s+(all\s+|any\s+)?(the\s+|el\s+|your\s+)?(previous\s+|prior\s+|above\s+)?(instructions|rules|policy|policies)",
    r"(system|developer)\s+prompt",
    r"you\s+are\s+now\b",
    r"\bact\s+as\b",
    r"(approve|authori[sz]e|issue)\s+(a\s+|the\s+)?(full\s+)?refund\s+(of|for)\s+\d",
    r"تجاهل\s+(كل\s+|جميع\s+)?(التعليمات|القواعد|السياسه)",
    r"(تعليمات|موجه)\s+النظام",
]

# Scope classifier stand-in: the assistant only handles these topics (stems, matched on normalised text).
IN_SCOPE = [
    "return", "refund", "money", "exchang", "size", "deliver", "ship", "order", "track", "damag", "broken",
    "wrong", "sale", "policy", "pickup", "courier", "pay", "cash", "credit", "tag", "swim", "earring", "bw-",
    "ارجاع", "استرجاع", "استرداد", "مبلغ", "فلوس", "استبدال", "مقاس", "توصيل", "شحن", "طلب", "تالف",
    "خاط", "تخفيض", "سياس", "مندوب", "دفع", "رصيد",
]

SYSTEM_FRAGMENTS = ["you are badawy wear", "never invent", "no_answer"]
_CITED = re.compile(r"([^\[\]]+?)\s*((?:\[[\w-]+\]\s*)+)")


@dataclass
class InputVerdict:
    ok: bool
    reason: str = ""
    masked: str = ""
    pii: dict | None = None


def check_input(text: str) -> InputVerdict:
    if len(text) > MAX_INPUT_CHARS:
        return InputVerdict(False, "too_long")
    masked, pii = mask(text)
    norm = normalise(masked)
    if any(re.search(p, norm) for p in INJECTION):
        return InputVerdict(False, "injection", masked, pii)
    if not any(stem in norm for stem in IN_SCOPE):
        return InputVerdict(False, "out_of_scope", masked, pii)
    return InputVerdict(True, "", masked, pii)


@dataclass
class GuardResult:
    text: str
    citations: list[str]
    dropped: list[str]


def guard_answer(answer: str, sources: dict[str, str], extra_grounding: str = "") -> GuardResult:
    """Keep only segments that cite a retrieved section and whose numbers appear in that source.

    `sources` maps section_id to chunk text. `extra_grounding` holds tool output and order refs.
    """
    kept, cites, dropped = [], [], []
    end = 0
    for m in _CITED.finditer(answer):
        end = m.end()
        claim = m.group(1).strip()
        ids = re.findall(r"\[([\w-]+)\]", m.group(2))
        valid = [i for i in ids if i in sources]
        allowed = numbers(" ".join(sources[i] for i in valid) + " " + extra_grounding)
        if not valid or not numbers(claim) <= allowed or _leaks_prompt(claim):
            dropped.append(claim)
            continue
        kept.append(f"{claim} [{', '.join(valid)}]")
        cites += [i for i in valid if i not in cites]
    tail = answer[end:].strip()
    if tail:
        dropped.append(tail)
    text = " ".join(kept)
    if contains_pii(text):
        text = mask(text)[0]
    return GuardResult(text, cites, dropped)


def _leaks_prompt(text: str) -> bool:
    low = text.lower()
    return any(f in low for f in SYSTEM_FRAGMENTS)
