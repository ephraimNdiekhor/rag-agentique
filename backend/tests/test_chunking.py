import pytest

from app.domain.page import PageContent
from app.services.chunking import chunk_pages, estimate_tokens


def words(text: str) -> int:
    """Compteur déterministe de test : 1 mot = 1 token."""
    return len(text.split())


def para(tag: str, n: int) -> str:
    return " ".join(f"{tag}{i}" for i in range(n))


def page(n: int, *paragraphs: str) -> PageContent:
    return PageContent(page_number=n, text="\n\n".join(paragraphs), source="text")


def test_estimate_tokens() -> None:
    assert estimate_tokens("") == 1
    assert estimate_tokens("a" * 400) == 100


def test_multi_page_provenance_and_contiguous_index() -> None:
    pages = [page(1, para("a", 8), para("b", 8)), page(2, para("c", 8)), page(3, para("d", 8))]
    chunks = chunk_pages(pages, chunk_size=20, overlap=0, token_counter=words)

    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    assert [(c.page_start, c.page_end) for c in chunks] == [(1, 1), (2, 3)]
    assert chunks[0].content == f"{para('a', 8)}\n\n{para('b', 8)}"
    assert chunks[1].content.startswith("c0")


def test_chunks_respect_size() -> None:
    pages = [page(i, *(para(f"p{i}x{j}", 7) for j in range(5))) for i in range(1, 6)]
    chunks = chunk_pages(pages, chunk_size=25, overlap=8, token_counter=words)
    assert len(chunks) > 3
    assert all(words(c.content) <= 25 for c in chunks)
    assert all(c.token_count == words(c.content) for c in chunks)
    assert all(c.page_start <= c.page_end for c in chunks)


def test_overlap_between_consecutive_chunks() -> None:
    pages = [page(1, *(para(f"s{j}_", 5) for j in range(8)))]
    chunks = chunk_pages(pages, chunk_size=16, overlap=5, token_counter=words)
    assert len(chunks) >= 2
    for prev, nxt in zip(chunks, chunks[1:], strict=False):
        last_segment = prev.content.split("\n\n")[-1]
        assert nxt.content.startswith(last_segment)


def test_giant_paragraph_split_on_same_page() -> None:
    chunks = chunk_pages([page(4, para("g", 100))], chunk_size=30, overlap=0, token_counter=words)
    assert len(chunks) >= 4
    assert all((c.page_start, c.page_end) == (4, 4) for c in chunks)
    assert all(words(c.content) <= 30 for c in chunks)
    assert " ".join(c.content for c in chunks).split() == para("g", 100).split()


def test_empty_pages_ignored_and_no_empty_chunk() -> None:
    pages = [page(1, "   "), page(2, para("x", 5)), page(3, ""), page(4, "\n\n\n")]
    chunks = chunk_pages(pages, chunk_size=50, overlap=10, token_counter=words)
    assert len(chunks) == 1
    assert (chunks[0].page_start, chunks[0].page_end) == (2, 2)
    assert chunk_pages([page(1, "")], 50, 10, words) == []


def test_deterministic() -> None:
    pages = [page(i, para(f"d{i}", 30)) for i in range(1, 4)]
    assert chunk_pages(pages, 20, 5, words) == chunk_pages(pages, 20, 5, words)


def test_invalid_params() -> None:
    with pytest.raises(ValueError):
        chunk_pages([], chunk_size=10, overlap=10)
