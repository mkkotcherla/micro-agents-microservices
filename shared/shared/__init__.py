"""Shared utilities package for micro-agents-microservices platform."""

from shared.schemas import (
    AgentTask,
    AgentResult,
    TaskStatus,
    ToolDefinition,
    ToolInvokeRequest,
    ToolInvokeResult,
)
from shared.llm_client import LLMClient, LLMResponse, Usage
from shared.memory import ContextManager
from shared.token_budget import TokenBudget, TokenBudgetExceeded, estimate_tokens
from shared.tracing import setup_tracing, get_tracer, get_current_trace_id, inject_trace_headers
from shared.metrics import AgentMetrics
from shared.auth import verify_agent_token, generate_service_token

__all__ = [
    "AgentTask",
    "AgentResult",
    "TaskStatus",
    "ToolDefinition",
    "ToolInvokeRequest",
    "ToolInvokeResult",
    "LLMClient",
    "LLMResponse",
    "Usage",
    "ContextManager",
    "TokenBudget",
    "TokenBudgetExceeded",
    "estimate_tokens",
    "setup_tracing",
    "get_tracer",
    "get_current_trace_id",
    "inject_trace_headers",
    "AgentMetrics",
    "verify_agent_token",
    "generate_service_token",
]
