import uuid

from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    top_k: int | None = Field(default=None, ge=1, le=20)
    workspace_id: uuid.UUID | None = None
    document_ids: list[uuid.UUID] | None = None


class PassageOut(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    page_start: int
    page_end: int
    score: float
    content: str


class SearchResponse(BaseModel):
    query: str
    results: list[PassageOut]
