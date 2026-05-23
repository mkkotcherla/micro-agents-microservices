#!/usr/bin/env python3
"""Seed the Tool Registry with default tool definitions on local startup."""

from __future__ import annotations

import asyncio
import os
import sys

import httpx

TOOL_REGISTRY_URL = os.getenv("TOOL_REGISTRY_URL", "http://localhost:8000")

TOOLS = [
    {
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
        "endpoint": "http://localhost:8100/invoke",
        "health_url": "http://localhost:8100/health",
        "auth_type": "none",
        "rate_limit": 30,
        "timeout_ms": 15000,
        "tags": ["search", "web"],
    },
    {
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
        "endpoint": "http://localhost:8101/invoke",
        "health_url": "http://localhost:8101/health",
        "auth_type": "none",
        "rate_limit": 20,
        "timeout_ms": 35000,
        "tags": ["code", "execution", "sandbox"],
    },
    {
        "name": "vector_search",
        "version": "1.0.0",
        "description": "Search the agent's long-term vector memory for semantically similar content.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Semantic search query"},
                "top_k": {
                    "type": "integer",
                    "description": "Number of results to return (1-10)",
                    "default": 3,
                    "minimum": 1,
                    "maximum": 10,
                },
            },
            "required": ["query"],
        },
        "returns": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "content": {"type": "string"},
                    "score": {"type": "number"},
                    "session_id": {"type": "string"},
                },
            },
        },
        "endpoint": "http://localhost:8102/invoke",
        "health_url": "http://localhost:8102/health",
        "auth_type": "none",
        "rate_limit": 60,
        "timeout_ms": 5000,
        "tags": ["memory", "vector", "semantic"],
    },
]


async def seed() -> None:
    print(f"Seeding tool registry at {TOOL_REGISTRY_URL}...")
    success_count = 0
    fail_count = 0

    async with httpx.AsyncClient(timeout=15) as client:
        for tool in TOOLS:
            try:
                resp = await client.post(f"{TOOL_REGISTRY_URL}/tools", json=tool)
                resp.raise_for_status()
                print(f"  ✓ {tool['name']} v{tool['version']}")
                success_count += 1
            except httpx.ConnectError:
                print(f"  ✗ {tool['name']} — cannot connect to {TOOL_REGISTRY_URL} (is it running?)")
                fail_count += 1
            except Exception as exc:
                print(f"  ✗ {tool['name']} — {exc}")
                fail_count += 1

    print(f"\nSeeding complete: {success_count} succeeded, {fail_count} failed")
    if fail_count > 0:
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(seed())
