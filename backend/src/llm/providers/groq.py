from __future__ import annotations

from src.llm.providers.openai_compat import OpenAICompatProvider

GROQ_BASE_URL = "https://api.groq.com/openai/v1"

# Rough context windows for priority truncation (B-15) -- char/4 token estimate.
CONTEXT_LIMITS = {
    "llama-3.3-70b-versatile": 128_000,
    "llama-3.1-8b-instant": 128_000,
}


def make_groq_provider(model: str, api_key: str | None) -> OpenAICompatProvider:
    return OpenAICompatProvider(
        name="groq", model=model, base_url=GROQ_BASE_URL, api_key=api_key,
        context_limit=CONTEXT_LIMITS.get(model, 32_000),
    )
