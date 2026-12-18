"""Reproducible retrieval / RAG evaluation.

Measures over evaluation/queries.json:
  - Precision@K, Recall@K, MRR, nDCG@K for lexical / vector / hybrid retrieval
  - latency per mode
  - Standard RAG vs. GraphRAG grounding, abstention, and citation correctness

Usage (with docker-compose stack running):
  RUN_EVAL=1 python evaluation/evaluate.py [--k 5]
or inside the backend container:
  docker exec srw_backend python evaluation/evaluate.py --k 5
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

QUERIES_FILE = Path(__file__).parent / "queries.json"


def load_queries() -> list[dict]:
    with open(QUERIES_FILE) as fh:
        data = json.load(fh)
    return data["queries"]


def compute_ndcg_at_k(
    ranked_ids: list[int],
    relevant_ids: set[int],
    k: int,
    grades: dict[int, float] | None = None,
) -> float:
    """Compute nDCG@K using binary relevance or optional graded scores."""
    if k <= 0 or not relevant_ids:
        return 0.0

    def gain(doc_id: int) -> float:
        if grades is not None:
            return float(grades.get(doc_id, 0.0))
        return 1.0 if doc_id in relevant_ids else 0.0

    dcg = 0.0
    for idx, doc_id in enumerate(ranked_ids[:k], start=1):
        rel = gain(doc_id)
        if rel > 0:
            dcg += (2.0**rel - 1.0) / math.log2(idx + 1)

    ideal_rels = sorted((gain(doc_id) for doc_id in relevant_ids), reverse=True)[:k]
    idcg = sum(
        (2.0**rel - 1.0) / math.log2(idx + 1)
        for idx, rel in enumerate(ideal_rels, start=1)
        if rel > 0
    )
    return dcg / idcg if idcg > 0 else 0.0


def score_retrieval_query(
    got_ids: list[int],
    relevant_ids: set[int],
    k: int,
    grades: dict[int, float] | None = None,
) -> dict[str, float]:
    """Compute Precision@K, Recall@K, MRR, and nDCG@K for one ranked list."""
    ranked = got_ids[:k]
    hits = [1 if pid in relevant_ids else 0 for pid in ranked]
    precision = sum(hits) / k if k else 0.0
    recall = sum(hits) / len(relevant_ids) if relevant_ids else 0.0

    rr = 0.0
    for rank, pid in enumerate(ranked, start=1):
        if pid in relevant_ids:
            rr = 1.0 / rank
            break

    ndcg = compute_ndcg_at_k(ranked, relevant_ids, k, grades=grades)
    return {"precision": precision, "recall": recall, "rr": rr, "ndcg": ndcg}


def _p95(latencies: list[float]) -> float:
    if not latencies:
        return 0.0
    ordered = sorted(latencies)
    idx = max(0, int(math.ceil(len(ordered) * 0.95)) - 1)
    return round(ordered[idx], 1)


def evaluate_retrieval(db, queries: list[dict], k: int) -> dict:
    from app.services.search_service import run_search

    eval_queries = [q for q in queries if q.get("relevant_paper_ids")]
    report: dict[str, dict] = {}
    for mode in ("lexical", "bm25", "vector", "hybrid"):
        precisions, recalls, rrs, ndcgs, latencies = [], [], [], [], []

        for q in eval_queries:
            t0 = time.perf_counter()
            out = run_search(db, q["query"], mode=mode, limit=k)
            latencies.append((time.perf_counter() - t0) * 1000)

            got_ids = [r["id"] for r in out["results"]][:k]
            rel = set(q["relevant_paper_ids"])
            raw_grades = q.get("relevance_scores") or {}
            grades = {int(pid): float(score) for pid, score in raw_grades.items()} if raw_grades else None

            metrics = score_retrieval_query(got_ids, rel, k, grades=grades)
            precisions.append(metrics["precision"])
            recalls.append(metrics["recall"])
            rrs.append(metrics["rr"])
            ndcgs.append(metrics["ndcg"])

        report[mode] = {
            f"precision@{k}": round(statistics.mean(precisions), 4) if precisions else 0.0,
            f"recall@{k}": round(statistics.mean(recalls), 4) if recalls else 0.0,
            "mrr": round(statistics.mean(rrs), 4) if rrs else 0.0,
            f"ndcg@{k}": round(statistics.mean(ndcgs), 4) if ndcgs else 0.0,
            "latency_ms_avg": round(statistics.mean(latencies), 1) if latencies else 0.0,
            "latency_ms_p95": _p95(latencies),
        }
    return report


def evaluate_graphrag(db, queries: list[dict], *, use_graph: bool = True) -> dict:
    from app.services.graphrag import answer_question

    latencies: list[float] = []
    grounded_count = 0
    abstained_count = 0
    citation_correct = 0
    graph_expanded_answers = 0

    answerable = [q for q in queries if q.get("answerable", True)]
    unanswerable = [q for q in queries if not q.get("answerable", True)]
    correct_abstentions = 0
    false_grounding = 0
    citation_precisions: list[float] = []

    for q in queries:
        t0 = time.perf_counter()
        result = answer_question(db, q["query"], use_graph=use_graph)
        latencies.append((time.perf_counter() - t0) * 1000)

        is_answerable = q.get("answerable", True)
        is_grounded = bool(result.get("grounded")) and bool(result.get("citations"))

        if is_grounded:
            grounded_count += 1
            if result["citation_check"]["all_citations_valid"]:
                citation_correct += 1
            faith = result["citation_check"].get("faithfulness") or {}
            if "citation_precision" in faith:
                citation_precisions.append(float(faith["citation_precision"]))
            if result.get("retrieval", {}).get("graph_expanded", 0) > 0:
                graph_expanded_answers += 1
            if not is_answerable:
                false_grounding += 1
        else:
            abstained_count += 1
            if not is_answerable:
                correct_abstentions += 1
            # Explicit "insufficient evidence" is valid citation behaviour
            citation_correct += 1

    return {
        "queries": len(queries),
        "answerable_queries": len(answerable),
        "unanswerable_queries": len(unanswerable),
        "grounded_answers": grounded_count,
        "abstained_answers": abstained_count,
        "abstention_accuracy": (
            round(correct_abstentions / len(unanswerable), 4) if unanswerable else None
        ),
        "false_grounding_count": false_grounding,
        "graph_expanded_answers": graph_expanded_answers,
        "citation_correctness": round(citation_correct / len(queries), 4) if queries else 0.0,
        "citation_precision_avg": (
            round(statistics.mean(citation_precisions), 4) if citation_precisions else 0.0
        ),
        "latency_ms_avg": round(statistics.mean(latencies), 1) if latencies else 0.0,
        "latency_ms_p95": _p95(latencies),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--k", type=int, default=5)
    args = parser.parse_args()

    from app.db.databases import SessionLocal

    db = SessionLocal()
    try:
        queries = load_queries()
        dataset_name = json.loads(QUERIES_FILE.read_text()).get("dataset", "srw-retrieval-eval-v2")
        retrieval = evaluate_retrieval(db, queries, args.k)
        standard_rag = evaluate_graphrag(db, queries, use_graph=False)
        graphrag = evaluate_graphrag(db, queries, use_graph=True)

        report = {
            "dataset": dataset_name,
            "k": args.k,
            "retrieval": retrieval,
            "standard_rag": standard_rag,
            "graphrag": graphrag,
        }
        print(json.dumps(report, indent=2))

        out = Path(__file__).parent / "results.json"
        out.write_text(json.dumps(report, indent=2))
        print(f"\nSaved to {out}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
