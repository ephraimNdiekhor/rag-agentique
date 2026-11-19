import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ChatMode = Literal["simple", "agentic"]


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    mode: ChatMode = "simple"
    conversation_id: uuid.UUID | None = None
    workspace_id: uuid.UUID | None = None
    document_ids: list[uuid.UUID] | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)


class CitationOut(BaseModel):
    marker: str
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    page_start: int
    page_end: int
    snippet: str


class UsageOut(BaseModel):
    model: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class ChatResponse(BaseModel):
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    mode: ChatMode
    answer: str
    abstained: bool
    abstention_reason: str | None
    citations: list[CitationOut]
    usage: UsageOut
    latency_ms: int
    agent_run_id: uuid.UUID | None = None


class MessageOut(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    citations: list[CitationOut] | None
    abstained: bool
    mode: str | None = None
    created_at: datetime | None


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str
    messages: list[MessageOut]


class RetrievalLogOut(BaseModel):
    position: int
    iteration: int
    query: str
    top_k: int
    chunk_ids: list[str]
    scores: list[float]
    duration_ms: int


class AgentRunOut(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID | None
    message_id: uuid.UUID | None
    question: str
    status: str
    stop_reason: str | None
    error_code: str | None
    iterations: int
    llm_calls: int
    tool_calls: int
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    steps: list[dict[str, Any]]
    retrieval_logs: list[RetrievalLogOut]
    created_at: datetime | None
