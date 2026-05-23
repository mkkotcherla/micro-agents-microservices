"""DuckDuckGo web search wrapper."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from duckduckgo_search import AsyncDDGS

__all__ = ["web_search", "SearchResult"]


@dataclass
class SearchResult:
    """A single search result entry."""

    url: str
    title: str
    snippet: str


async def web_search(query: str, num_results: int = 5) -> list[SearchResult]:
    """Perform an async DuckDuckGo search and return structured results.

    Falls back to SerpAPI if SERPAPI_KEY is set in the environment and DDG returns
    no results — useful for queries that DuckDuckGo throttles.
    """
    num_results = max(1, min(num_results, 20))
    results: list[SearchResult] = []

    try:
        async with AsyncDDGS() as ddgs:
            async for r in ddgs.text(query, max_results=num_results):
                results.append(
                    SearchResult(
                        url=r.get("href", ""),
                        title=r.get("title", ""),
                        snippet=r.get("body", ""),
                    )
                )
    except Exception:
        pass

    if not results:
        serpapi_key = os.getenv("SERPAPI_KEY", "")
        if serpapi_key:
            results = await _serpapi_search(query, num_results, serpapi_key)

    return results


async def _serpapi_search(
    query: str, num_results: int, api_key: str
) -> list[SearchResult]:
    import httpx

    params: dict[str, Any] = {
        "q": query,
        "num": num_results,
        "api_key": api_key,
        "engine": "google",
    }
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get("https://serpapi.com/search", params=params)
        resp.raise_for_status()
        data = resp.json()

    return [
        SearchResult(
            url=item.get("link", ""),
            title=item.get("title", ""),
            snippet=item.get("snippet", ""),
        )
        for item in data.get("organic_results", [])[:num_results]
    ]
