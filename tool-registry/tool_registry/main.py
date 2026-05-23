"""Tool Registry FastAPI application entry point."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import AsyncIterator

import redis.asyncio as aioredis
from fastapi import FastAPI
from prometheus_client import make_asgi_app
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from shared.tracing import setup_tracing

from .models import Base
from .routes import router

setup_tracing("tool-registry")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Connect to Postgres and Redis on startup; close on shutdown."""
    db_url = os.getenv(
        "DATABASE_URL",
        "postgresql+asyncpg://postgres:postgres@localhost:5432/tool_registry",
    )
    engine = create_async_engine(db_url, pool_size=10, max_overflow=20, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    app.state.db_session_factory = session_factory

    redis = aioredis.from_url(
        os.getenv("REDIS_URL", "redis://localhost:6379"),
        decode_responses=True,
    )
    app.state.redis = redis

    yield

    await redis.aclose()
    await engine.dispose()


app = FastAPI(
    title="Tool Registry",
    version="0.1.0",
    description="Central tool registry with ACL, rate limiting, and schema validation",
    lifespan=lifespan,
)

app.include_router(router)

metrics_app = make_asgi_app()
app.mount("/metrics", metrics_app)
