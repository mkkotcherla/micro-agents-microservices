"""Supervisor: retries, timeouts, escalation, and DLQ for individual DAG steps."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any

import httpx
from aiokafka import AIOKafkaProducer

__all__ = ["Supervisor", "SupervisorEscalation", "StepResult"]

logger = logging.getLogger(__name__)

_AGENT_URLS = {
    "agent-search": os.getenv("AGENT_SEARCH_URL", "http://agent-search:8001"),
    "agent-summarize": os.getenv("AGENT_SUMMARIZE_URL", "http://agent-summarize:8002"),
    "agent-code": os.getenv("AGENT_CODE_URL", "http://agent-code:8003"),
}
_MAX_RETRIES = 3
_STEP_TIMEOUT = 60


class SupervisorEscalation(Exception):
    """Raised when a step exhausts all retries and must be sent to the DLQ."""


@dataclass
class StepResult:
    """Result from a single step dispatch."""

    step_id: str
    agent: str
    output: str
    success: bool
    error: str | None = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)


class Supervisor:
    """Dispatches a step to the appropriate agent with retry and timeout logic."""

    def __init__(self, producer: AIOKafkaProducer) -> None:
        self.producer = producer

    async def dispatch(self, step: dict[str, Any], context: dict[str, Any]) -> StepResult:
        """Dispatch a step with up to 3 retries (1s, 2s, 4s backoff).

        Injects outputs from completed dependency steps into the task prompt.
        On exhausted retries, publishes to DLQ and raises SupervisorEscalation.
        """
        enriched_prompt = self._enrich_prompt(step, context)
        task_payload = {
            "id": f"{step['id']}_{context.get('session_id', 'unknown')}",
            "session_id": context.get("session_id", ""),
            "prompt": enriched_prompt,
            "max_steps": 10,
            "token_budget": 8192,
        }

        agent = step["agent"]
        base_url = _AGENT_URLS.get(agent)
        if not base_url:
            raise SupervisorEscalation(f"No URL configured for agent '{agent}'")

        last_exc: Exception | None = None
        for attempt in range(_MAX_RETRIES):
            if attempt > 0:
                await asyncio.sleep(2 ** (attempt - 1))
            try:
                result = await self._call_agent(base_url, task_payload)
                return StepResult(
                    step_id=step["id"],
                    agent=agent,
                    output=result.get("output", ""),
                    success=result.get("status") == "completed",
                    tool_calls=result.get("tool_calls", []),
                )
            except Exception as exc:
                logger.warning("Step '%s' attempt %d failed: %s", step["id"], attempt + 1, exc)
                last_exc = exc

        dlq_payload = {
            "step": step,
            "context": context,
            "error": str(last_exc),
            "retry_count": _MAX_RETRIES,
        }
        await self.producer.send(
            "agent.tasks.dlq",
            value=json.dumps(dlq_payload).encode("utf-8"),
        )
        raise SupervisorEscalation(
            f"Step '{step['id']}' failed after {_MAX_RETRIES} retries: {last_exc}"
        ) from last_exc

    async def _call_agent(self, base_url: str, task: dict[str, Any]) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=_STEP_TIMEOUT) as client:
            resp = await client.post(f"{base_url}/run", json=task)
            resp.raise_for_status()
            return resp.json()

    def _enrich_prompt(self, step: dict[str, Any], context: dict[str, Any]) -> str:
        """Inject outputs from upstream steps into this step's task description."""
        base = step["task"]
        dep_outputs = []
        for dep_id in step.get("deps", []):
            dep_result = context.get("results", {}).get(dep_id)
            if dep_result:
                dep_outputs.append(f"[Output from step {dep_id}]:\n{dep_result}")
        if dep_outputs:
            return base + "\n\n## Context from previous steps\n" + "\n\n".join(dep_outputs)
        return base
