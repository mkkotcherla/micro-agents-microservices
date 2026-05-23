"""Tool Registry client for agent-summarize."""

from __future__ import annotations

import os
from typing import Any

import httpx

__all__ = ["ToolRegistryClient"]


class ToolRegistryClient:
    """Async HTTP client for the Tool Registry service."""

    def __init__(self, base_url: str = "") -> None:
        self.base_url = base_url or os.getenv("TOOL_REGISTRY_URL", "http://localhost:8000")

    async def get_tool_schemas(self, agent_id: str) -> list[dict[str, Any]]:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(f"{self.base_url}/tools", params={"agent_id": agent_id})
            resp.raise_for_status()
            tools = resp.json()
        return [_to_openai_tool(t) for t in tools]

    async def invoke(self, tool_name: str, agent_id: str, params: dict[str, Any], idempotency_key: str = "") -> dict[str, Any]:
        payload: dict[str, Any] = {"tool_name": tool_name, "agent_id": agent_id, "params": params}
        if idempotency_key:
            payload["idempotency_key"] = idempotency_key
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(f"{self.base_url}/invoke/{tool_name}", json=payload)
            resp.raise_for_status()
            return resp.json()

    async def is_healthy(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get(f"{self.base_url}/health")
                return resp.status_code == 200
        except Exception:
            return False


def _to_openai_tool(tool: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": tool["name"],
            "description": tool["description"],
            "parameters": tool["parameters"],
        },
    }
