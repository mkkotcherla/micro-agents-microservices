"""Agent Search HTTP endpoints."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
from starlette.responses import Response

from shared.schemas import AgentTask, AgentResult, TaskStatus

router = APIRouter()

_AGENT_ID = "agent-search"
_SYNC_TIMEOUT = 30


@router.post("/run", response_model=AgentResult)
async def run_sync(task_in: AgentTask, request: Request) -> AgentResult:
    """Execute a task synchronously (max 30 s)."""
    runner = request.app.state.runner
    try:
        result = await asyncio.wait_for(runner.run(task_in), timeout=_SYNC_TIMEOUT)
    except asyncio.TimeoutError:
        raise HTTPException(status_code=504, detail=f"Task exceeded {_SYNC_TIMEOUT}s timeout")
    return result


@router.post("/tasks", status_code=202)
async def run_async(task_in: AgentTask, request: Request) -> dict[str, str]:
    """Publish a task to Kafka for async execution; return task_id immediately."""
    producer = request.app.state.kafka_producer
    redis = request.app.state.redis

    task_id = task_in.id
    await redis.set(
        f"task_status:{task_id}",
        json.dumps({"status": TaskStatus.pending.value, "task_id": task_id}),
        ex=86400,
    )
    await producer.send(
        "agent.tasks.search",
        value=task_in.model_dump(mode="json"),
    )
    return {"task_id": task_id, "status": "pending"}


@router.get("/tasks/{task_id}")
async def get_task_status(task_id: str, request: Request) -> dict[str, Any]:
    """Poll task status from Redis."""
    redis = request.app.state.redis
    raw = await redis.get(f"task_status:{task_id}")
    if not raw:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")
    return json.loads(raw)


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "agent_id": _AGENT_ID}


@router.get("/ready")
async def ready(request: Request) -> dict[str, Any]:
    """Readiness probe: checks Redis ping and Tool Registry reachability."""
    deps: dict[str, str] = {}

    try:
        await request.app.state.redis.ping()
        deps["redis"] = "ok"
    except Exception as exc:
        deps["redis"] = f"error: {exc}"

    try:
        healthy = await request.app.state.tool_client.is_healthy()
        deps["tool_registry"] = "ok" if healthy else "degraded"
    except Exception as exc:
        deps["tool_registry"] = f"error: {exc}"

    overall = "ok" if all(v == "ok" for v in deps.values()) else "degraded"
    status_code = 200 if overall == "ok" else 503
    return Response(
        content=json.dumps({"status": overall, "dependencies": deps}),
        status_code=status_code,
        media_type="application/json",
    )


@router.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
