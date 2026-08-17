"""Gemini adapter (B-13). Gemini's REST shape differs from OpenAI-compat, so
it gets its own small adapter rather than reusing openai_compat.py."""
from __future__ import annotations

import time

import httpx

from src.llm.providers.base import ContextOverflow, Provider, ProviderResponse, ProviderUnavailable, RateLimited

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

# Free-tier context windows (input); used for B-15 priority truncation.
CONTEXT_LIMITS = {
    "gemini-2.5-flash": 1_000_000,
    "gemini-2.5-flash-lite": 1_000_000,
}


class GeminiProvider(Provider):
    def __init__(self, *, model: str, api_key: str | None):
        self.name = "gemini"
        self.model = model
        self.api_key = api_key
        self.context_limit = CONTEXT_LIMITS.get(model, 32_000)

    def is_configured(self) -> bool:
        return bool(self.api_key)

    async def complete(self, *, system_prompt: str, user_prompt: str, timeout: float) -> ProviderResponse:
        if not self.is_configured():
            raise ProviderUnavailable("gemini: no API key configured")

        url = f"{GEMINI_BASE_URL}/{self.model}:generateContent?key={self.api_key}"
        body = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"response_mime_type": "application/json", "temperature": 0},
        }
        start = time.monotonic()
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json=body)
        latency_ms = (time.monotonic() - start) * 1000

        if resp.status_code == 429:
            raise RateLimited("gemini: HTTP 429")
        if resp.status_code == 400:
            text_l = resp.text.lower()
            if "token" in text_l and ("exceed" in text_l or "too long" in text_l or "limit" in text_l):
                raise ContextOverflow(f"gemini: {resp.text[:300]}")
        if resp.status_code >= 400:
            raise RuntimeError(f"gemini: HTTP {resp.status_code} {resp.text[:300]}")

        data = resp.json()
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError) as exc:
            raise RuntimeError(f"gemini: unexpected response shape {data}") from exc
        return ProviderResponse(text=text, latency_ms=latency_ms, http_status=resp.status_code)
