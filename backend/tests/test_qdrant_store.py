"""Adaptateur Qdrant réel, sur le client local en mémoire."""

import uuid

import pytest
from qdrant_client import QdrantClient

from app.adapters.vectorstore.qdrant_store import CollectionDimensionError, QdrantVectorStore
from app.domain.retrieval import SearchFilter, VectorPoint, point_id_for
from tests.fakes import TEST_DIM, HashEmbedder


def _point(embedder: HashEmbedder, doc: uuid.UUID, ws: uuid.UUID, idx: int, text: str):
    return VectorPoint(
        id=point_id_for(doc, idx),
        vector=embedder.embed_query(text),
        payload={
            "document_id": str(doc),
            "workspace_id": str(ws),
            "chunk_id": str(uuid.uuid4()),
            "chunk_index": idx,
        },
    )


@pytest.fixture
def populated(vector_store: QdrantVectorStore, embedder: HashEmbedder):
    ws_a, ws_b = uuid.uuid4(), uuid.uuid4()
    doc_a, doc_b = uuid.uuid4(), uuid.uuid4()
    vector_store.upsert(
        [
            _point(embedder, doc_a, ws_a, 0, "politique de congés payés annuels"),
            _point(embedder, doc_a, ws_a, 1, "procédure de remboursement des frais"),
            _point(embedder, doc_b, ws_b, 0, "congés payés de l'organisation B"),
        ]
    )
    return ws_a, ws_b, doc_a, doc_b


def test_point_id_is_deterministic() -> None:
    doc = uuid.uuid4()
    assert point_id_for(doc, 3) == point_id_for(doc, 3)
    assert point_id_for(doc, 3) != point_id_for(doc, 4)


def test_search_ranks_by_similarity(vector_store, embedder, populated) -> None:
    hits = vector_store.search(embedder.embed_query("remboursement des frais"), top_k=3)
    assert hits[0].payload["chunk_index"] == 1
    assert hits[0].score > hits[-1].score


def test_workspace_filter_isolates_tenants(vector_store, embedder, populated) -> None:
    ws_a, ws_b, _, doc_b = populated
    hits = vector_store.search(
        embedder.embed_query("congés payés"), filters=SearchFilter(workspace_ids=(ws_a,)), top_k=10
    )
    assert hits and all(h.payload["workspace_id"] == str(ws_a) for h in hits)
    assert str(doc_b) not in {h.payload["document_id"] for h in hits}


def test_empty_access_list_returns_nothing(vector_store, embedder, populated) -> None:
    """Liste d'accès vide = aucun accès (jamais « pas de filtre »)."""
    hits = vector_store.search(
        embedder.embed_query("congés"), filters=SearchFilter(workspace_ids=()), top_k=10
    )
    assert hits == []


def test_delete_document_removes_only_its_points(vector_store, populated) -> None:
    _, _, doc_a, doc_b = populated
    vector_store.delete_document(doc_a)
    assert vector_store.count(SearchFilter(document_ids=(doc_a,))) == 0
    assert vector_store.count(SearchFilter(document_ids=(doc_b,))) == 1
    vector_store.delete_document(doc_a)  # idempotent


def test_upsert_same_ids_does_not_duplicate(vector_store, embedder) -> None:
    doc, ws = uuid.uuid4(), uuid.uuid4()
    pts = [_point(embedder, doc, ws, i, f"texte {i}") for i in range(3)]
    vector_store.upsert(pts)
    vector_store.upsert(pts)
    assert vector_store.count() == 3


def test_dimension_mismatch_is_rejected() -> None:
    client = QdrantClient(":memory:")
    QdrantVectorStore(client=client, collection="c", dimension=TEST_DIM).ensure_collection()
    with pytest.raises(CollectionDimensionError):
        QdrantVectorStore(client=client, collection="c", dimension=1024).ensure_collection()
