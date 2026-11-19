from collections.abc import Callable

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import DocumentChunk, IngestionJob
from app.models.enums import JobStatus
from app.ports.vectorstore import VectorStore
from app.worker import tasks
from tests.pdf_factory import text_pdf

Row = tuple[object, int, str, int, int, object]


def _chunks(db: Session, job: IngestionJob) -> list[Row]:
    """Instantané (id, index, content, page_start, page_end, point_id)."""
    db.expire_all()
    return [
        (c.id, c.chunk_index, c.content, c.page_start, c.page_end, c.point_id)
        for c in db.scalars(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == job.document_id)
            .order_by(DocumentChunk.chunk_index)
        )
    ]


def test_reingestion_same_chunks_no_duplicates(
    db: Session,
    make_job: Callable[[bytes], IngestionJob],
    eager_celery: None,
    monkeypatch: pytest.MonkeyPatch,
    vector_store: VectorStore,
) -> None:
    """T-ING-08 étendu : deux ingestions complètes -> mêmes chunks, aucun doublon."""
    monkeypatch.setattr(settings, "chunk_size_tokens", 12)
    monkeypatch.setattr(settings, "chunk_overlap_tokens", 4)
    job = make_job(
        text_pdf([f"Page {i} avec un contenu assez long pour chunker" for i in range(5)])
    )

    tasks.ingest_document.delay(str(job.id))
    first = _chunks(db, job)

    # Rejeu complet (ex. relance manuelle) : on remet le job en file.
    stored = db.get(IngestionJob, job.id)
    assert stored is not None and stored.status == JobStatus.COMPLETED
    stored.status = JobStatus.QUEUED
    db.commit()
    tasks.ingest_document.delay(str(job.id))  # pas d'IntegrityError attendue
    second = _chunks(db, job)

    assert len(first) > 1
    assert len(second) == len(first)
    assert [r[1] for r in second] == list(range(len(second)))
    assert [r[1:5] for r in second] == [r[1:5] for r in first]
    assert {r[0] for r in first}.isdisjoint({r[0] for r in second})
    # P2 : point_id déterministe -> mêmes points Qdrant, aucun doublon après réindexation.
    assert all(r[5] is not None for r in second)
    assert [r[5] for r in second] == [r[5] for r in first]
    assert vector_store.count() == len(second)
    j = db.get(IngestionJob, job.id)
    assert j is not None and j.status == JobStatus.COMPLETED and j.attempts == 2
