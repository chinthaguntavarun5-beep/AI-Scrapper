"""
B-36 (nice-to-have): sequences all phases in one command WITHOUT weakening
the independent runnability of each module -- every vertical below remains
separately invocable as `python -m src.scrapers.<vertical>`.

    python -m src.run_all
"""
from __future__ import annotations

import argparse
import asyncio

from src.observability.logger import get_logger, log_event

logger = get_logger("run_all")


async def run(*, db_path: str | None = None, skip_startups: bool = False, skip_products: bool = False) -> dict:
    results = {}

    import src.scrapers.papers as papers_mod
    results["papers"] = await papers_mod.run(db_path=db_path)

    if not skip_startups:
        import src.scrapers.startups as startups_mod
        try:
            results["startups"] = await startups_mod.run(db_path=db_path)
        except Exception as exc:  # noqa: BLE001 -- one phase failing must not abort the sequence
            log_event(logger, 40, "run_all_startups_failed", error=str(exc))
            results["startups"] = {"error": str(exc)}

    if not skip_products:
        import src.scrapers.products as products_mod
        try:
            results["products"] = await products_mod.run(db_path=db_path)
        except Exception as exc:  # noqa: BLE001
            log_event(logger, 40, "run_all_products_failed", error=str(exc))
            results["products"] = {"error": str(exc)}

    import src.scrapers.news as news_mod
    results["news"] = await news_mod.run(db_path=db_path)

    import src.scrapers.jobs as jobs_mod
    results["jobs"] = await jobs_mod.run(db_path=db_path)

    from src.storage.db import get_connection
    from src.export.tabular import export_csv, export_xlsx

    conn = get_connection(db_path)
    csv_files = export_csv(conn, "var/exports/csv")
    xlsx_file = export_xlsx(conn, "var/exports/aig_export.xlsx")
    conn.close()
    results["export"] = {"csv_files": csv_files, "xlsx_file": xlsx_file}

    log_event(logger, 20, "run_all_complete", results={k: (v if not isinstance(v, dict) or "error" not in v else v) for k, v in results.items()})
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Sequence all AI-Scrapper phases in one command")
    parser.add_argument("--db", type=str, default=None)
    parser.add_argument("--skip-startups", action="store_true", help="skip the Playwright-heavy YC vertical")
    parser.add_argument("--skip-products", action="store_true")
    args = parser.parse_args()
    results = asyncio.run(run(db_path=args.db, skip_startups=args.skip_startups, skip_products=args.skip_products))
    print("run_all complete:")
    for phase, r in results.items():
        print(f"  {phase}: {r}")


if __name__ == "__main__":
    main()
