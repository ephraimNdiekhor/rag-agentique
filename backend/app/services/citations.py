"""Citation Builder : marqueurs [S<n>] de la réponse -> documents + pages.

Les marqueurs qui ne correspondent à aucune source fournie sont retirés du texte
(citation inventée) et comptés pour la traçabilité.
"""

import re
from dataclasses import dataclass

from app.domain.retrieval import RetrievedChunk

_MARKER = re.compile(r"\[S(\d+)\]")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_SNIPPET_LEN = 240


@dataclass(frozen=True)
class Citation:
    marker: str  # "S1"
    chunk_id: str
    document_id: str
    filename: str
    page_start: int
    page_end: int
    snippet: str


@dataclass(frozen=True)
class CitationResult:
    text: str  # réponse nettoyée des marqueurs invalides
    citations: list[Citation]  # sources effectivement citées, ordre d'apparition
    invalid_markers: int
    uncited_sentences: int  # phrases (> 20 car.) sans aucune citation


def source_label(index: int) -> str:
    return f"S{index + 1}"


def build_citations(answer: str, sources: list[RetrievedChunk]) -> CitationResult:
    invalid = 0
    cited_order: list[int] = []

    def _check(match: re.Match[str]) -> str:
        nonlocal invalid
        idx = int(match.group(1)) - 1
        if 0 <= idx < len(sources):
            if idx not in cited_order:
                cited_order.append(idx)
            return match.group(0)
        invalid += 1
        return ""

    cleaned = _MARKER.sub(_check, answer)
    cleaned = re.sub(r"[ \t]+([.,;:!?])", r"\1", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()

    sentences = [s for s in _SENTENCE_END.split(cleaned) if len(s.strip()) > 20]
    uncited = sum(1 for s in sentences if not _MARKER.search(s))

    citations = [
        Citation(
            marker=source_label(i),
            chunk_id=str(sources[i].chunk_id),
            document_id=str(sources[i].document_id),
            filename=sources[i].filename,
            page_start=sources[i].page_start,
            page_end=sources[i].page_end,
            snippet=_snippet(sources[i].content),
        )
        for i in cited_order
    ]
    return CitationResult(
        text=cleaned, citations=citations, invalid_markers=invalid, uncited_sentences=uncited
    )


def _snippet(content: str) -> str:
    flat = " ".join(content.split())
    return flat if len(flat) <= _SNIPPET_LEN else flat[: _SNIPPET_LEN - 1].rstrip() + "…"
