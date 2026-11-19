"""Doubles de test : embedder déterministe (hachage lexical) et LLM scripté."""

import hashlib
import math
import re
import unicodedata
from collections.abc import Callable

from app.ports.embeddings import EmbeddingProvider
from app.ports.llm import ChatMessage, LLMError, LLMProvider, LLMResponse

TEST_DIM = 128
_WORD = re.compile(r"\w{3,}")


def _tokens(text: str) -> list[str]:
    flat = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return _WORD.findall(flat)


class HashEmbedder(EmbeddingProvider):
    """Sac de mots haché puis normalisé : cosinus ~ recouvrement lexical."""

    def __init__(self, dim: int = TEST_DIM) -> None:
        self._dim = dim
        self.calls = 0

    @property
    def dimension(self) -> int:
        return self._dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        return [self._vector(t) for t in texts]

    def _vector(self, text: str) -> list[float]:
        v = [0.0] * self._dim
        for tok in _tokens(text):
            v[int(hashlib.md5(tok.encode()).hexdigest(), 16) % self._dim] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        if norm == 1.0 and not any(v):
            v[0] = 1.0  # texte vide : vecteur non nul
            return v
        return [x / norm for x in v]


Responder = Callable[[list[ChatMessage]], str]


class ScriptedLLM(LLMProvider):
    """Renvoie `reply` (str ou fonction des messages) et mémorise les appels."""

    def __init__(self, reply: str | Responder = "", *, fail: bool = False) -> None:
        self.reply = reply
        self.fail = fail
        self.calls: list[list[ChatMessage]] = []

    def chat(self, messages: list[ChatMessage], *, temperature: float | None = None) -> LLMResponse:
        self.calls.append(messages)
        if self.fail:
            raise LLMError("LLM indisponible (test)")
        text = self.reply(messages) if callable(self.reply) else self.reply
        return LLMResponse(text=text, model="fake-llm", prompt_tokens=100, completion_tokens=20)
