"""Embeddings locaux via fastembed (ONNX Runtime, sans torch ni service externe).

Le modèle est téléchargé une seule fois dans `fastembed_cache_dir`, puis chargé
paresseusement au premier appel (le démarrage de l'API reste instantané).
Requêtes et passages sont encodés différemment (`query_embed` / `passage_embed`),
comme le recommandent les modèles d'embedding asymétriques (Qwen3, E5…).
"""

import threading
from typing import Any

from app.core.config import settings
from app.ports.embeddings import EmbeddingError, EmbeddingProvider


class FastEmbedProvider(EmbeddingProvider):
    def __init__(
        self,
        model: str | None = None,
        dimension: int | None = None,
        cache_dir: str | None = None,
        batch_size: int | None = None,
        engine: Any = None,  # injectable pour les tests (évite le téléchargement)
    ) -> None:
        self._model_name = model or settings.fastembed_model
        self._dimension = dimension or settings.embedding_dim
        self._cache_dir = cache_dir or settings.fastembed_cache_dir
        self._batch_size = batch_size or settings.embedding_batch_size
        self._engine = engine
        self._lock = threading.Lock()

    @property
    def dimension(self) -> int:
        return self._dimension

    def _get_engine(self) -> Any:
        if self._engine is None:
            with self._lock:
                if self._engine is None:
                    try:
                        from fastembed import TextEmbedding

                        self._engine = TextEmbedding(
                            model_name=self._model_name, cache_dir=self._cache_dir
                        )
                    except Exception as exc:  # téléchargement, modèle inconnu, ONNX
                        raise EmbeddingError(
                            f"Chargement du modèle d'embedding impossible ({self._model_name}): "
                            f"{type(exc).__name__}"
                        ) from exc
        return self._engine

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return self._run("passage_embed", texts)

    def embed_query(self, text: str) -> list[float]:
        return self._run("query_embed", [text])[0]

    def _run(self, method: str, texts: list[str]) -> list[list[float]]:
        engine = self._get_engine()
        try:
            vectors = [
                [float(x) for x in v]
                for v in getattr(engine, method)(texts, batch_size=self._batch_size)
            ]
        except Exception as exc:
            raise EmbeddingError(f"Échec embeddings ({self._model_name}): {exc}") from exc
        if len(vectors) != len(texts):
            raise EmbeddingError(f"{len(vectors)} vecteurs reçus pour {len(texts)} textes")
        for v in vectors:
            if len(v) != self._dimension:
                raise EmbeddingError(
                    f"Dimension {len(v)} != {self._dimension} attendue (modèle {self._model_name}) "
                    "— ajuster EMBEDDING_DIM et recréer la collection Qdrant"
                )
        return vectors
