"""B-41 / B-42: run lifecycle + SSE log streaming."""
from __future__ import annotations

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.services import log_stream
from app.services.run_manager import RUN_MANAGER

router = APIRouter(prefix="/api/runs", tags=["runs"])


class StartRunRequest(BaseModel):
    phase: str
    vertical: str
    config_overrides: dict | None = None


@router.post("", status_code=202)
def start_run(body: StartRunRequest) -> dict:
    handle = RUN_MANAGER.start(phase=body.phase, vertical=body.vertical, config_overrides=body.config_overrides)
    return handle.to_dict()


@router.get("")
def list_runs(phase: str | None = Query(default=None), vertical: str | None = Query(default=None),
              limit: int = Query(default=50, le=200)) -> dict:
    return {"items": RUN_MANAGER.list(phase=phase, vertical=vertical, limit=limit)}


@router.get("/{run_id}")
def get_run(run_id: str) -> dict:
    return RUN_MANAGER.get(run_id).to_dict()


@router.post("/{run_id}/stop", status_code=202)
def stop_run(run_id: str) -> dict:
    handle = RUN_MANAGER.stop(run_id)
    return handle.to_dict()


@router.get("/{run_id}/events")
async def run_events(run_id: str, request: Request, level: str | None = Query(default=None),
                      source: str | None = Query(default=None),
                      last_event_id: str | None = Header(default=None, alias="Last-Event-ID")) -> StreamingResponse:
    handle = RUN_MANAGER.get(run_id)
    generator = log_stream.stream(request, level=level, source=source, vertical=handle.vertical,
                                   last_event_id=last_event_id)
    return StreamingResponse(generator, media_type="text/event-stream", headers={
        "Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive",
    })
