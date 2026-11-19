"""Adaptateurs Ollama testés contre un transport HTTP simulé (aucun réseau)."""

import json

import httpx
import pytest

from app.adapters.embeddings.ollama import EmbeddingError, OllamaEmbeddingProvider
from app.adapters.llm.ollama import OllamaLLMProvider
from app.ports.llm import ChatMessage, LLMError


def _client(handler) -> httpx.Client:  # noqa: ANN001
    return httpx.Client(base_url="http://ollama", transport=httpx.MockTransport(handler))


def test_embeddings_are_batched_and_validated() -> None:
    batches: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.url.path == "/api/embed" and body["model"] == "bge-m3"
        batches.append(body["input"])
        return httpx.Response(200, json={"embeddings": [[0.1] * 4 for _ in body["input"]]})

    provider = OllamaEmbeddingProvider(
        model="bge-m3", dimension=4, batch_size=2, client=_client(handler)
    )
    vectors = provider.embed(["a", "b", "c"])
    assert len(vectors) == 3
    assert batches == [["a", "b"], ["c"]]


def test_embedding_dimension_mismatch_raises() -> None:
    provider = OllamaEmbeddingProvider(
        dimension=1024,
        client=_client(lambda r: httpx.Response(200, json={"embeddings": [[0.0] * 768]})),
    )
    with pytest.raises(EmbeddingError, match="Dimension 768"):
        provider.embed(["x"])


def test_embedding_http_error_raises() -> None:
    provider = OllamaEmbeddingProvider(
        dimension=4, client=_client(lambda r: httpx.Response(500, text="boom"))
    )
    with pytest.raises(EmbeddingError):
        provider.embed(["x"])


def test_llm_chat_parses_response_and_usage() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["stream"] is False
        assert body["messages"][0] == {"role": "system", "content": "sys"}
        return httpx.Response(
            200,
            json={
                "model": "qwen2.5:7b",
                "message": {"role": "assistant", "content": "Bonjour [S1]."},
                "prompt_eval_count": 42,
                "eval_count": 7,
            },
        )

    llm = OllamaLLMProvider(model="qwen2.5:7b", client=_client(handler))
    resp = llm.chat([ChatMessage("system", "sys"), ChatMessage("user", "q")])
    assert resp.text == "Bonjour [S1]."
    assert (resp.prompt_tokens, resp.completion_tokens) == (42, 7)


def test_llm_unavailable_raises_llm_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(LLMError):
        OllamaLLMProvider(client=_client(handler)).chat([ChatMessage("user", "q")])
