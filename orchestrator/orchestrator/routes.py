"""Orchestrator HTTP endpoints."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
from pydantic import BaseModel
from starlette.responses import Response

router = APIRouter()


class RunRequest(BaseModel):
    prompt: str
    session_id: str = ""


class RunResponse(BaseModel):
    session_id: str
    output: str


@router.post("/run", response_model=RunResponse)
async def run(body: RunRequest, request: Request) -> RunResponse:
    """Execute a multi-agent task and return the synthesized result."""
    session_id = body.session_id or str(uuid.uuid4())
    orchestrator = request.app.state.orchestrator
    try:
        output = await asyncio.wait_for(
            orchestrator.execute(body.prompt, session_id), timeout=300
        )
    except asyncio.TimeoutError:
        raise HTTPException(status_code=504, detail="Orchestration timed out after 300s")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    return RunResponse(session_id=session_id, output=output)


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "orchestrator"}


@router.get("/ready")
async def ready(request: Request) -> dict[str, Any]:
    return {"status": "ok"}


@router.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
