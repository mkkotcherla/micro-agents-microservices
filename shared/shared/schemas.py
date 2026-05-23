"""Core Pydantic v2 schemas shared across all agent microservices."""

from __future__ import annotations

import uuid
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, model_validator

__all__ = [
    "TaskStatus",
    "AgentTask",
    "AgentResult",
    "ToolDefinition",
    "ToolInvokeRequest",
    "ToolInvokeResult",
]


class TaskStatus(str, Enum):
    """Lifecycle states for an agent task."""

    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"


class AgentTask(BaseModel):
    """Represents a unit of work dispatched to an agent."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    prompt: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    max_steps: int = Field(default=10, ge=1, le=50)
    token_budget: int = Field(default=8192, ge=256, le=128000)

    model_config = {"json_schema_extra": {"examples": [{"prompt": "Summarise the latest AI news"}]}}


class AgentResult(BaseModel):
    """The outcome of an agent task execution."""

    task_id: str
    status: TaskStatus
    output: str = ""
    steps_used: int = 0
    tokens_used: int = 0
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    error: str | None = None
    duration_ms: int = 0


class AuthType(str, Enum):
    """Authentication schemes supported by tools."""

    none = "none"
    bearer = "bearer"
    api_key = "api_key"
    mtls = "mtls"


class ToolDefinition(BaseModel):
    """Describes a tool registered in the Tool Registry."""

    name: str
    version: str = "1.0.0"
    description: str
    parameters: dict[str, Any]  # JSON Schema object
    returns: dict[str, Any]  # JSON Schema object
    endpoint: str  # e.g., http://tool-web-search:8100/invoke
    health_url: str  # e.g., http://tool-web-search:8100/health
    auth_type: AuthType = AuthType.none
    rate_limit: int = Field(default=60, description="Requests per minute per agent")
    timeout_ms: int = Field(default=10000, ge=100, le=120000)
    tags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_endpoint_scheme(self) -> "ToolDefinition":
        if not self.endpoint.startswith(("http://", "https://")):
            raise ValueError("endpoint must start with http:// or https://")
        return self


class ToolInvokeRequest(BaseModel):
    """Payload sent by an agent to invoke a registered tool."""

    tool_name: str
    agent_id: str
    params: dict[str, Any]
    idempotency_key: str = Field(default_factory=lambda: str(uuid.uuid4()))


class ToolInvokeResult(BaseModel):
    """Result returned by the tool registry after tool invocation."""

    tool_name: str
    success: bool
    output: Any = None
    error: str | None = None
    latency_ms: int = 0
