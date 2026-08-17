from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class News(BaseModel):
    """
    FR-56 canonical schema. `full_text` is REQUIRED and stored IN FULL in
    SQLite (FR-59). Export-time truncation (FR-100) lives exclusively in
    export/mapping.py and must never be applied here.
    """

    model_config = ConfigDict(extra="forbid")

    schemaVersion: str = "1.0"
    recordType: Literal["NEWS"] = "NEWS"
    title: str
    source_url: str
    published_date: datetime
    date_confidence: Literal["confirmed", "heuristic"]
    full_text: str
    summary: str | None = None


class NewsLLMExtract(BaseModel):
    """
    Used only for the fallback summary-generation path (OQ-10): when a feed
    provides no description and full_text was extracted, an LLM may generate
    a short summary FROM the extracted text. This is the one place
    LLM-generated prose is acceptable (FR-30/OQ-10). The prompt receives the
    already-extracted body text, never the source_url.
    """

    model_config = ConfigDict(extra="forbid")

    summary: str
