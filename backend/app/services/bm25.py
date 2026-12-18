"""Okapi BM25 sparse retrieval over indexed chunks.

Provides a reproducible, length-normalized BM25 baseline (k1=1.5, b=0.75)
alongside PostgreSQL FTS so lexical vs. BM25 vs. dense vs. RRF hybrid can be
benchmarked on identical chunks.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Sequence

from sqlalchemy import text
from sqlalchemy.orm import Session

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
        "has", "have", "in", "is", "it", "its", "of", "on", "or", "that",
        "the", "their", "these", "this", "to", "was", "were", "which", "with",
    }
)


def tokenize(text_value: str) -> list[str]:
    """Lowercase alphanumeric tokenization with light stopword removal."""
    tokens = _TOKEN_RE.findall((text_value or "").lower())
    filtered = [t for t in tokens if t not in _STOPWORDS and len(t) > 1]
    return filtered or tokens


class OkapiBM25:
    """In-memory Okapi BM25 scorer over a sequence of tokenized documents."""

    def __init__(
        self,
        corpus_tokens: Sequence[list[str]],
        *,
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        self.k1 = k1
        self.b = b
        self.corpus_size = len(corpus_tokens)
        self.doc_freqs: list[Counter[str]] = []
        self.doc_lengths: list[int] = []
        df: Counter[str] = Counter()

        for doc in corpus_tokens:
            tf = Counter(doc)
            self.doc_freqs.append(tf)
            self.doc_lengths.append(len(doc))
            for term in tf:
                df[term] += 1

        self.avgdl = (
            sum(self.doc_lengths) / self.corpus_size if self.corpus_size > 0 else 0.0
        )
        # Robertson-Sparck Jones non-negative IDF (BM25+)
        self.idf: dict[str, float] = {
            term: math.log(1.0 + (self.corpus_size - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }

    def score_all(self, query_tokens: Sequence[str]) -> list[float]:
        if self.corpus_size == 0 or not query_tokens or self.avgdl == 0.0:
            return [0.0] * self.corpus_size

        scores = [0.0] * self.corpus_size
        for q_term in query_tokens:
            idf = self.idf.get(q_term)
            if idf is None:
                continue
            for idx, tf_map in enumerate(self.doc_freqs):
                tf = tf_map.get(q_term, 0)
                if tf == 0:
                    continue
                dl = self.doc_lengths[idx]
                denom = tf + self.k1 * (1.0 - self.b + self.b * (dl / self.avgdl))
                scores[idx] += idf * (tf * (self.k1 + 1.0)) / denom
        return scores


def bm25_search(
    db: Session,
    query: str,
    limit: int = 15,
    *,
    k1: float = 1.5,
    b: float = 0.75,
) -> list[dict[str, Any]]:
    """Run Okapi BM25 over all indexed chunks in PostgreSQL."""
    q_tokens = tokenize(query)
    if not q_tokens:
        return []

    rows = db.execute(
        text(
            """
            SELECT c.id AS chunk_id,
                   c.paper_id,
                   p.title,
                   p.publication_year AS year,
                   p.doi,
                   p.venue,
                   c.content
            FROM chunks c
            JOIN papers p ON p.id = c.paper_id
            ORDER BY c.id
            """
        )
    ).fetchall()
    if not rows:
        return []

    records = [dict(r._mapping) for r in rows]
    corpus_tokens = [tokenize(r["content"]) for r in records]
    scorer = OkapiBM25(corpus_tokens, k1=k1, b=b)
    scores = scorer.score_all(q_tokens)

    scored = [
        {**rec, "score": raw_score}
        for rec, raw_score in zip(records, scores)
        if raw_score > 0.0
    ]
    scored.sort(key=lambda r: r["score"], reverse=True)
    return scored[:limit]
