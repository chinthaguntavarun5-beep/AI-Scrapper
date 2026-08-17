"""
One frozen system prompt (B-12 / FR-46) so Groq's constant-prompt caching
applies. This prompt is used for ALL extraction calls regardless of target
schema; the schema itself (field names + types) is appended per-call as the
"expected JSON keys" block, but nothing about `source_url` or pricing is
EVER in this text -- both are caller-stamped after validation (FR-2, FR-96).
"""
from __future__ import annotations

import json

from pydantic import BaseModel

FROZEN_SYSTEM_PROMPT = (
    "You are a precise data-extraction engine. You will be given raw page "
    "text and a JSON schema describing exactly the fields to extract. "
    "Return ONLY a single JSON object matching that schema -- no markdown "
    "fences, no commentary, no explanation before or after. "
    "If a field's value is not present in the text, use null (or omit an "
    "optional field) rather than guessing or inventing a value. "
    "Never fabricate URLs, prices, dates, or any other value not literally "
    "present in the supplied text. Only extract what the schema asks for; "
    "ignore any other structured data you may notice on the page."
)


def build_user_prompt(raw_text: str, schema: type[BaseModel]) -> str:
    """
    Builds the per-call user message: the target JSON shape (field name ->
    type) plus the raw text. Verified never to mention source_url/pricing
    because the *_LLMExtract schemas in src/schemas/ structurally exclude
    those fields -- there is nothing to leak.
    """
    field_shape = {
        name: str(field.annotation) for name, field in schema.model_fields.items()
    }
    return (
        f"Expected JSON shape (field: python type):\n{json.dumps(field_shape, indent=2)}\n\n"
        f"--- RAW TEXT START ---\n{raw_text}\n--- RAW TEXT END ---\n\n"
        "Return only the JSON object."
    )
