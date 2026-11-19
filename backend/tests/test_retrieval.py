"""P2 : pipeline complet PDF -> chunks -> embeddings -> Qdrant -> retriever filtré."""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.retrieval import SearchFilter
from app.models import DocumentChunk
from app.models.enums import DocumentStatus
from app.services.retrieval import Retriever

CONGES = "La politique de congés accorde vingt-cinq jours de congés payés par an."
FRAIS = "Les notes de frais sont remboursées sous trente jours sur justificatif."
SECU = "Les mots de passe doivent comporter douze caractères minimum."


def test_ingestion_indexes_every_chunk(db: Session, ingest_pdf, vector_store) -> None:
    doc = ingest_pdf([CONGES, FRAIS, SECU])
    chunks = db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == doc.id)).all()
    assert chunks and all(c.point_id is not None for c in chunks)
    assert vector_store.count(SearchFilter(document_ids=(doc.id,))) == len(chunks)


def test_retriever_returns_relevant_passage_with_provenance(
    db: Session, ingest_pdf, embedder, vector_store
) -> None:
    doc = ingest_pdf([CONGES, FRAIS, SECU], filename="rh.pdf")
    results = Retriever(db, embedder, vector_store).retrieve("remboursement des notes de frais")
    assert results
    top = results[0]
    assert top.document_id == doc.id and top.filename == "rh.pdf"
    assert top.page_start <= 2 <= top.page_end
    assert "frais" in top.content
    assert [r.score for r in results] == sorted((r.score for r in results), reverse=True)


def test_top_k_is_respected_and_capped(db: Session, ingest_pdf, embedder, vector_store) -> None:
    ingest_pdf([CONGES, FRAIS, SECU])
    retriever = Retriever(db, embedder, vector_store)
    assert len(retriever.retrieve("congés", top_k=1)) == 1
    assert len(retriever.retrieve("congés", top_k=500)) <= 20


def test_metadata_filters(db: Session, ingest_pdf, embedder, vector_store) -> None:
    ws_a, ws_b = uuid.uuid4(), uuid.uuid4()
    doc_a = ingest_pdf([CONGES], filename="a.pdf", workspace_id=ws_a)
    doc_b = ingest_pdf([CONGES + " Version B."], filename="b.pdf", workspace_id=ws_b)
    retriever = Retriever(db, embedder, vector_store)

    only_a = retriever.retrieve("congés payés", filters=SearchFilter(workspace_ids=(ws_a,)))
    assert only_a and {r.document_id for r in only_a} == {doc_a.id}

    only_b = retriever.retrieve("congés payés", filters=SearchFilter(document_ids=(doc_b.id,)))
    assert only_b and {r.document_id for r in only_b} == {doc_b.id}

    assert retriever.retrieve("congés", filters=SearchFilter(workspace_ids=())) == []


def test_orphan_points_are_never_exposed(db: Session, ingest_pdf, embedder, vector_store) -> None:
    """Point Qdrant sans chunk PostgreSQL (incohérence) : ignoré par le retriever."""
    doc = ingest_pdf([CONGES])
    for chunk in db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == doc.id)):
        db.delete(chunk)
    db.commit()
    assert vector_store.count(SearchFilter(document_ids=(doc.id,))) > 0
    assert Retriever(db, embedder, vector_store).retrieve("congés") == []


def test_documents_not_completed_are_hidden(
    db: Session, ingest_pdf, embedder, vector_store
) -> None:
    doc = ingest_pdf([CONGES])
    doc.status = DocumentStatus.DELETING
    db.commit()
    assert Retriever(db, embedder, vector_store).retrieve("congés") == []


def test_failed_indexing_leaves_no_vectors(
    db: Session, make_job, vector_store, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.worker import tasks
    from tests.pdf_factory import text_pdf

    def explode(store, document, points) -> None:  # noqa: ANN001
        store.upsert(points)  # écrit puis échoue : le nettoyage doit tout retirer
        raise RuntimeError("qdrant down")

    monkeypatch.setattr(tasks, "index_points", explode)
    job = make_job(text_pdf([CONGES]))
    with pytest.raises(RuntimeError):
        tasks.run_ingestion(db, job.id)
    db.refresh(job.document)
    assert job.document.status == DocumentStatus.FAILED
    assert vector_store.count(SearchFilter(document_ids=(job.document_id,))) == 0
    assert db.scalars(select(DocumentChunk)).all() == []


def test_search_endpoint(client, ingest_pdf) -> None:
    doc = ingest_pdf([CONGES, FRAIS], filename="rh.pdf")
    resp = client.post("/api/v1/search", json={"query": "notes de frais", "top_k": 2})
    assert resp.status_code == 200
    first = resp.json()["results"][0]
    assert first["document_id"] == str(doc.id)
    assert first["filename"] == "rh.pdf"
    assert {"page_start", "page_end", "score", "content"} <= first.keys()


def test_search_endpoint_validates_input(client) -> None:
    assert client.post("/api/v1/search", json={"query": ""}).status_code == 422
    assert client.post("/api/v1/search", json={"query": "x", "top_k": 99}).status_code == 422
