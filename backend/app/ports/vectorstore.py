import uuid
from abc import ABC, abstractmethod

from app.domain.retrieval import SearchFilter, VectorHit, VectorPoint


class VectorStore(ABC):
    @abstractmethod
    def ensure_collection(self) -> None:
        """Crée la collection si absente ; échoue si la dimension existante diffère."""

    @abstractmethod
    def upsert(self, points: list[VectorPoint]) -> None: ...

    @abstractmethod
    def search(
        self,
        vector: list[float],
        filters: SearchFilter | None = None,
        top_k: int = 5,
    ) -> list[VectorHit]: ...

    @abstractmethod
    def delete_document(self, document_id: uuid.UUID) -> None:
        """Supprime tous les points d'un document (idempotent)."""

    @abstractmethod
    def count(self, filters: SearchFilter | None = None) -> int: ...
