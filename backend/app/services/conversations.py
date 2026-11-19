"""Persistance des conversations / messages du chat."""

import uuid
from dataclasses import asdict

from sqlalchemy.orm import Session

from app.models import Conversation, Message
from app.services.rag import RagAnswer

TITLE_MAX_LEN = 80


class ConversationNotFoundError(LookupError):
    pass


def get_or_create_conversation(
    db: Session,
    conversation_id: uuid.UUID | None,
    *,
    question: str,
    workspace_id: uuid.UUID | None,
) -> Conversation:
    if conversation_id is not None:
        conversation = db.get(Conversation, conversation_id)
        if conversation is None or conversation.workspace_id != workspace_id:
            raise ConversationNotFoundError(str(conversation_id))
        return conversation
    title = " ".join(question.split())[:TITLE_MAX_LEN]
    conversation = Conversation(workspace_id=workspace_id, title=title)
    db.add(conversation)
    db.flush()
    return conversation


def record_exchange(
    db: Session, conversation: Conversation, question: str, answer: RagAnswer, *, mode: str
) -> Message:
    db.add(Message(conversation_id=conversation.id, role="user", content=question))
    assistant = Message(
        conversation_id=conversation.id,
        role="assistant",
        content=answer.text,
        citations=[asdict(c) for c in answer.citations],
        abstained=answer.abstained,
        abstention_reason=answer.abstention_reason,
        mode=mode,
        model=answer.model,
        prompt_tokens=answer.prompt_tokens,
        completion_tokens=answer.completion_tokens,
        latency_ms=answer.latency_ms,
    )
    db.add(assistant)
    db.commit()
    return assistant
