import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_storage, get_vector_store
from app.models import Document, DocumentChunk
from app.ports.storage import FileStorage
from app.ports.vectorstore import VectorStore
from app.schemas.documents import DocumentStatusResponse, JobStatusOut, UploadResponse
from app.services.deletion import DocumentBusyError, delete_document
from app.services.ingestion import latest_job, register_upload
from app.services.validation import ValidationError, max_size_bytes, too_large_error
from app.worker.tasks import ingest_document

__all__ = ["router", "get_storage"]

router = APIRouter(prefix="/documents", tags=["documents"])

DbDep = Annotated[Session, Depends(get_db)]
StorageDep = Annotated[FileStorage, Depends(get_storage)]
VectorStoreDep = Annotated[VectorStore, Depends(get_vector_store)]


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=UploadResponse)
async def upload_document(
    db: DbDep,
    storage: StorageDep,
    file: Annotated[UploadFile, File()],
    workspace_id: Annotated[uuid.UUID | None, Form()] = None,
) -> UploadResponse:
    # Lecture bornée : jamais plus que la limite + 1 octet en mémoire.
    data = await file.read(max_size_bytes() + 1)
    try:
        if len(data) > max_size_bytes():
            raise too_large_error()
        result = register_upload(
            db,
            storage,
            data=data,
            filename=file.filename or "document.pdf",
            content_type=file.content_type,
            workspace_id=workspace_id,
        )
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc

    if not result.duplicate and result.job is not None:
        ingest_document.delay(str(result.job.id))

    return UploadResponse(
        document_id=result.document.id,
        job_id=result.job.id if result.job else None,
        status=result.document.status,
        duplicate=result.duplicate,
    )


@router.get("/{document_id}/status", response_model=DocumentStatusResponse)
def get_document_status(document_id: uuid.UUID, db: DbDep) -> DocumentStatusResponse:
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document introuvable")
    job = latest_job(db, document.id)
    job_out = (
        JobStatusOut(status=job.status, attempts=job.attempts, error_code=job.error_code)
        if job
        else None
    )
    chunk_count = db.scalar(
        select(func.count())
        .select_from(DocumentChunk)
        .where(DocumentChunk.document_id == document.id)
    )
    return DocumentStatusResponse(
        document_id=document.id,
        status=document.status,
        page_count=document.page_count,
        chunk_count=chunk_count or 0,
        job=job_out,
    )


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_document(
    document_id: uuid.UUID, db: DbDep, storage: StorageDep, store: VectorStoreDep
) -> Response:
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document introuvable")
    try:
        delete_document(db, document, storage=storage, store=store)
    except DocumentBusyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
