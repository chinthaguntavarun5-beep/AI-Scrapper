"""
Papers vertical entry point (B-10/B-11/B-11b). Run as:

    python -m src.scrapers.papers --limit 20

No queue/runner engine is needed here -- both arXiv and HF daily_papers are
single structured-API calls per page, not link-discovery crawls, so this
module fetches directly and writes straight through the gate + repository.
The 24h freshness filter does NOT apply to papers (OQ-8) -- Phase I bulk.
"""
from __future__ import annotations

import argparse
import asyncio

from src.observability.logger import get_logger, log_event
from src.schemas.research_paper import ResearchPaper
from src.sources.arxiv import DEFAULT_CATEGORIES, fetch_papers
from src.sources.github_stars import fetch_live_stars, log_staleness_delta, parse_owner_repo
from src.sources.hf_papers import fetch_daily_papers
from src.storage.db import get_connection, now_iso
from src.storage.raw_documents import new_run_id
from src.storage.records import insert_research_paper
from src.storage.run_status import (
    ensure_source_status, record_run_counters, set_source_state, start_run, end_run,
)
from src.validation.source_url_gate import gate_record

logger = get_logger("scrapers.papers")


async def run(*, limit: int = 20, categories: tuple[str, ...] = DEFAULT_CATEGORIES, db_path: str | None = None,
               fetch_github_stars: bool = True) -> dict:
    run_id = new_run_id()
    conn = get_connection(db_path)
    stats = {"arxiv": 0, "hf": 0, "quarantined": 0, "github_enriched": 0}
    try:
        start_run(conn, run_id=run_id, phase="phase1", vertical="papers", stage="both", trigger_source="cli")
        for src_name in ("arxiv", "huggingface_daily_papers"):
            ensure_source_status(conn, source_name=src_name, vertical="papers")
            set_source_state(conn, source_name=src_name, vertical="papers", state="running", last_run_id=run_id)

        seen_arxiv_ids: set[str] = set()

        # --- arXiv ---
        try:
            arxiv_papers = await fetch_papers(categories=categories, max_results=limit, run_id=run_id)
        except Exception as exc:  # noqa: BLE001 -- NFR-8, one source's failure can't abort the run
            log_event(logger, 40, "arxiv_fetch_failed", error=str(exc))
            set_source_state(conn, source_name="arxiv", vertical="papers", state="failed", last_run_id=run_id, last_error=str(exc))
            arxiv_papers = []

        for p in arxiv_papers:
            seen_arxiv_ids.add(p.arxiv_id)
            payload = {"arxiv_id": p.arxiv_id, "title": p.title}
            if not gate_record(conn, url=p.paper_url, record_type="RESEARCH_PAPER", vertical="papers",
                                source_name="arxiv", payload=payload, run_id=run_id):
                stats["quarantined"] += 1
                continue
            model = ResearchPaper(
                title=p.title, authors=p.authors, paper_url=p.paper_url,
                github_url=None, github_stars=None, published_date=p.published_date,
            )
            insert_research_paper(conn, model, raw_document_id=None, run_id=run_id, source_name="arxiv")
            stats["arxiv"] += 1

        record_run_counters(conn, source_name="arxiv", vertical="papers",
                             discovered=len(arxiv_papers), extracted=stats["arxiv"], quarantined=stats["quarantined"])
        if arxiv_papers or True:
            set_source_state(conn, source_name="arxiv", vertical="papers", state="done", last_run_id=run_id)

        # --- HF daily_papers ---
        try:
            hf_papers = await fetch_daily_papers(limit=limit, run_id=run_id)
        except Exception as exc:  # noqa: BLE001
            log_event(logger, 40, "hf_daily_papers_fetch_failed", error=str(exc))
            set_source_state(conn, source_name="huggingface_daily_papers", vertical="papers", state="failed",
                              last_run_id=run_id, last_error=str(exc))
            hf_papers = []

        hf_extracted = 0
        hf_quarantined = 0
        for p in hf_papers:
            if p.arxiv_id in seen_arxiv_ids:
                continue  # dedup on arXiv ID (B-11 acceptance criterion)
            seen_arxiv_ids.add(p.arxiv_id)
            paper_url = f"https://arxiv.org/abs/{p.arxiv_id}"
            if p.github_repo:
                github_url = (p.github_repo if p.github_repo.startswith("http")
                              else f"https://github.com/{p.github_repo}")
            else:
                github_url = None
            payload = {"arxiv_id": p.arxiv_id, "title": p.title}
            if not gate_record(conn, url=paper_url, record_type="RESEARCH_PAPER", vertical="papers",
                                source_name="huggingface_daily_papers", payload=payload, run_id=run_id):
                hf_quarantined += 1
                continue

            github_stars = None
            stars_collected_at = None
            match_method = "hf_resolved" if github_url else None
            if github_url and fetch_github_stars:
                owner_repo = parse_owner_repo(github_url)
                if owner_repo:
                    try:
                        live = await fetch_live_stars(*owner_repo)
                        if live:
                            github_stars = live.stargazers_count
                            stars_collected_at = live.collected_at
                            log_staleness_delta(github_url=github_url, cached=p.github_stars_cached, live=live.stargazers_count)
                            stats["github_enriched"] += 1
                    except Exception as exc:  # noqa: BLE001
                        log_event(logger, 30, "github_star_enrich_failed", github_url=github_url, error=str(exc))

            model = ResearchPaper(
                title=p.title, authors=p.authors, paper_url=paper_url,
                github_url=github_url, github_stars=github_stars, published_date=p.published_date,
            )
            insert_research_paper(
                conn, model, raw_document_id=None, run_id=run_id, source_name="huggingface_daily_papers",
                github_stars_collectedAt=stars_collected_at, github_stars_cached=p.github_stars_cached,
                github_match_method=match_method,
            )
            hf_extracted += 1

        stats["hf"] = hf_extracted
        stats["quarantined"] += hf_quarantined
        record_run_counters(conn, source_name="huggingface_daily_papers", vertical="papers",
                             discovered=len(hf_papers), extracted=hf_extracted, quarantined=hf_quarantined)
        set_source_state(conn, source_name="huggingface_daily_papers", vertical="papers", state="done", last_run_id=run_id)

        end_run(conn, run_id=run_id, state="completed")
        log_event(logger, 20, "papers_run_complete", **stats)
        return stats
    except Exception as exc:  # noqa: BLE001
        end_run(conn, run_id=run_id, state="failed", error=str(exc))
        raise
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="AI-Scrapper papers vertical (arXiv + HF daily_papers)")
    parser.add_argument("--limit", type=int, default=20, help="max results per source")
    parser.add_argument("--categories", type=str, default=",".join(DEFAULT_CATEGORIES),
                         help="comma-separated arXiv categories")
    parser.add_argument("--db", type=str, default=None, help="override sqlite db path")
    parser.add_argument("--no-github-stars", action="store_true", help="skip GitHub star enrichment")
    args = parser.parse_args()

    categories = tuple(c.strip() for c in args.categories.split(",") if c.strip())
    stats = asyncio.run(run(limit=args.limit, categories=categories, db_path=args.db,
                             fetch_github_stars=not args.no_github_stars))
    print(f"papers run complete: {stats}")


if __name__ == "__main__":
    main()
