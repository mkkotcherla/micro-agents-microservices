"""AgentRunner for agent-summarize — identical loop to agent-search with summarize-specific imports."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

import redis.asyncio as aioredis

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
_tracer = get_tracer("agent-summarize.core")
_CHECKPOINT_TTL = 3600


class AgentRunner:
    """Executes an AgentTask through a plan-act-observe loop for summarization tasks."""

    def __init__(self, agent_id: str, llm: LLMClient, memory: ContextManager,
                 tool_client: ToolRegistryClient, metrics: AgentMetrics, redis: aioredis.Redis) -> None:
        self.agent_id = agent_id
        self.llm = llm
        self.memory = memory
        self.tool_client = tool_client
        self.metrics = metrics
        self.redis = redis

    async def run(self, task: AgentTask) -> AgentResult:
        start_ms = int(time.time() * 1000)
        self.metrics.inc_tasks("running")
        with _tracer.start_as_current_span("agent.run", attributes={"task.id": task.id, "agent.id": self.agent_id}) as span:
            try:
                result = await self._run_loop(task, start_ms)
            except Exception as exc:
                logger.exception("Unexpected error in task %s", task.id)
                span.record_exception(exc)
                result = AgentResult(task_id=task.id, status=TaskStatus.failed, error=str(exc),
                                     duration_ms=int(time.time() * 1000) - start_ms)
        self.metrics.inc_tasks(result.status.value)
        self.metrics.observe_duration((int(time.time() * 1000) - start_ms) / 1000)
        if result.steps_used:
            self.metrics.observe_steps(result.steps_used)
        return result

    async def _run_loop(self, task: AgentTask, start_ms: int) -> AgentResult:
        budget = TokenBudget(total=task.token_budget)
        tool_schemas = await self.tool_client.get_tool_schemas(self.agent_id)
        context = await self.memory.load(task.session_id)
        step_history, all_tool_calls = await self._restore_checkpoint(task.id)
        partial_output = ""
        steps_used = len(step_history) // 2

        for step in range(steps_used, task.max_steps):
            messages = build_messages(context + step_history, task.prompt)
            llm_response = await self.llm.complete(messages, tools=tool_schemas)

            if llm_response.usage:
                budget.consume(llm_response.usage.total_tokens, partial_output=partial_output)
                self.metrics.inc_tokens("prompt", llm_response.usage.prompt_tokens, llm_response.usage.model)
                self.metrics.inc_tokens("completion", llm_response.usage.completion_tokens, llm_response.usage.model)

            step_history.append(
                {"role": "assistant", "content": llm_response.content or "", "tool_calls": llm_response.tool_calls}
                if llm_response.tool_calls
                else {"role": "assistant", "content": llm_response.content}
            )

            if llm_response.finish_reason == "stop" or not llm_response.tool_calls:
                partial_output = llm_response.content
                await self._save_checkpoint(task.id, step_history, all_tool_calls)
                await self.memory.save(task.session_id, context + step_history)
                return AgentResult(task_id=task.id, status=TaskStatus.completed, output=partial_output,
                                   steps_used=step + 1, tokens_used=budget.used, tool_calls=all_tool_calls,
                                   duration_ms=int(time.time() * 1000) - start_ms)

            tool_results = await self._execute_tools(llm_response.tool_calls, task)
            all_tool_calls.extend(tool_results)
            step_history.extend(tool_result_messages(tool_results))
            await self._save_checkpoint(task.id, step_history, all_tool_calls)

        return AgentResult(task_id=task.id, status=TaskStatus.failed, output=partial_output,
                           error=f"Max steps ({task.max_steps}) exceeded", steps_used=task.max_steps,
                           tokens_used=budget.used, tool_calls=all_tool_calls,
                           duration_ms=int(time.time() * 1000) - start_ms)

    async def _execute_tools(self, tool_calls: list[dict[str, Any]], task: AgentTask) -> list[dict[str, Any]]:
        tasks = [self._invoke_one_tool(tc, task.id) for tc in tool_calls]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        output = []
        for tc, res in zip(tool_calls, results):
            fn = tc.get("function", {})
            if isinstance(res, Exception):
                self.metrics.inc_tool_calls(fn.get("name", "unknown"), "error")
                output.append({"id": tc["id"], "name": fn.get("name", ""), "error": str(res)})
            else:
                self.metrics.inc_tool_calls(fn.get("name", "unknown"), "success" if res.get("success") else "error")
                output.append({"id": tc["id"], "name": fn.get("name", ""), **res})
        return output

    async def _invoke_one_tool(self, tool_call: dict[str, Any], task_id: str) -> dict[str, Any]:
        fn = tool_call.get("function", {})
        params = json.loads(fn.get("arguments", "{}"))
        return await self.tool_client.invoke(fn.get("name", ""), self.agent_id, params, f"{task_id}:{tool_call['id']}")

    async def _save_checkpoint(self, task_id: str, step_history: list, tool_calls: list) -> None:
        key = f"checkpoint:{self.agent_id}:{task_id}"
        await self.redis.set(key, json.dumps({"step_history": step_history, "tool_calls": tool_calls}), ex=_CHECKPOINT_TTL)

    async def _restore_checkpoint(self, task_id: str) -> tuple[list, list]:
        key = f"checkpoint:{self.agent_id}:{task_id}"
        raw = await self.redis.get(key)
        if raw:
            data = json.loads(raw)
            return data["step_history"], data["tool_calls"]
        return [], []
