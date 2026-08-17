"""
News vertical entry point (B-23/B-24). Run as:

    python -m src.scrapers.news

Direct fetch-and-process per feed (no queue needed -- feeds themselves are
the discovery list; each entry is processed inline). 24h freshness filter
(FR-36) + cross-run dedup (FR-37) both apply; papers do NOT go through this
path.
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone

from bs4 import BeautifulSoup

from src.freshness.date_parser import parse_date
from src.freshness.dedup import claim_or_skip, finalize_emitted
from src.freshness.window import is_within_24h
from src.observability.logger import get_logger, log_event
from src.schemas.news import News
from src.sources.news_feeds import (
    NEWS_FEEDS, fetch_article_html, fetch_feed_items, host_of, resolve_full_text,
)
from src.net.extract import extract_full_text
from src.storage.db import get_connection
from src.storage.quarantine import quarantine_record
from src.storage.raw_documents import new_run_id
from src.storage.records import insert_news
from src.storage.run_status import ensure_source_status, record_run_counters, set_source_state, start_run, end_run
from src.validation.source_url_gate import gate_record

logger = get_logger("scrapers.news")


async def _resolve_summary(*, description: str | None, full_text: str | None) -> str | None:
    """OQ-10: feed description when present, else LLM-generated from extracted text, else None."""
    if description:
        text = BeautifulSoup(description, "lxml").get_text(separator=" ").strip()
        if text:
            return text[:500]
    if full_text:
        try:
            from src.llm.orchestrator import extract as llm_extract
            from src.schemas.news import NewsLLMExtract

            result = await llm_extract(full_text[:6000], NewsLLMExtract)
            if result:
                return result.summary
        except Exception as exc:  # noqa: BLE001 -- summary is best-effort, never blocks the record
            log_event(logger, 30, "news_summary_llm_failed", error=str(exc))
    return None


async def run(*, db_path: str | None = None) -> dict:
    run_id = new_run_id()
    conn = get_connection(db_path)
    scraped_at = datetime.now(timezone.utc)
    stats = {"extracted": 0, "dropped_stale": 0, "duplicate": 0, "quarantined": 0}
    try:
        start_run(conn, run_id=run_id, phase="phase2", vertical="news", stage="both", trigger_source="cli")
        for source in NEWS_FEEDS:
            ensure_source_status(conn, source_name=source.source_name, vertical="news")
            set_source_state(conn, source_name=source.source_name, vertical="news", state="running", last_run_id=run_id)

            discovered = extracted = dropped = deduped = quarantined = 0
            try:
                items = await fetch_feed_items(source, run_id=run_id)
            except Exception as exc:  # noqa: BLE001 -- NFR-8: one source failing never aborts the run
                log_event(logger, 40, "news_source_failed", source=source.source_name, error=str(exc))
                set_source_state(conn, source_name=source.source_name, vertical="news", state="failed",
                                  last_run_id=run_id, last_error=str(exc))
                continue

            discovered = len(items)
            for item in items:
                if not item.link:
                    continue

                if not claim_or_skip(conn, vertical="news", url=item.link, source_name=source.source_name,
                                      record_type="NEWS", run_id=run_id):
                    deduped += 1
                    stats["duplicate"] += 1
                    continue

                parsed = parse_date(item.published_raw, scraped_at=scraped_at)
                if parsed is None or not is_within_24h(parsed.dt, scraped_at=scraped_at):
                    quarantine_record(
                        conn, reason="freshness_24h", detail=f"published_raw={item.published_raw!r} not within 24h",
                        intended_record_type="NEWS", attempted_url=item.link, vertical="news",
                        source_name=source.source_name, payload={"title": item.title}, run_id=run_id,
                    )
                    dropped += 1
                    stats["dropped_stale"] += 1
                    continue

                full_text = resolve_full_text(item)
                if not full_text:
                    html = await fetch_article_html(item.link, source_name=source.source_name, run_id=run_id)
                    if html:
                        full_text = extract_full_text(html, host=host_of(item.link))

                if not full_text:
                    quarantine_record(
                        conn, reason="other", detail="no full_text could be extracted (feed + readability both failed)",
                        intended_record_type="NEWS", attempted_url=item.link, vertical="news",
                        source_name=source.source_name, payload={"title": item.title}, run_id=run_id,
                    )
                    quarantined += 1
                    stats["quarantined"] += 1
                    continue

                summary = await _resolve_summary(description=item.description, full_text=full_text)

                if not gate_record(conn, url=item.link, record_type="NEWS", vertical="news",
                                    source_name=source.source_name, payload={"title": item.title}, run_id=run_id):
                    quarantined += 1
                    stats["quarantined"] += 1
                    continue

                model = News(
                    title=item.title or "(untitled)", source_url=item.link, published_date=parsed.dt,
                    date_confidence=parsed.confidence, full_text=full_text, summary=summary,
                )
                insert_news(conn, model, raw_document_id=None, run_id=run_id, source_name=source.source_name)
                finalize_emitted(conn, vertical="news", url=item.link, content=full_text)
                extracted += 1
                stats["extracted"] += 1

            record_run_counters(conn, source_name=source.source_name, vertical="news",
                                 discovered=discovered, extracted=extracted, dropped_stale=dropped,
                                 deduped=deduped, quarantined=quarantined)
            set_source_state(conn, source_name=source.source_name, vertical="news", state="done", last_run_id=run_id)
            log_event(logger, 20, "news_source_complete", source=source.source_name, discovered=discovered,
                      extracted=extracted, dropped_stale=dropped, deduped=deduped)

        end_run(conn, run_id=run_id, state="completed")
        log_event(logger, 20, "news_run_complete", **stats)
        return stats
    except Exception as exc:  # noqa: BLE001
        end_run(conn, run_id=run_id, state="failed", error=str(exc))
        raise
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="AI-Scrapper news vertical (5 verified-live feeds)")
    parser.add_argument("--db", type=str, default=None)
    args = parser.parse_args()
    stats = asyncio.run(run(db_path=args.db))
    print(f"news run complete: {stats}")


if __name__ == "__main__":
    main()
