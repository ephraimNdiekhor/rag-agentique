import uuid
from collections.abc import Callable, Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401  (enregistre les tables)
from app.api.documents import get_storage
from app.core import db as db_module
from app.core.db import Base, get_db
from app.main import app
from app.models import Document, IngestionJob
from app.models.enums import DocumentStatus, JobStatus
from app.ports.storage import FileStorage
from app.worker.celery_app import celery

VALID_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


class FakeStorage(FileStorage):
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    def save(self, path: str, data: bytes) -> str:
        self.files[path] = data
        return path

    def read(self, path: str) -> bytes:
        return self.files[path]

    def delete(self, path: str) -> None:
        self.files.pop(path, None)

    def signed_url(self, path: str, expires_in: int = 3600) -> str:
        return f"file:///{path}"


@pytest.fixture
def session_factory(monkeypatch: pytest.MonkeyPatch) -> Generator[sessionmaker[Session]]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    # Le worker utilise db_module.SessionLocal : on le redirige vers SQLite.
    monkeypatch.setattr(db_module, "SessionLocal", factory)
    yield factory
    engine.dispose()


@pytest.fixture
def db(session_factory: sessionmaker[Session]) -> Generator[Session]:
    session = session_factory()
    yield session
    session.close()


@pytest.fixture
def storage() -> FakeStorage:
    return FakeStorage()


@pytest.fixture
def worker_storage(monkeypatch: pytest.MonkeyPatch) -> FakeStorage:
    """Stockage lu par le worker (tasks.get_storage)."""
    from app.worker import tasks

    store = FakeStorage()
    monkeypatch.setattr(tasks, "get_storage", lambda: store)
    return store


@pytest.fixture
def make_job(db: Session, worker_storage: FakeStorage) -> Callable[[bytes], IngestionJob]:
    """Crée Document + IngestionJob QUEUED pointant vers `data` dans le stockage worker."""

    def _make(data: bytes) -> IngestionJob:
        path = f"{uuid.uuid4().hex}.pdf"
        worker_storage.save(path, data)
        doc = Document(
            filename="a.pdf",
            content_type="application/pdf",
            size_bytes=len(data),
            checksum=uuid.uuid4().hex,
            storage_path=path,
            status=DocumentStatus.QUEUED,
        )
        job = IngestionJob(document=doc, status=JobStatus.QUEUED, attempts=0)
        db.add_all([doc, job])
        db.commit()
        return job

    return _make


@pytest.fixture
def eager_celery() -> Generator[None]:
    celery.conf.task_always_eager = True
    celery.conf.task_eager_propagates = True
    yield
    celery.conf.task_always_eager = False
    celery.conf.task_eager_propagates = False


@pytest.fixture
def enqueued(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []
    from app.worker import tasks

    monkeypatch.setattr(tasks.ingest_document, "delay", lambda job_id: calls.append(job_id))
    return calls


@pytest.fixture
def client(
    session_factory: sessionmaker[Session], storage: FakeStorage, enqueued: list[str]
) -> Generator[TestClient]:
    def _get_db() -> Generator[Session]:
        s = session_factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _get_db
    app.dependency_overrides[get_storage] = lambda: storage
    yield TestClient(app)
    app.dependency_overrides.clear()


# --- P2 / P3 : embeddings, Qdrant (mode mémoire), LLM -------------------------

from qdrant_client import QdrantClient  # noqa: E402

from app.adapters.vectorstore.qdrant_store import QdrantVectorStore  # noqa: E402
from app.core import deps  # noqa: E402
from tests.fakes import TEST_DIM, HashEmbedder, ScriptedLLM  # noqa: E402


@pytest.fixture
def embedder() -> HashEmbedder:
    return HashEmbedder()


@pytest.fixture
def vector_store() -> Generator[QdrantVectorStore]:
    """Vrai adaptateur Qdrant sur le client local en mémoire (pas de serveur requis)."""
    client = QdrantClient(":memory:")
    yield QdrantVectorStore(client=client, collection="test_chunks", dimension=TEST_DIM)
    client.close()


@pytest.fixture
def llm() -> ScriptedLLM:
    return ScriptedLLM("Réponse par défaut [S1].")


@pytest.fixture(autouse=True)
def _wire_ai_adapters(
    monkeypatch: pytest.MonkeyPatch,
    embedder: HashEmbedder,
    vector_store: QdrantVectorStore,
    llm: ScriptedLLM,
) -> None:
    """Aucun test ne doit joindre Ollama/Qdrant réels : worker et API pointent sur les fakes."""
    from app.worker import tasks

    monkeypatch.setattr(tasks, "get_embedder", lambda: embedder)
    monkeypatch.setattr(tasks, "get_vector_store", lambda: vector_store)
    app.dependency_overrides[deps.get_embedder] = lambda: embedder
    app.dependency_overrides[deps.get_vector_store] = lambda: vector_store
    app.dependency_overrides[deps.get_llm] = lambda: llm


@pytest.fixture
def ingest_pdf(db: Session, make_job: Callable[[bytes], IngestionJob]) -> Callable[..., Document]:
    """Ingestion complète synchrone (extraction -> chunks -> embeddings -> Qdrant)."""
    from app.worker import tasks
    from tests.pdf_factory import text_pdf

    def _ingest(
        pages: list[str], *, filename: str = "a.pdf", workspace_id: uuid.UUID | None = None
    ) -> Document:
        job = make_job(text_pdf(pages))
        job.document.filename = filename
        job.document.workspace_id = workspace_id
        db.commit()
        tasks.run_ingestion(db, job.id)
        db.refresh(job.document)
        assert job.document.status == DocumentStatus.COMPLETED
        return job.document

    return _ingest
