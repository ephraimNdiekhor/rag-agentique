"""Agent RAG (P4) orchestré par LangGraph.

    analyze -> plan -> retrieve -> evaluate --(manque + budget)--> retrieve
                                            \\--(suffisant | limite)--> generate -> END

- analyze  (LLM)   : question simple ou complexe, sous-requêtes candidates ;
- plan     (code)  : normalise, dédoublonne, plafonne les requêtes à exécuter ;
- retrieve (outil) : recherche à périmètre figé, fusion des passages par chunk ;
- evaluate (LLM)   : le contexte couvre-t-il la question ? sinon requêtes complémentaires ;
- generate (LLM)   : réponse sourcée partagée avec le RAG simple (citations + abstention).

Garde-fous (`Budget`) : tours, sous-requêtes, appels LLM/outil, tokens et durée bornés ;
un appel LLM reste toujours réservé à la génération. Le LLM ne fournit que du texte de
requête : il ne peut ni modifier le périmètre d'accès ni appeler un autre outil.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agent.limits import AgentLimits, Budget
from app.agent.prompts import (
    ANALYZER_SYSTEM,
    EVALUATOR_SYSTEM,
    analyzer_user_prompt,
    evaluator_user_prompt,
    parse_analysis,
    parse_evaluation,
)
from app.agent.tools import RetrieverTool, ToolCall, sanitize_query
from app.core.config import settings
from app.domain.retrieval import RetrievedChunk, SearchFilter
from app.ports.llm import ChatMessage, LLMError, LLMProvider
from app.services.rag import RagAnswer, abstention, generate_grounded_answer
from app.services.retrieval import Retriever

logger = logging.getLogger(__name__)


class AgentState(TypedDict, total=False):
    question: str
    complex: bool
    candidates: list[str]
    pending: list[str]
    executed: list[str]
    passages: dict[str, RetrievedChunk]
    iteration: int
    stop_reason: str | None
    result: Any


@dataclass
class AgentTrace:
    """Journal d'exécution : décisions, appels d'outil, consommation."""

    steps: list[dict] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    stop_reason: str | None = None
    iterations: int = 0
    llm_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    status: str = "RUNNING"
    error_code: str | None = None

    def log(self, node: str, **data: Any) -> None:
        self.steps.append({"node": node, **data})


@dataclass(frozen=True)
class AgentResult:
    answer: RagAnswer
    trace: AgentTrace


class AgentRunError(RuntimeError):
    """Échec pendant l'exécution : la trace partielle reste disponible pour le journal."""

    def __init__(self, cause: Exception, trace: AgentTrace) -> None:
        super().__init__(str(cause))
        self.cause = cause
        self.trace = trace


class AgenticRag:
    def __init__(
        self,
        retriever: Retriever,
        llm: LLMProvider,
        *,
        limits: AgentLimits | None = None,
        min_score: float | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.retriever = retriever
        self.llm = llm
        self.limits = limits or AgentLimits.from_settings()
        self.min_score = settings.rag_min_score if min_score is None else min_score
        self._clock = clock

    def run(
        self, question: str, *, filters: SearchFilter | None = None, top_k: int | None = None
    ) -> AgentResult:
        budget = Budget(self.limits, self._clock) if self._clock else Budget(self.limits)
        trace = AgentTrace()
        k = min(top_k or settings.retrieval_top_k, settings.retrieval_max_top_k)
        graph = self._build(budget, trace, RetrieverTool(self.retriever, filters, k))
        initial: AgentState = {
            "question": question,
            "executed": [],
            "passages": {},
            "iteration": 0,
            "stop_reason": None,
        }
        try:
            final = graph.invoke(
                initial, config={"recursion_limit": 6 + 2 * self.limits.max_iterations}
            )
        except Exception as exc:
            _close(trace, budget, status="FAILED", error=exc)
            raise AgentRunError(exc, trace) from exc
        _close(trace, budget, status="COMPLETED")
        return AgentResult(answer=final["result"], trace=trace)

    def _build(self, budget: Budget, trace: AgentTrace, tool: RetrieverTool):  # noqa: ANN202
        limits = self.limits

        def ask(system: str, user: str, node: str) -> str | None:
            """Appel LLM de décision ; en cas d'erreur, None (repli déterministe)."""
            try:
                response = self.llm.chat(
                    [ChatMessage("system", system), ChatMessage("user", user)], temperature=0.0
                )
            except LLMError as exc:
                budget.record_llm(None)
                trace.log(node, llm_error=type(exc).__name__)
                return None
            budget.record_llm(response)
            return response.text

        def analyze(state: AgentState) -> AgentState:
            blocked = budget.blocking_reason()
            text = None
            if not blocked:
                text = ask(ANALYZER_SYSTEM, analyzer_user_prompt(state["question"]), "analyze")
            analysis = parse_analysis(text or "", limits.max_subqueries)
            trace.log(
                "analyze",
                complex=analysis.complex,
                subqueries=analysis.subqueries,
                fallback=analysis.fallback,
                skipped=blocked,
            )
            return {"complex": analysis.complex, "candidates": analysis.subqueries}

        def plan(state: AgentState) -> AgentState:
            question = sanitize_query(state["question"]) or state["question"][:300]
            queries = [question]
            if state.get("complex"):
                queries += state.get("candidates", [])
            pending = _dedupe(queries, set())[: limits.max_subqueries]
            trace.log("plan", queries=pending)
            return {"pending": pending}

        def retrieve(state: AgentState) -> AgentState:
            iteration = state["iteration"] + 1
            passages = dict(state["passages"])
            executed = list(state["executed"])
            stop = None
            for query in state.get("pending", []):
                if not budget.can_call_tool():
                    stop = "TIMEOUT" if budget.expired() else "TOOL_CALL_BUDGET"
                    break
                found, call = tool(query, iteration=iteration)
                budget.record_tool()
                trace.tool_calls.append(call)
                executed.append(query)
                for p in found:
                    key = str(p.chunk_id)
                    if key not in passages or p.score > passages[key].score:
                        passages[key] = p
            trace.iterations = iteration
            trace.log("retrieve", iteration=iteration, total_passages=len(passages), stop=stop)
            return {
                "iteration": iteration,
                "passages": passages,
                "executed": executed,
                "pending": [],
                "stop_reason": stop,
            }

        def evaluate(state: AgentState) -> AgentState:
            if state.get("stop_reason"):
                return {}
            if state["iteration"] >= limits.max_iterations:
                return {"stop_reason": "MAX_ITERATIONS"}
            blocked = budget.blocking_reason()
            if blocked:
                return {"stop_reason": blocked}
            ranked = _ranked(state["passages"], limits.max_context_passages)
            text = ask(
                EVALUATOR_SYSTEM,
                evaluator_user_prompt(state["question"], ranked, state["executed"]),
                "evaluate",
            )
            ev = parse_evaluation(text or "", limits.max_subqueries)
            new = _dedupe(ev.queries, {q.casefold() for q in state["executed"]})
            trace.log(
                "evaluate",
                iteration=state["iteration"],
                sufficient=ev.sufficient,
                missing=ev.missing,
                new_queries=new,
                fallback=ev.fallback,
            )
            if ev.sufficient:
                return {"stop_reason": "SUFFICIENT"}
            if not new:
                return {"stop_reason": "NO_NEW_QUERY"}
            return {"pending": new[: limits.max_subqueries]}

        def generate(state: AgentState) -> AgentState:
            passages = _ranked(state["passages"], limits.max_context_passages)
            if budget.blocking_reason(for_generation=True):
                result = abstention("BUDGET_EXHAUSTED")
            else:
                result = generate_grounded_answer(
                    self.llm, state["question"], passages, min_score=self.min_score
                )
                if result.response is not None:
                    budget.record_llm(result.response)
            trace.stop_reason = state.get("stop_reason") or "SUFFICIENT"
            trace.log(
                "generate",
                passages=len(passages),
                abstained=result.abstained,
                reason=result.abstention_reason,
                citations=len(result.citations),
            )
            resp = result.response
            answer = RagAnswer(
                text=result.text,
                abstained=result.abstained,
                abstention_reason=result.abstention_reason,
                citations=result.citations,
                passages=passages,
                model=resp.model if resp else None,
                prompt_tokens=budget.prompt_tokens,
                completion_tokens=budget.completion_tokens,
                latency_ms=budget.elapsed_ms(),
                diagnostics={
                    "iterations": state["iteration"],
                    "tool_calls": budget.tool_calls,
                    "llm_calls": budget.llm_calls,
                    "stop_reason": trace.stop_reason,
                }
                | result.diagnostics,
            )
            return {"result": answer}

        def route(state: AgentState) -> str:
            if state.get("pending") and not state.get("stop_reason"):
                return "retrieve"
            return "generate"

        g = StateGraph(AgentState)
        g.add_node("analyze", analyze)
        g.add_node("plan", plan)
        g.add_node("retrieve", retrieve)
        g.add_node("evaluate", evaluate)
        g.add_node("generate", generate)
        g.add_edge(START, "analyze")
        g.add_edge("analyze", "plan")
        g.add_edge("plan", "retrieve")
        g.add_edge("retrieve", "evaluate")
        g.add_conditional_edges("evaluate", route, {"retrieve": "retrieve", "generate": "generate"})
        g.add_edge("generate", END)
        return g.compile()


def _close(
    trace: AgentTrace, budget: Budget, *, status: str, error: Exception | None = None
) -> None:
    trace.status = status
    trace.llm_calls = budget.llm_calls
    trace.prompt_tokens = budget.prompt_tokens
    trace.completion_tokens = budget.completion_tokens
    trace.latency_ms = budget.elapsed_ms()
    if error is not None:
        trace.error_code = str(getattr(error, "code", None) or type(error).__name__.upper())[:64]
        trace.stop_reason = trace.stop_reason or "ERROR"


def _dedupe(queries: list[str], seen: set[str]) -> list[str]:
    out: list[str] = []
    for q in queries:
        key = q.casefold()
        if key not in seen:
            seen.add(key)
            out.append(q)
    return out


def _ranked(passages: dict[str, RetrievedChunk], limit: int) -> list[RetrievedChunk]:
    return sorted(passages.values(), key=lambda p: p.score, reverse=True)[:limit]
