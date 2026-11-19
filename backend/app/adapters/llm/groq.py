"""LLM hébergé via Groq (API compatible OpenAI `/chat/completions`).

Seul le LLM passe par Groq : Groq ne fournit pas d'embeddings, bge-m3 reste servi
par Ollama (ou tout autre EmbeddingProvider).
"""

import httpx

from app.core.config import settings
from app.ports.llm import ChatMessage, LLMError, LLMProvider, LLMResponse


class GroqLLMProvider(LLMProvider):
    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        key = api_key or settings.groq_api_key.get_secret_value()
        if not key:
            raise LLMError("GROQ_API_KEY manquante (LLM_PROVIDER=groq)")
        self._model = model or settings.groq_model
        self._client = client or httpx.Client(
            base_url=base_url or settings.groq_base_url, timeout=settings.llm_timeout_s
        )
        self._headers = {"Authorization": f"Bearer {key}"}

    def chat(self, messages: list[ChatMessage], *, temperature: float | None = None) -> LLMResponse:
        body = {
            "model": self._model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": settings.llm_temperature if temperature is None else temperature,
            "max_tokens": settings.llm_max_tokens,
        }
        try:
            resp = self._client.post("/chat/completions", json=body, headers=self._headers)
        except httpx.HTTPError as exc:
            raise LLMError(f"Groq injoignable ({self._model}): {type(exc).__name__}") from exc
        if resp.status_code == 429:
            retry = resp.headers.get("retry-after", "?")
            raise LLMError(f"Quota Groq atteint (429), réessayer dans {retry}s")
        if resp.status_code >= 400:
            # Jamais le corps complet ni la clé dans le message d'erreur.
            raise LLMError(f"Erreur Groq HTTP {resp.status_code} ({self._model})")
        try:
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError) as exc:
            raise LLMError(f"Réponse Groq invalide ({self._model})") from exc
        usage = data.get("usage") or {}
        return LLMResponse(
            text=text or "",
            model=data.get("model", self._model),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
        )
