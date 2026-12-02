"""Chat and SSE Streaming Endpoint with HITL Quality-Control Audit Logging.

What this module does:
1. Provides the `log_audit_background` task function which persists low-confidence
   or failed responses to Neon PostgreSQL, including `confidence_score` and
   `retrieved_sources` for context gap analysis.
2. Implements the SSE (Server-Sent Events) streaming endpoint (`POST /api/v1/chat/stream`)
   that streams live reasoning/token updates and triggers `log_audit_background`
   whenever the confidence threshold is breached.
3. Implements the synchronous fallback endpoint (`POST /api/v1/chat/query`) returning
   a structured `ChatQueryResponse`.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable
from typing import Any
from uuid import UUID

import anyio
from fastapi import APIRouter, BackgroundTasks, Depends, status, Request
from fastapi.responses import StreamingResponse
from langchain_core.messages import HumanMessage

from src.api.deps import OptionalCurrentUser
from src.core.database import AsyncSessionLocal
from src.core.logging import conversation_id_ctx, request_id_ctx
from src.core.rate_limit import get_chat_rate_limit, get_chat_rate_limit_key, limiter
from src.models.audit import AuditLog
from src.schemas.chat import (
    ChatQueryRequest,
    ChatQueryResponse,
    SourceCitation,
)

from src.services.guardrails import (
    PROMPT_INJECTION_REFUSAL_MESSAGE,
    detect_prompt_injection,
    redact_pii,
    sanitize_output,
)
from src.services.telegram_alert import send_low_confidence_telegram_alert

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["Agentic Chat & Streaming"])

# Default quality-control threshold: queries scoring below this trigger HITL audit
DEFAULT_AUDIT_CONFIDENCE_THRESHOLD = 0.70

# User-facing disclaimer message when AI confidence is below threshold
LOW_CONFIDENCE_USER_MESSAGE = (
    "I'm not completely certain about this answer based on our current course materials. "
    "I've automatically flagged your question for an instructor to review and verify for you."
)

INFRA_ERROR_USER_MESSAGE = (
    "The AI service encountered a temporary connection or rate-limit issue while processing your request. "
    "Please try again shortly—this incident has also been flagged for review."
)

INFRA_ESCALATION_CAUSES = {"rate_limit", "network_error", "retrieval_error", "llm_error"}


def build_thread_id(user_id: UUID | None, conversation_id: UUID) -> str:
    owner_prefix = f"user:{user_id}" if user_id else "anon"
    return f"{owner_prefix}:conv:{conversation_id}"

async def log_audit_background(
    user_query: str,
    ai_response: str,
    confidence_score: float | None = None,
    retrieved_sources: list[dict[str, Any]] | dict[str, Any] | None = None,
    user_id: UUID | None = None,
    status: str = "pending",
    audit_id: UUID | None = None,
    escalation_cause: str = "low_confidence",
    error_detail: str | None = None,
) -> None:

    assigned_id = audit_id or uuid.uuid4()
    logger.info(
        "Persisting audit record in background: audit_id=%s, cause=%s, confidence=%s, user_id=%s",
        assigned_id,
        escalation_cause,
        confidence_score,
        user_id,
    )

    persisted_successfully = False
    try:
        async with AsyncSessionLocal() as session:
            audit_entry = AuditLog( 
                id=assigned_id,
                user_query=user_query,
                ai_response=ai_response,
                confidence_score=confidence_score,
                retrieved_sources=retrieved_sources,
                status=status,
                user_id=user_id,
            )
            session.add(audit_entry)
            await session.commit()
            persisted_successfully = True
            logger.info("Successfully persisted AuditLog record: %s", assigned_id)

    except Exception as exc:
        logger.exception("Failed to persist AuditLog in background task: %s", exc)

    # Dispatch Telegram alert after DB session has committed and released its connection
    if persisted_successfully:
        try:
            await send_low_confidence_telegram_alert(
                audit_id=assigned_id,
                user_query=user_query,
                ai_response=ai_response,
                confidence_score=confidence_score,
                retrieved_sources=retrieved_sources,
                user_id=user_id,
                escalation_cause=escalation_cause,
                error_detail=error_detail,
            )
        except Exception as exc:
            logger.warning("Failed to trigger Telegram alert for audit_id=%s: %s", assigned_id, exc)


# Context Extraction & Agent Invocation Helper
def extract_sources_snapshot(
    reranked_results: list[dict[str, Any]] | None,
    retrieved_results: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Create a structured JSON-serializable list of document chunks for context gap analysis."""
    snapshots: list[dict[str, Any]] = []
    source_list = reranked_results if reranked_results else (retrieved_results or [])

    for item in source_list:
        sub_q = item.get("question", "") if isinstance(item, dict) else getattr(item, "question", "")
        documents = item.get("documents", []) if isinstance(item, dict) else getattr(item, "documents", [])

        for doc in documents:
            content = getattr(doc, "page_content", str(doc))
            metadata = getattr(doc, "metadata", {})
            filename = metadata.get("filename") or metadata.get("source") or "knowledge_document"

            snapshots.append({
                "sub_question": sub_q,
                "filename": filename,
                "content": content,
                "metadata": metadata,
            })

    return snapshots


def _map_node_update_to_status(
    node_name: str,
    node_output: dict[str, Any] | None,
) -> tuple[str, str] | None:
    """Translate a completed LangGraph node update into a user-friendly next-stage status."""
    payload = node_output or {}

    if node_name == "initial":
        if payload.get("need_retrieval") and not payload.get("error_occurred"):
            return ("planning", "Planning how to search the documents…")
        return None
    if node_name == "decomposer":
        sub_qs = payload.get("sub_questions") or []
        if len(sub_qs) > 1:
            return ("searching", f"Searching documents across {len(sub_qs)} topics…")
        return ("searching", "Searching documents…")
    if node_name == "retriever":
        return ("reranking", "Reviewing the most relevant sections…")
    if node_name == "reranker":
        return ("synthesizing", "Drafting an answer from the sources…")
    if node_name == "synthesizer":
        return ("validating", "Verifying the answer against sources…")
    if node_name in ("reset_decomposer", "reset_retriever", "reset_reranker"):
        return ("retrying", "Double-checking additional sources…")
    return None


def _extract_retriever_errors(retrieved_results: list[dict[str, Any]]) -> list[str]:
    """Collect any error strings attached by parallel RetrieverAgent nodes."""
    errors: list[str] = []
    for item in retrieved_results:
        err = item.get("error") if isinstance(item, dict) else getattr(item, "error", None)
        if err:
            errors.append(str(err))
    return errors


def _resolve_escalation_decision(
    confidence_score: float,
    confidence_threshold: float,
    escalation_context: dict[str, Any],
) -> tuple[bool, str, str | None, str]:
    """Return (should_escalate, cause, error_detail, user_disclaimer_message)."""
    cause = str(escalation_context.get("cause") or "low_confidence")
    error_detail = escalation_context.get("detail")
    is_infra_error = cause in INFRA_ESCALATION_CAUSES
    should_escalate = is_infra_error or (confidence_score < confidence_threshold)
    if not should_escalate:
        return False, "ok", None, ""
    if not is_infra_error:
        cause = "low_confidence"
    user_msg = INFRA_ERROR_USER_MESSAGE if is_infra_error else LOW_CONFIDENCE_USER_MESSAGE
    return True, cause, error_detail, user_msg


async def run_agent_workflow(
    query: str,
    agent_graph: Any,
    thread_id: str,
    category: str | None = None,
    vector_backend: str = "pgvector",
    on_status: Callable[[str, str], Awaitable[None]] | None = None,
    escalation_context: dict[str, Any] | None = None,
) -> tuple[str, float, list[dict[str, Any]]]:
    """Execute the multi-agent LangGraph RAG pipeline or safely produce fallback evidence.

    Returns:
        tuple[str, float, list[dict[str, Any]]]: (ai_answer, confidence_score, retrieved_sources)
    """
    try:
        # Check verified Golden Q&A hotfix cache first for fast-path high-confidence match
        from src.agent.utils.golden_qa import acheck_golden_cache
        golden_match = await acheck_golden_cache(query, threshold=0.80)
        if golden_match:
            logger.info("Serving query '%s' directly from Golden Q&A hotfix cache", query)
            hotfix_answer = golden_match["answer"]
            source_doc = golden_match.get("source_doc_id", "golden_qa.md")
            sources = [{
                "sub_question": query,
                "filename": source_doc,
                "content": hotfix_answer,
                "metadata": {
                    "source": source_doc,
                    "type": "golden_qa_override",
                    "instructor_id": golden_match.get("instructor_id", "TA"),
                    "match_score": golden_match.get("match_score", 1.0),
                    "match_reason": golden_match.get("match_reason"),
                },
            }]
            return str(hotfix_answer), 1.0, sources


        if agent_graph is None:
            from src.agent.main import main as agent_graph

        initial_state = {
            "messages": [HumanMessage(content=query)],
            "max_try": 3,
            "try_no": 0,
            "category": category,
            "final_answer": "",
            "validation_result": None,
            "sub_questions": [],
        }

        config = {"configurable": {"thread_id": thread_id}}

        result: dict[str, Any] = {}
        if on_status is not None and hasattr(agent_graph, "astream"):
            last_emitted: tuple[str, str] | None = None
            async for mode, chunk in agent_graph.astream(
                initial_state,
                config=config,
                stream_mode=["updates", "values"],
            ):
                if mode == "values" and isinstance(chunk, dict):
                    result = chunk
                elif mode == "updates" and isinstance(chunk, dict):
                    for node_name, node_output in chunk.items():
                        next_status = _map_node_update_to_status(
                            node_name,
                            node_output if isinstance(node_output, dict) else None,
                        )
                        if next_status and next_status != last_emitted:
                            last_emitted = next_status
                            await on_status(*next_status)
        else:
            raw_result = await agent_graph.ainvoke(initial_state, config=config)
            result = raw_result if isinstance(raw_result, dict) else {}

        # Short-circuit direct responses (non-retrieval / clarification) so stale turn artifacts never leak
        if result.get("need_retrieval") is False:
            messages = result.get("messages", [])
            direct_answer = result.get("final_answer") or (
                messages[-1].content if messages else "No response returned."
            )
            return str(direct_answer), 1.0, []

        # Extract synthesized answer
        answer = result.get("final_answer")
        if not answer:
            messages = result.get("messages", [])
            answer = messages[-1].content if messages else "No synthesized answer returned."

        # Extract validator confidence score
        val_result = result.get("validation_result") or {}
        if isinstance(val_result, dict):
            raw_score = val_result.get("confidence_score")
            confidence = float(raw_score) if raw_score is not None else 0.85
        else:
            confidence = getattr(val_result, "confidence_score", 0.85)

        # Extract retrieved & reranked context documents
        reranked = result.get("reranked_results") or []
        retrieved = result.get("retrieved_results") or []
        sources = extract_sources_snapshot(reranked, retrieved)

        # Populate accurate escalation cause & detail if any node hit an upstream error
        if escalation_context is not None:
            error_cause = result.get("error_cause")
            error_detail = result.get("error_detail")
            retriever_errors = _extract_retriever_errors(retrieved)
            if not error_cause and retriever_errors:
                from src.agent.utils.helper_functions import classify_error_cause

                error_detail = "; ".join(retriever_errors)
                error_cause = classify_error_cause(error_detail, default_cause="retrieval_error")

            if error_cause:
                escalation_context["cause"] = error_cause
                escalation_context["detail"] = error_detail
            elif isinstance(val_result, dict) and val_result.get("failure_type") in (
                "llm_invocation_error_fallback",
                "critical_error_fallback",
            ):
                from src.agent.utils.helper_functions import classify_error_cause

                reason = str(val_result.get("reason") or "")
                escalation_context["cause"] = classify_error_cause(reason)
                escalation_context["detail"] = reason
            else:
                escalation_context["cause"] = "low_confidence"

        return str(answer), float(confidence), sources

    except Exception as exc:
        logger.warning(
            "Agent pipeline execution fallback for query '%s' (thread_id=%s): %s",
            query,
            thread_id,
            exc,
        )
        if escalation_context is not None:
            from src.agent.utils.helper_functions import classify_error_cause

            escalation_context["cause"] = classify_error_cause(exc)
            escalation_context["detail"] = f"WorkflowException: {exc}"
        fallback_answer = (
            "I encountered an unexpected error while processing your question. "
            "Please try again shortly—your inquiry has also been logged for review."
        )
        return fallback_answer, 0.0, []



def format_sse(data: dict[str, Any], event: str | None = None) -> str:
    """Format dictionary into RFC 8895 compliant Server-Sent Events text."""
    payload = json.dumps(data)
    if event:
        return f"event: {event}\ndata: {payload}\n\n"
    return f"data: {payload}\n\n"


async def chat_sse_event_stream(
    query: str,
    agent_graph: Any,
    thread_id: str, 
    conversation_id: UUID, 
    confidence_threshold: float,
    user_id: UUID | None,
    background_tasks: BackgroundTasks,
    category: str | None = None,
    vector_backend: str = "pgvector",
    request_id: str | None = None,
) -> AsyncGenerator[str, None]:
    """Asynchronous generator that produces SSE events during chat processing."""
    req_token = request_id_ctx.set(request_id) if request_id else None
    conv_token = conversation_id_ctx.set(str(conversation_id))
    try:
        is_injection, injection_rule = detect_prompt_injection(query)
        if is_injection:
            logger.warning("Blocked prompt injection in SSE stream (rule=%s)", injection_rule)
            yield format_sse({
                "type": "start",
                "query": "[BLOCKED]",
                "conversation_id": str(conversation_id),
                "status": "processing",
            })
            yield format_sse({
                "type": "token",
                "content": PROMPT_INJECTION_REFUSAL_MESSAGE,
            })
            yield format_sse({
                "type": "done",
                "answer": PROMPT_INJECTION_REFUSAL_MESSAGE,
                "conversation_id": str(conversation_id),
                "escalated_to_audit": False,
                "escalation_cause": None,
                "disclaimer": None,
                "audit_id": None,
            })
            return

        sanitized_query, pii_types = redact_pii(query)
        if pii_types:
            logger.info("Redacted input PII types before LLM/logging: %s", pii_types)

        yield format_sse({
            "type": "start",
            "query": sanitized_query,
            "conversation_id": str(conversation_id),
            "status": "processing",
        })
        await asyncio.sleep(0.01)

        yield format_sse({
            "type": "status",
            "stage": "understanding",
            "message": "Understanding your question…",
        })

        status_queue: asyncio.Queue[tuple[str, str] | None] = asyncio.Queue()
        escalation_context: dict[str, Any] = {}

        async def _push_status(stage: str, message: str) -> None:
            await status_queue.put((stage, message))

        async def _run_workflow_task() -> tuple[str, float, list[dict[str, Any]]]:
            try:
                return await run_agent_workflow(
                    query=sanitized_query,
                    agent_graph=agent_graph,
                    thread_id=thread_id,
                    category=category,
                    vector_backend=vector_backend,
                    on_status=_push_status,
                    escalation_context=escalation_context,
                )
            finally:
                await status_queue.put(None)

        workflow_task = asyncio.create_task(_run_workflow_task())
        try:
            while True:
                item = await status_queue.get()
                if item is None:
                    break
                stage, message = item
                yield format_sse({
                    "type": "status",
                    "stage": stage,
                    "message": message,
                })

            ai_response, confidence_score, retrieved_sources = await workflow_task
        except asyncio.CancelledError:
            workflow_task.cancel()
            raise

        ai_response = sanitize_output(ai_response)

        if retrieved_sources:
            yield format_sse({
                "type": "sources",
                "count": len(retrieved_sources),
                "sources": retrieved_sources,
            })
            await asyncio.sleep(0.01)

        words = ai_response.split(" ")
        for idx, word in enumerate(words):
            chunk = word + (" " if idx < len(words) - 1 else "")
            yield format_sse({"type": "token", "content": chunk})
            await asyncio.sleep(0.01)

        should_escalate, cause, error_detail, disclaimer_msg = _resolve_escalation_decision(
            confidence_score=confidence_score,
            confidence_threshold=confidence_threshold,
            escalation_context=escalation_context,
        )
        audit_id: UUID | None = None

        if should_escalate:
            audit_id = uuid.uuid4()
            logger.warning(
                "Flagging query for audit (audit_id=%s, cause=%s, confidence=%.2f).",
                audit_id,
                cause,
                confidence_score,
            )

            background_tasks.add_task(
                log_audit_background,
                user_query=sanitized_query,
                ai_response=ai_response,
                confidence_score=confidence_score,
                retrieved_sources=retrieved_sources,
                user_id=user_id,
                status="pending",
                audit_id=audit_id,
                escalation_cause=cause,
                error_detail=error_detail,
            )

            yield format_sse({
                "type": "audit_escalation",
                "escalated": True,
                "cause": cause,
                "audit_id": str(audit_id),
                "message": disclaimer_msg,
            })
            await asyncio.sleep(0.01)

        yield format_sse({
            "type": "done",
            "answer": ai_response,
            "conversation_id": str(conversation_id),
            "escalated_to_audit": should_escalate,
            "escalation_cause": cause if should_escalate else None,
            "disclaimer": disclaimer_msg if should_escalate else None,
            "audit_id": str(audit_id) if audit_id else None,
        })
    finally:
        conversation_id_ctx.reset(conv_token)
        if req_token is not None:
            request_id_ctx.reset(req_token)




@router.post(
    "/stream",
    summary="Stream Chat Response via SSE",
    description=(
        "Streams token-by-token AI answers with live status updates over Server-Sent Events (SSE). "
        "If confidence_score is below the threshold, live values are passed to log_audit_background "
        "and securely persisted in Neon PostgreSQL."
    ),
)
@limiter.shared_limit(get_chat_rate_limit, scope="chat", key_func=get_chat_rate_limit_key)
async def chat_stream_endpoint(
    request: Request,
    payload: ChatQueryRequest,
    background_tasks: BackgroundTasks,
    current_user: OptionalCurrentUser = None,
) -> StreamingResponse:
    """Handle incoming student query with SSE streaming and background quality-control auditing."""
    user_id = current_user.id if current_user else None
    conversation_id = payload.conversation_id or uuid.uuid4()
    thread_id = build_thread_id(user_id=user_id, conversation_id=conversation_id)
    threshold = payload.confidence_threshold or DEFAULT_AUDIT_CONFIDENCE_THRESHOLD

    generator = chat_sse_event_stream(
        query=payload.query,
        agent_graph=getattr(request.app.state, "agent_graph", None),
        thread_id=thread_id,
        conversation_id=conversation_id,
        confidence_threshold=threshold,
        user_id=user_id,
        background_tasks=background_tasks,
        category=payload.category,
        vector_backend=payload.vector_backend,
        request_id=request_id_ctx.get(),
    )

    headers = {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }

    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers=headers,
        background=background_tasks,
    )


@router.post(
    "/query",
    response_model=ChatQueryResponse,
    status_code=status.HTTP_200_OK,
    summary="Synchronous Chat Query",
    description="Standard request-response chat query endpoint for headless or non-streaming clients.",
)
@limiter.shared_limit(get_chat_rate_limit, scope="chat", key_func=get_chat_rate_limit_key)
async def chat_query_endpoint(
    request: Request,
    payload: ChatQueryRequest,
    background_tasks: BackgroundTasks,
    current_user: OptionalCurrentUser = None,
) -> ChatQueryResponse:
    """Execute synchronous chat query with background audit logging for low-confidence results."""
    user_id = current_user.id if current_user else None
    conversation_id = payload.conversation_id or uuid.uuid4()
    thread_id = build_thread_id(user_id=user_id, conversation_id=conversation_id)
    threshold = payload.confidence_threshold or DEFAULT_AUDIT_CONFIDENCE_THRESHOLD

    conv_token = conversation_id_ctx.set(str(conversation_id))
    try:
        is_injection, injection_rule = detect_prompt_injection(payload.query)
        if is_injection:
            logger.warning("Blocked prompt injection in /query (rule=%s)", injection_rule)
            return ChatQueryResponse(
                answer=PROMPT_INJECTION_REFUSAL_MESSAGE,
                conversation_id=conversation_id,
                sources=[],
                confidence_score=1.0,
                escalated_to_audit=False,
                audit_id=None,
                disclaimer=None,
            )

        sanitized_query, pii_types = redact_pii(payload.query)
        if pii_types:
            logger.info("Redacted input PII types before LLM/logging: %s", pii_types)

        escalation_context: dict[str, Any] = {}
        ai_response, confidence_score, retrieved_sources = await run_agent_workflow(
            query=sanitized_query,
            agent_graph=getattr(request.app.state, "agent_graph", None),
            thread_id=thread_id,
            category=payload.category,
            vector_backend=payload.vector_backend,
            escalation_context=escalation_context,
        )
        ai_response = sanitize_output(ai_response)

        should_escalate, cause, error_detail, disclaimer_msg = _resolve_escalation_decision(
            confidence_score=confidence_score,
            confidence_threshold=threshold,
            escalation_context=escalation_context,
        )
        audit_id: UUID | None = None

        if should_escalate:
            audit_id = uuid.uuid4()
            background_tasks.add_task(
                log_audit_background,
                user_query=sanitized_query,
                ai_response=ai_response,
                confidence_score=confidence_score,
                retrieved_sources=retrieved_sources,
                user_id=user_id,
                status="pending",
                audit_id=audit_id,
                escalation_cause=cause,
                error_detail=error_detail,
            )

        citations: list[SourceCitation] = [
            SourceCitation(
                filename=src.get("filename", "unknown"),
                category=payload.category,
                similarity_score=confidence_score,
                content_snippet=src.get("content", "")[:200] if src.get("content") else None,
            )
            for src in retrieved_sources
        ]

        return ChatQueryResponse(
            answer=ai_response,
            conversation_id=conversation_id,
            sources=citations,
            confidence_score=confidence_score,
            escalated_to_audit=should_escalate,
            audit_id=audit_id,
            disclaimer=disclaimer_msg if should_escalate else None,
        )
    finally:
        conversation_id_ctx.reset(conv_token)
