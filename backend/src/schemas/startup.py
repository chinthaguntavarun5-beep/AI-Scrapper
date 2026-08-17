from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class Startup(BaseModel):
    """FR-56 canonical schema. Field names are contractual -- do not rename."""

    model_config = ConfigDict(extra="forbid")

    schemaVersion: str = "1.0"
    recordType: Literal["STARTUP"] = "STARTUP"
    source_name: str
    source_url: str  # caller-stamped after validation; never in an LLM prompt (FR-2)
    entityName: str  # canonical, post-resolution (FR-55)
    employeeCount: int | None = None
    collectedAt: datetime


class StartupLLMExtract(BaseModel):
    """
    What the LLM is actually asked to produce for a startup: everything
    except the caller-stamped fields (source_name, source_url, collectedAt)
    and the pre-resolution raw entity name, which is resolved by
    src/resolution/entity_resolver.py, not the model.
    """

    model_config = ConfigDict(extra="forbid")

    entityName_raw: str
    employeeCount: int | None = None
