from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

PricingModel = Literal["FREE", "FREEMIUM", "PAID", "ENTERPRISE", "UNKNOWN"]


class Product(BaseModel):
    """
    FR-56 canonical schema, extended per FR-99/D-11: `UNKNOWN` pricing member
    and the `pricing_source` audit field. Both `pricingModel` and
    `pricing_source` are caller-stamped by src/pricing/rules.py, never by the
    LLM (FR-96) -- see src/llm/prompts.py which never mentions pricing.
    """

    model_config = ConfigDict(extra="forbid")

    schemaVersion: str = "1.0"
    recordType: Literal["PRODUCT"] = "PRODUCT"
    source_name: str
    source_url: str
    startupName: str  # canonical, post-resolution
    pricingModel: PricingModel
    pricing_source: str  # "stated" | "derived:PR-<n>" | "unknown"
    collectedAt: datetime


class ProductLLMExtract(BaseModel):
    """
    What the LLM is asked to produce: ONLY the product's raw entity name.
    Pricing is never mentioned in the extraction prompt at all (see
    src/llm/prompts.py) -- any PR-1 "stated" pricing signal must come from
    deterministic, non-LLM parsing (e.g. a CSS selector) added alongside a
    new rule row in src/pricing/rules.py, never from the model's output.
    """

    model_config = ConfigDict(extra="forbid")

    startupName_raw: str
