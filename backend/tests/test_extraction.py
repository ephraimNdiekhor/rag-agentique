from collections.abc import Callable

import pymupdf
import pytest
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import IngestionJob
from app.models.enums import DocumentStatus, JobStatus
from app.services.extraction import CorruptPdf, PageLimitExceeded, extract_pages
from app.worker import tasks
from tests.pdf_factory import blank_pdf, table_pdf, text_pdf

MakeJob = Callable[[bytes], IngestionJob]


def _no_ocr(page: pymupdf.Page) -> str:
    raise AssertionError("OCR ne doit pas être appelé sur une page texte")


def test_text_pdf_extracted_per_page() -> None:
    """T-ING-01."""
    pages = extract_pages(
        text_pdf(["Premiere page de contenu", "Deuxieme page de contenu"]), ocr=_no_ocr
    )
    assert [p.page_number for p in pages] == [1, 2]
    assert all(p.source == "text" for p in pages)
    assert "Premiere page" in pages[0].text
    assert "Deuxieme page" in pages[1].text


def test_table_pdf_best_effort() -> None:
    """T-ING-03."""
    pages = extract_pages(table_pdf(), ocr=_no_ocr)
    text = pages[0].text
    for cell in ["Produit", "Prix", "Stock", "Pomme", "1.20", "Poire", "12"]:
        assert cell in text


def test_corrupt_pdf_raises() -> None:
    with pytest.raises(CorruptPdf):
        extract_pages(b"%PDF-1.4\nceci n'est pas un pdf\n%%EOF")


def test_page_limit_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "max_pages", 2)
    with pytest.raises(PageLimitExceeded):
        extract_pages(blank_pdf(3), ocr=lambda p: "")


# --- Intégration worker ------------------------------------------------------


def _reload(db: Session, job: IngestionJob) -> IngestionJob:
    db.expire_all()
    j = db.get(IngestionJob, job.id)
    assert j is not None
    return j


def test_worker_fills_page_count_and_passes_normalized_pages(
    db: Session, make_job: MakeJob, eager_celery: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    received: list[list[str]] = []

    def fake_chunk(s: Session, d: object, pages: list) -> list:
        received.append([p.text for p in pages])
        return []

    monkeypatch.setattr(tasks, "chunk_document", fake_chunk)
    job = make_job(text_pdf(["Alpha    beta", "Gamma delta epsilon"]))

    tasks.ingest_document.delay(str(job.id))

    j = _reload(db, job)
    assert j.status == JobStatus.COMPLETED
    assert j.document.page_count == 2
    assert received == [["Alpha beta", "Gamma delta epsilon"]]


@pytest.mark.parametrize(
    ("data", "max_pages", "code"),
    [
        (b"%PDF-1.4\ngarbage\n%%EOF", 500, "CORRUPT_PDF"),  # T-ING-04
        (blank_pdf(3), 2, "PAGE_LIMIT"),
    ],
)
def test_worker_permanent_errors_fail_without_retry(
    db: Session,
    make_job: MakeJob,
    eager_celery: None,
    monkeypatch: pytest.MonkeyPatch,
    data: bytes,
    max_pages: int,
    code: str,
) -> None:
    monkeypatch.setattr(settings, "max_pages", max_pages)
    job = make_job(data)

    result = tasks.ingest_document.delay(str(job.id))  # ne lève pas : worker vivant

    assert result.get() == JobStatus.FAILED
    j = _reload(db, job)
    assert j.status == JobStatus.FAILED
    assert j.error_code == code
    assert j.attempts == 1  # pas de retry
    assert j.document.status == DocumentStatus.FAILED
