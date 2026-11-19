"""Évaluation baseline P2/P3 sur un jeu de questions JSONL (corpus déjà ingéré).

Usage :  python -m scripts.eval_baseline eval/questions.example.jsonl [--top-k 5] [--no-llm]

Chaque ligne : {"question": "...", "expected": [{"filename": "rh.pdf", "pages": [3]}]}
`expected` vide => question hors corpus (abstention attendue).

Mesures : Recall@K, MRR (retrieval) ; taux de réponse / abstention correcte,
Citation Accuracy, latence, tokens (RAG simple). Faithfulness (LLM-juge) : P6.
"""

import argparse
import json
import statistics
import sys
from pathlib import Path

from app.agent.graph import AgenticRag
from app.core.db import SessionLocal
from app.core.deps import get_embedder, get_llm, get_vector_store
from app.evaluation.metrics import (
    Expected,
    Passage,
    citation_accuracy,
    mean,
    recall_at_k,
    reciprocal_rank,
)
from app.services.rag import RagAnswer, SimpleRag
from app.services.retrieval import Retriever


def load(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("questions", type=Path)
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--no-llm", action="store_true", help="retrieval seulement")
    parser.add_argument(
        "--mode", choices=["simple", "agentic"], default="simple", help="RAG simple ou agent (P4)"
    )
    args = parser.parse_args()

    db = SessionLocal()
    retriever = Retriever(db, get_embedder(), get_vector_store())
    rag = None
    if not args.no_llm:
        if args.mode == "agentic":
            agent = AgenticRag(retriever, get_llm())

            def rag_answer(question: str, top_k: int) -> RagAnswer:
                return agent.run(question, top_k=top_k).answer
        else:
            simple = SimpleRag(retriever, get_llm())

            def rag_answer(question: str, top_k: int) -> RagAnswer:
                return simple.answer(question, top_k=top_k)

        rag = rag_answer

    recalls, rrs, cit_acc, latencies, tokens = [], [], [], [], []
    tool_calls: list[int] = []
    answered_ok = abstained_ok = n_in = n_out = 0
    for row in load(args.questions):
        expected = [Expected(e["filename"], frozenset(e.get("pages", []))) for e in row["expected"]]
        in_corpus = bool(expected)
        n_in += in_corpus
        n_out += not in_corpus

        if in_corpus:
            ranked = [
                Passage(p.filename, p.page_start, p.page_end)
                for p in retriever.retrieve(row["question"], top_k=args.top_k)
            ]
            recalls.append(recall_at_k(ranked, expected, args.top_k))
            rrs.append(reciprocal_rank(ranked, expected))

        if rag is None:
            continue
        ans = rag(row["question"], args.top_k)
        latencies.append(ans.latency_ms)
        tool_calls.append(ans.diagnostics.get("tool_calls", 1))
        tokens.append((ans.prompt_tokens or 0) + (ans.completion_tokens or 0))
        if in_corpus and not ans.abstained:
            answered_ok += 1
            acc = citation_accuracy(
                [Passage(c.filename, c.page_start, c.page_end) for c in ans.citations], expected
            )
            if acc is not None:
                cit_acc.append(acc)
        if not in_corpus and ans.abstained:
            abstained_ok += 1
        print(f"- {row['question'][:70]!r} -> abstained={ans.abstained} cites={len(ans.citations)}")

    report = {
        "questions_in_corpus": n_in,
        "questions_out_of_corpus": n_out,
        f"recall@{args.top_k}": round(mean(recalls), 3),
        "mrr": round(mean(rrs), 3),
    }
    if rag is not None:
        report |= {
            "mode": args.mode,
            "searches_per_question_mean": round(mean(tool_calls), 2) if tool_calls else None,
            "answer_rate_in_corpus": round(answered_ok / n_in, 3) if n_in else None,
            "correct_abstention_rate": round(abstained_ok / n_out, 3) if n_out else None,
            "citation_accuracy": round(mean(cit_acc), 3) if cit_acc else None,
            "latency_ms_p50": statistics.median(latencies) if latencies else None,
            "tokens_mean": round(mean(tokens), 1) if tokens else None,
        }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
