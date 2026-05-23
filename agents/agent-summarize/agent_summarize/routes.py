"""Agent Summarize HTTP endpoints."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
from starlette.responses import Response

from shared.schemas import AgentTask, AgentResult, TaskStatus

router = APIRouter()
_AGENT_ID = "agent-summarize"
_SYNC_TIMEOUT = 30


@router.post("/run", response_model=AgentResult)
async def run_sync(task_in: AgentTask, request: Request) -> AgentResult:
    try:
        return await asyncio.wait_for(request.app.state.runner.run(task_in), timeout=_SYNC_TIMEOUT)
    except asyncio.TimeoutError:
        raise HTTPException(status_code=504, detail=f"Task exceeded {_SYNC_TIMEOUT}s timeout")


@router.post("/tasks", status_code=202)
async def run_async(task_in: AgentTask, request: Request) -> dict[str, str]:
    await request.app.state.redis.set(
        f"task_status:{task_in.id}",
        json.dumps({"status": TaskStatus.pending.value, "task_id": task_in.id}),
        ex=86400,
    )
    await request.app.state.kafka_producer.send("agent.tasks.summarize", value=task_in.model_dump(mode="json"))
    return {"task_id": task_in.id, "status": "pending"}


@router.get("/tasks/{task_id}")
async def get_task_status(task_id: str, request: Request) -> dict[str, Any]:
    raw = await request.app.state.redis.get(f"task_status:{task_id}")
    if not raw:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")
    return json.loads(raw)


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "agent_id": _AGENT_ID}


@router.get("/ready")
async def ready(request: Request) -> Response:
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
    return Response(
        content=json.dumps({"status": overall, "dependencies": deps}),
        status_code=200 if overall == "ok" else 503,
        media_type="application/json",
    )


@router.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
