"""LLM open source via l'API Ollama `/api/chat` (non streamé)."""

import httpx

from app.core.config import settings
from app.ports.llm import ChatMessage, LLMError, LLMProvider, LLMResponse


class OllamaLLMProvider(LLMProvider):
    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self._model = model or settings.llm_model
        self._client = client or httpx.Client(
            base_url=base_url or settings.ollama_url, timeout=settings.llm_timeout_s
        )

    def chat(self, messages: list[ChatMessage], *, temperature: float | None = None) -> LLMResponse:
        body = {
            "model": self._model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": False,
            "options": {
                "temperature": settings.llm_temperature if temperature is None else temperature,
                "num_ctx": settings.llm_num_ctx,
            },
        }
        try:
            resp = self._client.post("/api/chat", json=body)
            resp.raise_for_status()
            data = resp.json()
            text = data["message"]["content"]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise LLMError(f"Échec LLM Ollama ({self._model}): {exc}") from exc
        return LLMResponse(
            text=text,
            model=data.get("model", self._model),
            prompt_tokens=data.get("prompt_eval_count"),
            completion_tokens=data.get("eval_count"),
        )
