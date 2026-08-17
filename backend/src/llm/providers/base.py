"""Provider adapter interface (B-13). Every provider (Gemini, Groq, OpenRouter,
any OpenAI-compatible endpoint) implements this shape so orchestrator.py never
knows which one served a call."""
from __future__ import annotations

from dataclasses import dataclass


class ProviderError(RuntimeError):
    pass


class RateLimited(ProviderError):
    """HTTP 429. Caller applies exponential backoff + jitter then retries/falls through."""


class ContextOverflow(ProviderError):
    """HTTP 413 or an explicit context-length error from the provider."""


class ProviderUnavailable(ProviderError):
    """No credential configured for this provider -- skip the rung, don't fail the record."""


@dataclass
class ProviderResponse:
    text: str
    latency_ms: float
    http_status: int | None = None


class Provider:
    name: str = "base"
    model: str = ""

    def is_configured(self) -> bool:  # pragma: no cover - overridden
        raise NotImplementedError

    async def complete(self, *, system_prompt: str, user_prompt: str, timeout: float) -> ProviderResponse:
        """
        Raises RateLimited / ContextOverflow / ProviderError on failure.
        Returns the raw text response (expected to be a JSON object) on success.
        """
        raise NotImplementedError
