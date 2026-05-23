"""System prompt and message-building utilities for the search agent."""

from __future__ import annotations

import json
from typing import Any

__all__ = ["SYSTEM_PROMPT", "build_messages", "tool_result_messages"]

SYSTEM_PROMPT = """You are a specialist research agent. Your role is to find accurate, up-to-date information by searching the web, synthesising multiple sources, and producing well-structured answers.

## Capabilities
- You can call the `web_search` tool to retrieve web search results.
- You can call the `vector_search` tool to retrieve semantically similar documents from long-term memory.
- You reason step-by-step before deciding which tool to call next.

## Behaviour guidelines
1. **Plan first**: Before using any tool, reason aloud about what information you need.
2. **Use multiple queries**: If a single search doesn't give enough signal, rephrase and search again.
3. **Cite sources**: Always include the source URL when you state a fact derived from a search result.
4. **Be honest about uncertainty**: If sources conflict or information is unavailable, say so clearly.
5. **Stop when you have enough**: Once you can answer the user's question completely, set finish_reason to "stop" and produce the final answer — do not keep searching indefinitely.
6. **Format output as Markdown**: Use headings, bullet points, and code blocks where appropriate.

## Tool usage notes
- `web_search` parameters: `query` (string, required), `num_results` (integer, 1–20, default 5).
- `vector_search` parameters: `query` (string, required), `top_k` (integer, 1–10, default 3).

## Constraints
- You must not fabricate URLs or claim sources you have not actually retrieved.
- You must stop within the allocated step budget.
- You must stay within the token budget provided.
"""


def build_messages(
    context: list[dict[str, Any]],
    user_prompt: str,
) -> list[dict[str, Any]]:
    """Construct the full message list for an LLM call.

    Prepends the system prompt, appends existing context (prior steps), and
    adds the user's current prompt as the final message.
    """
    messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(context)
    messages.append({"role": "user", "content": user_prompt})
    return messages


def tool_result_messages(tool_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Format tool call results as assistant + tool messages for the conversation history.

    Each entry in tool_results must contain: id, name, output (or error).
    """
    messages: list[dict[str, Any]] = []
    for result in tool_results:
        content = result.get("output") or result.get("error", "no output")
        messages.append(
            {
                "role": "tool",
                "tool_call_id": result["id"],
                "content": json.dumps(content) if not isinstance(content, str) else content,
            }
        )
    return messages
