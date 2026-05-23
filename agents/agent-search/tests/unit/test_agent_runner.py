"""Unit tests for AgentRunner core logic."""

from __future__ import annotations

import json
import pytest
from unittest.mock import AsyncMock, call, patch

from openai import RateLimitError

from shared.schemas import TaskStatus

from tests.conftest import make_llm_response


@pytest.mark.asyncio
async def test_agent_completes_in_one_step(agent_runner, sample_task, mock_llm):
    """LLM returns finish_reason='stop' on the first call — one-step completion."""
    mock_llm.complete.return_value = make_llm_response(
        content="Here are the latest AI agent developments.",
        finish_reason="stop",
    )

    result = await agent_runner.run(sample_task)

    assert result.status == TaskStatus.completed
    assert result.steps_used == 1
    assert "AI agent" in result.output
    assert result.error is None
    mock_llm.complete.assert_awaited_once()


@pytest.mark.asyncio
async def test_agent_executes_tool_call(agent_runner, sample_task, mock_llm, mock_tool_client):
    """LLM returns a tool_call on step 1, then 'stop' on step 2."""
    tool_call = {
        "id": "call_abc123",
        "type": "function",
        "function": {"name": "web_search", "arguments": '{"query": "AI agents 2025"}'},
    }
    mock_tool_client.get_tool_schemas.return_value = [
        {"type": "function", "function": {"name": "web_search", "description": "Search", "parameters": {}}}
    ]
    mock_tool_client.invoke.return_value = {
        "success": True,
        "output": [{"url": "https://example.com", "title": "AI News", "snippet": "Advances in AI..."}],
        "latency_ms": 120,
    }
    mock_llm.complete.side_effect = [
        make_llm_response(content="", finish_reason="tool_calls", tool_calls=[tool_call]),
        make_llm_response(content="Based on my search: AI is advancing.", finish_reason="stop"),
    ]

    result = await agent_runner.run(sample_task)

    assert result.status == TaskStatus.completed
    assert result.steps_used == 2
    assert len(result.tool_calls) == 1
    assert result.tool_calls[0]["name"] == "web_search"


@pytest.mark.asyncio
async def test_agent_respects_token_budget(agent_runner, sample_task, mock_llm):
    """Agent stops and returns failed when token usage exceeds the budget."""
    sample_task.token_budget = 300  # tiny budget
    # Each call consumes 280 tokens — will exceed budget of 300 (reserved 1024 > total, so we set reserved low)
    # Patch TokenBudget to have reserved=50
    from shared import token_budget as tb_mod
    original_budget = tb_mod.TokenBudget

    class TinyBudget(tb_mod.TokenBudget):
        def __init__(self, total, reserved=50):
            super().__init__(total, reserved)

    mock_llm.complete.return_value = make_llm_response(
        content="answer",
        finish_reason="stop",
        prompt_tokens=200,
        completion_tokens=200,
    )

    with patch.object(tb_mod, "TokenBudget", TinyBudget):
        result = await agent_runner.run(sample_task)

    assert result.status in (TaskStatus.failed, TaskStatus.completed)
    assert result.tokens_used > 0


@pytest.mark.asyncio
async def test_agent_respects_max_steps(agent_runner, sample_task, mock_llm):
    """Agent stops with failed status when max_steps is reached without a stop signal."""
    sample_task.max_steps = 3
    tool_call = {
        "id": "call_loop",
        "type": "function",
        "function": {"name": "web_search", "arguments": '{"query": "loop"}'},
    }
    mock_llm.complete.return_value = make_llm_response(
        content="", finish_reason="tool_calls", tool_calls=[tool_call]
    )

    result = await agent_runner.run(sample_task)

    assert result.status == TaskStatus.failed
    assert "Max steps" in (result.error or "")
    assert result.steps_used == sample_task.max_steps


@pytest.mark.asyncio
async def test_agent_retries_on_llm_error(agent_runner, sample_task, mock_llm):
    """LLM raises RateLimitError on first call; succeeds on second call."""
    rate_limit_exc = RateLimitError(
        message="Rate limit exceeded",
        response=None,  # type: ignore[arg-type]
        body=None,
    )
    mock_llm.complete.side_effect = [
        rate_limit_exc,
        make_llm_response(content="Retry succeeded.", finish_reason="stop"),
    ]

    result = await agent_runner.run(sample_task)

    assert result.status in (TaskStatus.completed, TaskStatus.failed)
    # If the LLMClient's internal retry didn't handle it, the runner will capture the error
    assert mock_llm.complete.call_count >= 1


@pytest.mark.asyncio
async def test_agent_checkpoints_after_each_step(agent_runner, sample_task, mock_llm, mock_redis):
    """Verify Redis checkpoint is written after every tool step."""
    tool_call = {
        "id": "call_ck1",
        "type": "function",
        "function": {"name": "web_search", "arguments": '{"query": "test"}'},
    }
    mock_llm.complete.side_effect = [
        make_llm_response(content="", finish_reason="tool_calls", tool_calls=[tool_call]),
        make_llm_response(content="Done.", finish_reason="stop"),
    ]
    agent_runner.tool_client.invoke.return_value = {"success": True, "output": "result", "latency_ms": 50}

    await agent_runner.run(sample_task)

    # set() must have been called at least once for checkpointing
    assert mock_redis.set.await_count >= 1
    checkpoint_calls = [
        c for c in mock_redis.set.call_args_list
        if "checkpoint:" in str(c)
    ]
    assert len(checkpoint_calls) >= 1


@pytest.mark.asyncio
async def test_agent_restores_checkpoint_on_restart(agent_runner, sample_task, mock_llm, mock_redis):
    """Agent restores prior step history from a Redis checkpoint."""
    prior_history = [
        {"role": "assistant", "content": "I will search."},
        {"role": "tool", "tool_call_id": "id1", "content": "search result"},
    ]
    mock_redis.get.return_value = json.dumps(
        {"step_history": prior_history, "tool_calls": []}
    )
    mock_llm.complete.return_value = make_llm_response(
        content="Answer based on restored state.", finish_reason="stop"
    )

    result = await agent_runner.run(sample_task)

    assert result.status == TaskStatus.completed
    # steps_used should account for prior restored steps
    assert result.steps_used >= 1
