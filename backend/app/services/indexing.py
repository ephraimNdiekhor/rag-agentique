"""Vectorisation des chunks et indexation Qdrant (fin du pipeline d'ingestion)."""

import logging

from app.adapters.vectorstore.qdrant_store import NO_WORKSPACE
from app.domain.retrieval import VectorPoint, point_id_for
from app.models import Document, DocumentChunk
from app.ports.embeddings import EmbeddingProvider
from app.ports.vectorstore import VectorStore

logger = logging.getLogger(__name__)


def embed_chunks(embedder: EmbeddingProvider, chunks: list[DocumentChunk]) -> list[list[float]]:
    vectors = embedder.embed([c.content for c in chunks])
    if len(vectors) != len(chunks):
        raise RuntimeError(f"{len(vectors)} vecteurs pour {len(chunks)} chunks")
    return vectors


def build_points(
    document: Document, chunks: list[DocumentChunk], vectors: list[list[float]]
) -> list[VectorPoint]:
    """Construit les points et renseigne `chunk.point_id` (déterministe -> idempotent)."""
    points: list[VectorPoint] = []
    for chunk, vector in zip(chunks, vectors, strict=True):
        pid = point_id_for(document.id, chunk.chunk_index)
        chunk.point_id = pid
        points.append(
            VectorPoint(
                id=pid,
                vector=vector,
                payload={
                    "document_id": str(document.id),
                    "workspace_id": str(document.workspace_id or NO_WORKSPACE),
                    "chunk_id": str(chunk.id),
                    "chunk_index": chunk.chunk_index,
                    "page_start": chunk.page_start,
                    "page_end": chunk.page_end,
                    "filename": document.filename,
                },
            )
        )
    return points


def index_points(store: VectorStore, document: Document, points: list[VectorPoint]) -> None:
    """Remplace la version précédente du document dans l'index vectoriel."""
    store.delete_document(document.id)
    store.upsert(points)
    logger.info("document %s : %d points indexés", document.id, len(points))
