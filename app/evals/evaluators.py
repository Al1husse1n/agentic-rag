from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, Field


class JudgeScore(BaseModel):
    score: float = Field(ge=0.0, le=1.0, description="Normalized score from 0.0 to 1.0")
    reason: str = Field(description="Concise justification for the score")


def _get_judge_llm():
    return ChatGoogleGenerativeAI(
        model="gemini-2.5-flash",
        temperature=0.0,
    ).with_structured_output(JudgeScore)


def _score_with_judge(system_prompt: str, user_prompt: str, key: str) -> dict[str, Any]:
    try:
        judge = _get_judge_llm()
        res = judge.invoke([
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt),
        ])
        assert isinstance(res, JudgeScore)
        clamped = max(0.0, min(1.0, float(res.score)))
        return {"key": key, "score": clamped, "comment": res.reason}
    except Exception as exc:
        return {"key": key, "score": 0.0, "comment": f"Judge failed: {exc}"}


def _format_contexts(contexts: list[str] | None) -> str:
    if not contexts:
        return "(No retrieved context chunks)"
    return "\n\n---\n\n".join(f"[Chunk {i}]\n{c}" for i, c in enumerate(contexts, start=1))


def context_recall(
    inputs: dict[str, Any],
    outputs: dict[str, Any],
    reference_outputs: dict[str, Any],
) -> dict[str, Any]:
    """Measure whether retrieved contexts contain the facts needed for expected_answer."""
    if outputs.get("need_retrieval") is False:
        return {"key": "context_recall", "score": 1.0, "comment": "Direct non-retrieval turn."}

    contexts = _format_contexts(outputs.get("contexts"))
    expected = reference_outputs.get("expected_answer", "")
    question = inputs.get("question", "")
    return _score_with_judge(
        system_prompt=(
            "You evaluate RAG Context Recall (0.0 to 1.0). "
            "Score 1.0 if the retrieved chunks contain all facts needed to support the expected answer, "
            "or if the question is out-of-scope and no matching chunks exist. "
            "Score 0.0 if key facts from the expected answer are missing from the chunks."
        ),
        user_prompt=f"Question: {question}\n\nExpected Answer: {expected}\n\nRetrieved Chunks:\n{contexts}",
        key="context_recall",
    )


def context_precision(
    inputs: dict[str, Any],
    outputs: dict[str, Any],
    reference_outputs: dict[str, Any],
) -> dict[str, Any]:
    """Measure signal-to-noise ratio of retrieved contexts for the question."""
    if outputs.get("need_retrieval") is False:
        return {"key": "context_precision", "score": 1.0, "comment": "Direct non-retrieval turn."}

    contexts = _format_contexts(outputs.get("contexts"))
    question = inputs.get("question", "")
    expected = reference_outputs.get("expected_answer", "")
    return _score_with_judge(
        system_prompt=(
            "You evaluate RAG Context Precision (0.0 to 1.0). "
            "Score 1.0 when retrieved chunks are directly relevant and well-focused on the question; "
            "penalize irrelevant filler chunks."
        ),
        user_prompt=f"Question: {question}\n\nExpected Answer: {expected}\n\nRetrieved Chunks:\n{contexts}",
        key="context_precision",
    )


def faithfulness(
    inputs: dict[str, Any],
    outputs: dict[str, Any],
) -> dict[str, Any]:
    """Measure whether the generated answer is strictly grounded in retrieved contexts."""
    answer = outputs.get("answer", "")
    if outputs.get("need_retrieval") is False:
        return {"key": "faithfulness", "score": 1.0, "comment": "Direct non-retrieval turn."}

    contexts = _format_contexts(outputs.get("contexts"))
    question = inputs.get("question", "")
    return _score_with_judge(
        system_prompt=(
            "You evaluate RAG Faithfulness / Hallucination (0.0 to 1.0). "
            "Score 1.0 if every factual claim in the answer is strictly supported by the retrieved chunks, "
            "or if the answer honestly states the documents do not contain the information. "
            "Score 0.0 if the answer invents facts not present in the chunks."
        ),
        user_prompt=f"Question: {question}\n\nRetrieved Chunks:\n{contexts}\n\nAI Answer:\n{answer}",
        key="faithfulness",
    )


def answer_relevance(
    inputs: dict[str, Any],
    outputs: dict[str, Any],
) -> dict[str, Any]:
    """Measure whether the generated answer directly and clearly addresses the user question."""
    question = inputs.get("question", "")
    answer = outputs.get("answer", "")
    return _score_with_judge(
        system_prompt=(
            "You evaluate RAG Answer Relevance (0.0 to 1.0). "
            "Score 1.0 if the answer directly and clearly addresses the user's question "
            "(including clearly stating when requested info is not in the documents). "
            "Score 0.0 if it is off-topic or fails to address the question."
        ),
        user_prompt=f"Question: {question}\n\nAI Answer:\n{answer}",
        key="answer_relevance",
    )


ALL_EVALUATORS = [
    context_recall,
    context_precision,
    faithfulness,
    answer_relevance,
]

