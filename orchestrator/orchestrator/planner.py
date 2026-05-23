"""LLM-based task DAG decomposition."""

from __future__ import annotations

import json
import logging
from typing import Any

from shared.llm_client import LLMClient

__all__ = ["Planner"]

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """You are a task decomposition specialist. Given a user request, decompose it into a directed acyclic graph (DAG) of sub-tasks, each assigned to the most appropriate agent.

Available agents:
- agent-search: web search, research, information retrieval
- agent-summarize: summarizing long texts, documents, or multiple sources
- agent-code: writing, executing, and debugging code

Return ONLY a valid JSON array. Each element must have:
- "id": unique string identifier (e.g. "step_1")
- "agent": one of ["agent-search", "agent-summarize", "agent-code"]
- "task": clear description of what this step should do
- "deps": array of step ids this step depends on (empty array [] for independent steps)

Example output:
[
  {"id": "step_1", "agent": "agent-search", "task": "Search for recent AI benchmarks", "deps": []},
  {"id": "step_2", "agent": "agent-summarize", "task": "Summarise the search results", "deps": ["step_1"]}
]

Do not include any text outside the JSON array."""


class Planner:
    """Decomposes a user request into an executable task DAG via LLM."""

    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm

    async def decompose(self, user_request: str) -> list[dict[str, Any]]:
        """Call the LLM to produce a JSON task DAG from the user request.

        Returns a validated list of step dicts with id, agent, task, deps fields.
        """
        response = await self.llm.complete(
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": user_request},
            ]
        )

        content = response.content.strip()
        if content.startswith("```"):
            content = content.split("```")[1]
            if content.startswith("json"):
                content = content[4:]

        try:
            plan = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Planner returned invalid JSON: {exc}\nContent: {content[:500]}") from exc

        if not isinstance(plan, list):
            raise ValueError(f"Planner must return a JSON array, got: {type(plan)}")

        return [self._validate_step(step, i) for i, step in enumerate(plan)]

    def _validate_step(self, step: Any, index: int) -> dict[str, Any]:
        if not isinstance(step, dict):
            raise ValueError(f"Step {index} must be a dict, got {type(step)}")
        required = {"id", "agent", "task", "deps"}
        missing = required - set(step.keys())
        if missing:
            raise ValueError(f"Step {index} missing fields: {missing}")
        valid_agents = {"agent-search", "agent-summarize", "agent-code"}
        if step["agent"] not in valid_agents:
            raise ValueError(f"Step {index} has unknown agent '{step['agent']}'; must be one of {valid_agents}")
        if not isinstance(step["deps"], list):
            raise ValueError(f"Step {index} 'deps' must be a list")
        return step
