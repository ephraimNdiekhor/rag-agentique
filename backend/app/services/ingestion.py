import hashlib
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.storage.local_storage import storage_key_for
from app.models import Document, IngestionJob
from app.models.enums import DocumentStatus, JobStatus
from app.ports.storage import FileStorage
from app.services.validation import validate_pdf


@dataclass(frozen=True)
class UploadResult:
    document: Document
    job: IngestionJob | None
    duplicate: bool


def compute_checksum(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def find_by_checksum(db: Session, checksum: str) -> Document | None:
    return db.scalar(select(Document).where(Document.checksum == checksum).limit(1))


def latest_job(db: Session, document_id: uuid.UUID) -> IngestionJob | None:
    return db.scalar(
        select(IngestionJob)
        .where(IngestionJob.document_id == document_id)
        .order_by(IngestionJob.created_at.desc())
        .limit(1)
    )


def register_upload(
    db: Session,
    storage: FileStorage,
    *,
    data: bytes,
    filename: str,
    content_type: str | None,
    workspace_id: uuid.UUID | None = None,
) -> UploadResult:
    """valider -> checksum -> dédup -> stocker -> Document + IngestionJob (QUEUED)."""
    validate_pdf(data, content_type)
    checksum = compute_checksum(data)

    existing = find_by_checksum(db, checksum)
    if existing is not None:
        return UploadResult(document=existing, job=latest_job(db, existing.id), duplicate=True)

    storage_path = storage.save(storage_key_for(checksum), data)
    document = Document(
        workspace_id=workspace_id,
        filename=filename[:512],
        content_type="application/pdf",
        size_bytes=len(data),
        checksum=checksum,
        storage_path=storage_path,
        status=DocumentStatus.QUEUED,
    )
    job = IngestionJob(document=document, status=JobStatus.QUEUED, attempts=0)
    db.add_all([document, job])
    db.commit()
    return UploadResult(document=document, job=job, duplicate=False)
