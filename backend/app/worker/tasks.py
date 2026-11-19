import logging
import uuid

from celery import Task
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core import db as db_module
from app.core import deps
from app.core.config import settings
from app.domain.page import PageContent
from app.models import Document, DocumentChunk, IngestionJob
from app.models.enums import DocumentStatus, JobStatus
from app.ports.embeddings import EmbeddingProvider
from app.ports.storage import FileStorage
from app.ports.vectorstore import VectorStore
from app.services.chunking import chunk_pages
from app.services.extraction import extract_pages
from app.services.indexing import build_points, embed_chunks, index_points
from app.services.normalization import normalize
from app.worker.celery_app import MAX_RETRIES, celery

logger = logging.getLogger(__name__)

ERROR_MESSAGE_MAX_LEN = 500


# Points d'injection (monkeypatchés dans les tests).
def get_storage() -> FileStorage:
    return deps.get_storage()


def get_embedder() -> EmbeddingProvider:
    return deps.get_embedder()


def get_vector_store() -> VectorStore:
    return deps.get_vector_store()


# --- Étapes du pipeline -------------------------------------------------------


def extract_text(document: Document) -> list[PageContent]:
    """S5 : lecture du PDF stocké -> pages extraites (texte/OCR) et normalisées."""
    data = get_storage().read(document.storage_path)
    pages = extract_pages(data)
    document.page_count = len(pages)
    for page in pages:
        page.text = normalize(page.text)
    logger.info(
        "document %s : %d pages, %d OCR, %d caractères",
        document.id,
        len(pages),
        sum(1 for p in pages if p.source == "ocr"),
        sum(len(p.text) for p in pages),
    )
    return pages


def chunk_document(
    db: Session, document: Document, pages: list[PageContent]
) -> list[DocumentChunk]:
    """S6 : chunking -> DocumentChunk (committé avec le passage en COMPLETED)."""
    chunks = chunk_pages(pages, settings.chunk_size_tokens, settings.chunk_overlap_tokens)
    rows = [
        DocumentChunk(
            id=uuid.uuid4(),
            document_id=document.id,
            chunk_index=c.chunk_index,
            content=c.content,
            page_start=c.page_start,
            page_end=c.page_end,
            token_count=c.token_count,
        )
        for c in chunks
    ]
    db.add_all(rows)
    logger.info(
        "document %s : %d chunks, %d tokens",
        document.id,
        len(chunks),
        sum(c.token_count for c in chunks),
    )
    return rows


# --- Machine à états ----------------------------------------------------------


def _set_doc_status(db: Session, document: Document, new_status: DocumentStatus) -> None:
    logger.info("document %s : %s -> %s", document.id, document.status, new_status)
    document.status = new_status
    db.commit()


def _safe_error(exc: Exception) -> tuple[str, str]:
    """Code + message tronqué. Jamais de contenu PDF : seul le type et le message court."""
    code = getattr(exc, "code", None) or type(exc).__name__.upper()
    message = f"{type(exc).__name__}: {exc}"[:ERROR_MESSAGE_MAX_LEN]
    return str(code)[:64], message


def _cleanup_vectors(document_id: uuid.UUID) -> None:
    """Best effort : pas de points Qdrant sans chunks PostgreSQL après un échec."""
    try:
        get_vector_store().delete_document(document_id)
    except Exception:  # noqa: BLE001 - le retriever ignore de toute façon les orphelins
        logger.warning("document %s : nettoyage Qdrant impossible", document_id)


def run_ingestion(db: Session, job_id: uuid.UUID) -> IngestionJob | None:
    """Déroule la machine à états. En cas d'erreur : marque FAILED puis relève."""
    job = db.get(IngestionJob, job_id)
    if job is None:
        logger.error("job %s introuvable", job_id)
        return None
    if job.status == JobStatus.COMPLETED:
        logger.info("job %s déjà COMPLETED, rien à faire", job_id)
        return job

    document = job.document
    job.attempts += 1
    job.status = JobStatus.RUNNING
    job.error_code = None
    job.error_message = None
    # Idempotence : on repart d'un document sans chunks.
    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
    db.commit()
    logger.info("job %s RUNNING (tentative %d)", job_id, job.attempts)

    try:
        _set_doc_status(db, document, DocumentStatus.EXTRACTING)
        pages = extract_text(document)

        _set_doc_status(db, document, DocumentStatus.CHUNKING)
        chunks = chunk_document(db, document, pages)

        _set_doc_status(db, document, DocumentStatus.EMBEDDING)
        vectors = embed_chunks(get_embedder(), chunks)

        _set_doc_status(db, document, DocumentStatus.INDEXING)
        index_points(get_vector_store(), document, build_points(document, chunks, vectors))

        job.status = JobStatus.COMPLETED
        _set_doc_status(db, document, DocumentStatus.COMPLETED)
        logger.info("job %s COMPLETED", job_id)
        return job
    except Exception as exc:
        db.rollback()
        # Les chunks ont pu être committés avec EMBEDDING/INDEXING : FAILED = aucun chunk.
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
        _cleanup_vectors(document.id)
        code, message = _safe_error(exc)
        job.status = JobStatus.FAILED
        job.error_code = code
        job.error_message = message
        document.status = DocumentStatus.FAILED
        db.commit()
        logger.error("job %s FAILED [%s] (tentative %d)", job_id, code, job.attempts)
        raise


@celery.task(bind=True, name="ingest_document", max_retries=MAX_RETRIES)
def ingest_document(self: Task, job_id: str) -> str | None:
    db = db_module.SessionLocal()  # session dédiée au worker (pas get_db)
    try:
        job = run_ingestion(db, uuid.UUID(job_id))
        return str(job.status) if job else None
    except Exception as exc:
        if getattr(exc, "permanent", False):
            logger.error("job %s : erreur définitive, pas de retry", job_id)
            return str(JobStatus.FAILED)
        job = db.get(IngestionJob, uuid.UUID(job_id))
        attempts = job.attempts if job else MAX_RETRIES
        if attempts < MAX_RETRIES:
            raise self.retry(exc=exc, countdown=2**attempts) from exc
        logger.error("job %s abandonné après %d tentatives", job_id, attempts)
        return str(JobStatus.FAILED)
    finally:
        db.close()
