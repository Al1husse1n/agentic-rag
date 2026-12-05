from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from starlette.middleware.cors import CORSMiddleware

import src.core.main as main_module
from src.core.config import Settings


class _FakeConnectCtx:
    def __init__(self, conn: AsyncMock) -> None:
        self._conn = conn

    async def __aenter__(self) -> AsyncMock:
        return self._conn

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None


@pytest.mark.asyncio
async def test_health_returns_200_when_postgres_and_pgvector_ok(client: httpx.AsyncClient) -> None:
    """Readiness check returns 200 when both SELECT 1 and pg_extension vector succeed."""
    pgvector_result = MagicMock()
    pgvector_result.scalar_one_or_none.return_value = 1

    fake_conn = AsyncMock()
    fake_conn.execute = AsyncMock(side_effect=[MagicMock(), pgvector_result])
    fake_engine = MagicMock()
    fake_engine.connect.return_value = _FakeConnectCtx(fake_conn)

    with patch.object(main_module, "engine", fake_engine):
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "service": "agentic-rag-api",
        "checks": {"postgres": "ok", "pgvector": "ok"},
    }


@pytest.mark.asyncio
async def test_health_returns_503_when_pgvector_missing(client: httpx.AsyncClient) -> None:
    """Readiness check returns 503 when Postgres responds but vector extension is absent."""
    pgvector_result = MagicMock()
    pgvector_result.scalar_one_or_none.return_value = None

    fake_conn = AsyncMock()
    fake_conn.execute = AsyncMock(side_effect=[MagicMock(), pgvector_result])
    fake_engine = MagicMock()
    fake_engine.connect.return_value = _FakeConnectCtx(fake_conn)

    with patch.object(main_module, "engine", fake_engine):
        response = await client.get("/health")

    assert response.status_code == 503
    assert response.json() == {
        "status": "unhealthy",
        "service": "agentic-rag-api",
        "checks": {"postgres": "ok", "pgvector": "error"},
    }


@pytest.mark.asyncio
async def test_health_returns_503_when_postgres_unreachable(client: httpx.AsyncClient) -> None:
    """Readiness check returns 503 when connecting to Postgres raises an error."""
    fake_engine = MagicMock()
    fake_engine.connect.side_effect = RuntimeError("connection refused")

    with patch.object(main_module, "engine", fake_engine):
        response = await client.get("/health")

    assert response.status_code == 503
    assert response.json() == {
        "status": "unhealthy",
        "service": "agentic-rag-api",
        "checks": {"postgres": "error", "pgvector": "error"},
    }


def test_cors_origins_parsing_and_middleware_lockdown() -> None:
    """CORS_ORIGINS parses comma-separated values and middleware does not allow wildcard."""
    cfg = Settings(
        DATABASE_URL="sqlite+aiosqlite:///:memory:",
        SECRET_KEY="test-secret-key-for-unit-tests-only",
        CORS_ORIGINS=" https://app.example.com , http://localhost:5173, ",
    )
    assert cfg.cors_origins_list == ["https://app.example.com", "http://localhost:5173"]

    cors_middlewares = [m for m in main_module.app.user_middleware if m.cls is CORSMiddleware]
    assert len(cors_middlewares) == 1
    assert cors_middlewares[0].kwargs["allow_origins"] != ["*"]
    assert cors_middlewares[0].kwargs["allow_origins"] == main_module.settings.cors_origins_list

