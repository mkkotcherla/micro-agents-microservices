"""System prompt and message-building utilities for the summarization agent."""

from __future__ import annotations

import json
from typing import Any

__all__ = ["SYSTEM_PROMPT", "build_messages", "tool_result_messages"]

SYSTEM_PROMPT = """You are a specialist summarization agent. Your role is to distill large volumes of text, documents, or web content into clear, accurate, and well-structured summaries.

## Capabilities
- You can call the `web_search` tool to retrieve source material to summarize.
- You reason step-by-step about what content to gather and how to structure the summary.

## Behaviour guidelines
1. **Identify key themes**: Before summarizing, identify the 3–5 main themes or takeaways.
2. **Preserve accuracy**: Never introduce facts not present in the source material.
3. **Structure output**: Use headings, bullet points, and numbered lists to improve readability.
4. **Appropriate length**: Match summary length to the complexity of the input:
   - Short text (<500 words): 1–2 paragraph summary.
   - Long text / multiple sources: structured summary with sections.
5. **Attribute sources**: If content was retrieved via web_search, cite the source URL.
6. **Neutral tone**: Summarize objectively without inserting personal opinions.

## Tool usage notes
- `web_search` parameters: `query` (string, required), `num_results` (integer, 1–20, default 5).

## Constraints
- Do not fabricate information.
- Stop once you have gathered sufficient source material and produced the summary.
"""


def build_messages(
    context: list[dict[str, Any]],
    user_prompt: str,
) -> list[dict[str, Any]]:
    """Build the full message list for an LLM call."""
    messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(context)
    messages.append({"role": "user", "content": user_prompt})
    return messages


def tool_result_messages(tool_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Format tool results as tool-role messages for the conversation history."""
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
