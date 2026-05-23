"""Agent Search FastAPI application entry point."""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from typing import AsyncIterator

import redis.asyncio as aioredis
from aiokafka import AIOKafkaProducer
from fastapi import FastAPI

from shared.llm_client import LLMClient
from shared.memory import ContextManager
from shared.metrics import AgentMetrics
from shared.tracing import setup_tracing

from .core import AgentRunner
from .routes import router
from .tools import ToolRegistryClient
from .worker import start_worker

_AGENT_ID = "agent-search"
setup_tracing(_AGENT_ID)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    redis = aioredis.from_url(
        os.getenv("REDIS_URL", "redis://localhost:6379"), decode_responses=True
    )
    producer = AIOKafkaProducer(
        bootstrap_servers=os.getenv("KAFKA_BROKERS", "localhost:9092"),
    )
    await producer.start()

    tool_client = ToolRegistryClient()
    llm = LLMClient()
    memory = ContextManager(agent_id=_AGENT_ID)
    metrics = AgentMetrics(_AGENT_ID)
    runner = AgentRunner(
        agent_id=_AGENT_ID,
        llm=llm,
        memory=memory,
        tool_client=tool_client,
        metrics=metrics,
        redis=redis,
    )

    app.state.runner = runner
    app.state.redis = redis
    app.state.kafka_producer = producer
    app.state.tool_client = tool_client

    def runner_factory():
        return AgentRunner(
            agent_id=_AGENT_ID,
            llm=LLMClient(),
            memory=ContextManager(agent_id=_AGENT_ID),
            tool_client=ToolRegistryClient(),
            metrics=AgentMetrics(_AGENT_ID),
            redis=redis,
        )

    worker_task = asyncio.create_task(start_worker(runner_factory))

    yield

    worker_task.cancel()
    try:
        await worker_task
    except asyncio.CancelledError:
        pass
    await producer.stop()
    await redis.aclose()


app = FastAPI(
    title="Agent Search",
    version="0.1.0",
    description="Search-focused agent microservice with plan-act-observe loop",
    lifespan=lifespan,
)

app.include_router(router)
