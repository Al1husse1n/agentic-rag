"""Unit tests for LangSmith RAG evaluation dataset, target wrapper, and evaluators."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from langchain_core.documents import Document
from langchain_core.messages import AIMessage

from evals.evaluators import (
    JudgeScore,
    answer_relevance,
    context_precision,
    context_recall,
    faithfulness,
)
from evals.run_eval import DEFAULT_DATASET_PATH, load_eval_examples, run_rag_target


def test_dataset_json_is_valid():
    examples = load_eval_examples(DEFAULT_DATASET_PATH)
    assert len(examples) >= 5
    for ex in examples:
        assert "question" in ex["inputs"]
        assert "expected_answer" in ex["outputs"]
        assert isinstance(ex["inputs"]["question"], str) and ex["inputs"]["question"]


def test_run_rag_target_extracts_answer_and_contexts():
    mock_graph = MagicMock()
    mock_graph.invoke.return_value = {
        "final_answer": "Two weeks from semester start.",
        "need_retrieval": True,
        "reranked_results": [
            {
                "question": "Add/drop deadline",
                "documents": [Document(page_content="Add/drop is two weeks.", metadata={})],
            }
        ],
        "validation_result": {"confidence_score": 0.92},
        "messages": [AIMessage(content="Two weeks from semester start.")],
    }

    with patch("evals.run_eval._get_eval_graph", return_value=mock_graph):
        out = run_rag_target({"question": "What is the add/drop deadline?"})

    assert out["answer"] == "Two weeks from semester start."
    assert out["contexts"] == ["Add/drop is two weeks."]
    assert out["need_retrieval"] is True
    assert out["confidence_score"] == 0.92


def test_evaluators_short_circuit_non_retrieval_and_score_with_judge():
    non_ret = {"answer": "Hello!", "contexts": [], "need_retrieval": False}
    assert context_recall({"question": "Hi"}, non_ret, {"expected_answer": "Hi"})["score"] == 1.0
    assert context_precision({"question": "Hi"}, non_ret, {"expected_answer": "Hi"})["score"] == 1.0
    assert faithfulness({"question": "Hi"}, non_ret)["score"] == 1.0

    mock_judge = MagicMock()
    mock_judge.invoke.return_value = JudgeScore(score=0.95, reason="Well grounded.")
    with patch("evals.evaluators._get_judge_llm", return_value=mock_judge):
        f_res = faithfulness(
            {"question": "Fee?"},
            {"answer": "Fee is $150.", "contexts": ["The fee is $150."], "need_retrieval": True},
        )
        r_res = answer_relevance(
            {"question": "Fee?"},
            {"answer": "Fee is $150."},
        )
        c_res = context_recall(
            {"question": "Fee?"},
            {"contexts": ["The fee is $150."], "need_retrieval": True},
            {"expected_answer": "The fee is $150."},
        )

    assert f_res["key"] == "faithfulness" and f_res["score"] == 0.95
    assert r_res["key"] == "answer_relevance" and r_res["score"] == 0.95
    assert c_res["key"] == "context_recall" and c_res["score"] == 0.95

