"""Tests for hybrid user/IP rate limiting with slowapi and Upstash Redis config."""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from starlette.requests import Request

from src.core.config import settings
from src.core.rate_limit import get_chat_rate_limit, get_chat_rate_limit_key, limiter
from src.core.security import create_access_token


def _make_request(headers: dict[str, str] | None = None, host: str = "203.0.113.10") -> Request:
    raw_headers = [
        (k.lower().encode("latin-1"), v.encode("latin-1"))
        for k, v in (headers or {}).items()
    ]
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/chat/query",
        "headers": raw_headers,
        "client": (host, 12345),
    }
    return Request(scope)


def test_rate_limit_key_prefers_authenticated_user_and_falls_back_to_ip():
    user_id = uuid.uuid4()
    token = create_access_token(subject=user_id)

    auth_req = _make_request(headers={"Authorization": f"Bearer {token}"})
    assert get_chat_rate_limit_key(auth_req) == f"user:{user_id}"

    anon_req = _make_request()
    assert get_chat_rate_limit_key(anon_req) == "ip:203.0.113.10"

    bad_token_req = _make_request(headers={"Authorization": "Bearer invalid.jwt.token"})
    assert get_chat_rate_limit_key(bad_token_req) == "ip:203.0.113.10"


def test_dynamic_rate_limits_differentiate_user_and_ip():
    assert get_chat_rate_limit("user:123") == settings.CHAT_RATE_LIMIT_AUTH
    assert get_chat_rate_limit("ip:127.0.0.1") == settings.CHAT_RATE_LIMIT_ANON


@pytest.mark.asyncio
async def test_shared_chat_rate_limit_enforces_429_across_stream_and_query(
    client: httpx.AsyncClient,
):
    limiter.reset()
    try:
        with (
            patch.object(settings, "CHAT_RATE_LIMIT_ANON", "2/minute"),
            patch(
                "src.api.v1.chat.run_agent_workflow",
                new=AsyncMock(return_value=("Answer", 0.95, [])),
            ),
        ):
            r1 = await client.post("/api/v1/chat/query", json={"query": "First question?"})
            assert r1.status_code == 200

            r2 = await client.post("/api/v1/chat/stream", json={"query": "Second question?"})
            assert r2.status_code == 200

            r3 = await client.post("/api/v1/chat/query", json={"query": "Third question?"})
            assert r3.status_code == 429
    finally:
        limiter.reset()

