"""Code execution tool FastAPI service — self-registers on startup."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .executor import execute

_TOOL_DEF = {
    "name": "code_exec",
    "version": "1.0.0",
    "description": "Execute Python or JavaScript code in a sandboxed subprocess.",
    "parameters": {
        "type": "object",
        "properties": {
            "code": {"type": "string", "description": "Source code to execute"},
            "language": {
                "type": "string",
                "enum": ["python", "javascript"],
                "description": "Programming language",
            },
            "timeout": {
                "type": "integer",
                "description": "Execution timeout in seconds (max 30)",
                "default": 10,
                "minimum": 1,
                "maximum": 30,
            },
        },
        "required": ["code", "language"],
    },
    "returns": {
        "type": "object",
        "properties": {
            "stdout": {"type": "string"},
            "stderr": {"type": "string"},
            "exit_code": {"type": "integer"},
            "timed_out": {"type": "boolean"},
        },
    },
    "endpoint": os.getenv("SELF_URL", "http://tool-code-exec:8101") + "/invoke",
    "health_url": os.getenv("SELF_URL", "http://tool-code-exec:8101") + "/health",
    "auth_type": "none",
    "rate_limit": 20,
    "timeout_ms": 35000,
    "tags": ["code", "execution", "sandbox"],
}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    registry_url = os.getenv("TOOL_REGISTRY_URL", "http://localhost:8000")
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(f"{registry_url}/tools", json=_TOOL_DEF)
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning("Tool self-registration failed: %s", exc)
    yield


app = FastAPI(title="Tool: Code Exec", version="1.0.0", lifespan=lifespan)


class InvokeRequest(BaseModel):
    params: dict[str, Any]


@app.post("/invoke")
async def invoke(body: InvokeRequest) -> dict[str, Any]:
    """Execute code and return stdout/stderr/exit_code/timed_out."""
    code = body.params.get("code")
    language = body.params.get("language")
    if not code or not language:
        raise HTTPException(status_code=422, detail="'code' and 'language' are required")

    timeout = min(int(body.params.get("timeout", 10)), 30)
    result = await execute(code, language, timeout)
    return {
        "stdout": result.stdout,
        "stderr": result.stderr,
        "exit_code": result.exit_code,
        "timed_out": result.timed_out,
    }


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "tool": "code_exec"}
