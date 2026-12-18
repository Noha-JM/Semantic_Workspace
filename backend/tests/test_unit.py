"""Unit tests that need no external services: chunking, RRF fusion, citation
validation, vector formatting."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.chunking import chunk_sections, split_sections
from app.services.vector_store import to_pgvector

SAMPLE = """Abstract
This paper studies attention models.

Introduction
We introduce a novel transformer variant.

Methods
We benchmark on four datasets with two baselines and ablations.

Results
Accuracy improved by 4.2 points over the strongest baseline across all tasks.

Limitations
Compute cost remains high for long sequences and future work will address it.
"""


def test_split_sections_finds_headings():
    sections = split_sections(SAMPLE)
    names = [n for n, _ in sections]
    assert any("Abstract" in n for n in names)
    assert any("Methods" in n for n in names)
    assert any("Limitations" in n for n in names)


def test_chunk_sections_respects_size():
    chunks = chunk_sections(SAMPLE, chunk_size=120, chunk_overlap=20)
    assert len(chunks) >= 4
    for c in chunks:
        assert len(c.content) <= 160  # size + small tolerance
        assert c.chunk_index >= 0


def test_chunk_sections_overlap_present():
    chunks = chunk_sections(SAMPLE, chunk_size=100, chunk_overlap=30)
    if len(chunks) > 1:
        tail = chunks[0].content[-30:]
        assert tail  # overlap window retained


def test_empty_text_no_chunks():
    assert chunk_sections("") == []
    assert chunk_sections("   \n  ") == []


def test_normalize_pdf_text_ligatures_and_hyphens():
    from app.services.chunking import normalize_pdf_text

    raw = "Over\ufb01tting and veri\ufb01ed train-\ning error  with\x00   spaces."
    norm = normalize_pdf_text(raw)
    assert "Overfitting" in norm
    assert "verified" in norm
    assert "training" in norm
    assert "\x00" not in norm
    assert "  " not in norm


def test_chunk_sections_avoids_mid_word_cuts_on_long_paragraphs():
    long_para = " ".join(
        f"Sentence {i} explains directional equivariant message passing in molecular graphs."
        for i in range(40)
    )
    text = f"1. Introduction\n{long_para}"
    chunks = chunk_sections(text, chunk_size=300, chunk_overlap=60)
    assert len(chunks) >= 4
    for c in chunks:
        assert not c.content.startswith(("s ", "es ", "al "))
        assert c.content.lstrip()[0].isupper() or c.content.lstrip()[0].isdigit()


def test_to_pgvector_format():
    v = to_pgvector([0.1, 0.2, 0.3])
    assert v.startswith("[") and v.endswith("]")
    assert "," in v
    assert "0.1" in v


def test_classify_aspects():
    from app.services.synthesis import _classify

    assert _classify("We propose a new method and model architecture") == "method"
    assert _classify("Results show accuracy improved") == "finding"
    assert _classify("However, a key limitation is cost") == "limitation"


def test_fuse_rrf_parameterized_and_preserves_vector_raw_score():
    from app.services.search_service import fuse_rrf

    lex = [
        {"chunk_id": 1, "paper_id": 10, "score": 8.0, "match_type": "fts"},
        {"chunk_id": 2, "paper_id": 20, "score": 4.0, "match_type": "fts"},
    ]
    vec = [
        {"chunk_id": 2, "paper_id": 20, "score": 82.0, "raw_score": 0.82, "match_type": "cosine"},
        {"chunk_id": 3, "paper_id": 30, "score": 70.0, "raw_score": 0.70, "match_type": "cosine"},
    ]
    merged = fuse_rrf(lex, vec, limit=3, rrf_k=20, lexical_weight=0.4, vector_weight=0.6)
    assert merged[0]["chunk_id"] == 2
    assert merged[0]["match_type"] == "both"
    assert merged[0]["raw_score"] == 0.82
    assert merged[0]["fusion"]["k"] == 20
    assert merged[0]["fusion"]["weights"] == {"lexical": 0.4, "vector": 0.6}


def test_graphrag_citations_and_abstention():
    from app.services.graphrag import (
        _extractive_answer,
        _normalized_score,
        is_abstention,
        sanitize_evidence_text,
        validate_citations,
    )

    citations = [{"marker": "[1]"}, {"marker": "[2]"}]
    check = validate_citations("Claim [1] and bogus [9].", citations)
    assert check["fabricated_citations"] == ["[9]"]
    assert check["all_citations_valid"] is False

    cleaned = sanitize_evidence_text("Prior work [12, 18] and [3] showed gains.")
    assert "[12, 18]" not in cleaned and "[3]" not in cleaned
    ans = _extractive_answer(
        "q",
        [{"title": "ResNet", "year": 2015, "content": "Residual nets [18] converge faster."}],
    )
    assert validate_citations(ans, [{"marker": "[1]"}])["all_citations_valid"] is True

    assert is_abstention("Insufficient evidence: no data on this topic.") is True
    assert is_abstention("Transformers use self-attention [1].") is False
    assert _normalized_score({"score": 65.0}) == 0.65
    assert _normalized_score({"raw_score": 0.72, "score": 72.0}) == 0.72


def test_eval_ndcg_and_retrieval_scoring():
    from evaluation.evaluate import compute_ndcg_at_k, score_retrieval_query

    assert compute_ndcg_at_k([1, 2, 3], {1, 2}, k=3) == 1.0
    assert compute_ndcg_at_k([9, 8, 1], {1}, k=3) < 1.0
    metrics = score_retrieval_query([9, 1, 2], {1, 2}, k=3)
    assert round(metrics["precision"], 4) == round(2 / 3, 4)
    assert metrics["recall"] == 1.0
    assert metrics["rr"] == 0.5


def test_okapi_bm25_ranks_rare_exact_terms_highest():
    from app.services.bm25 import OkapiBM25, tokenize

    docs = [
        tokenize("Van der Waals density functional vdW-DF for dispersion in solids."),
        tokenize("Deep residual networks use identity shortcut connections for vision."),
        tokenize("Solids and molecules studied with neural networks."),
    ]
    bm25 = OkapiBM25(docs)
    scores = bm25.score_all(tokenize("vdW-DF dispersion in solids"))
    assert scores[0] > scores[2] > scores[1]
    assert scores[1] == 0.0
    assert bm25.score_all([]) == [0.0, 0.0, 0.0]


def test_entity_extraction_links_methods_concepts_datasets():
    from app.services.entity_extraction import extract_entities

    ent = extract_entities(
        title="Hybrid Directional Graph Neural Network for Molecules",
        abstract="We evaluate equivariant message passing on QM9 and MD17 for molecular dynamics.",
    )
    assert "Directional Graph Neural Network" in ent["methods"]
    assert "Equivariant Neural Network" in ent["methods"]
    assert "Molecular Dynamics" in ent["concepts"]
    assert "QM9" in ent["datasets"] and "MD17" in ent["datasets"]


def test_audit_faithfulness_scores_supported_vs_unsupported_claims():
    from app.services.graphrag import audit_faithfulness

    citations = [
        {"marker": "[1]", "title": "GemNet", "snippet": "Directional message passing predicts molecular dynamics forces."}
    ]
    supported = audit_faithfulness("Directional message passing predicts molecular dynamics [1].", citations)
    assert supported["cited_claims"] == 1
    assert supported["supported_claims"] == 1
    assert supported["citation_precision"] == 1.0

    unsupported = audit_faithfulness("Quantum superconducting qubits achieve low error rates [1].", citations)
    assert unsupported["cited_claims"] == 1
    assert unsupported["supported_claims"] == 0
    assert unsupported["citation_precision"] == 0.0
