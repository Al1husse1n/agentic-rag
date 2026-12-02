"""Tests for Chat and SSE Streaming Endpoint with HITL Quality-Control Audit Logging.

Verifies:
1. `log_audit_background`:
   - Accepts `confidence_score` and `retrieved_sources`.
   - Persists `AuditLog` into database with non-null audit tracking values.
2. `POST /api/v1/chat/stream` (SSE streaming):
   - Returns `text/event-stream` media type.
   - Streams start, status, token, and done SSE events.
   - Triggers `log_audit_background` and emits `audit_escalation` event when confidence is below threshold.
   - Does NOT trigger audit escalation when confidence meets/exceeds threshold.
3. `POST /api/v1/chat/query` (Synchronous):
   - Returns structured `ChatQueryResponse`.
   - Enforces threshold escalation and returns `audit_id`.
"""

from __future__ import annotations

import json
import uuid
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.v1.chat import log_audit_background
from src.models.audit import AuditLog


# ---------------------------------------------------------------------------
# Background Audit Logging Service Unit Tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_log_audit_background_persists_confidence_and_sources(
    test_session: AsyncSession,
):
    """Verify that log_audit_background persists confidence_score and retrieved_sources."""
    audit_id = uuid.uuid4()
    query = "What are the admission requirements for graduate engineering?"
    response = "Applicants require a minimum GPA of 3.2 and GRE scores."
    confidence = 0.52
    sources = [
        {
            "filename": "grad_admissions_guide.pdf",
            "content": "Engineering graduate requirements: minimum GPA 3.2.",
            "sub_question": "What is the minimum GPA?",
            "metadata": {"page": 4},
        }
    ]

    # Invoke log_audit_background directly
    await log_audit_background(
        user_query=query,
        ai_response=response,
        confidence_score=confidence,
        retrieved_sources=sources,
        user_id=None,
        status="pending",
        audit_id=audit_id,
    )

    # Query Neon / DB session to verify record
    stmt = select(AuditLog).where(AuditLog.id == audit_id)
    result = await test_session.execute(stmt)
    record = result.scalars().first()

    assert record is not None
    assert record.user_query == query
    assert record.ai_response == response
    assert record.confidence_score == pytest.approx(0.52, abs=1e-3)
    assert record.retrieved_sources == sources
    assert record.status == "pending"
    assert record.user_id is None


@pytest.mark.asyncio
async def test_log_audit_background_with_authenticated_user(
    instructor_user: dict[str, Any],
    test_session: AsyncSession,
):
    """Verify log_audit_background properly attaches user_id when user is authenticated."""
    audit_id = uuid.uuid4()
    user_id = instructor_user["id"]

    await log_audit_background(
        user_query="Can I take an incomplete grade?",
        ai_response="Incompletes must be resolved within one semester.",
        confidence_score=0.45,
        retrieved_sources=[{"content": "Incomplete policy handbook chunk"}],
        user_id=user_id,
        status="pending",
        audit_id=audit_id,
    )

    stmt = select(AuditLog).where(AuditLog.id == audit_id)
    result = await test_session.execute(stmt)
    record = result.scalars().first()

    assert record is not None
    assert record.user_id == user_id
    assert record.confidence_score == 0.45
    assert len(record.retrieved_sources) == 1


# ---------------------------------------------------------------------------
# SSE Streaming Endpoint Tests (POST /api/v1/chat/stream)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_chat_stream_low_confidence_triggers_audit_and_sse_events(
    client: httpx.AsyncClient,
    instructor_user: dict[str, Any],
    test_session: AsyncSession,
):
    """Verify SSE streaming emits audit escalation and dispatches log_audit_background on low confidence."""
    mock_sources = [
        {"filename": "academic_calendar.pdf", "content": "Classes begin Sept 1."}
    ]
    mock_answer = "Classes start around September according to the calendar."
    mock_confidence = 0.48  # Below default 0.70 threshold

    with patch(
        "src.api.v1.chat.run_agent_workflow",
        new=AsyncMock(return_value=(mock_answer, mock_confidence, mock_sources)),
    ):
        response = await client.post(
            "/api/v1/chat/stream",
            json={
                "query": "When do fall semester classes start?",
                "confidence_threshold": 0.70,
            },
            headers=instructor_user["headers"],
        )

    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]

    # Parse SSE payload
    raw_lines = response.text.split("\n")
    events: list[dict[str, Any]] = []
    for line in raw_lines:
        line_clean = line.strip()
        if line_clean.startswith("data: "):
            events.append(json.loads(line_clean[6:]))

    # Check event types received
    event_types = [e["type"] for e in events]
    assert "start" in event_types
    assert "status" in event_types
    assert "sources" in event_types
    assert "token" in event_types
    assert "audit_escalation" in event_types
    assert "done" in event_types

    # Verify audit escalation payload
    escalation_event = next(e for e in events if e["type"] == "audit_escalation")
    assert escalation_event["audit_id"] is not None
    assert escalation_event["escalated"] is True
    assert "not completely certain" in escalation_event["message"]

    # Verify done event
    done_event = next(e for e in events if e["type"] == "done")
    assert done_event["escalated_to_audit"] is True
    assert done_event["disclaimer"] is not None
    assert "not completely certain" in done_event["disclaimer"]
    assert done_event["audit_id"] == escalation_event["audit_id"]

    # Verify the AuditLog entry was persisted in the database
    audit_uuid = uuid.UUID(escalation_event["audit_id"])
    stmt = select(AuditLog).where(AuditLog.id == audit_uuid)
    res = await test_session.execute(stmt)
    persisted = res.scalars().first()

    assert persisted is not None
    assert persisted.confidence_score == pytest.approx(0.48, abs=1e-3)
    assert persisted.retrieved_sources == mock_sources
    assert persisted.user_id == instructor_user["id"]


@pytest.mark.asyncio
async def test_chat_stream_high_confidence_no_audit(
    client: httpx.AsyncClient,
    test_session: AsyncSession,
):
    """Verify SSE streaming does NOT emit audit escalation when confidence meets threshold."""
    mock_answer = "Tuition is due on August 15."
    mock_confidence = 0.95  # Exceeds 0.70 threshold

    with patch(
        "src.api.v1.chat.run_agent_workflow",
        new=AsyncMock(return_value=(mock_answer, mock_confidence, [])),
    ):
        response = await client.post(
            "/api/v1/chat/stream",
            json={
                "query": "When is tuition due?",
                "confidence_threshold": 0.70,
            },
        )

    assert response.status_code == 200

    raw_lines = response.text.split("\n")
    events = [
        json.loads(line.strip()[6:])
        for line in raw_lines
        if line.strip().startswith("data: ")
    ]

    event_types = [e["type"] for e in events]
    assert "audit_escalation" not in event_types

    done_event = next(e for e in events if e["type"] == "done")
    assert done_event["escalated_to_audit"] is False
    assert done_event["audit_id"] is None
    assert done_event.get("disclaimer") is None


# ---------------------------------------------------------------------------
# Synchronous Chat Query Endpoint Tests (POST /api/v1/chat/query)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_chat_query_synchronous_audit_escalation(
    client: httpx.AsyncClient,
    test_session: AsyncSession,
):
    """Verify POST /api/v1/chat/query escalates and logs when confidence is below threshold."""
    mock_sources = [{"filename": "fee_waiver.pdf", "content": "Waivers subject to approval."}]
    mock_answer = "Fee waiver criteria require committee approval."
    mock_confidence = 0.55

    with patch(
        "src.api.v1.chat.run_agent_workflow",
        new=AsyncMock(return_value=(mock_answer, mock_confidence, mock_sources)),
    ):
        response = await client.post(
            "/api/v1/chat/query",
            json={
                "query": "How do fee waivers work?",
                "confidence_threshold": 0.75,
            },
        )

    assert response.status_code == 200
    data = response.json()
    assert data["escalated_to_audit"] is True
    assert data["confidence_score"] == 0.55
    assert data["audit_id"] is not None
    assert data["disclaimer"] is not None
    assert "not completely certain" in data["disclaimer"]
    assert len(data["sources"]) == 1
    assert data["sources"][0]["filename"] == "fee_waiver.pdf"

    # Confirm record in database
    audit_uuid = uuid.UUID(data["audit_id"])
    stmt = select(AuditLog).where(AuditLog.id == audit_uuid)
    res = await test_session.execute(stmt)
    persisted = res.scalars().first()
    assert persisted is not None
    assert persisted.confidence_score == pytest.approx(0.55, abs=1e-3)
    assert persisted.retrieved_sources == mock_sources


@pytest.mark.asyncio
async def test_multi_turn_checkpointer_does_not_repeat_stale_answer_or_sources():
    """Verify non-retrieval follow-ups on the same thread_id do not repeat Turn 1 final_answer/sources."""
    from unittest.mock import MagicMock

    from langchain_core.documents import Document
    from langgraph.checkpoint.memory import MemorySaver
    from src.agent.main import build_agent_graph
    from src.agent.schemas import (
        DecomposerResponse,
        InitialResponse,
        SynthesizerResponse,
        ValidatorResponse,
    )
    from src.api.v1.chat import run_agent_workflow

    turn1_initial = InitialResponse(need_retrieval=True, need_clarification=False, response=None)
    turn1_decompose = DecomposerResponse(sub_questions=["How do I apply for scholarships?"])
    turn1_synth = SynthesizerResponse(final_answer="The provided documents do not mention scholarships.")
    turn1_val = ValidatorResponse(
        is_valid=True,
        confidence_score=0.45,
        failure_type="none",
        reason="Insufficient evidence.",
    )
    turn2_initial = InitialResponse(
        need_retrieval=False,
        need_clarification=False,
        response="You're very welcome! Feel free to ask anything else.",
    )

    schema_responses = {
        InitialResponse: [turn1_initial, turn2_initial],
        DecomposerResponse: [turn1_decompose],
        SynthesizerResponse: [turn1_synth],
        ValidatorResponse: [turn1_val],
    }

    def fake_with_structured_output(schema):
        runner = MagicMock()
        runner.invoke.side_effect = lambda *_args, **_kwargs: schema_responses[schema].pop(0)
        return runner

    mock_llm = MagicMock()
    mock_llm.with_structured_output.side_effect = fake_with_structured_output
    mock_docs = [Document(page_content="General handbook text.", metadata={"filename": "handbook.pdf"})]
    mock_retriever = MagicMock()
    mock_retriever.invoke.return_value = mock_docs

    graph = build_agent_graph(checkpointer=MemorySaver())
    thread_id = "anon:conv:multi-turn-test"

    with (
        patch("src.agent.utils.golden_qa.acheck_golden_cache", new=AsyncMock(return_value=None)),
        patch("src.agent.main.llm", mock_llm),
        patch("src.agent.main.retriever", mock_retriever),
        patch("src.agent.main.reranker_function", return_value=mock_docs),
    ):
        ans1, conf1, src1 = await run_agent_workflow(
            query="How do I apply for tuition assistance or scholarships?",
            agent_graph=graph,
            thread_id=thread_id,
        )
        ans2, conf2, src2 = await run_agent_workflow(
            query="thank you",
            agent_graph=graph,
            thread_id=thread_id,
        )

    assert ans1 == "The provided documents do not mention scholarships."
    assert conf1 == pytest.approx(0.45, abs=1e-3)
    assert len(src1) == 1

    assert ans2 == "You're very welcome! Feel free to ask anything else."
    assert conf2 == 1.0
    assert src2 == []


@pytest.mark.asyncio
async def test_chat_stream_emits_progressive_status_without_chroma_jargon(
    client: httpx.AsyncClient,
):
    """Verify SSE /stream emits live node-by-node status updates without exposing backend jargon."""
    from unittest.mock import MagicMock

    from langchain_core.documents import Document
    from langgraph.checkpoint.memory import MemorySaver
    from src.agent.main import build_agent_graph
    from src.agent.schemas import (
        DecomposerResponse,
        InitialResponse,
        SynthesizerResponse,
        ValidatorResponse,
    )
    from src.core.main import app

    schema_responses = {
        InitialResponse: [InitialResponse(need_retrieval=True, need_clarification=False, response=None)],
        DecomposerResponse: [DecomposerResponse(sub_questions=["Where is admissions?", "What are deadlines?"])],
        SynthesizerResponse: [SynthesizerResponse(final_answer="Admissions is in Building B.")],
        ValidatorResponse: [ValidatorResponse(is_valid=True, confidence_score=0.95, failure_type="none", reason="Verified")],
    }

    def fake_with_structured_output(schema):
        runner = MagicMock()
        runner.invoke.side_effect = lambda *_args, **_kwargs: schema_responses[schema].pop(0)
        return runner

    mock_llm = MagicMock()
    mock_llm.with_structured_output.side_effect = fake_with_structured_output
    mock_docs = [Document(page_content="Admissions is in Building B.", metadata={"filename": "guide.pdf"})]
    mock_retriever = MagicMock()
    mock_retriever.invoke.return_value = mock_docs

    app.state.agent_graph = build_agent_graph(checkpointer=MemorySaver())
    try:
        with (
            patch("src.agent.utils.golden_qa.acheck_golden_cache", new=AsyncMock(return_value=None)),
            patch("src.agent.main.llm", mock_llm),
            patch("src.agent.main.retriever", mock_retriever),
            patch("src.agent.main.reranker_function", return_value=mock_docs),
        ):
            response = await client.post(
                "/api/v1/chat/stream",
                json={"query": "Where is admissions and what are the deadlines?"},
            )
    finally:
        if hasattr(app.state, "agent_graph"):
            delattr(app.state, "agent_graph")

    assert response.status_code == 200
    events = [
        json.loads(line.strip()[6:])
        for line in response.text.split("\n")
        if line.strip().startswith("data: ")
    ]
    status_events = [e for e in events if e["type"] == "status"]
    stages = [e["stage"] for e in status_events]

    assert stages == ["understanding", "planning", "searching", "reranking", "synthesizing", "validating"]
    assert all("chroma" not in e["message"].lower() for e in status_events)


@pytest.mark.asyncio
async def test_rate_limit_still_audits_and_sends_rate_limit_cause(
    client: httpx.AsyncClient,
    test_session: AsyncSession,
):
    """Verify 429 rate limits still persist AuditLog and dispatch Telegram with escalation_cause='rate_limit'."""
    from unittest.mock import MagicMock

    from langchain_core.documents import Document
    from langgraph.checkpoint.memory import MemorySaver
    from src.agent.main import build_agent_graph
    from src.agent.schemas import (
        DecomposerResponse,
        InitialResponse,
        SynthesizerResponse,
        ValidatorResponse,
    )
    from src.core.main import app

    def fake_with_structured_output(schema):
        runner = MagicMock()
        if schema is InitialResponse:
            runner.invoke.return_value = InitialResponse(need_retrieval=True, need_clarification=False, response=None)
        elif schema is DecomposerResponse:
            runner.invoke.return_value = DecomposerResponse(sub_questions=["Tell me about Ethiopia"])
        elif schema is SynthesizerResponse:
            runner.invoke.side_effect = RuntimeError("Error code: 429 - Rate limit reached for requests")
        elif schema is ValidatorResponse:
            runner.invoke.side_effect = RuntimeError("Error code: 429 - Rate limit reached for requests")
        return runner

    mock_llm = MagicMock()
    mock_llm.with_structured_output.side_effect = fake_with_structured_output
    mock_docs = [Document(page_content="General note", metadata={"filename": "notes.pdf"})]
    mock_retriever = MagicMock()
    mock_retriever.invoke.return_value = mock_docs

    app.state.agent_graph = build_agent_graph(checkpointer=MemorySaver())
    try:
        with (
            patch("src.agent.utils.golden_qa.acheck_golden_cache", new=AsyncMock(return_value=None)),
            patch("src.agent.main.llm", mock_llm),
            patch("src.agent.main.retriever", mock_retriever),
            patch("src.agent.main.reranker_function", return_value=mock_docs),
            patch("src.api.v1.chat.send_low_confidence_telegram_alert", new=AsyncMock()) as mock_tg,
        ):
            response = await client.post(
                "/api/v1/chat/stream",
                json={"query": "ok tell me about ethiopia"},
            )
    finally:
        if hasattr(app.state, "agent_graph"):
            delattr(app.state, "agent_graph")

    assert response.status_code == 200
    events = [
        json.loads(line.strip()[6:])
        for line in response.text.split("\n")
        if line.strip().startswith("data: ")
    ]
    done_event = next(e for e in events if e["type"] == "done")
    assert done_event["escalated_to_audit"] is True
    assert done_event["escalation_cause"] == "rate_limit"

    # AuditLog persisted in DB
    audit_uuid = uuid.UUID(done_event["audit_id"])
    persisted = (await test_session.execute(select(AuditLog).where(AuditLog.id == audit_uuid))).scalars().first()
    assert persisted is not None

    # Telegram alert received accurate cause + detail
    mock_tg.assert_awaited_once()
    tg_kwargs = mock_tg.call_args.kwargs
    assert tg_kwargs["escalation_cause"] == "rate_limit"
    assert "429" in (tg_kwargs["error_detail"] or "")


def test_resilient_structured_llm_retries_and_falls_back_to_gemini():
    """Verify primary LLM 429 failure retries and fails over to fallback_llm."""
    from unittest.mock import MagicMock

    from langchain_core.runnables import RunnableLambda
    import src.agent.main as agent_main
    from src.agent.schemas import InitialResponse

    primary_attempts = 0

    def failing_primary(_msgs):
        nonlocal primary_attempts
        primary_attempts += 1
        raise RuntimeError("Error code: 429 - Rate limit reached")

    expected = InitialResponse(need_retrieval=False, need_clarification=False, response="Handled by Gemini.")
    mock_primary = MagicMock()
    mock_primary.with_structured_output.return_value = RunnableLambda(failing_primary)

    mock_fallback = MagicMock()
    mock_fallback.with_structured_output.return_value = RunnableLambda(lambda _msgs: expected)

    with (
        patch.object(agent_main, "primary_llm", mock_primary),
        patch.object(agent_main, "llm", mock_primary),
        patch.object(agent_main, "fallback_llm", mock_fallback),
    ):
        runnable = agent_main._get_resilient_structured_llm(InitialResponse)
        out = runnable.invoke([])

    assert primary_attempts == 2
    assert out == expected


@pytest.mark.asyncio
async def test_category_filter_flows_from_workflow_to_chroma_retriever():
    """Verify ChatQueryRequest.category propagates through AgentState into retrieve_documents."""
    from unittest.mock import MagicMock

    from langchain_core.documents import Document
    from langgraph.checkpoint.memory import MemorySaver
    from src.agent.main import build_agent_graph
    from src.agent.retriever import retrieve_documents
    from src.agent.schemas import (
        DecomposerResponse,
        InitialResponse,
        SynthesizerResponse,
        ValidatorResponse,
    )
    from src.api.v1.chat import run_agent_workflow

    schema_responses = {
        InitialResponse: [InitialResponse(need_retrieval=True, need_clarification=False, response=None)],
        DecomposerResponse: [DecomposerResponse(sub_questions=["What is the application deadline?"])],
        SynthesizerResponse: [SynthesizerResponse(final_answer="Deadline is June 1.")],
        ValidatorResponse: [ValidatorResponse(is_valid=True, confidence_score=0.95, failure_type="none", reason="Verified")],
    }

    def fake_with_structured_output(schema):
        runner = MagicMock()
        runner.invoke.side_effect = lambda *_args, **_kwargs: schema_responses[schema].pop(0)
        return runner

    mock_llm = MagicMock()
    mock_llm.with_structured_output.side_effect = fake_with_structured_output
    mock_docs = [Document(page_content="Admissions deadline is June 1.", metadata={"filename": "adm.pdf", "category": "Admissions"})]

    graph = build_agent_graph(checkpointer=MemorySaver())
    with (
        patch("src.agent.utils.golden_qa.acheck_golden_cache", new=AsyncMock(return_value=None)),
        patch("src.agent.main.llm", mock_llm),
        patch("src.agent.main.retrieve_documents", return_value=mock_docs) as mock_retrieve_docs,
        patch("src.agent.main.reranker_function", return_value=mock_docs),
    ):
        ans, conf, _ = await run_agent_workflow(
            query="What is the application deadline?",
            agent_graph=graph,
            thread_id="anon:conv:category-test",
            category="Admissions",
        )

    assert ans == "Deadline is June 1."
    assert conf == 0.95
    mock_retrieve_docs.assert_called_once_with("What is the application deadline?", category="Admissions")

    with patch("src.agent.retriever.vector_store") as mock_vs:
        mock_vs.similarity_search.return_value = mock_docs
        filtered = retrieve_documents("deadline", category="Admissions", k=5)
        assert filtered == mock_docs
        mock_vs.similarity_search.assert_called_once_with("deadline", k=5, filter={"category": "Admissions"})

