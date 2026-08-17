from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class Job(BaseModel):
    """
    FR-56 canonical schema + FR-57/D-3 deviation: `source_url` added because
    FR-1 traceability takes precedence over the brief's literal field table.
    """

    model_config = ConfigDict(extra="forbid")

    schemaVersion: str = "1.0"
    recordType: Literal["JOB"] = "JOB"
    company: str  # canonical, post-resolution
    date: datetime
    is_remote: bool
    role_family: str  # free string (OQ-5), via src/resolution mapping table
    source_url: str  # D-3 deviation (FR-57)
    date_confidence: Literal["confirmed", "heuristic"]


class JobLLMExtract(BaseModel):
    """
    Jobs are sourced from structured JSON/RSS APIs (Remotive, Arbeitnow,
    Jobicy, HN Algolia, WWR RSS) and parsed deterministically -- no LLM call
    is required for the job vertical in this build. Present for symmetry.
    """

    model_config = ConfigDict(extra="forbid")

    company_raw: str
    role_family_raw: str | None = None
