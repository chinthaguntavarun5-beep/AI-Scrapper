"""
Generic OpenAI-Chat-Completions-compatible adapter (B-13 / FR-42). Groq,
OpenRouter, DeepSeek, Ollama and any future OpenAI-compatible endpoint are
all just this class with a different base_url/api_key/model -- adding a new
provider is a config-only change (an LLM_CHAIN rung + an env var), never a
code change.
"""
from __future__ import annotations

import time

import httpx

from src.llm.providers.base import ContextOverflow, Provider, ProviderResponse, ProviderUnavailable, RateLimited


class OpenAICompatProvider(Provider):
    def __init__(
        self, *, name: str, model: str, base_url: str, api_key: str | None,
        extra_headers: dict | None = None, context_limit: int = 32000,
    ):
        self.name = name
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.extra_headers = extra_headers or {}
        self.context_limit = context_limit

    def is_configured(self) -> bool:
        return bool(self.api_key)

    async def complete(self, *, system_prompt: str, user_prompt: str, timeout: float) -> ProviderResponse:
        if not self.is_configured():
            raise ProviderUnavailable(f"{self.name}: no API key configured")

        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json", **self.extra_headers}
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0,
        }
        start = time.monotonic()
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(f"{self.base_url}/chat/completions", headers=headers, json=body)
        latency_ms = (time.monotonic() - start) * 1000

        if resp.status_code == 429:
            raise RateLimited(f"{self.name}: HTTP 429")
        if resp.status_code == 413:
            raise ContextOverflow(f"{self.name}: HTTP 413")
        if resp.status_code >= 400:
            text_l = resp.text.lower()
            if "context" in text_l and ("length" in text_l or "too long" in text_l or "overflow" in text_l):
                raise ContextOverflow(f"{self.name}: {resp.status_code} {resp.text[:300]}")
            raise RuntimeError(f"{self.name}: HTTP {resp.status_code} {resp.text[:300]}")

        data = resp.json()
        text = data["choices"][0]["message"]["content"]
        return ProviderResponse(text=text, latency_ms=latency_ms, http_status=resp.status_code)
