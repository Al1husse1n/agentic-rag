# src/core/checkpointer.py
from contextlib import asynccontextmanager
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool

from src.core.config import settings


def _get_psycopg_uri() -> str:
    uri = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://")
    parts = urlsplit(uri)
    params = []
    for k, v in parse_qsl(parts.query, keep_blank_values=True):
        if k == "ssl":
            mapped = {"true": "require", "false": "disable"}.get(v.lower(), v)
            params.append(("sslmode", mapped))
        else:
            params.append((k, v))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(params), parts.fragment))


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool: AsyncConnectionPool[AsyncConnection[DictRow]] = AsyncConnectionPool(
        conninfo=_get_psycopg_uri(),
        min_size=1,
        max_size=5,
        open=False,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,  # Important for Neon / PgBouncer transaction poolers
            "row_factory": dict_row,
            "connect_timeout": 10,
        },
    )
    await pool.open(wait=True, timeout=15)
    checkpointer = AsyncPostgresSaver(pool)
    await checkpointer.setup()  


    from src.agent.main import build_agent_graph
    app.state.agent_graph = build_agent_graph(checkpointer=checkpointer)

    yield

    await pool.close()