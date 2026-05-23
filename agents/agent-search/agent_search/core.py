"""AgentRunner: full plan-act-observe loop with checkpointing and observability."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Any

import redis.asyncio as aioredis
from openai import RateLimitError

from shared.llm_client import LLMClient
from shared.memory import ContextManager
from shared.metrics import AgentMetrics
from shared.schemas import AgentResult, AgentTask, TaskStatus
from shared.token_budget import TokenBudget, TokenBudgetExceeded
from shared.tracing import get_tracer

from .prompts import build_messages, tool_result_messages
from .tools import ToolRegistryClient

__all__ = ["AgentRunner"]

logger = logging.getLogger(__name__)
_tracer = get_tracer("agent-search.core")

_CHECKPOINT_TTL = 3600  # seconds


class AgentRunner:
    """Executes an AgentTask through a plan-act-observe loop.

    Each step:
    1. Build messages from context + step history.
    2. Call LLM (with retry).
    3. If LLM returns tool calls, execute them in parallel and append results.
    4. If LLM finishes, return the result.
    5. Checkpoint to Redis after each step for crash recovery.
    """

    def __init__(
        self,
        agent_id: str,
        llm: LLMClient,
        memory: ContextManager,
        tool_client: ToolRegistryClient,
        metrics: AgentMetrics,
        redis: aioredis.Redis,
    ) -> None:
        self.agent_id = agent_id
        self.llm = llm
        self.memory = memory
        self.tool_client = tool_client
        self.metrics = metrics
        self.redis = redis

    async def run(self, task: AgentTask) -> AgentResult:
        """Execute the task and return a result. Never raises — errors are captured in result."""
        start_ms = int(time.time() * 1000)
        self.metrics.inc_tasks("running")

        with _tracer.start_as_current_span(
            "agent.run",
            attributes={"task.id": task.id, "agent.id": self.agent_id},
        ) as span:
            try:
                result = await self._run_loop(task, start_ms)
            except Exception as exc:
                logger.exception("Unexpected error in task %s", task.id)
                span.record_exception(exc)
                result = AgentResult(
                    task_id=task.id,
                    status=TaskStatus.failed,
                    error=str(exc),
                    duration_ms=int(time.time() * 1000) - start_ms,
                )

        self.metrics.inc_tasks(result.status.value)
        self.metrics.observe_duration((int(time.time() * 1000) - start_ms) / 1000)
        if result.steps_used:
            self.metrics.observe_steps(result.steps_used)

        return result

    async def _run_loop(self, task: AgentTask, start_ms: int) -> AgentResult:
        budget = TokenBudget(total=task.token_budget)
        tool_schemas = await self.tool_client.get_tool_schemas(self.agent_id)
        context = await self.memory.load(task.session_id)

        # Restore checkpoint if a prior run was interrupted mid-task.
        step_history, all_tool_calls = await self._restore_checkpoint(task.id)

        partial_output = ""
        steps_used = len(step_history) // 2  # each round-trip = 1 step

        for step in range(steps_used, task.max_steps):
            messages = build_messages(context + step_history, task.prompt)

            with _tracer.start_as_current_span(
                "agent.step",
                attributes={"step": step, "task.id": task.id},
            ):
                llm_response = await self._complete_with_retry(messages, tool_schemas)

            if llm_response.usage:
                budget.consume(
                    llm_response.usage.total_tokens, partial_output=partial_output
                )
                self.metrics.inc_tokens(
                    "prompt", llm_response.usage.prompt_tokens, llm_response.usage.model
                )
                self.metrics.inc_tokens(
                    "completion",
                    llm_response.usage.completion_tokens,
                    llm_response.usage.model,
                )

            step_history.append(
                {"role": "assistant", "content": llm_response.content or "", "tool_calls": llm_response.tool_calls or []}
                if llm_response.tool_calls
                else {"role": "assistant", "content": llm_response.content}
            )

            if llm_response.finish_reason == "stop" or not llm_response.tool_calls:
                partial_output = llm_response.content
                await self._save_checkpoint(task.id, step_history, all_tool_calls)
                await self.memory.save(task.session_id, context + step_history)
                return AgentResult(
                    task_id=task.id,
                    status=TaskStatus.completed,
                    output=partial_output,
                    steps_used=step + 1,
                    tokens_used=budget.used,
                    tool_calls=all_tool_calls,
                    duration_ms=int(time.time() * 1000) - start_ms,
                )

            # Execute all tool calls in parallel.
            tool_results = await self._execute_tools(llm_response.tool_calls, task)
            all_tool_calls.extend(tool_results)
            step_history.extend(tool_result_messages(tool_results))

            await self._save_checkpoint(task.id, step_history, all_tool_calls)

        # Max steps exceeded.
        return AgentResult(
            task_id=task.id,
            status=TaskStatus.failed,
            output=partial_output,
            error=f"Max steps ({task.max_steps}) exceeded",
            steps_used=task.max_steps,
            tokens_used=budget.used,
            tool_calls=all_tool_calls,
            duration_ms=int(time.time() * 1000) - start_ms,
        )

    async def _complete_with_retry(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ):
        """Call LLM with built-in retry/fallback from LLMClient."""
        return await self.llm.complete(messages, tools=tools)

    async def _execute_tools(
        self,
        tool_calls: list[dict[str, Any]],
        task: AgentTask,
    ) -> list[dict[str, Any]]:
        """Execute all tool calls concurrently; capture errors without propagating."""
        tasks = [
            self._invoke_one_tool(tc, task.id) for tc in tool_calls
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        output = []
        for tc, res in zip(tool_calls, results):
            fn = tc.get("function", {})
            if isinstance(res, Exception):
                self.metrics.inc_tool_calls(fn.get("name", "unknown"), "error")
                output.append({"id": tc["id"], "name": fn.get("name", ""), "error": str(res)})
            else:
                status = "success" if res.get("success") else "error"
                self.metrics.inc_tool_calls(fn.get("name", "unknown"), status)
                output.append({"id": tc["id"], "name": fn.get("name", ""), **res})
        return output

    async def _invoke_one_tool(
        self, tool_call: dict[str, Any], task_id: str
    ) -> dict[str, Any]:
        fn = tool_call.get("function", {})
        name = fn.get("name", "")
        raw_args = fn.get("arguments", "{}")
        params = json.loads(raw_args) if isinstance(raw_args, str) else raw_args

        with _tracer.start_as_current_span(
            "agent.tool_call",
            attributes={"tool.name": name, "task.id": task_id},
        ):
            return await self.tool_client.invoke(
                tool_name=name,
                agent_id=self.agent_id,
                params=params,
                idempotency_key=f"{task_id}:{tool_call['id']}",
            )

    async def _save_checkpoint(
        self,
        task_id: str,
        step_history: list[dict[str, Any]],
        tool_calls: list[dict[str, Any]],
    ) -> None:
        key = f"checkpoint:{self.agent_id}:{task_id}"
        payload = json.dumps({"step_history": step_history, "tool_calls": tool_calls})
        await self.redis.set(key, payload, ex=_CHECKPOINT_TTL)

    async def _restore_checkpoint(
        self, task_id: str
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        key = f"checkpoint:{self.agent_id}:{task_id}"
        raw = await self.redis.get(key)
        if raw:
            data = json.loads(raw)
            logger.info("Restored checkpoint for task %s (%d steps)", task_id, len(data["step_history"]) // 2)
            return data["step_history"], data["tool_calls"]
        return [], []
