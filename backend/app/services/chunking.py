"""Section-aware and sentence-aware chunking for the ingestion pipeline.

Normalizes raw PDF text (ligatures, soft hyphenation, line wraps), splits into
academic sections, and chunks each section on paragraph/sentence boundaries
with a size budget and overlap so embeddings retain coherent local context.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from app.core.config import get_settings

_HEADING_RE = re.compile(
    r"^\s*((?:(?:\d+(?:\.\d+)*|[IVX]+)\.?\s+)?(?:abstract|introduction|background|"
    r"preliminaries|related work|literature review|methodology?|methods|"
    r"materials and methods|approach|architecture|model|implementation|"
    r"experimental setup|experiments?|evaluation|ablation(?: study)?|results?|"
    r"discussion|conclusions?|future work|limitations|broader impact|"
    r"acknowledg(?:e)?ments?|references|bibliography|appendix)\b.*)$",
    re.IGNORECASE,
)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\[\"'])")


@dataclass
class Chunk:
    section_name: str
    section_order: int
    chunk_index: int
    content: str


def normalize_pdf_text(text: str) -> str:
    """Clean common pypdf extraction artifacts while preserving line structure."""
    if not text:
        return ""
    cleaned = unicodedata.normalize("NFKC", text)
    cleaned = cleaned.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    # Rejoin words hyphenated across PDF line breaks (e.g., "train-\ning" -> "training")
    cleaned = re.sub(r"([A-Za-z])-\s*\n\s*([A-Za-z])", r"\1\2", cleaned)
    # Collapse runs of horizontal whitespace without destroying newlines
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    return cleaned


def split_sections(text: str) -> list[tuple[str, str]]:
    """Return [(section_name, section_text)] from normalized PDF text."""
    normalized = normalize_pdf_text(text)
    sections: list[tuple[str, str]] = []
    current_name = "Front Matter"
    buffer: list[str] = []

    for line in normalized.splitlines():
        stripped = line.strip()
        if (
            stripped
            and len(stripped) < 90
            and not stripped.endswith((".", ",", ";"))
            and _HEADING_RE.match(stripped)
        ):
            if buffer:
                sections.append((current_name, "\n".join(buffer).strip()))
                buffer = []
            current_name = stripped[:200]
        else:
            buffer.append(line)

    if buffer:
        sections.append((current_name, "\n".join(buffer).strip()))

    return [(name, body) for name, body in sections if body]


def _word_boundary_pieces(text: str, size: int, overlap: int) -> list[str]:
    """Fallback splitter for a single oversized sentence, aligned to word boundaries."""
    pieces: list[str] = []
    start = 0
    step_floor = max(1, size - overlap)
    n = len(text)
    while start < n:
        end = min(n, start + size)
        if end < n:
            ws = text.rfind(" ", start + max(1, size // 2), end)
            if ws > start:
                end = ws
        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= n:
            break
        next_start = max(start + step_floor, end - overlap)
        if next_start < n and text[next_start - 1 : next_start] not in (" ", "\n"):
            ws_back = text.rfind(" ", start, next_start + 20)
            if ws_back > start:
                next_start = ws_back + 1
        start = max(start + 1, next_start)
    return pieces


def _split_oversized_paragraph(para: str, size: int, overlap: int) -> list[str]:
    """Split a long paragraph along sentence boundaries with sentence/word overlap."""
    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(para) if s.strip()]
    if not sentences:
        return _word_boundary_pieces(para, size, overlap)

    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    for sent in sentences:
        if len(sent) > size:
            if current:
                chunks.append(" ".join(current))
                current, current_len = [], 0
            chunks.extend(_word_boundary_pieces(sent, size, overlap))
            continue

        if current_len + len(sent) + (1 if current else 0) > size and current:
            chunks.append(" ".join(current))
            # Carry trailing sentences up to the overlap budget
            tail: list[str] = []
            tail_len = 0
            for prev in reversed(current):
                added = len(prev) + (1 if tail else 0)
                if tail_len + added > overlap and tail:
                    break
                if tail_len + added <= max(overlap, len(prev)) and tail_len < overlap:
                    tail.insert(0, prev)
                    tail_len += added
                else:
                    break
            current = tail
            current_len = tail_len

        current.append(sent)
        current_len += len(sent) + (1 if len(current) > 1 else 0)

    if current:
        chunks.append(" ".join(current))
    return chunks


def _tail_on_word_boundary(text: str, overlap: int) -> str:
    if overlap <= 0 or not text:
        return ""
    if len(text) <= overlap:
        return text
    cut = len(text) - overlap
    ws = text.find(" ", cut)
    if 0 <= ws < len(text) - 1:
        return text[ws + 1 :].strip()
    return text[cut:].strip()


def chunk_sections(
    text: str,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> list[Chunk]:
    """Split text into overlapping paragraph/sentence-boundary chunks per section."""
    settings = get_settings()
    size = chunk_size or settings.chunk_size
    overlap = chunk_overlap if chunk_overlap is not None else settings.chunk_overlap

    chunks: list[Chunk] = []
    index = 0

    for order, (section_name, section_text) in enumerate(split_sections(text)):
        raw_paragraphs = [p.strip() for p in re.split(r"\n\s*\n", section_text) if p.strip()]
        paragraphs = [re.sub(r"\s*\n\s*", " ", p).strip() for p in raw_paragraphs]
        current: list[str] = []
        current_len = 0

        for para in paragraphs:
            if not para:
                continue
            if len(para) > size:
                if current:
                    chunks.append(Chunk(section_name, order, index, "\n".join(current)))
                    index += 1
                    current, current_len = [], 0
                for piece in _split_oversized_paragraph(para, size, overlap):
                    chunks.append(Chunk(section_name, order, index, piece))
                    index += 1
                continue

            if current_len + len(para) + 1 > size and current:
                joined = "\n".join(current)
                chunks.append(Chunk(section_name, order, index, joined))
                index += 1
                tail = _tail_on_word_boundary(joined, overlap)
                current = [tail] if tail else []
                current_len = len(tail)

            current.append(para)
            current_len += len(para) + 1

        if current:
            joined = "\n".join(current).strip()
            if joined:
                chunks.append(Chunk(section_name, order, index, joined))
                index += 1

    return chunks
