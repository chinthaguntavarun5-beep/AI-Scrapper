"""
HF Spaces adapter (B-28 -- the always-works keyless Products floor, FR-12).
PR-2: publicly listed Spaces are free to view/use -> pricingModel=FREE,
pricing_source='derived:PR-2', deterministically, never from the LLM.
"""
from __future__ import annotations

from dataclasses import dataclass

from src.net.http_client import fetch
from src.observability.logger import get_logger, log_event

logger = get_logger("sources.hf_spaces")

HF_SPACES_URL = "https://huggingface.co/api/spaces"


@dataclass
class HfSpace:
    id: str  # "<author>/<space_name>"
    title: str
    likes: int
    url: str


async def fetch_spaces(*, limit: int = 50, run_id: str | None = None) -> list[HfSpace]:
    url = f"{HF_SPACES_URL}?sort=likes&limit={limit}"
    resp = await fetch(url, vertical="products", source_name="hf_spaces", run_id=run_id)
    log_event(logger, 20, "hf_spaces_request", url=url, status=resp.status_code)
    data = resp.json()
    out = []
    for item in data[:limit] if isinstance(data, list) else []:
        space_id = item.get("id", "")
        if not space_id:
            continue
        out.append(HfSpace(
            id=space_id, title=(item.get("cardData", {}) or {}).get("title") or space_id,
            likes=item.get("likes", 0), url=f"https://huggingface.co/spaces/{space_id}",
        ))
    return out
