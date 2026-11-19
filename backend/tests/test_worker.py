from collections.abc import Callable, Generator
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Document, DocumentChunk, IngestionJob
from app.models.enums import DocumentStatus, JobStatus
from app.worker import tasks
from app.worker.celery_app import MAX_RETRIES, celery
from tests.pdf_factory import text_pdf


@pytest.fixture(autouse=True)
def eager() -> Generator[None]:
    celery.conf.task_always_eager = True
    celery.conf.task_eager_propagates = True
    yield
    celery.conf.task_always_eager = False
    celery.conf.task_eager_propagates = False


@pytest.fixture
def job(make_job: Callable[[bytes], IngestionJob]) -> IngestionJob:
    return make_job(text_pdf(["Contenu de test suffisamment long"]))


def _reload(db: Session, job: IngestionJob) -> tuple[IngestionJob, Document]:
    db.expire_all()
    j = db.get(IngestionJob, job.id)
    assert j is not None
    return j, j.document


def test_worker_runs_state_machine_to_completed(
    db: Session, job: IngestionJob, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []
    real_set = tasks._set_doc_status

    def spy(s: Session, d: Document, st: DocumentStatus) -> None:
        seen.append(st)
        real_set(s, d, st)

    monkeypatch.setattr(tasks, "_set_doc_status", spy)

    result = tasks.ingest_document.delay(str(job.id))

    assert result.get() == JobStatus.COMPLETED
    assert seen == [
        DocumentStatus.EXTRACTING,
        DocumentStatus.CHUNKING,
        DocumentStatus.EMBEDDING,
        DocumentStatus.INDEXING,
        DocumentStatus.COMPLETED,
    ]
    j, d = _reload(db, job)
    assert j.status == JobStatus.COMPLETED and j.attempts == 1
    assert d.status == DocumentStatus.COMPLETED


def test_completed_job_is_not_reprocessed(db: Session, job: IngestionJob) -> None:
    tasks.ingest_document.delay(str(job.id))
    tasks.ingest_document.delay(str(job.id))
    j, _ = _reload(db, job)
    assert j.attempts == 1


def test_failure_marks_failed_retries_then_resumes_without_duplication(
    db: Session, job: IngestionJob, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T-ING-08."""
    # Chunk "orphelin" d'une tentative précédente : doit être nettoyé.
    db.add(
        DocumentChunk(
            document_id=job.document_id, chunk_index=0, content="x", page_start=1, page_end=1
        )
    )
    db.commit()

    def boom(document: Document) -> list[Any]:
        raise RuntimeError("extraction cassée")

    monkeypatch.setattr(tasks, "extract_text", boom)
    # En eager, les retries s'exécutent en chaîne ; on n'en propage pas l'exception Retry.
    celery.conf.task_eager_propagates = False
    tasks.ingest_document.delay(str(job.id))
    celery.conf.task_eager_propagates = True

    j, d = _reload(db, job)
    assert j.status == JobStatus.FAILED
    assert j.error_code == "RUNTIMEERROR"
    assert j.error_message is not None and "extraction cassée" in j.error_message
    assert j.attempts == MAX_RETRIES
    assert d.status == DocumentStatus.FAILED
    count = select(func.count()).select_from(DocumentChunk)
    assert db.scalar(count) == 0

    # Reprise : le stub fonctionne à nouveau.
    monkeypatch.setattr(tasks, "extract_text", lambda document: [])
    tasks.ingest_document.delay(str(job.id))

    j, d = _reload(db, job)
    assert j.status == JobStatus.COMPLETED
    assert j.attempts == MAX_RETRIES + 1
    assert j.error_code is None
    assert d.status == DocumentStatus.COMPLETED
    assert db.scalar(count) == 0
