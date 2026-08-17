"""
Products vertical entry point (B-28/B-29). Run as:

    python -m src.scrapers.products

Order: Product Hunt (credential-degraded) -> futuretools.io (sitemap) ->
HF Spaces (always-works floor, so this vertical can never return empty).
`pricingModel`/`pricing_source` are derived exclusively via
src/pricing/rules.py -- never by an LLM (FR-96).
"""
from __future__ import annotations

import argparse
import asyncio

from src.observability.logger import get_logger, log_event
from src.pricing.rules import derive_pricing
from src.resolution.entity_resolver import resolve, resolved_display_name
from src.schemas.product import Product
from src.sources.futuretools import fetch_tool_detail, fetch_tool_urls
from src.sources.hf_spaces import fetch_spaces
from src.sources.producthunt import fetch_posts, is_configured as ph_configured
from src.storage.db import get_connection
from src.storage.raw_documents import new_run_id
from src.storage.records import insert_product
from src.storage.run_status import ensure_source_status, record_run_counters, set_source_state, start_run, end_run
from src.validation.source_url_gate import gate_record

logger = get_logger("scrapers.products")


async def run(*, db_path: str | None = None, futuretools_limit: int = 30, hf_spaces_limit: int = 30) -> dict:
    run_id = new_run_id()
    conn = get_connection(db_path)
    stats = {"product_hunt": 0, "futuretools": 0, "hf_spaces": 0, "quarantined": 0}
    try:
        start_run(conn, run_id=run_id, phase="phase1", vertical="products", stage="both", trigger_source="cli")

        # --- Product Hunt ---
        ensure_source_status(conn, source_name="product_hunt", vertical="products")
        if not ph_configured():
            set_source_state(conn, source_name="product_hunt", vertical="products", state="idle", last_run_id=run_id)
            log_event(logger, 20, "product_hunt_skipped_no_credential")
        else:
            set_source_state(conn, source_name="product_hunt", vertical="products", state="running", last_run_id=run_id)
            try:
                posts = await fetch_posts(first=20)
            except Exception as exc:  # noqa: BLE001
                posts = []
                set_source_state(conn, source_name="product_hunt", vertical="products", state="failed",
                                  last_run_id=run_id, last_error=str(exc))
            extracted = 0
            for p in posts:
                if not gate_record(conn, url=p.url, record_type="PRODUCT", vertical="products",
                                    source_name="product_hunt", payload={"name": p.name}, run_id=run_id):
                    stats["quarantined"] += 1
                    continue
                pricing = derive_pricing(source_name="product_hunt")
                resolution = resolve(conn, p.name, record_type="PRODUCT", field_name="startupName",
                                      source_url=p.url, run_id=run_id)
                model = Product(
                    source_name="product_hunt", source_url=p.url,
                    startupName=resolved_display_name(p.name, resolution),
                    pricingModel=pricing.pricingModel, pricing_source=pricing.pricing_source,
                    collectedAt=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
                )
                insert_product(conn, model, raw_document_id=None, run_id=run_id, entity_id=resolution.entity_id)
                extracted += 1
            stats["product_hunt"] = extracted
            record_run_counters(conn, source_name="product_hunt", vertical="products",
                                 discovered=len(posts), extracted=extracted)
            set_source_state(conn, source_name="product_hunt", vertical="products", state="done", last_run_id=run_id)

        # --- futuretools.io ---
        ensure_source_status(conn, source_name="futuretools", vertical="products")
        set_source_state(conn, source_name="futuretools", vertical="products", state="running", last_run_id=run_id)
        ft_extracted = 0
        try:
            tool_urls = await fetch_tool_urls(run_id=run_id, max_tools=futuretools_limit)
        except Exception as exc:  # noqa: BLE001
            tool_urls = []
            set_source_state(conn, source_name="futuretools", vertical="products", state="failed",
                              last_run_id=run_id, last_error=str(exc))
        for url in tool_urls:
            try:
                item = await fetch_tool_detail(url, run_id=run_id)
            except Exception as exc:  # noqa: BLE001 -- NFR-8: one page's failure never aborts the run
                log_event(logger, 30, "futuretools_detail_failed", url=url, error=str(exc))
                continue
            if item is None:
                continue
            if not gate_record(conn, url=item.url, record_type="PRODUCT", vertical="products",
                                source_name="futuretools", payload={"title": item.title}, run_id=run_id):
                stats["quarantined"] += 1
                continue
            pricing = derive_pricing(source_name="futuretools", futuretools_label=item.pricing_label)
            resolution = resolve(conn, item.title, record_type="PRODUCT", field_name="startupName",
                                  source_url=item.url, run_id=run_id)
            model = Product(
                source_name="futuretools", source_url=item.url,
                startupName=resolved_display_name(item.title, resolution),
                pricingModel=pricing.pricingModel, pricing_source=pricing.pricing_source,
                collectedAt=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
            )
            insert_product(conn, model, raw_document_id=None, run_id=run_id, entity_id=resolution.entity_id)
            ft_extracted += 1
        stats["futuretools"] = ft_extracted
        record_run_counters(conn, source_name="futuretools", vertical="products",
                             discovered=len(tool_urls), extracted=ft_extracted)
        set_source_state(conn, source_name="futuretools", vertical="products", state="done", last_run_id=run_id)

        # --- HF Spaces (always-works floor) ---
        ensure_source_status(conn, source_name="hf_spaces", vertical="products")
        set_source_state(conn, source_name="hf_spaces", vertical="products", state="running", last_run_id=run_id)
        hf_extracted = 0
        try:
            spaces = await fetch_spaces(limit=hf_spaces_limit, run_id=run_id)
        except Exception as exc:  # noqa: BLE001
            spaces = []
            set_source_state(conn, source_name="hf_spaces", vertical="products", state="failed",
                              last_run_id=run_id, last_error=str(exc))
        for s in spaces:
            if not gate_record(conn, url=s.url, record_type="PRODUCT", vertical="products",
                                source_name="hf_spaces", payload={"title": s.title}, run_id=run_id):
                stats["quarantined"] += 1
                continue
            pricing = derive_pricing(source_name="hf_spaces")
            resolution = resolve(conn, s.title, record_type="PRODUCT", field_name="startupName",
                                  source_url=s.url, run_id=run_id)
            model = Product(
                source_name="hf_spaces", source_url=s.url,
                startupName=resolved_display_name(s.title, resolution),
                pricingModel=pricing.pricingModel, pricing_source=pricing.pricing_source,
                collectedAt=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
            )
            insert_product(conn, model, raw_document_id=None, run_id=run_id, entity_id=resolution.entity_id)
            hf_extracted += 1
        stats["hf_spaces"] = hf_extracted
        record_run_counters(conn, source_name="hf_spaces", vertical="products",
                             discovered=len(spaces), extracted=hf_extracted)
        set_source_state(conn, source_name="hf_spaces", vertical="products", state="done", last_run_id=run_id)

        end_run(conn, run_id=run_id, state="completed")
        log_event(logger, 20, "products_run_complete", **stats)
        return stats
    except Exception as exc:  # noqa: BLE001
        end_run(conn, run_id=run_id, state="failed", error=str(exc))
        raise
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="AI-Scrapper products vertical")
    parser.add_argument("--db", type=str, default=None)
    parser.add_argument("--futuretools-limit", type=int, default=30)
    parser.add_argument("--hf-spaces-limit", type=int, default=30)
    args = parser.parse_args()
    stats = asyncio.run(run(db_path=args.db, futuretools_limit=args.futuretools_limit, hf_spaces_limit=args.hf_spaces_limit))
    print(f"products run complete: {stats}")


if __name__ == "__main__":
    main()
