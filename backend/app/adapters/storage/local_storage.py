from pathlib import Path

from app.core.config import settings
from app.ports.storage import FileStorage


def storage_key_for(checksum: str) -> str:
    """Chemin relatif d'un PDF : {checksum[:2]}/{checksum}.pdf"""
    return f"{checksum[:2]}/{checksum}.pdf"


class LocalFileStorage(FileStorage):
    """Stockage sur le système de fichiers local (dev)."""

    def __init__(self, base_dir: str | None = None) -> None:
        self.base_dir = Path(base_dir or settings.storage_dir).resolve()

    def _resolve(self, path: str) -> Path:
        target = (self.base_dir / path).resolve()
        if not target.is_relative_to(self.base_dir):
            raise ValueError("Chemin de stockage invalide")
        return target

    def save(self, path: str, data: bytes) -> str:
        target = self._resolve(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return path

    def signed_url(self, path: str, expires_in: int = 3600) -> str:
        # Placeholder dev : les vraies URL signées arrivent en P5.
        return self._resolve(path).as_uri()

    def read(self, path: str) -> bytes:
        return self._resolve(path).read_bytes()

    def delete(self, path: str) -> None:
        self._resolve(path).unlink(missing_ok=True)
