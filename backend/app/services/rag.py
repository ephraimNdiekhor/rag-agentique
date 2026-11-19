"""RAG simple (baseline P3) : question -> retrieval -> contexte -> LLM -> citations.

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
from app.ports.llm import ChatMessage, LLMProvider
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
        best = max((p.score for p in passages), default=0.0)
        diagnostics: dict = {"retrieved": len(passages), "best_score": round(best, 4)}

        def result(**kwargs) -> RagAnswer:  # noqa: ANN003
            return RagAnswer(
                passages=passages,
                latency_ms=int((time.perf_counter() - started) * 1000),
                diagnostics=diagnostics,
                **kwargs,
            )

        def abstain(reason: str, **usage) -> RagAnswer:  # noqa: ANN003
            return result(
                text=ABSTENTION_MESSAGE,
                abstained=True,
                abstention_reason=reason,
                citations=[],
                **usage,
            )

        if not passages or best < self.min_score:
            return abstain("NO_RELEVANT_CONTEXT")

        response = self.llm.chat(
            [
                ChatMessage("system", SYSTEM_PROMPT),
                ChatMessage("user", build_user_prompt(question, passages)),
            ]
        )
        usage = {
            "model": response.model,
            "prompt_tokens": response.prompt_tokens,
            "completion_tokens": response.completion_tokens,
        }
        if ABSTAIN_TOKEN in response.text:
            return abstain("LLM_INSUFFICIENT_CONTEXT", **usage)

        cited = build_citations(response.text, passages)
        diagnostics["invalid_markers"] = cited.invalid_markers
        diagnostics["uncited_sentences"] = cited.uncited_sentences
        if not cited.citations:
            logger.warning("réponse sans citation valide : abstention")
            return abstain("UNSUPPORTED_ANSWER", **usage)

        return result(
            text=cited.text,
            abstained=False,
            abstention_reason=None,
            citations=cited.citations,
            **usage,
        )
