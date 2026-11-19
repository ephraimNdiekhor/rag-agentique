"""Fabriques des adaptateurs (singletons de processus), surchargées dans les tests."""

from functools import lru_cache

from app.adapters.embeddings.ollama import OllamaEmbeddingProvider
from app.adapters.llm.groq import GroqLLMProvider
from app.adapters.llm.ollama import OllamaLLMProvider
from app.adapters.storage.local_storage import LocalFileStorage
from app.adapters.vectorstore.qdrant_store import QdrantVectorStore
from app.core.config import settings
from app.ports.embeddings import EmbeddingProvider
from app.ports.llm import LLMProvider
from app.ports.storage import FileStorage
from app.ports.vectorstore import VectorStore


@lru_cache
def get_storage() -> FileStorage:
    return LocalFileStorage()


@lru_cache
def get_embedder() -> EmbeddingProvider:
    return OllamaEmbeddingProvider()


@lru_cache
def get_vector_store() -> VectorStore:
    return QdrantVectorStore()


def build_llm(provider: str | None = None) -> LLMProvider:
    name = (provider or settings.llm_provider).lower()
    if name == "groq":
        return GroqLLMProvider()
    if name == "ollama":
        return OllamaLLMProvider()
    raise ValueError(f"LLM_PROVIDER inconnu : {name!r} (attendu : ollama | groq)")


@lru_cache
def get_llm() -> LLMProvider:
    return build_llm()
