import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.worker import tasks
from tests.conftest import FakeStorage
from tests.pdf_factory import text_pdf


def test_status_after_full_ingestion(
    client: TestClient,
    storage: FakeStorage,
    enqueued: list[str],
    eager_celery: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tasks, "get_storage", lambda: storage)
    monkeypatch.setattr(settings, "chunk_size_tokens", 10)
    monkeypatch.setattr(settings, "chunk_overlap_tokens", 2)
    pdf = text_pdf([f"Contenu de la page numero {i} pour le test de statut" for i in range(3)])

    body = client.post(
        "/api/v1/documents", files={"file": ("d.pdf", pdf, "application/pdf")}
    ).json()
    before = client.get(f"/api/v1/documents/{body['document_id']}/status").json()
    assert before["page_count"] is None and before["chunk_count"] == 0

    tasks.ingest_document.apply(args=[enqueued[0]])

    status = client.get(f"/api/v1/documents/{body['document_id']}/status").json()
    assert status["status"] == "COMPLETED"
    assert status["page_count"] == 3
    assert status["chunk_count"] >= 3
    assert status["job"]["status"] == "COMPLETED"
