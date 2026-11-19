"""Chunking pur et déterministe : pages normalisées -> chunks avec provenance."""

import re
from collections.abc import Callable
from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.domain.page import PageContent

TokenCounter = Callable[[str], int]

_PARAGRAPH_BREAK = re.compile(r"\n\s*\n")
_JOINER = "\n\n"


def estimate_tokens(text: str) -> int:
    """Approximation MVP (~4 caractères/token). Remplacée par le tokenizer bge-m3 en P2."""
    return max(1, round(len(text) / 4))


@dataclass(frozen=True)
class Segment:
    text: str
    page_number: int


@dataclass(frozen=True)
class Chunk:
    chunk_index: int
    content: str
    page_start: int
    page_end: int
    token_count: int


def _segments(
    pages: list[PageContent], chunk_size: int, token_counter: TokenCounter
) -> list[Segment]:
    """Étape 1 : paragraphes (une seule page chacun), redécoupés si > chunk_size."""
    splitter = RecursiveCharacterTextSplitter(
        separators=["\n", ". ", " ", ""],
        length_function=token_counter,
        chunk_size=chunk_size,
        chunk_overlap=0,
    )
    segments: list[Segment] = []
    for page in pages:
        if not page.text.strip():
            continue
        for paragraph in _PARAGRAPH_BREAK.split(page.text):
            paragraph = paragraph.strip()
            if not paragraph:
                continue
            if token_counter(paragraph) <= chunk_size:
                segments.append(Segment(paragraph, page.page_number))
            else:
                segments.extend(
                    Segment(piece.strip(), page.page_number)
                    for piece in splitter.split_text(paragraph)
                    if piece.strip()
                )
    return segments


def chunk_pages(
    pages: list[PageContent],
    chunk_size: int,
    overlap: int,
    token_counter: TokenCounter = estimate_tokens,
) -> list[Chunk]:
    """Étape 2 : regroupe les segments en chunks <= chunk_size avec overlap par segment."""
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("Paramètres de chunking invalides (0 <= overlap < chunk_size).")

    def size(segs: list[Segment]) -> int:
        return token_counter(_JOINER.join(s.text for s in segs))

    chunks: list[Chunk] = []

    def close(segs: list[Segment]) -> None:
        content = _JOINER.join(s.text for s in segs)
        page_numbers = [s.page_number for s in segs]
        chunks.append(
            Chunk(
                chunk_index=len(chunks),
                content=content,
                page_start=min(page_numbers),
                page_end=max(page_numbers),
                token_count=token_counter(content),
            )
        )

    current: list[Segment] = []
    n_carried = 0  # segments en tête de current issus de l'overlap (déjà émis)
    for seg in _segments(pages, chunk_size, token_counter):
        if current and size([*current, seg]) > chunk_size:
            if len(current) > n_carried:
                close(current)
                # Overlap : derniers segments dont le cumul <= overlap.
                carry: list[Segment] = []
                for prev in reversed(current):
                    if size([prev, *carry]) > overlap:
                        break
                    carry.insert(0, prev)
                current = carry
            # Le nouveau segment doit tenir avec l'overlap : on rogne l'overlap si besoin.
            while current and size([*current, seg]) > chunk_size:
                current.pop(0)
            n_carried = len(current)
        current.append(seg)

    if len(current) > n_carried:
        close(current)
    return chunks
