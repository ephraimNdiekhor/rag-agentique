from abc import ABC, abstractmethod
from typing import Any


class VectorStore(ABC):
    @abstractmethod
    def upsert(self, points: list[dict[str, Any]]) -> None: ...

    @abstractmethod
    def search(
        self,
        vector: list[float],
        filters: dict[str, Any] | None = None,
        top_k: int = 5,
    ) -> list[dict[str, Any]]: ...
