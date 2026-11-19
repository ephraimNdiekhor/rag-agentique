import uuid

from fastapi import APIRouter, HTTPException, status

from app.agent.graph import AgenticRag, AgentRunError
from app.api.deps import DbDep, LLMDep, RetrieverDep, build_filter
from app.models import AgentRun, Conversation
from app.ports.embeddings import EmbeddingError
from app.ports.llm import LLMError
from app.schemas.chat import (
    AgentRunOut,
    ChatRequest,
    ChatResponse,
    CitationOut,
    ConversationOut,
    MessageOut,
    RetrievalLogOut,
    UsageOut,
)
from app.services.agent_runs import record_agent_run
from app.services.conversations import (
    ConversationNotFoundError,
    get_or_create_conversation,
    record_exchange,
)
from app.services.rag import SimpleRag

router = APIRouter(tags=["chat"])


def _unavailable(exc: Exception) -> HTTPException:
    if isinstance(exc, EmbeddingError):
        code, message = exc.code, "Service d'embeddings indisponible"
    else:
        code, message = "LLM_UNAVAILABLE", "Service LLM indisponible"
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={"code": code, "message": message},
    )


@router.post("/chat", response_model=ChatResponse)
def chat(body: ChatRequest, db: DbDep, retriever: RetrieverDep, llm: LLMDep) -> ChatResponse:
    """RAG simple (baseline) ou agentique (`mode="agentic"`), même périmètre d'accès."""
    try:
        conversation = get_or_create_conversation(
            db, body.conversation_id, question=body.question, workspace_id=body.workspace_id
        )
    except ConversationNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Conversation introuvable") from exc

    filters = build_filter(body.workspace_id, body.document_ids)
    trace = None
    try:
        if body.mode == "agentic":
            result = AgenticRag(retriever, llm).run(
                body.question, filters=filters, top_k=body.top_k
            )
            answer, trace = result.answer, result.trace
        else:
            answer = SimpleRag(retriever, llm).answer(
                body.question, filters=filters, top_k=body.top_k
            )
    except AgentRunError as exc:
        db.rollback()
        # Le journal d'un run échoué est conservé (diagnostic), sans message associé.
        record_agent_run(
            db,
            exc.trace,
            question=body.question,
            conversation_id=body.conversation_id,
            message_id=None,
        )
        if isinstance(exc.cause, EmbeddingError | LLMError):
            raise _unavailable(exc.cause) from exc
        raise
    except (EmbeddingError, LLMError) as exc:
        db.rollback()
        raise _unavailable(exc) from exc

    message = record_exchange(db, conversation, body.question, answer, mode=body.mode)
    run = None
    if trace is not None:
        run = record_agent_run(
            db,
            trace,
            question=body.question,
            conversation_id=conversation.id,
            message_id=message.id,
        )
    return ChatResponse(
        conversation_id=conversation.id,
        message_id=message.id,
        mode=body.mode,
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
        agent_run_id=run.id if run else None,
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
                mode=m.mode,
                created_at=m.created_at,
            )
            for m in conversation.messages
        ],
    )


@router.get("/agent-runs/{run_id}", response_model=AgentRunOut)
def get_agent_run(run_id: uuid.UUID, db: DbDep) -> AgentRunOut:
    """Journal d'exécution : décisions de l'agent, appels d'outil, consommation."""
    run = db.get(AgentRun, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Exécution introuvable")
    return AgentRunOut(
        **{c: getattr(run, c) for c in AgentRunOut.model_fields if c != "retrieval_logs"},
        retrieval_logs=[
            RetrievalLogOut.model_validate(log, from_attributes=True) for log in run.retrieval_logs
        ],
    )
