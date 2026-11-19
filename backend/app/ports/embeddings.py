from abc import ABC, abstractmethod


class EmbeddingError(RuntimeError):
    """Fournisseur d'embeddings indisponible ou réponse invalide (dimension, nombre)."""

    code = "EMBEDDING_FAILED"


class EmbeddingProvider(ABC):
    """Port d'embeddings denses. `dimension` doit correspondre à la collection vectorielle."""

    @property
    @abstractmethod
    def dimension(self) -> int: ...

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]:
        return self.embed([text])[0]
