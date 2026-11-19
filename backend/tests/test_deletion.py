"""T-ING-09 : suppression cohérente Storage + PostgreSQL + Qdrant."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.retrieval import SearchFilter
from app.models import Document, DocumentChunk, IngestionJob
from app.models.enums import DocumentStatus


def test_delete_removes_file_chunks_jobs_and_vectors(
    client, db: Session, ingest_pdf, vector_store, worker_storage, storage
) -> None:
    doc = ingest_pdf(["Contenu à supprimer intégralement du système."])
    doc_id, path = doc.id, doc.storage_path
    storage.save(path, worker_storage.read(path))  # stockage côté API
    assert vector_store.count(SearchFilter(document_ids=(doc_id,))) > 0

    resp = client.delete(f"/api/v1/documents/{doc_id}")

    assert resp.status_code == 204
    db.expire_all()
    assert db.get(Document, doc_id) is None
    chunks = select(func.count()).select_from(DocumentChunk)
    assert db.scalar(chunks.where(DocumentChunk.document_id == doc_id)) == 0
    jobs = select(func.count()).select_from(IngestionJob)
    assert db.scalar(jobs.where(IngestionJob.document_id == doc_id)) == 0
    assert vector_store.count(SearchFilter(document_ids=(doc_id,))) == 0
    assert path not in storage.files


def test_delete_keeps_other_documents(client, db: Session, ingest_pdf, vector_store) -> None:
    keep = ingest_pdf(["Document conservé avec son contenu."])
    drop = ingest_pdf(["Document supprimé avec son contenu."])
    assert client.delete(f"/api/v1/documents/{drop.id}").status_code == 204
    db.expire_all()
    assert vector_store.count(SearchFilter(document_ids=(keep.id,))) > 0
    assert db.get(Document, keep.id) is not None


def test_delete_unknown_document_returns_404(client) -> None:
    assert client.delete(f"/api/v1/documents/{uuid.uuid4()}").status_code == 404


def test_delete_during_ingestion_is_refused(client, db: Session, make_job) -> None:
    from tests.pdf_factory import text_pdf

    job = make_job(text_pdf(["x"]))
    job.document.status = DocumentStatus.EMBEDDING
    db.commit()
    resp = client.delete(f"/api/v1/documents/{job.document_id}")
    assert resp.status_code == 409
    assert resp.json()["detail"]["code"] == "DOCUMENT_BUSY"
