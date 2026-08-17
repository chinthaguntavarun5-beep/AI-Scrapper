"""
Jobs vertical entry point (B-25). Run as:

    python -m src.scrapers.jobs

We Work Remotely is kept deliberately despite being stale (FR-29) -- an
honest zero from it is a positive signal that the 24h filter works.
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone

from src.freshness.date_parser import parse_date
from src.freshness.dedup import claim_or_skip, finalize_emitted
from src.freshness.window import is_within_24h
from src.observability.logger import get_logger, log_event
from src.resolution.entity_resolver import resolve, resolved_display_name
from src.resolution.role_family import normalize_role_family
from src.schemas.job import Job
from src.sources.job_boards import (
    fetch_arbeitnow, fetch_hn_jobs, fetch_jobicy, fetch_remotive, fetch_wwr,
)
from src.storage.db import get_connection
from src.storage.quarantine import quarantine_record
from src.storage.raw_documents import new_run_id
from src.storage.records import insert_job
from src.storage.run_status import ensure_source_status, record_run_counters, set_source_state, start_run, end_run
from src.validation.source_url_gate import gate_record

logger = get_logger("scrapers.jobs")

FETCHERS = {
    "remotive": fetch_remotive,
    "arbeitnow": fetch_arbeitnow,
    "jobicy": fetch_jobicy,
    "hn_jobs": fetch_hn_jobs,
    "we_work_remotely": fetch_wwr,
}


async def run(*, db_path: str | None = None) -> dict:
    run_id = new_run_id()
    conn = get_connection(db_path)
    scraped_at = datetime.now(timezone.utc)
    stats = {"extracted": 0, "dropped_stale": 0, "duplicate": 0, "quarantined": 0}
    try:
        start_run(conn, run_id=run_id, phase="phase2", vertical="jobs", stage="both", trigger_source="cli")
        for source_name, fetcher in FETCHERS.items():
            ensure_source_status(conn, source_name=source_name, vertical="jobs")
            set_source_state(conn, source_name=source_name, vertical="jobs", state="running", last_run_id=run_id)

            try:
                items = await fetcher(run_id=run_id)
            except Exception as exc:  # noqa: BLE001 -- NFR-8
                log_event(logger, 40, "job_source_failed", source=source_name, error=str(exc))
                set_source_state(conn, source_name=source_name, vertical="jobs", state="failed",
                                  last_run_id=run_id, last_error=str(exc))
                continue

            discovered = len(items)
            extracted = dropped = deduped = quarantined = 0

            for item in items:
                if not item.url:
                    continue
                if not claim_or_skip(conn, vertical="jobs", url=item.url, source_name=item.source_name,
                                      record_type="JOB", run_id=run_id):
                    deduped += 1
                    stats["duplicate"] += 1
                    continue

                parsed = parse_date(item.date_raw, scraped_at=scraped_at)
                if parsed is None or not is_within_24h(parsed.dt, scraped_at=scraped_at):
                    quarantine_record(
                        conn, reason="freshness_24h", detail=f"date_raw={item.date_raw!r} not within 24h",
                        intended_record_type="JOB", attempted_url=item.url, vertical="jobs",
                        source_name=item.source_name, payload={"title": item.title}, run_id=run_id,
                    )
                    dropped += 1
                    stats["dropped_stale"] += 1
                    continue

                if not gate_record(conn, url=item.url, record_type="JOB", vertical="jobs",
                                    source_name=item.source_name, payload={"title": item.title}, run_id=run_id):
                    quarantined += 1
                    stats["quarantined"] += 1
                    continue

                resolution = resolve(conn, item.company_raw or "Unknown", record_type="JOB",
                                      field_name="company", source_url=item.url, run_id=run_id)
                company = resolved_display_name(item.company_raw or "Unknown", resolution)

                model = Job(
                    company=company, date=parsed.dt, is_remote=item.is_remote,
                    role_family=normalize_role_family(item.role_family_raw), source_url=item.url,
                    date_confidence=parsed.confidence,
                )
                insert_job(conn, model, raw_document_id=None, run_id=run_id,
                           entity_id=resolution.entity_id, source_name=item.source_name)
                finalize_emitted(conn, vertical="jobs", url=item.url, content=item.title)
                extracted += 1
                stats["extracted"] += 1

            record_run_counters(conn, source_name=source_name, vertical="jobs", discovered=discovered,
                                 extracted=extracted, dropped_stale=dropped, deduped=deduped, quarantined=quarantined)
            set_source_state(conn, source_name=source_name, vertical="jobs", state="done", last_run_id=run_id)
            log_event(logger, 20, "job_source_complete", source=source_name, discovered=discovered,
                      extracted=extracted, dropped_stale=dropped, deduped=deduped)

        end_run(conn, run_id=run_id, state="completed")
        log_event(logger, 20, "jobs_run_complete", **stats)
        return stats
    except Exception as exc:  # noqa: BLE001
        end_run(conn, run_id=run_id, state="failed", error=str(exc))
        raise
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="AI-Scrapper jobs vertical (5 verified-live boards)")
    parser.add_argument("--db", type=str, default=None)
    args = parser.parse_args()
    stats = asyncio.run(run(db_path=args.db))
    print(f"jobs run complete: {stats}")


if __name__ == "__main__":
    main()
