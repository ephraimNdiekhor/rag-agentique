from abc import ABC, abstractmethod


class FileStorage(ABC):
    @abstractmethod
    def save(self, path: str, data: bytes) -> str: ...

    @abstractmethod
    def read(self, path: str) -> bytes: ...

    @abstractmethod
    def delete(self, path: str) -> None:
        """Supprime le fichier ; ne lève pas s'il est déjà absent (idempotent)."""

    @abstractmethod
    def signed_url(self, path: str, expires_in: int = 3600) -> str: ...
