"""Shared test fixtures for agent-search."""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock

from shared.llm_client import LLMClient, LLMResponse, Usage
from shared.memory import ContextManager
from shared.metrics import AgentMetrics
from shared.schemas import AgentTask

from agent_search.core import AgentRunner
from agent_search.tools import ToolRegistryClient


@pytest.fixture
def mock_llm() -> MagicMock:
    llm = MagicMock(spec=LLMClient)
    llm.complete = AsyncMock()
    return llm


@pytest.fixture
def mock_memory() -> MagicMock:
    mem = MagicMock(spec=ContextManager)
    mem.load = AsyncMock(return_value=[])
    mem.save = AsyncMock()
    return mem


@pytest.fixture
def mock_tool_client() -> MagicMock:
    tc = MagicMock(spec=ToolRegistryClient)
    tc.get_tool_schemas = AsyncMock(return_value=[])
    tc.invoke = AsyncMock(return_value={"success": True, "output": "search result"})
    tc.is_healthy = AsyncMock(return_value=True)
    return tc


@pytest.fixture
def mock_redis() -> MagicMock:
    r = MagicMock()
    r.get = AsyncMock(return_value=None)
    r.set = AsyncMock()
    r.ping = AsyncMock(return_value=True)
    return r


@pytest.fixture
def agent_runner(mock_llm, mock_memory, mock_tool_client, mock_redis) -> AgentRunner:
    return AgentRunner(
        agent_id="agent-search",
        llm=mock_llm,
        memory=mock_memory,
        tool_client=mock_tool_client,
        metrics=AgentMetrics("agent-search"),
        redis=mock_redis,
    )


@pytest.fixture
def sample_task() -> AgentTask:
    return AgentTask(
        id="test-task-001",
        session_id="test-session-001",
        prompt="Find the latest news about AI agents",
        max_steps=5,
        token_budget=4096,
    )


def make_llm_response(
    content: str = "Final answer",
    finish_reason: str = "stop",
    tool_calls: list | None = None,
    prompt_tokens: int = 100,
    completion_tokens: int = 50,
) -> LLMResponse:
    return LLMResponse(
        content=content,
        finish_reason=finish_reason,
        tool_calls=tool_calls or [],
        usage=Usage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
            model="gpt-4o",
        ),
    )
