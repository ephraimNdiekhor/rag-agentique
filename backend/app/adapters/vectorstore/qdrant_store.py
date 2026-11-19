"""Adaptateur Qdrant : collection cosinus, payload indexé (document_id, workspace_id)."""

import uuid

from qdrant_client import QdrantClient, models

from app.core.config import settings
from app.domain.retrieval import SearchFilter, VectorHit, VectorPoint
from app.ports.vectorstore import VectorStore

_INDEXED_KEYWORDS = ("document_id", "workspace_id")
# Valeur stockée pour les documents sans workspace (avant P5) : reste filtrable.
NO_WORKSPACE = "none"
# Valeur jamais présente : une liste d'accès vide doit filtrer TOUT, jamais rien.
_NO_ACCESS = "__no_access__"


class CollectionDimensionError(RuntimeError):
    code = "VECTOR_DIM_MISMATCH"
    permanent = True


def _to_filter(filters: SearchFilter | None) -> models.Filter | None:
    if filters is None:
        return None
    must: list[models.Condition] = [
        models.FieldCondition(key=key, match=models.MatchAny(any=values or [_NO_ACCESS]))
        for key, values in filters.as_payload_conditions().items()
    ]
    return models.Filter(must=must) if must else None


class QdrantVectorStore(VectorStore):
    def __init__(
        self,
        client: QdrantClient | None = None,
        collection: str | None = None,
        dimension: int | None = None,
    ) -> None:
        self.client = client or QdrantClient(url=settings.qdrant_url)
        self.collection = collection or settings.qdrant_collection
        self.dimension = dimension or settings.embedding_dim
        self._ready = False

    def ensure_collection(self) -> None:
        if self._ready:
            return
        if self.client.collection_exists(self.collection):
            vectors = self.client.get_collection(self.collection).config.params.vectors
            size = vectors.size if isinstance(vectors, models.VectorParams) else None
            if size != self.dimension:
                raise CollectionDimensionError(
                    f"Collection '{self.collection}' en dimension {size}, attendu {self.dimension}"
                )
        else:
            self.client.create_collection(
                self.collection,
                vectors_config=models.VectorParams(
                    size=self.dimension, distance=models.Distance.COSINE
                ),
            )
            for key in _INDEXED_KEYWORDS:
                self.client.create_payload_index(
                    self.collection, key, field_schema=models.PayloadSchemaType.KEYWORD
                )
        self._ready = True

    def upsert(self, points: list[VectorPoint]) -> None:
        if not points:
            return
        self.ensure_collection()
        self.client.upsert(
            self.collection,
            points=[
                models.PointStruct(id=str(p.id), vector=p.vector, payload=p.payload) for p in points
            ],
            wait=True,
        )

    def search(
        self, vector: list[float], filters: SearchFilter | None = None, top_k: int = 5
    ) -> list[VectorHit]:
        self.ensure_collection()
        result = self.client.query_points(
            self.collection,
            query=vector,
            query_filter=_to_filter(filters),
            limit=top_k,
            with_payload=True,
        )
        return [
            VectorHit(id=uuid.UUID(str(p.id)), score=p.score, payload=p.payload or {})
            for p in result.points
        ]

    def delete_document(self, document_id: uuid.UUID) -> None:
        self.ensure_collection()
        self.client.delete(
            self.collection,
            points_selector=models.FilterSelector(
                filter=_to_filter(SearchFilter(document_ids=(document_id,)))
            ),
            wait=True,
        )

    def count(self, filters: SearchFilter | None = None) -> int:
        self.ensure_collection()
        return self.client.count(
            self.collection, count_filter=_to_filter(filters), exact=True
        ).count
