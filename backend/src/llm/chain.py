"""
Chain parsing (B-13 / FR-41). `LLM_CHAIN` is a comma-separated list of
`provider:model` rungs, parsed here and NEVER hardcoded elsewhere.
`openrouter:auto-free` is a pseudo-entry expanded at init time by resolving
the live free-model list (src/llm/providers/openrouter.py).
"""
from __future__ import annotations

from dataclasses import dataclass

from src.config.settings import SETTINGS
from src.llm.providers.base import Provider
from src.llm.providers.gemini import GeminiProvider
from src.llm.providers.groq import make_groq_provider
from src.llm.providers.openrouter import make_openrouter_provider, resolve_auto_free_model
from src.observability.logger import get_logger, log_event

logger = get_logger("llm.chain")


@dataclass
class Rung:
    spec: str  # e.g. "gemini:gemini-2.5-flash"
    provider: Provider


async def build_chain(chain_spec: str | None = None) -> list[Rung]:
    spec = (chain_spec or SETTINGS.llm_chain).strip()
    rungs: list[Rung] = []
    for entry in [e.strip() for e in spec.split(",") if e.strip()]:
        provider_name, _, model = entry.partition(":")
        if provider_name == "gemini":
            rungs.append(Rung(spec=entry, provider=GeminiProvider(model=model, api_key=SETTINGS.gemini_api_key)))
        elif provider_name == "groq":
            rungs.append(Rung(spec=entry, provider=make_groq_provider(model, SETTINGS.groq_api_key)))
        elif provider_name == "openrouter" and model == "auto-free":
            resolved_model = await resolve_auto_free_model()
            if resolved_model is None:
                log_event(logger, 30, "openrouter_auto_free_unresolved_skipping_rung")
                continue  # degrades silently -- chain proceeds without this rung
            rungs.append(Rung(
                spec=f"openrouter:{resolved_model}",
                provider=make_openrouter_provider(resolved_model, SETTINGS.openrouter_api_key),
            ))
        elif provider_name == "openrouter":
            rungs.append(Rung(spec=entry, provider=make_openrouter_provider(model, SETTINGS.openrouter_api_key)))
        elif provider_name == "openai_compat":
            # Format: openai_compat:<name>:<model> ; base_url/api_key come from
            # <NAME>_BASE_URL / <NAME>_API_KEY env vars, so DeepSeek/Ollama/etc.
            # are addable purely by config (FR-42).
            import os

            from src.llm.providers.openai_compat import OpenAICompatProvider

            sub_name, _, sub_model = model.partition(":")
            base_url = os.environ.get(f"{sub_name.upper()}_BASE_URL", "")
            api_key = os.environ.get(f"{sub_name.upper()}_API_KEY")
            if not base_url:
                log_event(logger, 30, "openai_compat_missing_base_url", rung=entry)
                continue
            rungs.append(Rung(
                spec=entry,
                provider=OpenAICompatProvider(name=sub_name, model=sub_model, base_url=base_url, api_key=api_key),
            ))
        else:
            log_event(logger, 30, "unknown_chain_rung_skipped", entry=entry)

    log_event(logger, 20, "llm_chain_built", rungs=[r.spec for r in rungs])
    return rungs
