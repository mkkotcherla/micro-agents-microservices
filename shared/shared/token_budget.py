"""Token budget management and tiktoken-based estimation utilities."""

from __future__ import annotations

import logging
from typing import Any

import tiktoken

__all__ = ["TokenBudget", "TokenBudgetExceeded", "estimate_tokens"]

logger = logging.getLogger(__name__)

_ENCODER_CACHE: dict[str, tiktoken.Encoding] = {}


def _get_encoder(model: str) -> tiktoken.Encoding:
    if model not in _ENCODER_CACHE:
        try:
            _ENCODER_CACHE[model] = tiktoken.encoding_for_model(model)
        except KeyError:
            _ENCODER_CACHE[model] = tiktoken.get_encoding("cl100k_base")
    return _ENCODER_CACHE[model]


def estimate_tokens(messages: list[dict[str, Any]], model: str = "gpt-4o") -> int:
    """Estimate the number of tokens consumed by a list of chat messages.

    Uses tiktoken with a per-message overhead of 4 tokens (role + framing), plus
    2 tokens for reply priming, matching the OpenAI cookbook calculation.
    """
    enc = _get_encoder(model)
    total = 2  # reply priming
    for message in messages:
        total += 4  # per-message overhead
        for key, value in message.items():
            if isinstance(value, str):
                total += len(enc.encode(value))
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, dict) and "text" in item:
                        total += len(enc.encode(item["text"]))
    return total


class TokenBudgetExceeded(Exception):
    """Raised when a task exceeds its allocated token budget."""

    def __init__(self, message: str, partial_output: str = "", tokens_used: int = 0) -> None:
        super().__init__(message)
        self.partial_output = partial_output
        self.tokens_used = tokens_used


class TokenBudget:
    """Tracks token consumption for a single agent task.

    reserved tokens are set aside for the final answer; the agent may only
    consume (total - reserved) tokens during plan-act-observe steps.
    """

    def __init__(self, total: int, reserved: int = 1024) -> None:
        if reserved >= total:
            raise ValueError("reserved must be less than total")
        self.total = total
        self.reserved = reserved
        self.used = 0

    @property
    def available(self) -> int:
        """Tokens the agent may still consume (excludes reserved headroom)."""
        return max(0, self.total - self.reserved - self.used)

    @property
    def remaining_pct(self) -> float:
        """Fraction of the usable budget remaining (0.0 – 1.0)."""
        usable = self.total - self.reserved
        if usable <= 0:
            return 0.0
        return max(0.0, (usable - self.used) / usable)

    def consume(self, tokens: int, partial_output: str = "") -> None:
        """Record token consumption; raises TokenBudgetExceeded when the budget is exhausted."""
        self.used += tokens
        if self.used >= self.total - self.reserved:
            raise TokenBudgetExceeded(
                f"Token budget exhausted: used {self.used} of {self.total} (reserved {self.reserved})",
                partial_output=partial_output,
                tokens_used=self.used,
            )
