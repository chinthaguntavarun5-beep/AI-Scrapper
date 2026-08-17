"""
B-14/B-15/AC-6/AC-7: LLM orchestrator fallback + truncation, with mocked
providers (no real network / no spend, NFR-17 -- total spend stays $0 in CI).
"""
from __future__ import annotations

import pytest
from pydantic import BaseModel

import src.llm.orchestrator as orch
from src.llm.chain import Rung
from src.llm.providers.base import ContextOverflow, Provider, ProviderResponse, RateLimited


class TargetSchema(BaseModel):
    value: str


class FakeProvider(Provider):
    def __init__(self, name, *, responses):
        self.name = name
        self.model = "fake-model"
        self.context_limit = 100_000
        self._responses = list(responses)  # list of callables/exceptions/strings, consumed in order
        self.calls = 0

    def is_configured(self):
        return True

    async def complete(self, *, system_prompt, user_prompt, timeout):
        self.calls += 1
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return ProviderResponse(text=item, latency_ms=1.0, http_status=200)


@pytest.fixture(autouse=True)
def reset_chain_cache():
    orch._chain_cache = None
    yield
    orch._chain_cache = None


@pytest.mark.asyncio
async def test_rate_limit_falls_through_to_next_rung(monkeypatch):
    """AC-6: a real 429 (simulated) on rung 0 falls through to rung 1, which succeeds."""
    rung0 = FakeProvider("gemini", responses=[RateLimited("429"), RateLimited("429")])
    rung1 = FakeProvider("groq", responses=['{"value": "ok"}'])

    async def fake_get_chain():
        return [Rung(spec="gemini:x", provider=rung0), Rung(spec="groq:y", provider=rung1)]

    monkeypatch.setattr(orch, "_get_chain", fake_get_chain)
    monkeypatch.setattr(orch, "BACKOFF_BASE_SECONDS", 0.001)
    monkeypatch.setattr(orch, "BACKOFF_JITTER_SECONDS", 0.001)

    result = await orch.extract("some raw text", TargetSchema)
    assert result is not None
    assert result.value == "ok"
    assert rung0.calls == 2  # MAX_RETRIES_PER_RUNG
    assert rung1.calls == 1


@pytest.mark.asyncio
async def test_validation_failure_never_coerced_falls_through(monkeypatch):
    """FR-5: a malformed response is never repaired -- it falls through."""
    rung0 = FakeProvider("gemini", responses=["not even json"])
    rung1 = FakeProvider("groq", responses=['{"value": "good"}'])

    async def fake_get_chain():
        return [Rung(spec="gemini:x", provider=rung0), Rung(spec="groq:y", provider=rung1)]

    monkeypatch.setattr(orch, "_get_chain", fake_get_chain)

    result = await orch.extract("raw text", TargetSchema)
    assert result.value == "good"


@pytest.mark.asyncio
async def test_all_rungs_exhausted_returns_none_never_fabricates(monkeypatch):
    rung0 = FakeProvider("gemini", responses=["garbage", "garbage"])

    async def fake_get_chain():
        return [Rung(spec="gemini:x", provider=rung0)]

    monkeypatch.setattr(orch, "_get_chain", fake_get_chain)
    result = await orch.extract("raw text", TargetSchema)
    assert result is None


@pytest.mark.asyncio
async def test_context_overflow_triggers_truncation_and_retry(monkeypatch):
    """AC-7: a 413 triggers priority truncation + one retry."""
    rung0 = FakeProvider("gemini", responses=[ContextOverflow("413"), '{"value": "fit"}'])

    async def fake_get_chain():
        return [Rung(spec="gemini:x", provider=rung0)]

    monkeypatch.setattr(orch, "_get_chain", fake_get_chain)
    big_text = "word " * 50_000
    result = await orch.extract(big_text, TargetSchema, title="T", byline="B", date="2026-08-16")
    assert result is not None
    assert result.value == "fit"
    assert rung0.calls == 2


def test_prompt_never_contains_source_url_or_pricing():
    from src.llm.prompts import build_user_prompt
    from src.schemas.startup import StartupLLMExtract

    prompt = build_user_prompt("some page text mentioning nothing special", StartupLLMExtract)
    assert "source_url" not in prompt
    assert "pricing" not in prompt.lower()
