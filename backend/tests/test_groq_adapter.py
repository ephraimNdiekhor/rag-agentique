"""Adaptateur Groq contre un transport HTTP simulé (aucun appel réseau, aucune vraie clé)."""

import json

import httpx
import pytest

from app.adapters.llm.groq import GroqLLMProvider
from app.adapters.llm.ollama import OllamaLLMProvider
from app.core import deps
from app.core.config import settings
from app.ports.llm import ChatMessage, LLMError

FAKE_KEY = "test-key-not-real"
MSGS = [ChatMessage("system", "sys"), ChatMessage("user", "q")]


def _provider(handler, **kw) -> GroqLLMProvider:  # noqa: ANN001
    client = httpx.Client(base_url="https://groq.test", transport=httpx.MockTransport(handler))
    return GroqLLMProvider(api_key=FAKE_KEY, model="llama-3.3-70b-versatile", client=client, **kw)


def test_chat_sends_openai_payload_and_parses_usage() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/chat/completions"
        assert request.headers["authorization"] == f"Bearer {FAKE_KEY}"
        body = json.loads(request.content)
        assert body["model"] == "llama-3.3-70b-versatile"
        assert body["messages"][0] == {"role": "system", "content": "sys"}
        return httpx.Response(
            200,
            json={
                "model": "llama-3.3-70b-versatile",
                "choices": [{"message": {"role": "assistant", "content": "Oui [S1]."}}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 5},
            },
        )

    resp = _provider(handler).chat(MSGS)
    assert resp.text == "Oui [S1]."
    assert (resp.prompt_tokens, resp.completion_tokens) == (50, 5)


def test_rate_limit_maps_to_llm_error() -> None:
    p = _provider(lambda r: httpx.Response(429, headers={"retry-after": "7"}))
    with pytest.raises(LLMError, match="429"):
        p.chat(MSGS)


def test_http_error_never_leaks_key_or_body() -> None:
    p = _provider(lambda r: httpx.Response(401, text=f"invalid key {FAKE_KEY}"))
    with pytest.raises(LLMError) as exc:
        p.chat(MSGS)
    assert FAKE_KEY not in str(exc.value) and "401" in str(exc.value)


def test_network_error_maps_to_llm_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    with pytest.raises(LLMError):
        _provider(handler).chat(MSGS)


def test_missing_key_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "groq_api_key", settings.groq_api_key.__class__(""))
    with pytest.raises(LLMError, match="GROQ_API_KEY"):
        GroqLLMProvider()


def test_provider_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "groq_api_key", settings.groq_api_key.__class__(FAKE_KEY))
    assert isinstance(deps.build_llm("groq"), GroqLLMProvider)
    assert isinstance(deps.build_llm("ollama"), OllamaLLMProvider)
    with pytest.raises(ValueError):
        deps.build_llm("openai")


def test_key_is_not_exposed_in_settings_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "groq_api_key", settings.groq_api_key.__class__(FAKE_KEY))
    assert FAKE_KEY not in repr(settings)
