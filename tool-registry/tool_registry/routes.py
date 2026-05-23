"""Tool Registry HTTP endpoints."""

from __future__ import annotations

import time
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from shared.schemas import ToolDefinition, ToolInvokeRequest, ToolInvokeResult

from .acl import ToolACL
from .models import ToolModel
from .rate_limiter import RateLimiter
from .validator import validate_tool_params

router = APIRouter()
_acl = ToolACL()


def _get_session(request: Request) -> AsyncSession:
    return request.app.state.db_session_factory()


def _get_redis(request: Request):
    return request.app.state.redis


@router.post("/tools", status_code=201)
async def register_tool(
    tool: ToolDefinition,
    request: Request,
) -> dict[str, Any]:
    """Upsert a tool definition by name + version."""
    async with _get_session(request) as session:
        stmt = (
            pg_insert(ToolModel)
            .values(
                name=tool.name,
                version=tool.version,
                description=tool.description,
                parameters=tool.parameters,
                returns=tool.returns,
                endpoint=tool.endpoint,
                health_url=tool.health_url,
                auth_type=tool.auth_type.value,
                rate_limit=tool.rate_limit,
                timeout_ms=tool.timeout_ms,
                tags=tool.tags,
                enabled=True,
            )
            .on_conflict_do_update(
                index_elements=["name"],
                set_={
                    "version": tool.version,
                    "description": tool.description,
                    "parameters": tool.parameters,
                    "returns": tool.returns,
                    "endpoint": tool.endpoint,
                    "health_url": tool.health_url,
                    "auth_type": tool.auth_type.value,
                    "rate_limit": tool.rate_limit,
                    "timeout_ms": tool.timeout_ms,
                    "tags": tool.tags,
                    "enabled": True,
                },
            )
        )
        await session.execute(stmt)
        await session.commit()
    return {"registered": tool.name}


@router.get("/tools")
async def list_tools(
    request: Request,
    agent_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return all enabled tools, optionally filtered by ACL for a given agent."""
    async with _get_session(request) as session:
        result = await session.execute(select(ToolModel).where(ToolModel.enabled == True))
        tools = result.scalars().all()

    if agent_id:
        allowed = set(_acl.get_allowed_tools(agent_id))
        tools = [t for t in tools if t.name in allowed]

    return [_tool_to_dict(t) for t in tools]


@router.get("/tools/{name}")
async def get_tool(name: str, request: Request) -> dict[str, Any]:
    """Return a specific tool definition by name."""
    async with _get_session(request) as session:
        result = await session.execute(
            select(ToolModel).where(ToolModel.name == name, ToolModel.enabled == True)
        )
        tool = result.scalar_one_or_none()
    if tool is None:
        raise HTTPException(status_code=404, detail=f"Tool '{name}' not found")
    return _tool_to_dict(tool)


@router.delete("/tools/{name}", status_code=204)
async def deregister_tool(name: str, request: Request) -> None:
    """Soft-delete a tool by disabling it."""
    async with _get_session(request) as session:
        await session.execute(
            delete(ToolModel).where(ToolModel.name == name)
        )
        await session.commit()


@router.post("/invoke/{tool_name}")
async def invoke_tool(
    tool_name: str,
    body: ToolInvokeRequest,
    request: Request,
) -> ToolInvokeResult:
    """Validate params, enforce ACL and rate limits, then forward to the tool endpoint."""
    if not _acl.check(body.agent_id, tool_name):
        raise HTTPException(
            status_code=403,
            detail=f"Agent '{body.agent_id}' is not allowed to call tool '{tool_name}'",
        )

    redis = _get_redis(request)
    limiter = RateLimiter(redis)

    async with _get_session(request) as session:
        result = await session.execute(
            select(ToolModel).where(ToolModel.name == tool_name, ToolModel.enabled == True)
        )
        tool = result.scalar_one_or_none()

    if tool is None:
        raise HTTPException(status_code=404, detail=f"Tool '{tool_name}' not found")

    within_limit = await limiter.check_and_consume(body.agent_id, tool_name, tool.rate_limit)
    if not within_limit:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded for agent '{body.agent_id}' on tool '{tool_name}'",
        )

    validate_tool_params(body.params, tool.parameters)

    start = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=tool.timeout_ms / 1000) as client:
            resp = await client.post(tool.endpoint, json={"params": body.params})
            resp.raise_for_status()
            output = resp.json()
        latency_ms = int((time.monotonic() - start) * 1000)
        return ToolInvokeResult(
            tool_name=tool_name,
            success=True,
            output=output,
            latency_ms=latency_ms,
        )
    except Exception as exc:
        latency_ms = int((time.monotonic() - start) * 1000)
        return ToolInvokeResult(
            tool_name=tool_name,
            success=False,
            error=str(exc),
            latency_ms=latency_ms,
        )


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "tool-registry"}


def _tool_to_dict(tool: ToolModel) -> dict[str, Any]:
    return {
        "name": tool.name,
        "version": tool.version,
        "description": tool.description,
        "parameters": tool.parameters,
        "returns": tool.returns,
        "endpoint": tool.endpoint,
        "health_url": tool.health_url,
        "auth_type": tool.auth_type,
        "rate_limit": tool.rate_limit,
        "timeout_ms": tool.timeout_ms,
        "tags": tool.tags,
    }
