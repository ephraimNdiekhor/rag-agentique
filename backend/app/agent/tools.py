"""Outil de recherche exposé à l'agent.

Le périmètre d'accès (`scope`) est figé à la construction, à partir de la requête
authentifiée : le LLM ne fournit qu'un texte de requête et ne peut jamais élargir,
remplacer ni retirer les filtres (P5 : scope calculé depuis le JWT).
"""

import re
import time
from dataclasses import dataclass

from app.domain.retrieval import RetrievedChunk, SearchFilter
from app.services.retrieval import Retriever

MAX_QUERY_CHARS = 300
_SPACES = re.compile(r"\s+")


def sanitize_query(raw: object) -> str | None:
    """Texte de requête nettoyé et borné ; None si inutilisable."""
    if not isinstance(raw, str):
        return None
    query = _SPACES.sub(" ", raw).strip()[:MAX_QUERY_CHARS]
    return query or None


@dataclass(frozen=True)
class ToolCall:
    iteration: int
    query: str
    top_k: int
    chunk_ids: list[str]
    scores: list[float]
    duration_ms: int


class RetrieverTool:
    name = "search_documents"

    def __init__(self, retriever: Retriever, scope: SearchFilter | None, top_k: int) -> None:
        self._retriever = retriever
        self._scope = scope  # figé : jamais modifiable par l'agent
        self._top_k = top_k

    @property
    def scope(self) -> SearchFilter | None:
        return self._scope

    def __call__(self, query: str, *, iteration: int) -> tuple[list[RetrievedChunk], ToolCall]:
        started = time.perf_counter()
        passages = self._retriever.retrieve(query, filters=self._scope, top_k=self._top_k)
        call = ToolCall(
            iteration=iteration,
            query=query,
            top_k=self._top_k,
            chunk_ids=[str(p.chunk_id) for p in passages],
            scores=[round(p.score, 4) for p in passages],
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
        return passages, call
