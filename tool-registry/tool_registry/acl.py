"""Agent-level RBAC: controls which agent may invoke which tool."""

from __future__ import annotations

import json
import os

__all__ = ["ToolACL"]

_DEFAULT_ACL: dict[str, list[str]] = {
    "agent-search": ["web_search", "vector_search"],
    "agent-code": ["code_exec", "package_search"],
    "agent-summarize": ["web_search"],
    "orchestrator": ["web_search", "vector_search", "code_exec", "package_search"],
    "test": ["web_search", "vector_search", "code_exec", "package_search"],
}


class ToolACL:
    """Load and enforce per-agent tool access control lists."""

    def __init__(self) -> None:
        raw = os.getenv("TOOL_ACL_CONFIG", "")
        if raw:
            self._acl: dict[str, list[str]] = json.loads(raw)
        else:
            self._acl = dict(_DEFAULT_ACL)

    def check(self, agent_id: str, tool_name: str) -> bool:
        """Return True if agent_id is allowed to call tool_name."""
        allowed = self._acl.get(agent_id, [])
        return tool_name in allowed

    def get_allowed_tools(self, agent_id: str) -> list[str]:
        """Return the list of tool names agent_id is permitted to invoke."""
        return list(self._acl.get(agent_id, []))
