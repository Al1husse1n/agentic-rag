from __future__ import annotations

import logging

from fastapi import Request
from slowapi import Limiter
from slowapi.util import get_remote_address

from src.core.config import settings
from src.core.security import decode_access_token

logger = logging.getLogger(__name__)


def get_chat_rate_limit_key(request: Request) -> str:
    """Rate-limit authenticated users by user_id and anonymous users by client IP."""
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        if token:
            payload = decode_access_token(token)
            if payload and payload.get("sub"):
                return f"user:{payload['sub']}"

    return f"ip:{get_remote_address(request)}"


def get_chat_rate_limit(key: str) -> str:
    """Return higher quota for authenticated users and tighter quota for anonymous IPs."""
    if key.startswith("user:"):
        return settings.CHAT_RATE_LIMIT_AUTH
    return settings.CHAT_RATE_LIMIT_ANON


storage_uri = settings.UPSTASH_REDIS_URL or "memory://"
if settings.UPSTASH_REDIS_URL:
    logger.info("Rate limiter configured with remote Upstash Redis backend.")
else:
    logger.info("UPSTASH_REDIS_URL not set; rate limiter using in-memory backend.")

limiter = Limiter(
    key_func=get_chat_rate_limit_key,
    storage_uri=storage_uri,
    swallow_errors=True,
    enabled=settings.RATE_LIMIT_ENABLED,
)

