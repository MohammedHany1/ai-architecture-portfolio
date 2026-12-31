"""Text helpers shared by retrieval, guards and evals."""

import re

_AR_CHARS = re.compile(r"[\u0600-\u06FF]")
_DIACRITICS = re.compile(r"[\u064B-\u0652\u0640]")  # harakat + tatweel
_TOKEN = re.compile(r"[\w\u0600-\u06FF]+", re.UNICODE)

STOPWORDS = {
    "the", "a", "an", "is", "are", "i", "my", "me", "you", "your", "do", "does", "can", "to", "of", "for",
    "it", "in", "on", "and", "or", "what", "how", "if", "be", "have", "with", "this", "that", "will",
    "في", "من", "على", "إلى", "الى", "عن", "هل", "ما", "كم", "أن", "ان", "او", "أو", "مع", "هذا", "هذه",
}


def is_arabic(text: str) -> bool:
    return len(_AR_CHARS.findall(text)) >= 3


def normalise(text: str) -> str:
    """Lower-case and unify Arabic letter variants. Used for matching only, never for display."""
    text = _DIACRITICS.sub("", text.lower())
    text = re.sub("[إأآا]", "ا", text)
    return text.replace("ى", "ي").replace("ة", "ه")


def tokens(text: str) -> list[str]:
    out = []
    for tok in _TOKEN.findall(normalise(text)):
        if tok in STOPWORDS:
            continue
        if len(tok) > 4 and tok.startswith("ال"):
            tok = tok[2:]
        out.append(tok)
    return out


def char_ngrams(text: str, n: int = 3) -> list[str]:
    t = f" {' '.join(tokens(text))} "
    return [t[i : i + n] for i in range(len(t) - n + 1)]


def numbers(text: str) -> set[str]:
    """Numbers as written (Western or Arabic-Indic digits), normalised to Western digits."""
    table = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
    out = set()
    for m in re.findall(r"\d+(?:\.\d+)?", text.translate(table)):
        if "." in m:
            m = m.rstrip("0").rstrip(".")
        out.add(m)
    return out
