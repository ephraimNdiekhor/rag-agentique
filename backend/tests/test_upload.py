import uuid
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.adapters.storage.local_storage import LocalFileStorage
from app.core.config import settings
from app.models import Document, IngestionJob
from app.services.ingestion import compute_checksum
from tests.conftest import VALID_PDF, FakeStorage


def _upload(
    client: TestClient, data: bytes, name: str = "doc.pdf", ctype: str = "application/pdf"
) -> httpx.Response:
    return client.post("/api/v1/documents", files={"file": (name, data, ctype)})


def test_valid_pdf_returns_202_and_creates_rows(
    client: TestClient, db: Session, storage: FakeStorage, enqueued: list[str]
) -> None:
    resp = _upload(client, VALID_PDF)

    assert resp.status_code == 202
    body = resp.json()
    assert body["duplicate"] is False
    assert body["status"] == "QUEUED"
    doc = db.get(Document, uuid.UUID(body["document_id"]))
    job = db.get(IngestionJob, uuid.UUID(body["job_id"]))
    assert doc is not None and job is not None
    checksum = compute_checksum(VALID_PDF)
    assert doc.checksum == checksum
    assert doc.storage_path == f"{checksum[:2]}/{checksum}.pdf"
    assert storage.files[doc.storage_path] == VALID_PDF
    assert enqueued == [body["job_id"]]


def test_fake_pdf_rejected_by_signature(client: TestClient, enqueued: list[str]) -> None:
    """T-ING-05 : fichier non-PDF renommé .pdf."""
    resp = _upload(client, b"MZ\x90\x00 pas un pdf %%EOF", name="malware.pdf")
    assert resp.status_code == 400
    assert resp.json()["detail"]["code"] == "INVALID_FILE_TYPE"
    assert enqueued == []


def test_wrong_content_type_rejected(client: TestClient) -> None:
    resp = _upload(client, VALID_PDF, ctype="text/plain")
    assert resp.status_code == 400


def test_too_large_rejected(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, enqueued: list[str]
) -> None:
    """T-ING-06 : limite abaissée à 1 Mo pour garder le test rapide (même chemin de code)."""
    monkeypatch.setattr(settings, "max_file_size_mb", 1)
    big = b"%PDF-1.4\n" + b"0" * (1024 * 1024) + b"\n%%EOF"
    resp = _upload(client, big)
    assert resp.status_code == 400
    detail = resp.json()["detail"]
    assert detail["code"] == "FILE_TOO_LARGE"
    assert "1 Mo" in detail["message"]
    assert enqueued == []


def test_duplicate_not_reingested(client: TestClient, db: Session, enqueued: list[str]) -> None:
    """T-ING-07 : même checksum => duplicate, pas de 2e ingestion."""
    first = _upload(client, VALID_PDF).json()
    second = _upload(client, VALID_PDF, name="copie.pdf")

    assert second.status_code == 202
    body = second.json()
    assert body["duplicate"] is True
    assert body["document_id"] == first["document_id"]
    assert len(enqueued) == 1
    assert db.scalar(select(func.count()).select_from(Document)) == 1
    assert db.scalar(select(func.count()).select_from(IngestionJob)) == 1


def test_status_endpoint(client: TestClient) -> None:
    doc_id = _upload(client, VALID_PDF).json()["document_id"]
    resp = client.get(f"/api/v1/documents/{doc_id}/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["document_id"] == doc_id
    assert body["status"] == "QUEUED"
    assert body["job"] == {"status": "QUEUED", "attempts": 0, "error_code": None}


def test_status_unknown_returns_404(client: TestClient) -> None:
    assert client.get(f"/api/v1/documents/{uuid.uuid4()}/status").status_code == 404


def test_local_storage_writes_under_storage_dir(tmp_path: Path) -> None:
    store = LocalFileStorage(str(tmp_path))
    rel = store.save("ab/abc.pdf", VALID_PDF)
    assert rel == "ab/abc.pdf"
    assert (tmp_path / "ab" / "abc.pdf").read_bytes() == VALID_PDF
    with pytest.raises(ValueError):
        store.save("../evil.pdf", b"x")
