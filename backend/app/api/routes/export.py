"""B-49: export trigger endpoints."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from app.errors import ValidationError
from app.services.export_manager import EXPORT_MANAGER, VALID_TARGETS

router = APIRouter(prefix="/api/export", tags=["export"])


class ExportRequest(BaseModel):
    targets: list[str]


@router.post("", status_code=202)
def start_export(body: ExportRequest) -> dict:
    targets = body.targets or []
    unknown = set(targets) - VALID_TARGETS
    if not targets or unknown:
        raise ValidationError(f"targets must be a non-empty subset of {sorted(VALID_TARGETS)}"
                               + (f"; unknown: {sorted(unknown)}" if unknown else ""))
    job = EXPORT_MANAGER.start(targets)
    return job.to_dict()


@router.get("/{export_id}")
def get_export(export_id: str) -> dict:
    return EXPORT_MANAGER.get(export_id).to_dict()
