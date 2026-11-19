from app.evaluation.metrics import (
    Expected,
    Passage,
    citation_accuracy,
    recall_at_k,
    reciprocal_rank,
)

EXP = [Expected("a.pdf", frozenset({3})), Expected("b.pdf")]
RANKED = [Passage("c.pdf", 1, 1), Passage("a.pdf", 2, 4), Passage("b.pdf", 9, 9)]


def test_recall_at_k() -> None:
    assert recall_at_k(RANKED, EXP, 1) == 0.0
    assert recall_at_k(RANKED, EXP, 2) == 0.5
    assert recall_at_k(RANKED, EXP, 3) == 1.0


def test_reciprocal_rank() -> None:
    assert reciprocal_rank(RANKED, EXP) == 0.5
    assert reciprocal_rank([Passage("z.pdf", 1, 1)], EXP) == 0.0


def test_citation_accuracy() -> None:
    assert citation_accuracy([Passage("a.pdf", 3, 3), Passage("a.pdf", 8, 8)], EXP) == 0.5
    assert citation_accuracy([], EXP) is None
