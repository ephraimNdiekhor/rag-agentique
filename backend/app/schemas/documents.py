import uuid

from pydantic import BaseModel


class UploadResponse(BaseModel):
    document_id: uuid.UUID
    job_id: uuid.UUID | None
    status: str
    duplicate: bool


class JobStatusOut(BaseModel):
    status: str
    attempts: int
    error_code: str | None = None


class DocumentStatusResponse(BaseModel):
    document_id: uuid.UUID
    status: str
    page_count: int | None
    chunk_count: int
    job: JobStatusOut | None
