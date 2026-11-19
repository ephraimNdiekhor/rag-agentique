from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal

Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    content: str


@dataclass(frozen=True)
class LLMResponse:
    text: str
    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class LLMError(RuntimeError):
    """Fournisseur LLM indisponible, timeout ou réponse invalide."""


class LLMProvider(ABC):
    @abstractmethod
    def chat(
        self, messages: list[ChatMessage], *, temperature: float | None = None
    ) -> LLMResponse: ...
