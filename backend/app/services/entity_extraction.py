"""NLP entity and relation extraction for GraphRAG (Track C).

Extracts canonicalized scientific entities (methods, concepts, datasets) from
a paper's title, abstract, and indexed chunks so Neo4j can connect papers beyond
explicit citations and co-authorship.
"""
from __future__ import annotations

import re
from typing import Iterable

_METHOD_CATALOG: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bdirectional graph neural networks?\b|\bgemnet\b", re.I), "Directional Graph Neural Network"),
    (re.compile(r"\bgraph neural networks?\b|\bgnns?\b", re.I), "Graph Neural Network"),
    (re.compile(r"\bmessage passing\b|\bmpnn\b", re.I), "Message Passing Neural Network"),
    (re.compile(r"\bequivariant\b", re.I), "Equivariant Neural Network"),
    (re.compile(r"\bresidual learning\b|\bresnet\b|\bresidual networks?\b", re.I), "Residual Neural Network"),
    (re.compile(r"\bskip connections?\b|\bshortcut connections?\b", re.I), "Skip Connection"),
    (re.compile(r"\bconvolutional neural networks?\b|\bcnns?\b", re.I), "Convolutional Neural Network"),
    (re.compile(r"\bu-?net\b", re.I), "U-Net"),
    (re.compile(r"\btransformers?\b|\bself-attention\b", re.I), "Transformer"),
    (re.compile(r"\bdensity functional theory\b|\bvdw-df\b|\bdensity functionals?\b", re.I), "Density Functional Theory"),
    (re.compile(r"\bclebsch-gordan\b", re.I), "Clebsch-Gordan Tensor Product"),
    (re.compile(r"\bspherical harmonics\b", re.I), "Spherical Harmonics"),
)

_CONCEPT_CATALOG: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bmolecular dynamics\b", re.I), "Molecular Dynamics"),
    (re.compile(r"\bmolecular (?:interactions?|propert(?:y|ies))\b", re.I), "Molecular Property Prediction"),
    (re.compile(r"\bvan der waals\b|\bdispersion\b", re.I), "Van der Waals Dispersion"),
    (re.compile(r"\bnon-?local correlation\b", re.I), "Non-local Electron Correlation"),
    (re.compile(r"\bimage recognition\b|\bimage classification\b", re.I), "Image Recognition"),
    (re.compile(r"\bdegradation problem\b|\bvanishing gradient\b", re.I), "Deep Network Degradation"),
    (re.compile(r"\bbrain tumor segmentation\b|\btumor segmentation\b", re.I), "Brain Tumor Segmentation"),
    (re.compile(r"\bmedical imaging\b|\bmri\b", re.I), "Medical Imaging"),
    (re.compile(r"\bsarcastic implicatures?\b|\bimplikatur\b", re.I), "Sarcastic Implicature"),
    (re.compile(r"\bpolitical discourse\b|\bpresidential debate\b", re.I), "Political Discourse"),
    (re.compile(r"\brotational equivariance\b|\btranslation and rotation symmetries\b", re.I), "Geometric Symmetry"),
)

_DATASET_CATALOG: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bbrats-?goat(?:\s*2024)?\b|\bbrats\b", re.I), "BraTS-GoAT 2024"),
    (re.compile(r"\bimagenet\b", re.I), "ImageNet"),
    (re.compile(r"\bcifar-?(?:10|100)\b", re.I), "CIFAR"),
    (re.compile(r"\bqm9\b", re.I), "QM9"),
    (re.compile(r"\bmd17\b", re.I), "MD17"),
    (re.compile(r"\boc20\b", re.I), "OC20"),
    (re.compile(r"\bcnn\s*2024\b|\bpresidential debate\b", re.I), "CNN 2024 Debate Corpus"),
)

_DATASET_CONTEXT_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9-]{2,20}(?:\s+\d{4})?)\s+(?:dataset|benchmark|corpus)\b"
)


def _match_catalog(text: str, catalog: tuple[tuple[re.Pattern[str], str], ...]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for pattern, canonical in catalog:
        if pattern.search(text) and canonical not in seen:
            seen.add(canonical)
            found.append(canonical)
    return found


def extract_entities(
    title: str | None = "",
    abstract: str | None = "",
    chunk_texts: Iterable[str] = (),
    max_per_type: int = 8,
) -> dict[str, list[str]]:
    """Extract canonicalized methods, concepts, and datasets from paper text."""
    combined = "\n".join(
        part for part in [title or "", abstract or "", *list(chunk_texts)[:8]] if part
    )
    if not combined.strip():
        return {"methods": [], "concepts": [], "datasets": []}

    methods = _match_catalog(combined, _METHOD_CATALOG)[:max_per_type]
    concepts = _match_catalog(combined, _CONCEPT_CATALOG)[:max_per_type]
    datasets = _match_catalog(combined, _DATASET_CATALOG)

    seen_ds = set(datasets)
    for match in _DATASET_CONTEXT_RE.findall(combined):
        candidate = match.strip()
        if candidate.lower() not in {"the", "this", "our", "each", "large"} and candidate not in seen_ds:
            seen_ds.add(candidate)
            datasets.append(candidate)
            if len(datasets) >= max_per_type:
                break

    return {
        "methods": methods[:max_per_type],
        "concepts": concepts[:max_per_type],
        "datasets": datasets[:max_per_type],
    }
