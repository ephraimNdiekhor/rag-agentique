from abc import ABC, abstractmethod


class FileStorage(ABC):
    @abstractmethod
    def save(self, path: str, data: bytes) -> str: ...

    @abstractmethod
    def signed_url(self, path: str, expires_in: int = 3600) -> str: ...
