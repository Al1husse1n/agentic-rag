# src/core/checkpointer.py
from contextlib import asynccontextmanager
from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool

from src.core.config import settings


def _get_psycopg_uri() -> str:
    return settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://")      # AsyncPostgresSaver uses psycopg


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool: AsyncConnectionPool[AsyncConnection[DictRow]] = AsyncConnectionPool(
        conninfo=_get_psycopg_uri(),
        max_size=10,
        open=False,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,  # Important for Neon / PgBouncer transaction poolers
            "row_factory": dict_row,  
        },
    )
    await pool.open()
    checkpointer = AsyncPostgresSaver(pool)
    await checkpointer.setup()  


    from src.agent.main import build_agent_graph
    app.state.agent_graph = build_agent_graph(checkpointer=checkpointer)

    yield

    await pool.close()