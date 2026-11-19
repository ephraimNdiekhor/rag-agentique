"""Retriever dense top-K filtré, hydraté depuis PostgreSQL (source de vérité)."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.domain.retrieval import RetrievedChunk, SearchFilter
from app.models import Document, DocumentChunk
from app.models.enums import DocumentStatus
from app.ports.embeddings import EmbeddingProvider
from app.ports.vectorstore import VectorStore


class Retriever:
    def __init__(self, db: Session, embedder: EmbeddingProvider, store: VectorStore) -> None:
        self.db = db
        self.embedder = embedder
        self.store = store

    def retrieve(
        self,
        query: str,
        *,
        filters: SearchFilter | None = None,
        top_k: int | None = None,
    ) -> list[RetrievedChunk]:
        k = max(1, min(top_k or settings.retrieval_top_k, settings.retrieval_max_top_k))
        hits = self.store.search(self.embedder.embed_query(query), filters=filters, top_k=k)

        scored: list[tuple[uuid.UUID, float]] = []
        for hit in hits:
            try:
                scored.append((uuid.UUID(str(hit.payload["chunk_id"])), hit.score))
            except (KeyError, ValueError):
                continue  # payload incomplet : ignoré
        if not scored:
            return []

        rows = self.db.execute(
            select(DocumentChunk, Document)
            .join(Document, DocumentChunk.document_id == Document.id)
            .where(DocumentChunk.id.in_([cid for cid, _ in scored]))
        ).all()
        by_id = {chunk.id: (chunk, doc) for chunk, doc in rows}

        results: list[RetrievedChunk] = []
        for chunk_id, score in scored:
            entry = by_id.get(chunk_id)
            if entry is None:
                continue  # point orphelin (document supprimé / réindexé) : jamais exposé
            chunk, doc = entry
            if doc.status != DocumentStatus.COMPLETED or not _allowed(doc, filters):
                continue  # défense en profondeur : filtre revérifié côté PostgreSQL
            results.append(
                RetrievedChunk(
                    chunk_id=chunk.id,
                    document_id=doc.id,
                    filename=doc.filename,
                    chunk_index=chunk.chunk_index,
                    page_start=chunk.page_start,
                    page_end=chunk.page_end,
                    content=chunk.content,
                    score=score,
                )
            )
        return results


def _allowed(doc: Document, filters: SearchFilter | None) -> bool:
    if filters is None:
        return True
    if filters.workspace_ids is not None and doc.workspace_id not in filters.workspace_ids:
        return False
    return filters.document_ids is None or doc.id in filters.document_ids
