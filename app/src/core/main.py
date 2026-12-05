import asyncio
import logging
import sys
import time
import uuid

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text
from src.api.router import api_router
from src.core.checkpointer import lifespan
from src.core.config import settings
from src.core.database import engine
from src.core.logging import conversation_id_ctx, request_id_ctx, setup_logging
from src.core.rate_limit import limiter

setup_logging()
logger = logging.getLogger(__name__)


app = FastAPI(
    title="Agentic RAG Dashboard API",
    description=(
        "Production-ready backend API for the Agentic RAG Dashboard. "
        "Powers authentication, normalized RBAC, knowledge base retrieval, and agent workflows."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):
    req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    req_token = request_id_ctx.set(req_id)
    conv_token = conversation_id_ctx.set(None)
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        duration_ms = (time.perf_counter() - start) * 1000
        logger.exception("%s %s -> 500 (%.1fms)", request.method, request.url.path, duration_ms)
        raise
    finally:
        request_id_ctx.reset(req_token)
        conversation_id_ctx.reset(conv_token)

    duration_ms = (time.perf_counter() - start) * 1000
    response.headers["X-Request-ID"] = req_id
    logger.info("%s %s -> %s (%.1fms)", request.method, request.url.path, response.status_code, duration_ms)
    return response


app.include_router(api_router)


@app.get("/health", tags=["Health"], summary="API Health Check")
async def health_check() -> JSONResponse:
    """Verify PostgreSQL and pgvector extension readiness."""
    checks: dict[str, str] = {"postgres": "error", "pgvector": "error"}
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            checks["postgres"] = "ok"
            result = await conn.execute(
                text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
            )
            if result.scalar_one_or_none() == 1:
                checks["pgvector"] = "ok"
    except Exception:
        logger.exception("Health check failed")

    healthy = all(v == "ok" for v in checks.values())
    status_code = status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "healthy" if healthy else "unhealthy",
            "service": "agentic-rag-api",
            "checks": checks,
        },
    )
