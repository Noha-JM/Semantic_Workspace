"""Search service: lexical (Postgres FTS), vector (pgvector), hybrid (RRF).

The hybrid mode runs BOTH lexical and vector retrieval, then fuses ranked
lists with Reciprocal Rank Fusion. Provenance (which retrievers contributed,
per-source ranks, scores) is preserved on every result.
"""
from __future__ import annotations

from typing import Any, Sequence

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.services.bm25 import bm25_search
from app.services.embeddings import get_embedding_service
from app.services.vector_store import lexical_search, vector_search

RRF_K = 60  # default RRF constant (overridable via Settings / kwargs)


# ------------------------------------------------------------------
# Lexical
# ------------------------------------------------------------------
def search_lexical(db: Session, q: str, limit: int = 15) -> list[dict[str, Any]]:
    results = lexical_search(db, q, limit=limit)
    for i, r in enumerate(results):
        raw_score = float(r.get("score") or 0.0)
        r.update(
            {
                "retriever": "lexical",
                "rank": i + 1,
                "raw_score": raw_score,
                "score": round(raw_score * 100, 2),
                "match_type": "fts",
            }
        )
    return results


# ------------------------------------------------------------------
# BM25 (Okapi BM25 over chunks)
# ------------------------------------------------------------------
def search_bm25(db: Session, q: str, limit: int = 15) -> list[dict[str, Any]]:
    results = bm25_search(db, q, limit=limit)
    max_raw = max((float(r.get("score") or 0.0) for r in results), default=0.0)
    for i, r in enumerate(results):
        raw_score = float(r.get("score") or 0.0)
        norm_score = round((raw_score / max_raw) * 100, 2) if max_raw > 0 else 0.0
        r.update(
            {
                "retriever": "bm25",
                "rank": i + 1,
                "raw_score": round(raw_score, 4),
                "score": norm_score,
                "match_type": "bm25",
            }
        )
    return results


# ------------------------------------------------------------------
# Vector
# ------------------------------------------------------------------
def search_vector(
    db: Session,
    q: str,
    limit: int = 15,
    min_score: float = 0.0,
    paper_ids: Sequence[int] | None = None,
) -> list[dict[str, Any]]:
    emb = get_embedding_service().embed_one(q)
    results = vector_search(db, emb, limit=limit, min_score=min_score, paper_ids=paper_ids)
    for i, r in enumerate(results):
        raw_score = float(r.get("score") or 0.0)
        r.update(
            {
                "retriever": "vector",
                "rank": i + 1,
                "raw_score": raw_score,
                "score": round(raw_score * 100, 2),
                "match_type": "cosine",
            }
        )
    return results


# ------------------------------------------------------------------
# Hybrid — Reciprocal Rank Fusion of both retrievers
# ------------------------------------------------------------------
def fuse_rrf(
    lexical: list[dict[str, Any]],
    vector: list[dict[str, Any]],
    *,
    limit: int = 15,
    rrf_k: int = RRF_K,
    lexical_weight: float = 0.5,
    vector_weight: float = 0.5,
    candidate_k: int | None = None,
) -> list[dict[str, Any]]:
    """Fuse ranked lexical and vector candidate lists with Reciprocal Rank Fusion."""
    fused: dict[int, dict[str, Any]] = {}

    def upsert(rec: dict[str, Any], retriever: str, rank: int, weight: float) -> None:
        key = rec["chunk_id"]
        if key not in fused:
            fused[key] = {**rec, "provenance": {}}
        entry = fused[key]
        rrf_score = weight / (rrf_k + rank)
        entry["rrf_score"] = entry.get("rrf_score", 0.0) + rrf_score
        # Preserve raw cosine similarity when available so downstream evidence
        # thresholding is not overwritten by FTS score scaling.
        if retriever == "vector" and "raw_score" in rec:
            entry["raw_score"] = rec["raw_score"]
            entry["score"] = rec.get("score", entry.get("score"))
        entry["provenance"][retriever] = {"rank": rank, "raw_score": rec.get("score")}
        entry["match_type"] = (
            "both" if len(entry["provenance"]) == 2 else entry.get("match_type", retriever)
        )

    for rank, rec in enumerate(lexical, start=1):
        upsert(rec, "lexical", rank, lexical_weight)
    for rank, rec in enumerate(vector, start=1):
        upsert(rec, "vector", rank, vector_weight)

    merged = sorted(fused.values(), key=lambda r: r["rrf_score"], reverse=True)[:limit]

    for i, r in enumerate(merged):
        r["retriever"] = "hybrid"
        r["rank"] = i + 1
        r["fusion"] = {
            "method": "rrf",
            "k": rrf_k,
            "candidate_k": candidate_k if candidate_k is not None else max(len(lexical), len(vector)),
            "weights": {"lexical": lexical_weight, "vector": vector_weight},
            "lexical_results": len(lexical),
            "vector_results": len(vector),
        }
    return merged


def search_hybrid(
    db: Session,
    q: str,
    limit: int = 15,
    lexical_weight: float | None = None,
    vector_weight: float | None = None,
    min_score: float = 0.0,
    rrf_k: int | None = None,
    candidate_k: int | None = None,
    sparse_mode: str | None = None,
) -> list[dict[str, Any]]:
    settings = get_settings()
    k = rrf_k if rrf_k is not None else settings.rrf_k
    lex_w = lexical_weight if lexical_weight is not None else settings.rrf_lexical_weight
    vec_w = vector_weight if vector_weight is not None else settings.rrf_vector_weight
    fetch_k = max(limit, candidate_k if candidate_k is not None else settings.rrf_candidate_k)
    sparse = (sparse_mode or settings.hybrid_sparse_mode or "bm25").lower()

    lexical = search_bm25(db, q, limit=fetch_k) if sparse == "bm25" else search_lexical(db, q, limit=fetch_k)
    vector = search_vector(db, q, limit=fetch_k, min_score=min_score)
    merged = fuse_rrf(
        lexical,
        vector,
        limit=limit,
        rrf_k=k,
        lexical_weight=lex_w,
        vector_weight=vec_w,
        candidate_k=fetch_k,
    )
    for r in merged:
        r["fusion"]["sparse_mode"] = sparse
    return merged


# ------------------------------------------------------------------
# Aggregate entry point (kept API-compatible with existing /search)
# ------------------------------------------------------------------
def run_search(
    db: Session,
    q: str,
    mode: str = "hybrid",
    limit: int = 15,
    min_score: float = 0.0,
    rrf_k: int | None = None,
    lexical_weight: float | None = None,
    vector_weight: float | None = None,
    candidate_k: int | None = None,
    sparse_mode: str | None = None,
) -> dict[str, Any]:
    mode = (mode or "hybrid").lower()
    if mode == "lexical":
        results = search_lexical(db, q, limit)
    elif mode == "bm25":
        results = search_bm25(db, q, limit)
    elif mode == "vector":
        results = search_vector(db, q, limit, min_score)
    elif mode == "hybrid":
        results = search_hybrid(
            db,
            q,
            limit,
            lexical_weight=lexical_weight,
            vector_weight=vector_weight,
            min_score=min_score,
            rrf_k=rrf_k,
            candidate_k=candidate_k,
            sparse_mode=sparse_mode,
        )
    else:
        raise ValueError(f"unsupported mode: {mode}")

    # Paper-level projection for UI cards (chunk-level info kept too)
    papers: dict[int, dict[str, Any]] = {}
    for r in results:
        pid = r["paper_id"]
        if pid not in papers:
            papers[pid] = {
                "id": pid,
                "paper_id": pid,
                "title": r["title"],
                "abstract": None,
                "publication_year": r.get("year"),
                "doi": r.get("doi"),
                "venue": r.get("venue"),
                "score": r.get("score"),
                "rrf_score": r.get("rrf_score"),
                "retriever": r.get("retriever"),
                "match_type": r.get("match_type"),
                "provenance": r.get("provenance"),
                "fusion": r.get("fusion"),
                "matching_snippet": r.get("content"),
                "chunks": [],
            }
        papers[pid]["chunks"].append(
            {
                "chunk_id": r["chunk_id"],
                "snippet": (r.get("content") or "")[:280],
                "score": r.get("score"),
                "rank": r.get("rank"),
                "provenance": r.get("provenance"),
            }
        )

    # Search retrieval returns chunk metadata, not the paper's author
    # relationships. Load authors in one query so result cards can display
    # the names already stored during OpenAlex/CORE import.
    if papers:
        author_rows = db.execute(
            text(
                "SELECT pa.paper_id, a.name "
                "FROM paper_authors pa JOIN authors a ON a.id=pa.author_id "
                "WHERE pa.paper_id IN :paper_ids "
                "ORDER BY pa.paper_id, pa.author_order"
            ).bindparams(bindparam("paper_ids", expanding=True)),
            {"paper_ids": list(papers)},
        ).fetchall()
        for paper in papers.values():
            paper["authors"] = []
        for row in author_rows:
            papers[row.paper_id]["authors"].append({"name": row.name})

    return {"results": list(papers.values()), "mode": mode, "query": q, "chunks": results}
