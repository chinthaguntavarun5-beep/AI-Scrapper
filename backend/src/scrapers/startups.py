"""
Startups vertical entry point (B-27 -- the discovery/extraction showcase).
Run as:

    python -m src.scrapers.startups

Discovery: Playwright infinite-scrolls bare /companies, harvests
/companies/{slug} hrefs into work_queue. Extraction: the generic runner
engine (src/scrapers/runner.py) leases from that queue and fetches detail
pages with plain httpx -- exercising the real two-stage queue protocol, not
a shortcut. HN Algolia YC-tagged posts run unconditionally as the fallback
(FR-9), independent of whether YC/Playwright succeeded.
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone

from src.observability.logger import get_logger, log_event
from src.queue.client import WorkItem, enqueue_many
from src.resolution.entity_resolver import resolve, resolved_display_name
from src.schemas.startup import Startup
from src.scrapers.runner import Runner
from src.sources.hn_algolia_startups import fetch_yc_tagged_posts
from src.sources.yc import discover_company_slugs, fetch_company_detail_html, parse_company_detail
from src.storage.db import get_connection
from src.storage.raw_documents import new_run_id
from src.storage.records import insert_startup
from src.storage.run_status import (
    ensure_source_status, record_run_counters, set_source_state, start_run, end_run, upsert_scrape_state,
)
from src.validation.source_url_gate import gate_record

logger = get_logger("scrapers.startups")


async def _yc_discovery_phase(*, db_path: str, run_id: str, headless: bool, max_scroll_rounds: int, target_count: int) -> int:
    conn = get_connection(db_path)
    try:
        try:
            slugs = await discover_company_slugs(max_scroll_rounds=max_scroll_rounds, target_count=target_count, headless=headless)
        except Exception as exc:  # noqa: BLE001 -- YC/Playwright failure must not abort the run (NFR-8)
            log_event(logger, 40, "yc_discovery_failed", error=str(exc))
            upsert_scrape_state(conn, vertical="startups", source_name="ycombinator", stage="discovery",
                                 status="failed", run_id=run_id, error=str(exc))
            return 0
        items = [{"vertical": "startups", "source_name": "ycombinator", "url": u, "run_id": run_id} for u in slugs]
        n = enqueue_many(conn, items)
        upsert_scrape_state(conn, vertical="startups", source_name="ycombinator", stage="discovery",
                             status="completed", items_seen=n, run_id=run_id)
        log_event(logger, 20, "yc_discovery_enqueued", count=n)
        return n
    finally:
        conn.close()


async def _extract_yc_detail(item: WorkItem, *, db_path: str, run_id: str) -> str:
    conn = get_connection(db_path)
    try:
        html = await fetch_company_detail_html(item.url, run_id=run_id)
        if not html:
            return "failed"
        parsed = parse_company_detail(html, item.url)

        if not gate_record(conn, url=item.url, record_type="STARTUP", vertical="startups",
                            source_name="ycombinator", payload=parsed, run_id=run_id):
            return "done"  # quarantined, not a queue failure

        resolution = resolve(conn, parsed["entityName_raw"], record_type="STARTUP", field_name="entityName",
                              source_url=item.url, run_id=run_id)
        model = Startup(
            source_name="ycombinator", source_url=item.url,
            entityName=resolved_display_name(parsed["entityName_raw"], resolution),
            employeeCount=parsed["employeeCount"], collectedAt=datetime.now(timezone.utc),
        )
        insert_startup(conn, model, raw_document_id=None, run_id=run_id, entity_id=resolution.entity_id)
        return "done"
    except Exception as exc:  # noqa: BLE001
        log_event(logger, 30, "yc_extraction_item_failed", url=item.url, error=str(exc))
        return "failed"
    finally:
        conn.close()


async def run(
    *, db_path: str | None = None, headless: bool = True, max_scroll_rounds: int = 8, target_count: int = 40,
    extraction_workers: int = 4,
) -> dict:
    from src.config.settings import SETTINGS

    db_path = db_path or SETTINGS.db_path
    run_id = new_run_id()
    conn = get_connection(db_path)
    stats = {"yc_enqueued": 0, "yc_extracted": 0, "hn_fallback": 0, "quarantined": 0}
    try:
        start_run(conn, run_id=run_id, phase="phase1", vertical="startups", stage="both", trigger_source="cli")
        for src_name in ("ycombinator", "hn_algolia"):
            ensure_source_status(conn, source_name=src_name, vertical="startups")

        # --- YC discovery ---
        set_source_state(conn, source_name="ycombinator", vertical="startups", state="running", last_run_id=run_id)
        n_enqueued = await _yc_discovery_phase(
            db_path=db_path, run_id=run_id, headless=headless, max_scroll_rounds=max_scroll_rounds, target_count=target_count,
        )
        stats["yc_enqueued"] = n_enqueued

        # --- YC extraction via the real queue/runner engine ---
        if n_enqueued > 0:
            runner = Runner(vertical="startups", db_path=db_path, extraction_workers=extraction_workers, poll_interval=0.2)
            await runner.run_extraction(
                lambda item: _extract_yc_detail(item, db_path=db_path, run_id=run_id), max_idle_polls=3,
            )
            stats["yc_extracted"] = runner.stats.extracted
            record_run_counters(conn, source_name="ycombinator", vertical="startups",
                                 discovered=n_enqueued, extracted=runner.stats.extracted)
            set_source_state(conn, source_name="ycombinator", vertical="startups", state="done", last_run_id=run_id)
        else:
            set_source_state(conn, source_name="ycombinator", vertical="startups", state="failed",
                              last_run_id=run_id, last_error="Playwright discovery yielded 0 companies")

        # --- HN Algolia fallback (always runs, FR-9) ---
        set_source_state(conn, source_name="hn_algolia", vertical="startups", state="running", last_run_id=run_id)
        try:
            hn_items = await fetch_yc_tagged_posts(run_id=run_id)
        except Exception as exc:  # noqa: BLE001
            hn_items = []
            set_source_state(conn, source_name="hn_algolia", vertical="startups", state="failed",
                              last_run_id=run_id, last_error=str(exc))
        hn_extracted = 0
        for item in hn_items:
            if not gate_record(conn, url=item.url, record_type="STARTUP", vertical="startups",
                                source_name="hn_algolia", payload={"title": item.title}, run_id=run_id):
                stats["quarantined"] += 1
                continue
            resolution = resolve(conn, item.title, record_type="STARTUP", field_name="entityName",
                                  source_url=item.url, run_id=run_id)
            model = Startup(
                source_name="hn_algolia", source_url=item.url,
                entityName=resolved_display_name(item.title, resolution),
                employeeCount=None, collectedAt=datetime.now(timezone.utc),
            )
            insert_startup(conn, model, raw_document_id=None, run_id=run_id, entity_id=resolution.entity_id)
            hn_extracted += 1
        stats["hn_fallback"] = hn_extracted
        record_run_counters(conn, source_name="hn_algolia", vertical="startups",
                             discovered=len(hn_items), extracted=hn_extracted)
        set_source_state(conn, source_name="hn_algolia", vertical="startups", state="done", last_run_id=run_id)

        end_run(conn, run_id=run_id, state="completed")
        log_event(logger, 20, "startups_run_complete", **stats)
        return stats
    except Exception as exc:  # noqa: BLE001
        end_run(conn, run_id=run_id, state="failed", error=str(exc))
        raise
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="AI-Scrapper startups vertical (YC Playwright + HN Algolia fallback)")
    parser.add_argument("--db", type=str, default=None)
    parser.add_argument("--no-headless", action="store_true")
    parser.add_argument("--max-scroll-rounds", type=int, default=8)
    parser.add_argument("--target-count", type=int, default=40)
    args = parser.parse_args()
    stats = asyncio.run(run(db_path=args.db, headless=not args.no_headless,
                             max_scroll_rounds=args.max_scroll_rounds, target_count=args.target_count))
    print(f"startups run complete: {stats}")


if __name__ == "__main__":
    main()
