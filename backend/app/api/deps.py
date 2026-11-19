"""Dépendances FastAPI partagées par les routes de recherche et de chat."""

import uuid
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_embedder, get_llm, get_vector_store
from app.domain.retrieval import SearchFilter
from app.ports.embeddings import EmbeddingProvider
from app.ports.llm import LLMProvider
from app.ports.vectorstore import VectorStore
from app.services.retrieval import Retriever

DbDep = Annotated[Session, Depends(get_db)]
LLMDep = Annotated[LLMProvider, Depends(get_llm)]


def get_retriever(
    db: DbDep,
    embedder: Annotated[EmbeddingProvider, Depends(get_embedder)],
    store: Annotated[VectorStore, Depends(get_vector_store)],
) -> Retriever:
    return Retriever(db, embedder, store)


RetrieverDep = Annotated[Retriever, Depends(get_retriever)]


def build_filter(
    workspace_id: uuid.UUID | None, document_ids: list[uuid.UUID] | None
) -> SearchFilter | None:
    """P2/P3 : filtres explicites. En P5 : workspaces calculés depuis l'identité (JWT)."""
    if workspace_id is None and document_ids is None:
        return None
    return SearchFilter(
        workspace_ids=(workspace_id,) if workspace_id is not None else None,
        document_ids=tuple(document_ids) if document_ids is not None else None,
    )
