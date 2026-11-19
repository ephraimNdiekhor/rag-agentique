import uuid

from fastapi import APIRouter, HTTPException, status

from app.api.deps import DbDep, LLMDep, RetrieverDep, build_filter
from app.models import Conversation
from app.ports.embeddings import EmbeddingError
from app.ports.llm import LLMError
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    CitationOut,
    ConversationOut,
    MessageOut,
    UsageOut,
)
from app.services.conversations import (
    ConversationNotFoundError,
    get_or_create_conversation,
    record_exchange,
)
from app.services.rag import SimpleRag

router = APIRouter(tags=["chat"])


def _unavailable(code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={"code": code, "message": message},
    )


@router.post("/chat", response_model=ChatResponse)
def chat(body: ChatRequest, db: DbDep, retriever: RetrieverDep, llm: LLMDep) -> ChatResponse:
    """RAG simple (baseline, non agentique)."""
    try:
        conversation = get_or_create_conversation(
            db, body.conversation_id, question=body.question, workspace_id=body.workspace_id
        )
    except ConversationNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Conversation introuvable") from exc

    try:
        answer = SimpleRag(retriever, llm).answer(
            body.question,
            filters=build_filter(body.workspace_id, body.document_ids),
            top_k=body.top_k,
        )
    except EmbeddingError as exc:
        db.rollback()
        raise _unavailable(exc.code, "Service d'embeddings indisponible") from exc
    except LLMError as exc:
        db.rollback()
        raise _unavailable("LLM_UNAVAILABLE", "Service LLM indisponible") from exc

    message = record_exchange(db, conversation, body.question, answer, mode="simple")
    return ChatResponse(
        conversation_id=conversation.id,
        message_id=message.id,
        answer=answer.text,
        abstained=answer.abstained,
        abstention_reason=answer.abstention_reason,
        citations=[CitationOut.model_validate(c, from_attributes=True) for c in answer.citations],
        usage=UsageOut(
            model=answer.model,
            prompt_tokens=answer.prompt_tokens,
            completion_tokens=answer.completion_tokens,
        ),
        latency_ms=answer.latency_ms,
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationOut)
def get_conversation(conversation_id: uuid.UUID, db: DbDep) -> ConversationOut:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Conversation introuvable")
    return ConversationOut(
        id=conversation.id,
        title=conversation.title,
        messages=[
            MessageOut(
                id=m.id,
                role=m.role,
                content=m.content,
                citations=[CitationOut.model_validate(c) for c in m.citations]
                if m.citations is not None
                else None,
                abstained=m.abstained,
                created_at=m.created_at,
            )
            for m in conversation.messages
        ],
    )
