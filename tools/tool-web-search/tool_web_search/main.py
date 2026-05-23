"""Web search tool FastAPI service — self-registers on startup."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .search import web_search

_TOOL_DEF = {
    "name": "web_search",
    "version": "1.0.0",
    "description": "Search the web using DuckDuckGo and return ranked results.",
    "parameters": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "The search query"},
            "num_results": {
                "type": "integer",
                "description": "Number of results to return (1-20)",
                "default": 5,
                "minimum": 1,
                "maximum": 20,
            },
        },
        "required": ["query"],
    },
    "returns": {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "title": {"type": "string"},
                "snippet": {"type": "string"},
            },
        },
    },
    "endpoint": os.getenv("SELF_URL", "http://tool-web-search:8100") + "/invoke",
    "health_url": os.getenv("SELF_URL", "http://tool-web-search:8100") + "/health",
    "auth_type": "none",
    "rate_limit": 30,
    "timeout_ms": 15000,
    "tags": ["search", "web"],
}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Register this tool with the Tool Registry on startup."""
    registry_url = os.getenv("TOOL_REGISTRY_URL", "http://localhost:8000")
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(f"{registry_url}/tools", json=_TOOL_DEF)
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning("Tool self-registration failed: %s", exc)
    yield


app = FastAPI(title="Tool: Web Search", version="1.0.0", lifespan=lifespan)


class InvokeRequest(BaseModel):
    """Invocation payload from the Tool Registry."""

    params: dict[str, Any]


@app.post("/invoke")
async def invoke(body: InvokeRequest) -> list[dict[str, Any]]:
    """Execute a web search and return the results."""
    query = body.params.get("query")
    if not query:
        raise HTTPException(status_code=422, detail="'query' param is required")
    num_results = int(body.params.get("num_results", 5))
    results = await web_search(query, num_results)
    return [{"url": r.url, "title": r.title, "snippet": r.snippet} for r in results]


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "tool": "web_search"}
