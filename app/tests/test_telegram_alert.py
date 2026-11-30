"""Unit tests for Telegram admin low-confidence alerting service."""

from __future__ import annotations

import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from src.core.config import settings
from src.services.telegram_alert import (
    find_source_file,
    format_sources_summary,
    send_low_confidence_telegram_alert,
    send_telegram_document_file,
)


@pytest.mark.asyncio
async def test_telegram_alert_skipped_when_unconfigured():
    """Verify that alert is gracefully skipped if bot token or chat ID is not set."""
    with patch.object(settings, "TELEGRAM_BOT_TOKEN", None), patch.object(
        settings, "TELEGRAM_ADMIN_CHAT_ID", None
    ):
        await send_low_confidence_telegram_alert(
            audit_id=uuid.uuid4(),
            user_query="How do I register?",
            ai_response="Registration is online.",
            confidence_score=0.45,
            retrieved_sources=[],
            user_id=None,
        )


@pytest.mark.asyncio
async def test_telegram_alert_payload_includes_user_id():
    """Verify that the Telegram alert payload includes user_id (or anonymous indicator)."""
    audit_id = uuid.uuid4()
    user_id = uuid.uuid4()

    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.raise_for_status = MagicMock()

    with patch.object(settings, "TELEGRAM_BOT_TOKEN", "123456:FAKE_TOKEN"), patch.object(
        settings, "TELEGRAM_ADMIN_CHAT_ID", "-100123456789"
    ), patch("httpx.AsyncClient.post", new=AsyncMock(return_value=mock_resp)) as mock_post:

        await send_low_confidence_telegram_alert(
            audit_id=audit_id,
            user_query="Can I apply for housing late?",
            ai_response="Late applications are placed on a waitlist.",
            confidence_score=0.35,
            retrieved_sources=[{"content": "Housing rule snippet"}],
            user_id=user_id,
        )

        assert mock_post.called
        call_kwargs = mock_post.call_args.kwargs
        payload = call_kwargs["json"]
        assert payload["chat_id"] == "-100123456789"
        assert str(user_id) in payload["text"]
        assert str(audit_id) in payload["text"]
        assert "0.35" in payload["text"]
        assert "User ID:" in payload["text"]


@pytest.mark.asyncio
async def test_telegram_alert_anonymous_user():
    """Verify that unauthenticated / anonymous users are labeled accordingly."""
    audit_id = uuid.uuid4()

    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.raise_for_status = MagicMock()

    with patch.object(settings, "TELEGRAM_BOT_TOKEN", "123456:FAKE_TOKEN"), patch.object(
        settings, "TELEGRAM_ADMIN_CHAT_ID", "-100123456789"
    ), patch("httpx.AsyncClient.post", new=AsyncMock(return_value=mock_resp)) as mock_post:

        await send_low_confidence_telegram_alert(
            audit_id=audit_id,
            user_query="Who is the dean?",
            ai_response="The dean is Dr. Smith.",
            confidence_score=0.40,
            retrieved_sources=[],
            user_id=None,
        )

        assert mock_post.called
        payload = mock_post.call_args.kwargs["json"]
        assert "Anonymous / Unauthenticated" in payload["text"]


@pytest.mark.asyncio
async def test_telegram_alert_includes_source_document_summary():
    """Verify that the source document details and excerpts are formatted in the alert text."""
    audit_id = uuid.uuid4()
    sources = [
        {
            "filename": "academic_calendar_2026.pdf",
            "content": "Add/drop period ends on the second Friday of each semester.",
            "metadata": {"page": 3},
        },
        {
            "filename": "undergrad_handbook.pdf",
            "content": "Tuition refund policies are managed by the bursar's office.",
            "metadata": {"page": 15},
        },
    ]

    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.raise_for_status = MagicMock()

    with patch.object(settings, "TELEGRAM_BOT_TOKEN", "123456:FAKE_TOKEN"), patch.object(
        settings, "TELEGRAM_ADMIN_CHAT_ID", "-100123456789"
    ), patch("httpx.AsyncClient.post", new=AsyncMock(return_value=mock_resp)) as mock_post:

        await send_low_confidence_telegram_alert(
            audit_id=audit_id,
            user_query="When is the add/drop deadline?",
            ai_response="Add/drop ends in the second week.",
            confidence_score=0.45,
            retrieved_sources=sources,
            user_id=None,
        )

        assert mock_post.called
        payload = mock_post.call_args.kwargs["json"]
        text = payload["text"]
        assert "Source Documents:" in text
        assert "academic_calendar_2026.pdf" in text
        assert "(p. 3)" in text
        assert "Add/drop period ends" in text
        assert "undergrad_handbook.pdf" in text
        assert "(p. 15)" in text


@pytest.mark.asyncio
async def test_telegram_alert_sends_physical_document_file(tmp_path: Path):
    """Verify that if a physical source document exists on disk, sendDocument is invoked."""
    audit_id = uuid.uuid4()

    # Create dummy source PDF file
    test_pdf = tmp_path / "course_catalog.pdf"
    test_pdf.write_bytes(b"%PDF-1.4 Mock document content for testing")

    sources = [
        {
            "filename": "course_catalog.pdf",
            "content": "Course prerequisites are outlined in section 2.",
            "metadata": {"file_path": str(test_pdf), "page": 1},
        }
    ]

    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.raise_for_status = MagicMock()

    with patch.object(settings, "TELEGRAM_BOT_TOKEN", "123456:FAKE_TOKEN"), patch.object(
        settings, "TELEGRAM_ADMIN_CHAT_ID", "-100123456789"
    ), patch("httpx.AsyncClient.post", new=AsyncMock(return_value=mock_resp)) as mock_post:

        await send_low_confidence_telegram_alert(
            audit_id=audit_id,
            user_query="What are the CS prerequisites?",
            ai_response="Prerequisites include CS101.",
            confidence_score=0.42,
            retrieved_sources=sources,
            user_id=None,
        )

        # Expect 2 calls: 1 for sendMessage (alert) + 1 for sendDocument (attachment)
        assert mock_post.call_count == 2
        endpoints = [call.args[0] for call in mock_post.call_args_list]
        assert any("sendMessage" in ep for ep in endpoints)
        assert any("sendDocument" in ep for ep in endpoints)


@pytest.mark.asyncio
async def test_telegram_alert_formats_rate_limit_and_network_causes():
    """Verify rate_limit and network_error alerts show accurate cause/detail instead of context gap."""
    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.raise_for_status = MagicMock()

    with patch.object(settings, "TELEGRAM_BOT_TOKEN", "123456:FAKE_TOKEN"), patch.object(
        settings, "TELEGRAM_ADMIN_CHAT_ID", "-100123456789"
    ), patch("httpx.AsyncClient.post", new=AsyncMock(return_value=mock_resp)) as mock_post:

        await send_low_confidence_telegram_alert(
            audit_id=uuid.uuid4(),
            user_query="ok tell me about ethiopia",
            ai_response="I apologize, but I encountered an error generating the final response.",
            confidence_score=0.0,
            retrieved_sources=[],
            user_id=None,
            escalation_cause="rate_limit",
            error_detail="SynthesizerAgent: Error code 429 - Rate limit reached",
        )
        rate_text = mock_post.call_args.kwargs["json"]["text"]
        assert "Rate Limit Hit" in rate_text
        assert "Upstream LLM rate limit" in rate_text
        assert "Error code 429" in rate_text
        assert "Potential Context Gap" not in rate_text
        assert "interrupted by upstream error" in rate_text

        await send_low_confidence_telegram_alert(
            audit_id=uuid.uuid4(),
            user_query="where is campus",
            ai_response="Error",
            confidence_score=0.0,
            retrieved_sources=[],
            user_id=None,
            escalation_cause="network_error",
            error_detail="RetrieverAgent (network_error): ConnectTimeout",
        )
        net_text = mock_post.call_args.kwargs["json"]["text"]
        assert "Network Error" in net_text
        assert "ConnectTimeout" in net_text
