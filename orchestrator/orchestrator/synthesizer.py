"""Synthesizer: merges sub-agent results into a cohesive final response."""

from __future__ import annotations

from typing import Any

from shared.llm_client import LLMClient

__all__ = ["Synthesizer"]

_SYSTEM_PROMPT = """You are a synthesis specialist. You receive the results of multiple sub-tasks that were executed by specialised AI agents as part of a larger user request. Your job is to merge these results into a single, coherent, well-structured final answer.

Guidelines:
- Present the information in a logical order that best serves the original request.
- Preserve important details from each sub-task result.
- Remove redundancies — do not repeat the same information multiple times.
- Use Markdown formatting: headings, bullet points, code blocks where appropriate.
- If sub-tasks failed, acknowledge the gap and work with available information.
- Do not invent information not present in the sub-task results."""


class Synthesizer:
    """Merges structured sub-agent results into a final answer using the LLM."""

    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm

    async def merge(
        self,
        original_request: str,
        step_results: list[dict[str, Any]],
    ) -> str:
        """Produce a unified answer from the step results.

        Args:
            original_request: The original user prompt.
            step_results: List of dicts with step_id, agent, output, success keys.

        Returns:
            A synthesized string answer.
        """
        results_text = self._format_results(step_results)
        user_message = (
            f"## Original request\n{original_request}\n\n"
            f"## Sub-task results\n{results_text}\n\n"
            "Please synthesise the above into a single, coherent answer."
        )

        response = await self.llm.complete(
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": user_message},
            ]
        )
        return response.content

    def _format_results(self, step_results: list[dict[str, Any]]) -> str:
        parts = []
        for result in step_results:
            status = "SUCCESS" if result.get("success") else "FAILED"
            parts.append(
                f"### Step: {result.get('step_id', 'unknown')} "
                f"(agent: {result.get('agent', 'unknown')}, status: {status})\n"
                f"{result.get('output', result.get('error', 'No output'))}"
            )
        return "\n\n".join(parts)
