"""Orchestrator FastAPI application entry point."""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from typing import AsyncIterator

from aiokafka import AIOKafkaProducer
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from shared.llm_client import LLMClient
from shared.tracing import setup_tracing

from .core import OrchestratorAgent
from .dlq_handler import DLQItem, start_dlq_handler
from .dlq_handler import _Base as DLQBase
from .planner import Planner
from .routes import router
from .supervisor import Supervisor
from .synthesizer import Synthesizer

setup_tracing("orchestrator")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    db_url = os.getenv(
        "DATABASE_URL",
        "postgresql+asyncpg://postgres:postgres@localhost:5432/orchestrator",
    )
    engine = create_async_engine(db_url, pool_size=5, max_overflow=10)
    async with engine.begin() as conn:
        await conn.run_sync(DLQBase.metadata.create_all)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    producer = AIOKafkaProducer(
        bootstrap_servers=os.getenv("KAFKA_BROKERS", "localhost:9092"),
        value_serializer=lambda v: v if isinstance(v, bytes) else str(v).encode(),
    )
    await producer.start()

    llm = LLMClient()
    orchestrator = OrchestratorAgent(
        planner=Planner(llm),
        supervisor=Supervisor(producer),
        synthesizer=Synthesizer(llm),
    )
    app.state.orchestrator = orchestrator

    dlq_task = asyncio.create_task(start_dlq_handler(session_factory, producer))
    yield
    dlq_task.cancel()
    try:
        await dlq_task
    except asyncio.CancelledError:
        pass
    await producer.stop()
    await engine.dispose()


app = FastAPI(
    title="Orchestrator",
    version="0.1.0",
    description="DAG-aware multi-agent orchestrator",
    lifespan=lifespan,
)

app.include_router(router)
