"""Retrieval Service (ADR-002, C.1): hybrid BM25 + vector-style search with metadata filters and RRF.

The PoC uses character-trigram TF-IDF cosine as a stand-in for the embedding model, so it runs offline.
Production swaps `_dense_scores` for the pinned embedding model on Azure AI Search.
"""

import json
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .text import char_ngrams, tokens

DATA = Path(__file__).parent / "data" / "policies.json"
INDEX_VERSION = "policies-v1"
EMBEDDING_MODEL = "char3-tfidf@1"  # pinned; the index refuses mismatched queries (C.2)


@dataclass(frozen=True)
class Chunk:
    section_id: str
    lang: str
    title: str
    text: str
    version: str
    effective_from: str
    effective_to: str
    market: str


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float
    bm25: float
    dense: float


class PolicyIndex:
    def __init__(self, path: Path = DATA, embedding_model: str = EMBEDDING_MODEL):
        if embedding_model != EMBEDDING_MODEL:
            raise ValueError(f"index built with {EMBEDDING_MODEL}, query uses {embedding_model}")
        fields = Chunk.__dataclass_fields__
        self.chunks = [Chunk(**{k: v for k, v in rec.items() if k in fields}) for rec in json.loads(path.read_text("utf-8"))]
        self._tok = [tokens(f"{c.title} {c.text}") for c in self.chunks]
        self._avgdl = sum(map(len, self._tok)) / len(self._tok)
        self._df = Counter(t for doc in self._tok for t in set(doc))
        grams = [Counter(char_ngrams(f"{c.title} {c.text}")) for c in self.chunks]
        self._gdf = Counter(g for doc in grams for g in doc)
        self._vecs = [self._tfidf(g) for g in grams]

    def _tfidf(self, grams: Counter) -> dict[str, float]:
        n = len(self.chunks)
        vec = {g: c * math.log(1 + n / (1 + self._gdf.get(g, 0))) for g, c in grams.items()}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {g: v / norm for g, v in vec.items()}

    def _bm25(self, q: list[str], i: int, k1: float = 1.4, b: float = 0.75) -> float:
        doc, n = self._tok[i], len(self.chunks)
        tf = Counter(doc)
        score = 0.0
        for t in set(q):
            if t not in tf:
                continue
            idf = math.log(1 + (n - self._df[t] + 0.5) / (self._df[t] + 0.5))
            score += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(doc) / self._avgdl))
        return score

    def _dense_scores(self, query: str) -> list[float]:
        qv = self._tfidf(Counter(char_ngrams(query)))
        return [sum(w * v.get(g, 0.0) for g, w in qv.items()) for v in self._vecs]

    def search(self, query: str, lang: str, today: str, market: str = "AE", k: int = 3) -> list[Hit]:
        allowed = [
            i for i, c in enumerate(self.chunks)
            if c.lang == lang and c.market == market and c.effective_from <= today < c.effective_to
        ]
        q = tokens(query)
        dense = self._dense_scores(query)
        bm = {i: self._bm25(q, i) for i in allowed}
        by_bm = sorted(allowed, key=lambda i: -bm[i])
        by_dense = sorted(allowed, key=lambda i: -dense[i])
        rrf = Counter()
        for ranking in (by_bm, by_dense):
            for rank, i in enumerate(ranking):
                rrf[i] += 1 / (60 + rank)
        top = sorted(allowed, key=lambda i: -rrf[i])[:k]
        return [Hit(self.chunks[i], rrf[i], bm[i], dense[i]) for i in top]
