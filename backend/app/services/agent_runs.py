"""Persistance du journal d'exécution de l'agent."""

import uuid

from sqlalchemy.orm import Session

from app.agent.graph import AgentTrace
from app.models import AgentRun, RetrievalLog


def record_agent_run(
    db: Session,
    trace: AgentTrace,
    *,
    question: str,
    conversation_id: uuid.UUID | None,
    message_id: uuid.UUID | None,
) -> AgentRun:
    run = AgentRun(
        conversation_id=conversation_id,
        message_id=message_id,
        question=question,
        status=trace.status,
        stop_reason=trace.stop_reason,
        error_code=trace.error_code,
        iterations=trace.iterations,
        llm_calls=trace.llm_calls,
        tool_calls=len(trace.tool_calls),
        prompt_tokens=trace.prompt_tokens,
        completion_tokens=trace.completion_tokens,
        latency_ms=trace.latency_ms,
        steps=trace.steps,
        retrieval_logs=[
            RetrievalLog(
                position=i,
                iteration=c.iteration,
                query=c.query,
                top_k=c.top_k,
                chunk_ids=c.chunk_ids,
                scores=c.scores,
                duration_ms=c.duration_ms,
            )
            for i, c in enumerate(trace.tool_calls)
        ],
    )
    db.add(run)
    db.commit()
    return run
