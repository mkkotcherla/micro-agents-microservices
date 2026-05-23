"""Prometheus metrics definitions for the micro-agents platform."""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

__all__ = [
    "agent_tasks_total",
    "agent_task_duration_seconds",
    "agent_llm_tokens_total",
    "agent_tool_calls_total",
    "agent_steps_per_task",
    "orchestrator_queue_depth",
    "AgentMetrics",
]

agent_tasks_total = Counter(
    "agent_tasks_total",
    "Total number of agent tasks by status",
    ["agent_id", "status"],
)

agent_task_duration_seconds = Histogram(
    "agent_task_duration_seconds",
    "Wall-clock time from task start to completion",
    ["agent_id"],
    buckets=[0.5, 1, 2, 5, 10, 30, 60, 120],
)

agent_llm_tokens_total = Counter(
    "agent_llm_tokens_total",
    "Cumulative LLM tokens by agent, type (prompt|completion), and model",
    ["agent_id", "token_type", "model"],
)

agent_tool_calls_total = Counter(
    "agent_tool_calls_total",
    "Tool invocations by agent, tool name, and outcome",
    ["agent_id", "tool_name", "status"],
)

agent_steps_per_task = Histogram(
    "agent_steps_per_task",
    "Number of plan-act-observe steps per completed task",
    ["agent_id"],
    buckets=[1, 2, 3, 5, 8, 10, 15, 20, 25],
)

orchestrator_queue_depth = Gauge(
    "orchestrator_queue_depth",
    "Number of tasks currently queued in the orchestrator",
)


class AgentMetrics:
    """Pre-labelled metric accessors for a specific agent instance."""

    def __init__(self, agent_id: str) -> None:
        self.agent_id = agent_id

    def inc_tasks(self, status: str) -> None:
        agent_tasks_total.labels(agent_id=self.agent_id, status=status).inc()

    def observe_duration(self, seconds: float) -> None:
        agent_task_duration_seconds.labels(agent_id=self.agent_id).observe(seconds)

    def inc_tokens(self, token_type: str, count: int, model: str) -> None:
        agent_llm_tokens_total.labels(
            agent_id=self.agent_id, token_type=token_type, model=model
        ).inc(count)

    def inc_tool_calls(self, tool_name: str, status: str) -> None:
        agent_tool_calls_total.labels(
            agent_id=self.agent_id, tool_name=tool_name, status=status
        ).inc()

    def observe_steps(self, steps: int) -> None:
        agent_steps_per_task.labels(agent_id=self.agent_id).observe(steps)
