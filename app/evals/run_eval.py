"""LangSmith Evaluation Runner for the Agentic RAG Pipeline.

Usage (from app/):
    poetry run python -m evals.run_eval
    poetry run python -m evals.run_eval --prefix groq-v1 --sync-dataset
    poetry run python -m evals.run_eval --sync-dataset --include-golden-qa
"""

from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langsmith import Client, evaluate

from evals.evaluators import ALL_EVALUATORS
from src.agent.main import build_agent_graph
from src.agent.utils.golden_qa import parse_golden_qa_file

DEFAULT_DATASET_NAME = "agentic-rag-golden-eval"
DEFAULT_DATASET_PATH = Path(__file__).resolve().parent / "dataset.json"

_eval_graph = None


def _get_eval_graph():
    global _eval_graph
    if _eval_graph is None:
        _eval_graph = build_agent_graph(checkpointer=MemorySaver())
    return _eval_graph


def load_eval_examples(
    dataset_path: Path = DEFAULT_DATASET_PATH,
    include_golden_qa: bool = False,
) -> list[dict[str, Any]]:
    examples: list[dict[str, Any]] = json.loads(dataset_path.read_text(encoding="utf-8"))
    if include_golden_qa:
        for entry in parse_golden_qa_file():
            examples.append({
                "inputs": {"question": entry["question"]},
                "outputs": {"expected_answer": entry["answer"]},
            })
    return examples


def sync_langsmith_dataset(
    client: Client,
    dataset_name: str,
    examples: list[dict[str, Any]],
) -> None:
    if client.has_dataset(dataset_name=dataset_name):
        dataset = client.read_dataset(dataset_name=dataset_name)
        existing = list(client.list_examples(dataset_id=dataset.id))
        if existing:
            client.delete_examples([ex.id for ex in existing])
    else:
        dataset = client.create_dataset(
            dataset_name=dataset_name,
            description="Golden evaluation dataset for Agentic RAG retrieval and generation metrics.",
        )

    client.create_examples(
        inputs=[ex["inputs"] for ex in examples],
        outputs=[ex["outputs"] for ex in examples],
        dataset_id=dataset.id,
    )


def run_rag_target(inputs: dict[str, Any]) -> dict[str, Any]:
    """Execute one isolated LangGraph turn and return answer + retrieved contexts."""
    question = str(inputs.get("question", ""))
    graph = _get_eval_graph()
    config = {"configurable": {"thread_id": f"eval-{uuid.uuid4()}"}}
    initial_state = {
        "messages": [HumanMessage(content=question)],
        "max_try": 3,
        "try_no": 0,
        "final_answer": "",
        "validation_result": None,
        "sub_questions": [],
    }
    result = graph.invoke(initial_state, config=config)  # type: ignore[arg-type]

    need_retrieval = bool(result.get("need_retrieval", True))
    answer = result.get("final_answer")
    if not answer:
        msgs = result.get("messages", [])
        answer = msgs[-1].content if msgs else ""

    reranked = result.get("reranked_results") or []
    retrieved = result.get("retrieved_results") or []
    source_list = reranked if reranked else retrieved
    contexts = [
        getattr(doc, "page_content", str(doc))
        for item in source_list
        for doc in (item.get("documents", []) if isinstance(item, dict) else getattr(item, "documents", []))
    ]

    val_result = result.get("validation_result") or {}
    confidence = val_result.get("confidence_score") if isinstance(val_result, dict) else getattr(val_result, "confidence_score", None)

    return {
        "answer": str(answer),
        "contexts": contexts,
        "need_retrieval": need_retrieval,
        "confidence_score": confidence,
    }


def main() -> None:
    load_dotenv(".env")
    parser = argparse.ArgumentParser(description="Run LangSmith RAG evaluation suite")
    parser.add_argument("--dataset", default=DEFAULT_DATASET_NAME)
    parser.add_argument("--prefix", default="agentic-rag-eval")
    parser.add_argument("--sync-dataset", action="store_true")
    parser.add_argument("--include-golden-qa", action="store_true")
    parser.add_argument("--max-concurrency", type=int, default=2)
    args = parser.parse_args()

    client = Client()
    if args.sync_dataset or not client.has_dataset(dataset_name=args.dataset):
        examples = load_eval_examples(include_golden_qa=args.include_golden_qa)
        sync_langsmith_dataset(client, args.dataset, examples)
        print(f"Synced {len(examples)} examples to LangSmith dataset '{args.dataset}'.")

    results = evaluate(
        run_rag_target,
        data=args.dataset,
        evaluators=ALL_EVALUATORS,
        experiment_prefix=args.prefix,
        max_concurrency=args.max_concurrency,
        client=client,
    )
    print(f"Completed LangSmith experiment: {results.experiment_name}")


if __name__ == "__main__":
    main()

