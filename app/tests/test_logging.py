"""Tests for structured JSON/console logging and request/conversation correlation IDs."""

from __future__ import annotations

import asyncio
import json
import logging

import httpx
import pytest

from src.core.logging import (
    ConsoleFormatter,
    CorrelationFilter,
    JsonFormatter,
    conversation_id_ctx,
    request_id_ctx,
)


def test_json_formatter_includes_correlation_fields():
    record = logging.LogRecord(
        name="src.api.v1.chat",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="Chat turn %s",
        args=("completed",),
        exc_info=None,
    )
    req_token = request_id_ctx.set("req-123")
    conv_token = conversation_id_ctx.set("conv-456")
    try:
        CorrelationFilter().filter(record)
        output = JsonFormatter().format(record)
    finally:
        request_id_ctx.reset(req_token)
        conversation_id_ctx.reset(conv_token)

    parsed = json.loads(output)
    assert parsed["level"] == "INFO"
    assert parsed["logger"] == "src.api.v1.chat"
    assert parsed["message"] == "Chat turn completed"
    assert parsed["request_id"] == "req-123"
    assert parsed["conversation_id"] == "conv-456"
    assert "dt" in parsed


def test_console_formatter_renders_correlation_fields():
    record = logging.LogRecord(
        name="src.core.main",
        level=logging.WARNING,
        pathname=__file__,
        lineno=20,
        msg="Fallback triggered",
        args=(),
        exc_info=None,
    )
    CorrelationFilter().filter(record)
    formatted = ConsoleFormatter().format(record)
    assert "WARNING" in formatted
    assert "req=-" in formatted
    assert "conv=-" in formatted
    assert "Fallback triggered" in formatted


@pytest.mark.asyncio
async def test_contextvars_propagate_into_async_tasks():
    req_token = request_id_ctx.set("req-bg")
    conv_token = conversation_id_ctx.set("conv-bg")
    try:
        async def _worker() -> tuple[str | None, str | None]:
            await asyncio.sleep(0)
            return request_id_ctx.get(), conversation_id_ctx.get()

        req_val, conv_val = await asyncio.create_task(_worker())
        assert req_val == "req-bg"
        assert conv_val == "conv-bg"
    finally:
        request_id_ctx.reset(req_token)
        conversation_id_ctx.reset(conv_token)


@pytest.mark.asyncio
async def test_http_middleware_sets_and_echoes_request_id(client: httpx.AsyncClient):
    resp_auto = await client.get("/health")
    assert resp_auto.status_code == 200
    assert resp_auto.headers.get("X-Request-ID")

    resp_custom = await client.get("/health", headers={"X-Request-ID": "trace-abc-999"})
    assert resp_custom.status_code == 200
    assert resp_custom.headers.get("X-Request-ID") == "trace-abc-999"

