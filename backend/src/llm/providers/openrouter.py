"""
OpenRouter adapter + the `openrouter:auto-free` pseudo-entry expansion
(B-13 / FR-47 / NFR-13). Free model IDs are NEVER hardcoded: resolved at
orchestrator init by GETting the public, unauthenticated
https://openrouter.ai/api/v1/models, filtering pricing.prompt == "0", and
sorting by context_length descending. If that endpoint requires auth or
fails, the chain degrades silently to whatever rung follows (Groq, per the
default LLM_CHAIN order).
"""
from __future__ import annotations

import httpx

from src.llm.providers.openai_compat import OpenAICompatProvider
from src.observability.logger import get_logger, log_event

logger = get_logger("llm.providers.openrouter")

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_MODELS_URL = f"{OPENROUTER_BASE_URL}/models"


async def resolve_auto_free_model(*, timeout: float = 15.0) -> str | None:
    """Returns the best free model id, or None if resolution fails (chain degrades)."""
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(OPENROUTER_MODELS_URL)
        if resp.status_code != 200:
            log_event(logger, 30, "openrouter_models_fetch_failed", status=resp.status_code)
            return None
        data = resp.json().get("data", [])
        free = [
            m for m in data
            if str(m.get("pricing", {}).get("prompt", "")) == "0"
        ]
        if not free:
            log_event(logger, 30, "openrouter_no_free_models_found")
            return None
        free.sort(key=lambda m: m.get("context_length") or 0, reverse=True)
        chosen = free[0]["id"]
        log_event(logger, 20, "openrouter_auto_free_resolved", model=chosen, candidates=len(free))
        return chosen
    except httpx.HTTPError as exc:
        log_event(logger, 30, "openrouter_models_fetch_error", error=str(exc))
        return None


def make_openrouter_provider(model: str, api_key: str | None) -> OpenAICompatProvider:
    # OpenRouter's free tier works with an empty/omitted key for some models,
    # but most require at least a (possibly key-less) Authorization header
    # convention; api_key may be None and the call will 401 -- treated the
    # same as ProviderUnavailable via the base class is_configured() check
    # EXCEPT auto-free is allowed to try keyless since the models endpoint
    # itself needs no auth. We still require OPENROUTER_API_KEY to actually
    # call chat/completions, matching FR-47's "requires >=1 verified key" note.
    return OpenAICompatProvider(
        name="openrouter", model=model, base_url=OPENROUTER_BASE_URL, api_key=api_key,
        extra_headers={"HTTP-Referer": "https://localhost", "X-Title": "AI-Scrapper"},
        context_limit=32_000,
    )
