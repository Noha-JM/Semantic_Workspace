"""Chunking ablation study & corpus re-ingestion helper (Track A).

Reads cached PDFs from MinIO for papers in Postgres, compares chunking
configurations (chunk_size, chunk_overlap), and optionally re-ingests all
cached papers with the upgraded normalizer + sentence-aware chunker.

Usage inside srw_backend:
  python evaluation/ablate_chunking.py
  python evaluation/ablate_chunking.py --reingest
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

CONFIGS = [
    (800, 120),
    (1200, 150),
    (1500, 200),
]


def _load_cached_pdfs() -> list[tuple[int, str, bytes]]:
    from minio import Minio
    from sqlalchemy import text

    from app.core.config import get_settings
    from app.db.databases import SessionLocal

    s = get_settings()
    client = Minio(
        f"{s.minio_host}:{s.minio_port}",
        access_key=s.minio_access_key,
        secret_key=s.minio_secret_key,
        secure=s.minio_secure,
    )
    db = SessionLocal()
    try:
        rows = db.execute(
            text("SELECT id, title FROM papers WHERE is_cached=TRUE ORDER BY id")
        ).fetchall()
    finally:
        db.close()

    pdfs: list[tuple[int, str, bytes]] = []
    for r in rows:
        obj = None
        for key in (f"paper_{r.id}.pdf", f"{r.id}.pdf"):
            try:
                obj = client.get_object(s.minio_bucket, key)
                break
            except Exception:
                obj = None
        if obj is None:
            continue
        try:
            pdfs.append((r.id, r.title, obj.read()))
        finally:
            obj.close()
            obj.release_conn()
    return pdfs


def run_ablation(pdfs: list[tuple[int, str, bytes]]) -> list[dict]:
    from app.services.chunking import chunk_sections, normalize_pdf_text
    from app.services.pipeline import _default_extractor

    extracted = [(pid, normalize_pdf_text(_default_extractor(raw))) for pid, _, raw in pdfs]
    results: list[dict] = []

    for size, overlap in CONFIGS:
        t0 = time.perf_counter()
        all_chunks = []
        for _, text_body in extracted:
            all_chunks.extend(chunk_sections(text_body, chunk_size=size, chunk_overlap=overlap))
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)

        lengths = [len(c.content) for c in all_chunks]
        lowercase_starts = sum(
            1 for c in all_chunks if c.content.lstrip() and c.content.lstrip()[0].islower()
        )
        results.append(
            {
                "chunk_size": size,
                "chunk_overlap": overlap,
                "papers": len(extracted),
                "total_chunks": len(all_chunks),
                "avg_chars": round(statistics.mean(lengths), 1) if lengths else 0.0,
                "min_chars": min(lengths) if lengths else 0,
                "max_chars": max(lengths) if lengths else 0,
                "lowercase_starts": lowercase_starts,
                "chunking_ms": elapsed_ms,
            }
        )
    return results


def reingest_cached(pdfs: list[tuple[int, str, bytes]]) -> list[dict]:
    from app.db.databases import SessionLocal
    from app.services.pipeline import run_ingestion_pipeline

    db = SessionLocal()
    summaries: list[dict] = []
    try:
        for pid, title, raw in pdfs:
            res = run_ingestion_pipeline(db, pid, raw)
            summaries.append({"paper_id": pid, "title": title[:60], **res})
    finally:
        db.close()
    return summaries


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reingest", action="store_true", help="Re-ingest cached PDFs into Postgres/Neo4j")
    args = parser.parse_args()

    pdfs = _load_cached_pdfs()
    ablation = run_ablation(pdfs)
    output: dict = {"ablation": ablation}

    if args.reingest:
        output["reingested"] = reingest_cached(pdfs)

    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
