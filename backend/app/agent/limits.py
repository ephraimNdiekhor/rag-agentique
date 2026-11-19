"""Garde-fous de l'agent : chaque ressource est plafonnée, aucune boucle n'est libre."""

import time
from collections.abc import Callable
from dataclasses import dataclass

from app.core.config import settings
from app.ports.llm import LLMResponse


@dataclass(frozen=True)
class AgentLimits:
    max_iterations: int = 3
    max_subqueries: int = 4
    max_llm_calls: int = 6
    max_tool_calls: int = 10
    max_total_tokens: int = 24000
    timeout_s: float = 90.0
    max_context_passages: int = 8

    @classmethod
    def from_settings(cls) -> "AgentLimits":
        return cls(
            max_iterations=settings.agent_max_iterations,
            max_subqueries=settings.agent_max_subqueries,
            max_llm_calls=settings.agent_max_llm_calls,
            max_tool_calls=settings.agent_max_tool_calls,
            max_total_tokens=settings.agent_max_total_tokens,
            timeout_s=settings.agent_timeout_s,
            max_context_passages=settings.agent_max_context_passages,
        )


class Budget:
    """Compteurs d'une exécution. Un appel LLM est toujours réservé à la génération finale."""

    GENERATION_RESERVE = 1

    def __init__(self, limits: AgentLimits, clock: Callable[[], float] = time.monotonic) -> None:
        self.limits = limits
        self._clock = clock
        self._started = clock()
        self.llm_calls = 0
        self.tool_calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def elapsed_ms(self) -> int:
        return int((self._clock() - self._started) * 1000)

    def expired(self) -> bool:
        return self._clock() - self._started >= self.limits.timeout_s

    def blocking_reason(self, *, for_generation: bool = False) -> str | None:
        """Raison d'arrêt si un nouvel appel LLM est interdit, sinon None."""
        reserve = 0 if for_generation else self.GENERATION_RESERVE
        if self.llm_calls + reserve >= self.limits.max_llm_calls:
            return "LLM_CALL_BUDGET"
        if not for_generation and self.total_tokens >= self.limits.max_total_tokens:
            return "TOKEN_BUDGET"
        if not for_generation and self.expired():
            return "TIMEOUT"
        return None

    def can_call_tool(self) -> bool:
        return self.tool_calls < self.limits.max_tool_calls and not self.expired()

    def record_llm(self, response: LLMResponse | None) -> None:
        self.llm_calls += 1
        if response is not None:
            self.prompt_tokens += response.prompt_tokens or 0
            self.completion_tokens += response.completion_tokens or 0

    def record_tool(self) -> None:
        self.tool_calls += 1
