"""
Single shared export mapping (B-18 / FR-72, FR-100, NFR-28, AC-17 -- the ONLY
place tab/column definitions and export-time transformations live). Both
export/tabular.py (CSV/XLSX) and export/sheets.py (Google Sheets) call
row_iterators() below; NEITHER reimplements truncation or column selection.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from src.config.settings import SETTINGS

TAB_NAMES = ("Startups", "Products", "Research Papers", "Jobs", "News", "Entity Mapping Log")


@dataclass
class Tab:
    name: str
    columns: list[str]
    query: str


def _news_excerpt(full_text: str, *, chars: int | None = None) -> str:
    """
    FR-100, implemented EXACTLY ONCE. Truncates full_text to `chars`
    (default NEWS_EXCERPT_CHARS), on a word boundary, with a visible
    ellipsis marker. If full_text already fits, it is returned unchanged
    with no marker (nothing to mark as truncated).
    """
    budget = chars if chars is not None else SETTINGS.news_excerpt_chars
    text = full_text or ""
    if len(text) <= budget:
        return text
    cut = text[:budget]
    last_space = cut.rfind(" ")
    if last_space > budget * 0.6:  # don't cut a tiny fragment if a word boundary is reasonably close
        cut = cut[:last_space]
    return cut.rstrip() + " … [truncated]"


def get_tabs(conn: sqlite3.Connection) -> list[Tab]:
    return [
        Tab(
            name="Startups",
            columns=["schemaVersion", "recordType", "entityName", "employeeCount", "source_name",
                     "source_url", "collectedAt"],
            query="""
                SELECT schemaVersion, recordType, entityName, employeeCount, source_name, source_url, collectedAt
                  FROM startup ORDER BY collectedAt DESC
            """,
        ),
        Tab(
            name="Products",
            columns=["schemaVersion", "recordType", "startupName", "pricingModel", "pricing_source",
                     "source_name", "source_url", "collectedAt"],
            query="""
                SELECT schemaVersion, recordType, startupName, pricingModel, pricing_source,
                       source_name, source_url, collectedAt
                  FROM product ORDER BY collectedAt DESC
            """,
        ),
        Tab(
            name="Research Papers",
            columns=["schemaVersion", "recordType", "title", "authors", "paper_url", "github_url",
                     "github_stars", "github_stars_collectedAt", "github_stars_cached",
                     "github_match_method", "published_date", "source_name"],
            query="""
                SELECT schemaVersion, recordType, title, authors, paper_url, github_url, github_stars,
                       github_stars_collectedAt, github_stars_cached, github_match_method, published_date, source_name
                  FROM research_paper ORDER BY published_date DESC
            """,
        ),
        Tab(
            name="Jobs",
            columns=["schemaVersion", "recordType", "company", "date", "is_remote", "role_family",
                     "source_url", "date_confidence", "source_name"],
            query="""
                SELECT schemaVersion, recordType, company, "date", is_remote, role_family,
                       source_url, date_confidence, source_name
                  FROM job ORDER BY "date" DESC
            """,
        ),
        Tab(
            name="News",
            # FR-100: the exported News tab carries an EXCERPT (not full_text), summary, source_url.
            # full_text itself is deliberately NOT a column here -- SQLite/the API keep it in full.
            columns=["schemaVersion", "recordType", "title", "source_url", "published_date",
                     "date_confidence", "excerpt", "summary", "source_name"],
            query="""
                SELECT schemaVersion, recordType, title, source_url, published_date,
                       date_confidence, full_text, summary, source_name
                  FROM news ORDER BY published_date DESC
            """,
        ),
        Tab(
            name="Entity Mapping Log",
            # OQ-6: richer 7-column default (raw_string, canonical_name, method,
            # confidence, record_type, source_url, decided_at) per schema.md S7.1.
            columns=["raw_string", "canonical_name", "method", "confidence", "record_type",
                     "source_url", "decided_at"],
            query="""
                SELECT raw_string, canonical_name, method, confidence, record_type, source_url, decided_at
                  FROM entity_mapping_log ORDER BY decided_at
            """,
        ),
    ]


def row_iterators(conn: sqlite3.Connection) -> dict[str, tuple[list[str], list[dict]]]:
    """Returns {tab_name: (columns, rows-as-dicts)}. News rows get full_text mapped to `excerpt` here."""
    out: dict[str, tuple[list[str], list[dict]]] = {}
    for tab in get_tabs(conn):
        rows = [dict(r) for r in conn.execute(tab.query).fetchall()]
        if tab.name == "News":
            for r in rows:
                r["excerpt"] = _news_excerpt(r.pop("full_text", "") or "")
        out[tab.name] = (tab.columns, rows)
    return out
