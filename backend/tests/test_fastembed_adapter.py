"""Adaptateur fastembed avec un moteur simulé (aucun téléchargement de modèle)."""

import pytest

from app.adapters.embeddings.fastembed import FastEmbedProvider
from app.adapters.embeddings.ollama import OllamaEmbeddingProvider
from app.core import deps
from app.ports.embeddings import EmbeddingError


class FakeEngine:
    def __init__(self, dim: int = 4) -> None:
        self.dim = dim
        self.calls: list[tuple[str, list[str], int]] = []

    def passage_embed(self, texts, batch_size):  # noqa: ANN001, ANN201
        self.calls.append(("passage", list(texts), batch_size))
        return [[0.5] * self.dim for _ in texts]

    def query_embed(self, texts, batch_size):  # noqa: ANN001, ANN201
        self.calls.append(("query", list(texts), batch_size))
        return [[0.25] * self.dim for _ in texts]


def test_passages_and_queries_use_distinct_encoders() -> None:
    engine = FakeEngine()
    provider = FastEmbedProvider(dimension=4, batch_size=8, engine=engine)
    assert provider.embed(["a", "b"]) == [[0.5] * 4, [0.5] * 4]
    assert provider.embed_query("q") == [0.25] * 4
    assert [c[0] for c in engine.calls] == ["passage", "query"]
    assert engine.calls[0][2] == 8
    assert provider.embed([]) == []


def test_dimension_mismatch_is_explicit() -> None:
    provider = FastEmbedProvider(dimension=1024, engine=FakeEngine(dim=384))
    with pytest.raises(EmbeddingError, match="EMBEDDING_DIM"):
        provider.embed(["x"])


def test_engine_failure_maps_to_embedding_error() -> None:
    class Broken(FakeEngine):
        def passage_embed(self, texts, batch_size):  # noqa: ANN001, ANN201
            raise RuntimeError("onnx")

    with pytest.raises(EmbeddingError):
        FastEmbedProvider(dimension=4, engine=Broken()).embed(["x"])


def test_unknown_model_load_maps_to_embedding_error(tmp_path) -> None:  # noqa: ANN001
    provider = FastEmbedProvider(model="modele/inexistant", cache_dir=str(tmp_path))
    with pytest.raises(EmbeddingError, match="Chargement"):
        provider.embed_query("x")


def test_embedding_provider_selection() -> None:
    assert isinstance(deps.build_embedder("fastembed"), FastEmbedProvider)
    assert isinstance(deps.build_embedder("ollama"), OllamaEmbeddingProvider)
    with pytest.raises(ValueError):
        deps.build_embedder("openai")


def test_defaults_are_groq_and_fastembed() -> None:
    from app.core.config import Settings

    s = Settings(_env_file=None)
    assert s.llm_provider == "groq" and s.embedding_provider == "fastembed"
