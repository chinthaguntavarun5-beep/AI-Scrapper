from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class ResearchPaper(BaseModel):
    """FR-56 canonical schema. `paper_url` is the FR-1 traceable column (OQ-4)."""

    model_config = ConfigDict(extra="forbid")

    schemaVersion: str = "1.0"
    recordType: Literal["RESEARCH_PAPER"] = "RESEARCH_PAPER"
    title: str
    authors: list[str]
    paper_url: str
    github_url: str | None = None
    github_stars: int | None = None
    published_date: datetime


class ResearchPaperLLMExtract(BaseModel):
    """
    Papers are NOT LLM-extracted at all in this build -- arXiv/HF are
    structured JSON/XML APIs, parsed deterministically in src/sources/.
    This model exists only for interface symmetry / future HTML-only paper
    sources and is currently unused.
    """

    model_config = ConfigDict(extra="forbid")

    title: str
    authors: list[str]
