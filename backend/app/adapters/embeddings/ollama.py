"""bge-m3 via l'API Ollama `/api/embed` (vecteurs normalisés, dim 1024)."""

import httpx

from app.core.config import settings
from app.ports.embeddings import EmbeddingError, EmbeddingProvider


class OllamaEmbeddingProvider(EmbeddingProvider):
    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        dimension: int | None = None,
        batch_size: int | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self._model = model or settings.ollama_embedding_model
        self._dimension = dimension or settings.embedding_dim
        self._batch_size = batch_size or settings.embedding_batch_size
        self._client = client or httpx.Client(
            base_url=base_url or settings.ollama_url, timeout=settings.embedding_timeout_s
        )

    @property
    def dimension(self) -> int:
        return self._dimension

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self._batch_size):
            vectors.extend(self._embed_batch(texts[start : start + self._batch_size]))
        return vectors

    def _embed_batch(self, batch: list[str]) -> list[list[float]]:
        if not batch:
            return []
        try:
            resp = self._client.post("/api/embed", json={"model": self._model, "input": batch})
            resp.raise_for_status()
            vectors = resp.json()["embeddings"]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise EmbeddingError(f"Échec embeddings Ollama ({self._model}): {exc}") from exc
        if len(vectors) != len(batch):
            raise EmbeddingError(f"{len(vectors)} vecteurs reçus pour {len(batch)} textes")
        for v in vectors:
            if len(v) != self._dimension:
                raise EmbeddingError(
                    f"Dimension {len(v)} != {self._dimension} attendue (modèle {self._model})"
                )
        return vectors


__all__ = ["EmbeddingError", "OllamaEmbeddingProvider"]
