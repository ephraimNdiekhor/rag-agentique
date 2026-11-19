"""Suppression cohérente d'un document : Qdrant -> stockage -> PostgreSQL (T-ING-09).

La ligne PostgreSQL est supprimée en dernier : si une étape échoue, le document reste
en DELETING et l'opération peut être rejouée (toutes les étapes sont idempotentes).
"""

import logging

from sqlalchemy.orm import Session

from app.models import Document
from app.models.enums import DocumentStatus
from app.ports.storage import FileStorage
from app.ports.vectorstore import VectorStore

logger = logging.getLogger(__name__)

# Une ingestion en cours pourrait réindexer après la suppression : on refuse.
BUSY_STATUSES = frozenset(
    {
        DocumentStatus.EXTRACTING,
        DocumentStatus.CHUNKING,
        DocumentStatus.EMBEDDING,
        DocumentStatus.INDEXING,
    }
)


class DocumentBusyError(RuntimeError):
    code = "DOCUMENT_BUSY"


def delete_document(
    db: Session, document: Document, *, storage: FileStorage, store: VectorStore
) -> None:
    if document.status in BUSY_STATUSES:
        raise DocumentBusyError(f"Ingestion en cours ({document.status})")

    document_id = document.id
    document.status = DocumentStatus.DELETING
    db.commit()

    store.delete_document(document_id)
    storage.delete(document.storage_path)
    db.delete(document)  # cascade ORM : chunks + jobs
    db.commit()
    logger.info("document %s supprimé (Qdrant, stockage, PostgreSQL)", document_id)
