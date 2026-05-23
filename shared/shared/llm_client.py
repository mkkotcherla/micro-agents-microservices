"""Model-agnostic LLM client with circuit breaker, retry logic, and fallback model support."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from typing import Any

from circuitbreaker import circuit
from openai import AsyncOpenAI, APIStatusError, RateLimitError
from tenacity import retry, stop_after_attempt, wait_exponential_jitter

__all__ = ["LLMClient", "LLMResponse", "Usage"]

logger = logging.getLogger(__name__)


@dataclass
class Usage:
    """Token usage for a single LLM call."""

    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    model: str


@dataclass
class LLMResponse:
    """Structured response from the LLM."""

    content: str
    finish_reason: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    usage: Usage | None = None


class LLMClient:
    """Async OpenAI client with circuit breaker, exponential-jitter retry, and model fallback.

    On RateLimitError or APIStatusError the client cycles through fallback_models before
    raising. The circuit breaker opens after 5 consecutive failures and recovers after 30 s.
    """

    def __init__(
        self,
        model: str = "",
        timeout: int = 30,
        fallback_models: list[str] | None = None,
    ) -> None:
        self.model = model or os.getenv("OPENAI_MODEL", "gpt-4o")
        self.timeout = timeout
        self.fallback_models: list[str] = fallback_models or [
            m.strip()
            for m in os.getenv("FALLBACK_MODELS", "gpt-4o-mini").split(",")
            if m.strip()
        ]
        self._client = AsyncOpenAI(
            api_key=os.getenv("OPENAI_API_KEY"),
            timeout=timeout,
        )

    @circuit(failure_threshold=5, recovery_timeout=30)
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential_jitter(initial=1, max=15),
        reraise=True,
    )
    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model: str | None = None,
    ) -> LLMResponse:
        """Send messages to the LLM and return a structured response.

        Falls back through self.fallback_models if rate-limited or the primary model errors.
        """
        models_to_try = [model or self.model] + self.fallback_models
        last_exc: Exception | None = None

        for attempt_model in models_to_try:
            try:
                return await self._call_once(messages, tools, attempt_model)
            except (RateLimitError, APIStatusError) as exc:
                logger.warning("Model %s failed (%s), trying next", attempt_model, exc)
                last_exc = exc

        raise last_exc or RuntimeError("All LLM models exhausted")

    async def _call_once(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        model: str,
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {"model": model, "messages": messages}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        response = await self._client.chat.completions.create(**kwargs)
        choice = response.choices[0]

        raw_tool_calls: list[dict[str, Any]] = []
        if choice.message.tool_calls:
            for tc in choice.message.tool_calls:
                raw_tool_calls.append(
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                )

        usage = None
        if response.usage:
            usage = Usage(
                prompt_tokens=response.usage.prompt_tokens,
                completion_tokens=response.usage.completion_tokens,
                total_tokens=response.usage.total_tokens,
                model=model,
            )

        return LLMResponse(
            content=choice.message.content or "",
            finish_reason=choice.finish_reason or "stop",
            tool_calls=raw_tool_calls,
            usage=usage,
        )
