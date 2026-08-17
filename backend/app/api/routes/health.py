from __future__ import annotations

from fastapi import APIRouter

from src.storage.db import now_iso

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "time": now_iso()}
