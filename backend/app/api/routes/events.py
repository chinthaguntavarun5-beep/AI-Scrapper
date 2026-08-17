"""B-42: the global (not per-run) SSE log stream."""
from __future__ import annotations

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import StreamingResponse

from app.services import log_stream

router = APIRouter(prefix="/api/events", tags=["events"])


@router.get("")
async def events(request: Request, level: str | None = Query(default=None),
                  source: str | None = Query(default=None),
                  last_event_id: str | None = Header(default=None, alias="Last-Event-ID")) -> StreamingResponse:
    generator = log_stream.stream(request, level=level, source=source, last_event_id=last_event_id)
    return StreamingResponse(generator, media_type="text/event-stream", headers={
        "Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive",
    })
