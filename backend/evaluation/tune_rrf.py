"""RRF hyperparameter grid search over evaluation/queries.json (Track B).

Sweeps (sparse_mode, rrf_k, lexical_weight, vector_weight, candidate_k)
and reports Precision@K, Recall@K, MRR, and nDCG@K.

Usage inside srw_backend:
  python evaluation/tune_rrf.py --k 5
"""
from __future__ import annotations

import argparse
import itertools
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evaluation.evaluate import load_queries, score_retrieval_query


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--k", type=int, default=5)
    args = parser.parse_args()

    from app.db.databases import SessionLocal
    from app.services.search_service import run_search

    queries = [q for q in load_queries() if q.get("relevant_paper_ids")]
    grid = list(
        itertools.product(
            ["bm25", "fts"],
            [20, 40, 60, 100],
            [(0.3, 0.7), (0.5, 0.5), (0.7, 0.3)],
            [15, 30, 50],
        )
    )

    db = SessionLocal()
    results: list[dict] = []
    try:
        for sparse_mode, rrf_k, (lex_w, vec_w), cand_k in grid:
            precisions, recalls, rrs, ndcgs, latencies = [], [], [], [], []
            for q in queries:
                t0 = time.perf_counter()
                out = run_search(
                    db,
                    q["query"],
                    mode="hybrid",
                    limit=args.k,
                    rrf_k=rrf_k,
                    lexical_weight=lex_w,
                    vector_weight=vec_w,
                    candidate_k=cand_k,
                    sparse_mode=sparse_mode,
                )
                latencies.append((time.perf_counter() - t0) * 1000)
                got_ids = [r["id"] for r in out["results"]][: args.k]
                m = score_retrieval_query(got_ids, set(q["relevant_paper_ids"]), args.k)
                precisions.append(m["precision"])
                recalls.append(m["recall"])
                rrs.append(m["rr"])
                ndcgs.append(m["ndcg"])

            results.append(
                {
                    "sparse_mode": sparse_mode,
                    "rrf_k": rrf_k,
                    "weights": [lex_w, vec_w],
                    "candidate_k": cand_k,
                    f"precision@{args.k}": round(statistics.mean(precisions), 4),
                    f"recall@{args.k}": round(statistics.mean(recalls), 4),
                    "mrr": round(statistics.mean(rrs), 4),
                    f"ndcg@{args.k}": round(statistics.mean(ndcgs), 4),
                    "latency_ms_avg": round(statistics.mean(latencies), 1),
                }
            )
    finally:
        db.close()

    results.sort(
        key=lambda r: (r[f"ndcg@{args.k}"], r["mrr"], r[f"precision@{args.k}"], -r["latency_ms_avg"]),
        reverse=True,
    )
    print(json.dumps({"top_configs": results[:8], "total_configs": len(results)}, indent=2))


if __name__ == "__main__":
    main()
