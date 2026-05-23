"""Integration tests for the agent-search HTTP API."""

from __future__ import annotations

import json
import pytest
from unittest.mock import AsyncMock, MagicMock

from httpx import AsyncClient, ASGITransport

from shared.schemas import AgentTask, AgentResult, TaskStatus
from shared.llm_client import LLMClient, LLMResponse, Usage
from shared.memory import ContextManager
from shared.metrics import AgentMetrics

from agent_search.main import app
from agent_search.core import AgentRunner
from agent_search.tools import ToolRegistryClient


def _make_runner() -> AgentRunner:
    llm = MagicMock(spec=LLMClient)
    llm.complete = AsyncMock(
        return_value=LLMResponse(
            content="Integration test result.",
            finish_reason="stop",
            tool_calls=[],
            usage=Usage(prompt_tokens=50, completion_tokens=30, total_tokens=80, model="gpt-4o"),
        )
    )
    mem = MagicMock(spec=ContextManager)
    mem.load = AsyncMock(return_value=[])
    mem.save = AsyncMock()

    tc = MagicMock(spec=ToolRegistryClient)
    tc.get_tool_schemas = AsyncMock(return_value=[])
    tc.invoke = AsyncMock(return_value={"success": True, "output": "result"})
    tc.is_healthy = AsyncMock(return_value=True)

    redis = MagicMock()
    redis.get = AsyncMock(return_value=None)
    redis.set = AsyncMock()
    redis.ping = AsyncMock(return_value=True)

    return AgentRunner(
        agent_id="agent-search",
        llm=llm,
        memory=mem,
        tool_client=tc,
        metrics=AgentMetrics("agent-search"),
        redis=redis,
    )


@pytest.fixture
async def client():
    redis_mock = MagicMock()
    redis_mock.get = AsyncMock(return_value=None)
    redis_mock.set = AsyncMock()
    redis_mock.ping = AsyncMock(return_value=True)

    producer_mock = MagicMock()
    producer_mock.send = AsyncMock()

    tool_client_mock = MagicMock(spec=ToolRegistryClient)
    tool_client_mock.is_healthy = AsyncMock(return_value=True)

    app.state.runner = _make_runner()
    app.state.redis = redis_mock
    app.state.kafka_producer = producer_mock
    app.state.tool_client = tool_client_mock

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


@pytest.mark.asyncio
async def test_health_endpoint(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert resp.json()["agent_id"] == "agent-search"


@pytest.mark.asyncio
async def test_run_sync_returns_result(client):
    task = AgentTask(prompt="What is the capital of France?", max_steps=3, token_budget=2048)
    resp = await client.post("/run", json=task.model_dump())
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "completed"
    assert "Integration test result." in data["output"]


@pytest.mark.asyncio
async def test_run_async_returns_task_id(client):
    task = AgentTask(prompt="Background task test", max_steps=3, token_budget=2048)
    resp = await client.post("/tasks", json=task.model_dump())
    assert resp.status_code == 202
    data = resp.json()
    assert "task_id" in data
    assert data["status"] == "pending"


@pytest.mark.asyncio
async def test_get_task_status_not_found(client):
    resp = await client.get("/tasks/nonexistent-id")
    assert resp.status_code == 404
