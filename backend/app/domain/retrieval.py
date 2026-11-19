"""Objets de domaine du retrieval (indépendants de Qdrant)."""

import uuid
from dataclasses import dataclass

# Espace de noms fixe : point_id = uuid5(document_id:chunk_index) -> réindexation idempotente.
_POINT_NAMESPACE = uuid.UUID("6f1c2a52-9d4e-4b6a-8a43-2f7d3c1e9b10")


def point_id_for(document_id: uuid.UUID, chunk_index: int) -> uuid.UUID:
    return uuid.uuid5(_POINT_NAMESPACE, f"{document_id}:{chunk_index}")


@dataclass(frozen=True)
class VectorPoint:
    id: uuid.UUID
    vector: list[float]
    payload: dict


@dataclass(frozen=True)
class VectorHit:
    id: uuid.UUID
    score: float
    payload: dict


@dataclass(frozen=True)
class SearchFilter:
    """Filtres de métadonnées. `None` = pas de contrainte ; tuple vide = aucun accès.

    En P5, `workspace_ids` sera calculé côté backend à partir de l'identité
    (Qdrant n'est pas couvert par la RLS PostgreSQL).
    """

    workspace_ids: tuple[uuid.UUID, ...] | None = None
    document_ids: tuple[uuid.UUID, ...] | None = None

    def as_payload_conditions(self) -> dict[str, list[str]]:
        conditions: dict[str, list[str]] = {}
        if self.workspace_ids is not None:
            conditions["workspace_id"] = [str(w) for w in self.workspace_ids]
        if self.document_ids is not None:
            conditions["document_id"] = [str(d) for d in self.document_ids]
        return conditions


@dataclass(frozen=True)
class RetrievedChunk:
    """Passage retrouvé, hydraté depuis PostgreSQL (source de vérité)."""

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    chunk_index: int
    page_start: int
    page_end: int
    content: str
    score: float
