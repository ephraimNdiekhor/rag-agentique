"""Métriques de retrieval et de citation (P2/P3, réutilisées en P6).

Un passage est « pertinent » s'il provient d'un document attendu et recouvre
une page attendue (pages attendues vides = tout le document est pertinent).
"""

from collections.abc import Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Expected:
    filename: str
    pages: frozenset[int] = field(default_factory=frozenset)


@dataclass(frozen=True)
class Passage:
    filename: str
    page_start: int
    page_end: int


def is_relevant(passage: Passage, expected: Sequence[Expected]) -> bool:
    for exp in expected:
        if passage.filename != exp.filename:
            continue
        if not exp.pages or any(passage.page_start <= p <= passage.page_end for p in exp.pages):
            return True
    return False


def recall_at_k(ranked: Sequence[Passage], expected: Sequence[Expected], k: int) -> float:
    """Part des éléments attendus retrouvés dans les k premiers passages."""
    if not expected:
        return 0.0
    top = ranked[:k]
    found = sum(1 for exp in expected if any(is_relevant(p, [exp]) for p in top))
    return found / len(expected)


def reciprocal_rank(ranked: Sequence[Passage], expected: Sequence[Expected]) -> float:
    for rank, passage in enumerate(ranked, start=1):
        if is_relevant(passage, expected):
            return 1.0 / rank
    return 0.0


def citation_accuracy(cited: Sequence[Passage], expected: Sequence[Expected]) -> float | None:
    """Part des citations qui pointent vers un passage pertinent (None si aucune citation)."""
    if not cited:
        return None
    return sum(1 for c in cited if is_relevant(c, expected)) / len(cited)


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0
