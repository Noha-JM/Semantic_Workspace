"""GraphRAG pipeline.

vector seed retrieval → graph expansion → candidate fusion → evidence
selection → grounded LLM generation → citation validation.

Every claim in the answer must trace to a retrieved evidence chunk. When
evidence is insufficient the endpoint says so explicitly — the model is never
allowed to invent citations.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.services import graph_sync
from app.services.bm25 import bm25_search, tokenize
from app.services.search_service import search_hybrid, search_vector

logger = logging.getLogger(__name__)

MIN_EVIDENCE_SCORE = 0.55  # calibrated cosine floor [0..1] for usable evidence
MIN_BM25_SCORE = 12.0      # sparse support floor for out-of-corpus abstention
MAX_EVIDENCE = 6


def _normalized_score(rec: dict[str, Any]) -> float:
    """Return cosine similarity score normalized onto [0.0, 1.0]."""
    if rec.get("retriever") == "bm25":
        return 0.0
    if rec.get("raw_score") is not None:
        raw = float(rec["raw_score"])
        return raw if raw <= 1.0 else raw / 100.0
    score = float(rec.get("score") or 0.0)
    return score / 100.0 if score > 1.0 else score


# ----------------------------------------------------------------------
# 1-3. Retrieval: seeds + graph expansion + fusion
# ----------------------------------------------------------------------
def retrieve_evidence(
    db: Session,
    question: str,
    limit: int = 8,
    expand_hops: int = 1,
    use_graph: bool = True,
    min_score: float | None = None,
    min_bm25: float | None = None,
) -> list[dict[str, Any]]:
    """Hybrid retrieval seeded on the question, expanded via the graph."""
    settings = get_settings()
    floor = min_score if min_score is not None else settings.min_evidence_score
    bm25_floor = min_bm25 if min_bm25 is not None else settings.min_bm25_score

    seeds = search_vector(db, question, limit=6)

    # Check sparse BM25 support to guard against dense-embedding hubness on
    # out-of-corpus queries (e.g. unrelated topics scoring ~0.64 cosine).
    bm25_hits = bm25_search(db, question, limit=3)
    top_bm25 = float(bm25_hits[0]["score"]) if bm25_hits else 0.0

    if not seeds:
        if top_bm25 < bm25_floor:
            return []
        seeds = search_hybrid(db, question, limit=6)
        seeds = [s for s in seeds if s.get("provenance")]

    top_vec = max((_normalized_score(s) for s in seeds), default=0.0)
    # Require either strong semantic match (>= 0.70) or combined semantic + BM25 support
    if top_vec < floor or (top_vec < 0.70 and top_bm25 < bm25_floor):
        return []

    seed_paper_ids = sorted({s["paper_id"] for s in seeds})
    expanded: list[dict[str, Any]] = []

    if use_graph and graph_sync.is_graph_enabled() and seed_paper_ids:
        try:
            neighbours = graph_sync.graph_expand(seed_paper_ids, max_hops=expand_hops, limit=12)
            for n in neighbours:
                nid = n.get("paper_id")
                if nid is None:
                    continue
                # Pull the highest-similarity chunk specifically from the expanded paper
                extra = search_vector(
                    db,
                    question + " " + (n.get("title") or ""),
                    limit=1,
                    paper_ids=[nid],
                )
                for e in extra:
                    e["graph_hops"] = n.get("hops", 1)
                    e["expanded_from"] = seed_paper_ids
                expanded.extend(extra)
        except Exception as exc:
            logger.warning("graph expansion failed (continuing): %s", exc)

    # Candidate fusion: dedupe by chunk, keep best score, merge provenance
    candidates: dict[int, dict[str, Any]] = {}
    for rec in seeds + expanded:
        cid = rec["chunk_id"]
        norm = _normalized_score(rec)
        existing = candidates.get(cid)
        existing_retrievers = (existing or {}).get("provenance", {}).get("retrievers", [])
        retrievers = sorted(set(existing_retrievers + [rec.get("retriever", "vector")]))

        if existing is None or norm > _normalized_score(existing):
            prov = {**rec.get("provenance", {}), "retrievers": retrievers}
            candidates[cid] = {**rec, "raw_score": norm, "provenance": prov}
        else:
            existing.setdefault("provenance", {})["retrievers"] = retrievers

    ranked = sorted(candidates.values(), key=_normalized_score, reverse=True)
    return [r for r in ranked if _normalized_score(r) >= floor or r.get("retriever") == "hybrid"][:limit]


_PDF_REF_RE = re.compile(r"\[(\d{1,3}(?:\s*[,–-]\s*\d{1,3})*)\]")


def sanitize_evidence_text(text: str | None) -> str:
    """Neutralize paper-internal numeric references like [18] or [1, 2].

    Prevents raw PDF bibliography citations from colliding with our [1]..[N]
    evidence markers during generation and citation validation.
    """
    return _PDF_REF_RE.sub(r"(ref. \1)", text or "")


# ----------------------------------------------------------------------
# 4. Evidence window for the generator
# ----------------------------------------------------------------------
def build_evidence_context(evidence: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    blocks: list[str] = []
    citations: list[dict[str, Any]] = []
    for i, ev in enumerate(evidence, start=1):
        marker = f"[{i}]"
        snippet = sanitize_evidence_text(ev.get("content"))[:900]
        blocks.append(
            f"{marker} {ev['title']} ({ev.get('year') or 'n.d.'}) "
            f"— paper #{ev['paper_id']}, chunk #{ev['chunk_id']}:\n{snippet}"
        )
        citations.append(
            {
                "marker": marker,
                "paper_id": ev["paper_id"],
                "chunk_id": ev["chunk_id"],
                "title": ev["title"],
                "year": ev.get("year"),
                "doi": ev.get("doi"),
                "venue": ev.get("venue"),
                "score": round(_normalized_score(ev) * 100, 1),
                "snippet": snippet[:300],
                "graph_hops": ev.get("graph_hops", 0),
                "provenance": ev.get("provenance", {}),
            }
        )
    return "\n\n".join(blocks), citations


# ----------------------------------------------------------------------
# 5. Grounded generation
# ----------------------------------------------------------------------
def _generate_llm(question: str, context: str) -> str | None:
    """Use the configured LLM provider (openai or local OpenAI-compatible), or None."""
    s = get_settings()
    provider = (s.llm_provider or "none").lower()
    if provider == "none":
        return None
    if provider == "openai" and not s.openai_api_key and not s.llm_base_url:
        return None
    if provider == "local" and not s.llm_base_url:
        return None

    try:
        from openai import OpenAI

        client_kwargs: dict[str, Any] = {
            "api_key": s.openai_api_key or "local",
        }
        if s.llm_base_url:
            client_kwargs["base_url"] = s.llm_base_url

        client = OpenAI(**client_kwargs)
        resp = client.chat.completions.create(
            model=s.llm_model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a scientific research assistant. Answer ONLY from the numbered "
                        "evidence blocks provided. Cite every factual claim with its exact marker "
                        "like [1]. Do not extrapolate beyond the evidence. If the evidence does "
                        "not contain enough information to answer the question, respond starting "
                        "with 'Insufficient evidence:' and explain what is missing."
                    ),
                },
                {"role": "user", "content": f"Evidence:\n{context}\n\nQuestion: {question}"},
            ],
            temperature=0.2,
        )
        return resp.choices[0].message.content
    except Exception as exc:
        logger.warning("LLM generation failed, using extractive fallback: %s", type(exc).__name__)
        return None


_CITE_RE = re.compile(r"\[(\d{1,2})\]")
_ABSTENTION_RE = re.compile(
    r"^\s*(?:insufficient evidence|i cannot answer|cannot determine|not enough (?:information|evidence))",
    re.IGNORECASE,
)


def is_abstention(answer: str) -> bool:
    """Return True when the generated response explicitly abstains."""
    return bool(_ABSTENTION_RE.search(answer or ""))


def _extractive_answer(question: str, evidence: list[dict[str, Any]]) -> str:
    """Deterministic fallback: compose the answer from top evidence sentences."""
    if not evidence:
        return "Insufficient evidence in the indexed corpus to answer this question."
    lines = [f"Based on {len(evidence)} retrieved evidence chunk(s):", ""]
    for i, ev in enumerate(evidence[:4], start=1):
        cleaned = sanitize_evidence_text(ev.get("content"))
        sentences = re.split(r"(?<=[.!?])\s+", cleaned)
        best = " ".join(sentences[:2]).strip() or cleaned[:240]
        lines.append(f"[{i}] {ev['title']} ({ev.get('year') or 'n.d.'}): {best}")
    lines.append("")
    lines.append(
        "Note: extractive synthesis (no LLM configured). Each line cites its evidence chunk."
    )
    return "\n".join(lines)


def validate_citations(answer: str, citations: list[dict[str, Any]]) -> dict[str, Any]:
    """Ensure every [n] marker in the answer refers to real evidence."""
    valid_markers = {c["marker"] for c in citations}
    used = {f"[{m}]" for m in _CITE_RE.findall(answer)}
    fabricated = sorted(used - valid_markers)
    return {
        "cited_markers": sorted(used),
        "valid_markers": sorted(valid_markers),
        "fabricated_citations": fabricated,
        "all_citations_valid": not fabricated and bool(used),
    }


def audit_faithfulness(answer: str, citations: list[dict[str, Any]]) -> dict[str, Any]:
    """Measure claim-to-citation lexical support and citation precision."""
    if not answer or not citations:
        return {"cited_claims": 0, "supported_claims": 0, "citation_precision": 0.0}

    by_marker = {c["marker"]: tokenize(f"{c.get('title', '')} {c.get('snippet', '')}") for c in citations}
    cited_claims = 0
    supported_claims = 0

    for line in re.split(r"(?<=[.!?])\s+|\n+", answer):
        markers = [f"[{m}]" for m in _CITE_RE.findall(line)]
        if not markers:
            continue
        cited_claims += 1
        claim_tokens = set(tokenize(_CITE_RE.sub("", line)))
        if not claim_tokens:
            supported_claims += 1
            continue
        ev_tokens: set[str] = set()
        for mk in markers:
            ev_tokens.update(by_marker.get(mk, ()))
        overlap = len(claim_tokens & ev_tokens) / max(len(claim_tokens), 1)
        if overlap >= 0.25:
            supported_claims += 1

    precision = round(supported_claims / cited_claims, 4) if cited_claims else 0.0
    return {
        "cited_claims": cited_claims,
        "supported_claims": supported_claims,
        "citation_precision": precision,
    }


# ----------------------------------------------------------------------
# Pipeline entry point
# ----------------------------------------------------------------------
def answer_question(
    db: Session,
    question: str,
    limit: int = MAX_EVIDENCE,
    expand_hops: int = 1,
    use_graph: bool = True,
    min_score: float | None = None,
) -> dict[str, Any]:
    evidence = retrieve_evidence(
        db,
        question,
        limit=limit,
        expand_hops=expand_hops,
        use_graph=use_graph,
        min_score=min_score,
    )

    if not evidence:
        return {
            "answer": (
                "Insufficient evidence: no indexed chunk is relevant enough to answer "
                f"\"{question}\". Try ingesting more papers or rephrasing the question."
            ),
            "citations": [],
            "grounded": False,
            "abstained": True,
            "citation_check": {"all_citations_valid": True, "fabricated_citations": []},
            "retrieval": {
                "seeds": 0,
                "graph_expanded": 0,
                "evidence_used": 0,
                "graph_enabled": graph_sync.is_graph_enabled() if use_graph else False,
            },
        }

    context, citations = build_evidence_context(evidence)
    llm_answer = _generate_llm(question, context)
    generation_mode = "llm" if llm_answer is not None else "extractive"
    answer = llm_answer if llm_answer is not None else _extractive_answer(question, evidence)
    abstained = is_abstention(answer)
    check = validate_citations(answer, citations)

    if check["fabricated_citations"]:
        # Strip fabricated markers rather than presenting them
        for marker in check["fabricated_citations"]:
            answer = answer.replace(marker, "")
        check["fabricated_citations_removed"] = True

    faithfulness = audit_faithfulness(answer, citations) if not abstained else {
        "cited_claims": 0,
        "supported_claims": 0,
        "citation_precision": 1.0,
    }
    check["faithfulness"] = faithfulness

    seed_count = len([c for c in citations if not c["graph_hops"]])
    expanded_count = len([c for c in citations if c["graph_hops"]])

    return {
        "answer": answer,
        "citations": [] if abstained else citations,
        "grounded": not abstained,
        "abstained": abstained,
        "generation_mode": generation_mode,
        "citation_check": check,
        "retrieval": {
            "seeds": seed_count,
            "graph_expanded": expanded_count,
            "evidence_used": len(evidence),
            "graph_enabled": graph_sync.is_graph_enabled() if use_graph else False,
        },
    }
