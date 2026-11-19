"""RAG simple (baseline P3) : question -> retrieval -> contexte -> LLM -> citations.

`generate_grounded_answer` est partagée avec l'agent (P4) : mêmes règles d'abstention
et même Citation Builder, pour une comparaison simple / agentique à armes égales.

Garde-fous :
- abstention sans appel LLM si aucun passage ou meilleur score < rag_min_score ;
- abstention si le LLM répond INSUFFICIENT_CONTEXT ;
- abstention si la réponse ne contient aucune citation valide (réponse non étayée).
"""

import logging
import time
from dataclasses import dataclass, field

from app.core.config import settings
from app.domain.retrieval import RetrievedChunk, SearchFilter
from app.ports.llm import ChatMessage, LLMProvider, LLMResponse
from app.services.citations import Citation, build_citations
from app.services.prompts import (
    ABSTAIN_TOKEN,
    ABSTENTION_MESSAGE,
    SYSTEM_PROMPT,
    build_user_prompt,
)
from app.services.retrieval import Retriever

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GroundedAnswer:
    text: str
    abstained: bool
    abstention_reason: str | None
    citations: list[Citation]
    response: LLMResponse | None  # None si aucun appel LLM
    diagnostics: dict = field(default_factory=dict)


def abstention(reason: str, response: LLMResponse | None = None, **diag) -> GroundedAnswer:  # noqa: ANN003
    return GroundedAnswer(ABSTENTION_MESSAGE, True, reason, [], response, dict(diag))


def generate_grounded_answer(
    llm: LLMProvider, question: str, passages: list[RetrievedChunk], *, min_score: float
) -> GroundedAnswer:
    best = max((p.score for p in passages), default=0.0)
    if not passages or best < min_score:
        return abstention("NO_RELEVANT_CONTEXT", best_score=round(best, 4))

    response = llm.chat(
        [
            ChatMessage("system", SYSTEM_PROMPT),
            ChatMessage("user", build_user_prompt(question, passages)),
        ]
    )
    if ABSTAIN_TOKEN in response.text:
        return abstention("LLM_INSUFFICIENT_CONTEXT", response)

    cited = build_citations(response.text, passages)
    diag = {"invalid_markers": cited.invalid_markers, "uncited_sentences": cited.uncited_sentences}
    if not cited.citations:
        logger.warning("réponse sans citation valide : abstention")
        return abstention("UNSUPPORTED_ANSWER", response, **diag)
    return GroundedAnswer(cited.text, False, None, cited.citations, response, diag)


@dataclass(frozen=True)
class RagAnswer:
    text: str
    abstained: bool
    abstention_reason: str | None
    citations: list[Citation]
    passages: list[RetrievedChunk]
    model: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: int = 0
    diagnostics: dict = field(default_factory=dict)


class SimpleRag:
    def __init__(
        self, retriever: Retriever, llm: LLMProvider, min_score: float | None = None
    ) -> None:
        self.retriever = retriever
        self.llm = llm
        self.min_score = settings.rag_min_score if min_score is None else min_score

    def answer(
        self,
        question: str,
        *,
        filters: SearchFilter | None = None,
        top_k: int | None = None,
    ) -> RagAnswer:
        started = time.perf_counter()
        passages = self.retriever.retrieve(question, filters=filters, top_k=top_k)
        result = generate_grounded_answer(self.llm, question, passages, min_score=self.min_score)
        best = max((p.score for p in passages), default=0.0)
        resp = result.response
        return RagAnswer(
            text=result.text,
            abstained=result.abstained,
            abstention_reason=result.abstention_reason,
            citations=result.citations,
            passages=passages,
            model=resp.model if resp else None,
            prompt_tokens=resp.prompt_tokens if resp else None,
            completion_tokens=resp.completion_tokens if resp else None,
            latency_ms=int((time.perf_counter() - started) * 1000),
            diagnostics={"retrieved": len(passages), "best_score": round(best, 4)}
            | result.diagnostics,
        )
