"""
LLM orchestrator (B-12/B-14/B-15/B-16). Sole public symbol:

    async def extract(raw_text: str, schema: type[BaseModel]) -> BaseModel | None

Tries providers in LLM_CHAIN order; callers never know which provider
served them. One frozen system prompt (src/llm/prompts.py) across all
extractions. Providers are prompted for JSON only, parsed THROUGH the
target Pydantic schema; a validation failure is logged and falls through to
the next rung -- never coerced, never repaired, never guessed (FR-5).

Caller-stamped fields (source_url, pricingModel, pricing_source) are
excluded from what the model is asked to produce by construction: callers
pass an `*_LLMExtract` schema (see src/schemas/), never the full record
schema, and the URL is never placed in any prompt (FR-2, FR-48, NFR-29).
"""
from __future__ import annotations

import json
import random
import sqlite3
import time

from pydantic import BaseModel, ValidationError

from src.llm.chain import Rung, build_chain
from src.llm.prompts import FROZEN_SYSTEM_PROMPT, build_user_prompt
from src.llm.providers.base import ContextOverflow, ProviderUnavailable, RateLimited
from src.llm.truncation import estimate_tokens, priority_truncate, strip_boilerplate
from src.observability.logger import get_logger, log_event
from src.storage.db import now_iso

logger = get_logger("llm.orchestrator")

MAX_RETRIES_PER_RUNG = 2
BACKOFF_BASE_SECONDS = 1.0
BACKOFF_JITTER_SECONDS = 1.0

_chain_cache: list[Rung] | None = None


async def _get_chain() -> list[Rung]:
    global _chain_cache
    if _chain_cache is None:
        _chain_cache = await build_chain()
    return _chain_cache


def _strip_json_fences(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t
        if t.endswith("```"):
            t = t.rsplit("```", 1)[0]
    return t.strip()


def _record_llm_call(
    conn: sqlite3.Connection | None, **fields
) -> None:
    if conn is None:
        return
    cols = ",".join(fields.keys())
    placeholders = ",".join("?" for _ in fields)
    conn.execute(f"INSERT INTO llm_call ({cols}) VALUES ({placeholders})", tuple(fields.values()))


async def extract(
    raw_text: str,
    schema: type[BaseModel],
    *,
    conn: sqlite3.Connection | None = None,
    run_id: str | None = None,
    source_url: str | None = None,
    raw_document_id: int | None = None,
    title: str | None = None,
    byline: str | None = None,
    date: str | None = None,
    timeout: float = 30.0,
) -> BaseModel | None:
    """Returns a validated instance of `schema`, or None if every rung failed / fell through."""
    chain = await _get_chain()
    if not chain:
        log_event(logger, 40, "llm_extract_no_usable_rungs")
        return None

    cleaned = strip_boilerplate(raw_text)

    for rung_index, rung in enumerate(chain):
        provider = rung.provider

        if not provider.is_configured():
            _record_llm_call(
                conn, run_id=run_id, rung_index=rung_index, chain_spec=rung.spec, provider=provider.name,
                model=provider.model, target_schema=schema.__name__, attempt=0, outcome="skipped",
                http_status=None, fell_through=0, next_rung_index=None, truncated=0,
                input_chars=len(cleaned), input_tokens_est=estimate_tokens(cleaned), output_chars=None,
                context_limit=getattr(provider, "context_limit", None), truncation_meta=None,
                latency_ms=None, backoff_ms=None, error_detail="no credential configured",
                source_url=source_url, raw_document_id=raw_document_id, started_at=now_iso(),
            )
            log_event(logger, 20, "llm_rung_skipped_no_credential", rung=rung.spec)
            continue

        context_limit_tokens = getattr(provider, "context_limit", 32_000)
        trunc = priority_truncate(cleaned, context_limit_tokens=context_limit_tokens, title=title, byline=byline, date=date)
        input_text = trunc.text

        user_prompt = build_user_prompt(input_text, schema)
        assert "source_url" not in user_prompt and "pricingModel" not in user_prompt and "pricing" not in user_prompt.lower(), (
            "prompt construction must never mention source_url or pricing (FR-2/FR-96)"
        )

        rung_result = await _try_rung(
            rung, rung_index, schema, user_prompt, conn=conn, run_id=run_id, source_url=source_url,
            raw_document_id=raw_document_id, truncation=trunc, timeout=timeout,
            context_limit_tokens=context_limit_tokens, title=title, byline=byline, date=date, cleaned=cleaned,
        )
        if rung_result is not None:
            return rung_result

    log_event(logger, 30, "llm_extract_all_rungs_exhausted", schema=schema.__name__)
    return None


async def _try_rung(
    rung: Rung, rung_index: int, schema: type[BaseModel], user_prompt: str, *, conn, run_id, source_url,
    raw_document_id, truncation, timeout, context_limit_tokens, title, byline, date, cleaned,
) -> BaseModel | None:
    provider = rung.provider
    for attempt in range(1, MAX_RETRIES_PER_RUNG + 1):
        started_at = now_iso()
        start_t = time.monotonic()
        try:
            resp = await provider.complete(system_prompt=FROZEN_SYSTEM_PROMPT, user_prompt=user_prompt, timeout=timeout)
        except RateLimited:
            backoff = BACKOFF_BASE_SECONDS * (2 ** (attempt - 1)) + random.uniform(0, BACKOFF_JITTER_SECONDS)
            will_fall_through = attempt >= MAX_RETRIES_PER_RUNG
            _record_llm_call(
                conn, run_id=run_id, rung_index=rung_index, chain_spec=rung.spec, provider=provider.name,
                model=provider.model, target_schema=schema.__name__, attempt=attempt, outcome="rate_limited",
                http_status=429, fell_through=1 if will_fall_through else 0,
                next_rung_index=rung_index + 1 if will_fall_through else None, truncated=1 if truncation.truncated else 0,
                input_chars=truncation.final_chars, input_tokens_est=estimate_tokens(truncation.text), output_chars=None,
                context_limit=context_limit_tokens, truncation_meta=json.dumps({"original_chars": truncation.original_chars}),
                latency_ms=(time.monotonic() - start_t) * 1000, backoff_ms=backoff * 1000, error_detail="HTTP 429",
                source_url=source_url, raw_document_id=raw_document_id, started_at=started_at,
            )
            log_event(logger, 30, "llm_rate_limited", rung=rung.spec, attempt=attempt, backoff_s=backoff)
            if will_fall_through:
                return None  # fall through to next rung
            await __import__("asyncio").sleep(backoff)
            continue
        except ContextOverflow:
            if not truncation.truncated:
                # Apply priority truncation once more aggressively and retry once (FR-44 step 3).
                aggressive = priority_truncate(
                    cleaned, context_limit_tokens=max(1000, context_limit_tokens // 2), title=title, byline=byline, date=date,
                )
                from src.llm.prompts import build_user_prompt as _bup
                user_prompt = _bup(aggressive.text, schema)
                truncation = aggressive
                _record_llm_call(
                    conn, run_id=run_id, rung_index=rung_index, chain_spec=rung.spec, provider=provider.name,
                    model=provider.model, target_schema=schema.__name__, attempt=attempt, outcome="context_overflow",
                    http_status=413, fell_through=0, next_rung_index=None, truncated=1,
                    input_chars=aggressive.final_chars, input_tokens_est=estimate_tokens(aggressive.text), output_chars=None,
                    context_limit=context_limit_tokens, truncation_meta=json.dumps({"retry_after_truncate": True}),
                    latency_ms=(time.monotonic() - start_t) * 1000, backoff_ms=None, error_detail="HTTP 413, retrying truncated once",
                    source_url=source_url, raw_document_id=raw_document_id, started_at=started_at,
                )
                log_event(logger, 30, "llm_context_overflow_retrying_truncated", rung=rung.spec)
                continue
            _record_llm_call(
                conn, run_id=run_id, rung_index=rung_index, chain_spec=rung.spec, provider=provider.name,
                model=provider.model, target_schema=schema.__name__, attempt=attempt, outcome="context_overflow",
                http_status=413, fell_through=1, next_rung_index=rung_index + 1, truncated=1,
                input_chars=truncation.final_chars, input_tokens_est=estimate_tokens(truncation.text), output_chars=None,
                context_limit=context_limit_tokens, truncation_meta=json.dumps({"gave_up_after_retry": True}),
                latency_ms=(time.monotonic() - start_t) * 1000, backoff_ms=None, error_detail="HTTP 413 persisted after truncation",
                source_url=source_url, raw_document_id=raw_document_id, started_at=started_at,
            )
            log_event(logger, 30, "llm_context_overflow_falling_through", rung=rung.spec)
            return None
        except ProviderUnavailable:
            return None
        except Exception as exc:  # noqa: BLE001 -- provider_error, fall through per FR-5 spirit (never fail the record)
            _record_llm_call(
                conn, run_id=run_id, rung_index=rung_index, chain_spec=rung.spec, provider=provider.name,
                model=provider.model, target_schema=schema.__name__, attempt=attempt, outcome="provider_error",
                http_status=None, fell_through=1, next_rung_index=rung_index + 1, truncated=1 if truncation.truncated else 0,
                input_chars=truncation.final_chars, input_tokens_est=estimate_tokens(truncation.text), output_chars=None,
                context_limit=context_limit_tokens, truncation_meta=None,
                latency_ms=(time.monotonic() - start_t) * 1000, backoff_ms=None, error_detail=str(exc)[:500],
                source_url=source_url, raw_document_id=raw_document_id, started_at=started_at,
            )
            log_event(logger, 40, "llm_provider_error", rung=rung.spec, error=str(exc))
            return None

        # success at the HTTP layer -- now validate through the schema.
        latency_ms = (time.monotonic() - start_t) * 1000
        raw_json_text = _strip_json_fences(resp.text)
        try:
            data = json.loads(raw_json_text)
            validated = schema.model_validate(data)
        except (json.JSONDecodeError, ValidationError) as exc:
            will_fall_through = True  # never coerce/repair -- always falls through (FR-5)
            _record_llm_call(
                conn, run_id=run_id, rung_index=rung_index, chain_spec=rung.spec, provider=provider.name,
                model=provider.model, target_schema=schema.__name__, attempt=attempt, outcome="validation_rejected",
                http_status=resp.http_status, fell_through=1, next_rung_index=rung_index + 1,
                truncated=1 if truncation.truncated else 0, input_chars=truncation.final_chars,
                input_tokens_est=estimate_tokens(truncation.text), output_chars=len(resp.text),
                context_limit=context_limit_tokens, truncation_meta=None, latency_ms=latency_ms, backoff_ms=None,
                error_detail=str(exc)[:500], source_url=source_url, raw_document_id=raw_document_id, started_at=started_at,
            )
            log_event(logger, 30, "llm_validation_rejected", rung=rung.spec, error=str(exc)[:300])
            return None

        _record_llm_call(
            conn, run_id=run_id, rung_index=rung_index, chain_spec=rung.spec, provider=provider.name,
            model=provider.model, target_schema=schema.__name__, attempt=attempt, outcome="success",
            http_status=resp.http_status, fell_through=0, next_rung_index=None,
            truncated=1 if truncation.truncated else 0, input_chars=truncation.final_chars,
            input_tokens_est=estimate_tokens(truncation.text), output_chars=len(resp.text),
            context_limit=context_limit_tokens, truncation_meta=None, latency_ms=latency_ms, backoff_ms=None,
            error_detail=None, source_url=source_url, raw_document_id=raw_document_id, started_at=started_at,
        )
        log_event(logger, 20, "llm_extract_success", rung=rung.spec, schema=schema.__name__)
        return validated

    return None
