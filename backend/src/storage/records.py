"""
Repositories for the five record tables (B-3). Every insert is an
`INSERT ... ON CONFLICT (<unique url column>) DO UPDATE` upsert -- never
check-then-insert (schema.md §3.4/§8) -- so re-running a scraper is
idempotent (NFR-9).

These repositories accept already-VALIDATED Pydantic models (the five
schemas in src/schemas/) plus provenance kwargs. They do not run the
source_url gate themselves -- that happens in src/validation/source_url_gate.py
before these are ever called (schema.md is enforcement layer 1; the gate is
layer 2; these repositories simply persist what already passed).
"""
from __future__ import annotations

import json
import sqlite3

from src.schemas.job import Job
from src.schemas.news import News
from src.schemas.product import Product
from src.schemas.research_paper import ResearchPaper
from src.schemas.startup import Startup
from src.storage.db import now_iso


def insert_startup(
    conn: sqlite3.Connection, m: Startup, *, raw_document_id: int | None, run_id: str | None, entity_id: int | None
) -> int:
    now = now_iso()
    cur = conn.execute(
        """
        INSERT INTO startup (
            schemaVersion, recordType, source_name, source_url, entityName,
            employeeCount, collectedAt, raw_document_id, run_id, entity_id, created_at, updated_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT (source_url) DO UPDATE SET
            entityName = excluded.entityName,
            employeeCount = excluded.employeeCount,
            collectedAt = excluded.collectedAt,
            entity_id = excluded.entity_id,
            updated_at = excluded.updated_at
        RETURNING id
        """,
        (
            m.schemaVersion, m.recordType, m.source_name, m.source_url, m.entityName,
            m.employeeCount, m.collectedAt.isoformat().replace("+00:00", "Z"),
            raw_document_id, run_id, entity_id, now, now,
        ),
    )
    return cur.fetchone()[0]


def insert_product(
    conn: sqlite3.Connection, m: Product, *, raw_document_id: int | None, run_id: str | None, entity_id: int | None
) -> int:
    now = now_iso()
    cur = conn.execute(
        """
        INSERT INTO product (
            schemaVersion, recordType, source_name, source_url, startupName,
            pricingModel, pricing_source, collectedAt, raw_document_id, run_id, entity_id,
            created_at, updated_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT (source_url) DO UPDATE SET
            startupName = excluded.startupName,
            pricingModel = excluded.pricingModel,
            pricing_source = excluded.pricing_source,
            collectedAt = excluded.collectedAt,
            entity_id = excluded.entity_id,
            updated_at = excluded.updated_at
        RETURNING id
        """,
        (
            m.schemaVersion, m.recordType, m.source_name, m.source_url, m.startupName,
            m.pricingModel, m.pricing_source, m.collectedAt.isoformat().replace("+00:00", "Z"),
            raw_document_id, run_id, entity_id, now, now,
        ),
    )
    return cur.fetchone()[0]


def insert_research_paper(
    conn: sqlite3.Connection,
    m: ResearchPaper,
    *,
    raw_document_id: int | None,
    run_id: str | None,
    source_name: str | None,
    github_stars_collectedAt: str | None = None,
    github_stars_cached: int | None = None,
    github_match_method: str | None = None,
) -> int:
    now = now_iso()
    cur = conn.execute(
        """
        INSERT INTO research_paper (
            schemaVersion, recordType, title, authors, paper_url, github_url,
            github_stars, published_date, source_name, github_stars_collectedAt,
            github_stars_cached, github_match_method,
            raw_document_id, run_id, created_at, updated_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT (paper_url) DO UPDATE SET
            title = excluded.title,
            authors = excluded.authors,
            github_url = excluded.github_url,
            github_stars = excluded.github_stars,
            github_stars_collectedAt = excluded.github_stars_collectedAt,
            github_stars_cached = excluded.github_stars_cached,
            github_match_method = excluded.github_match_method,
            updated_at = excluded.updated_at
        RETURNING id
        """,
        (
            m.schemaVersion, m.recordType, m.title, json.dumps(m.authors), m.paper_url, m.github_url,
            m.github_stars, m.published_date.isoformat().replace("+00:00", "Z"), source_name,
            github_stars_collectedAt, github_stars_cached, github_match_method,
            raw_document_id, run_id, now, now,
        ),
    )
    return cur.fetchone()[0]


def insert_job(
    conn: sqlite3.Connection, m: Job, *, raw_document_id: int | None, run_id: str | None, entity_id: int | None,
    source_name: str | None,
) -> int:
    now = now_iso()
    cur = conn.execute(
        """
        INSERT INTO job (
            schemaVersion, recordType, company, "date", is_remote, role_family,
            source_url, date_confidence, source_name,
            raw_document_id, run_id, entity_id, created_at, updated_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT (source_url) DO UPDATE SET
            company = excluded.company,
            "date" = excluded."date",
            is_remote = excluded.is_remote,
            role_family = excluded.role_family,
            date_confidence = excluded.date_confidence,
            entity_id = excluded.entity_id,
            updated_at = excluded.updated_at
        RETURNING id
        """,
        (
            m.schemaVersion, m.recordType, m.company, m.date.isoformat().replace("+00:00", "Z"),
            1 if m.is_remote else 0, m.role_family, m.source_url, m.date_confidence, source_name,
            raw_document_id, run_id, entity_id, now, now,
        ),
    )
    return cur.fetchone()[0]


def insert_news(
    conn: sqlite3.Connection, m: News, *, raw_document_id: int | None, run_id: str | None, source_name: str | None
) -> int:
    now = now_iso()
    cur = conn.execute(
        """
        INSERT INTO news (
            schemaVersion, recordType, title, source_url, published_date,
            date_confidence, full_text, summary, source_name,
            raw_document_id, run_id, created_at, updated_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT (source_url) DO UPDATE SET
            title = excluded.title,
            published_date = excluded.published_date,
            date_confidence = excluded.date_confidence,
            full_text = excluded.full_text,
            summary = excluded.summary,
            updated_at = excluded.updated_at
        RETURNING id
        """,
        (
            m.schemaVersion, m.recordType, m.title, m.source_url,
            m.published_date.isoformat().replace("+00:00", "Z"), m.date_confidence,
            m.full_text, m.summary, source_name, raw_document_id, run_id, now, now,
        ),
    )
    return cur.fetchone()[0]


def count_source_url_violations(conn: sqlite3.Connection) -> int:
    """AC-3 test query verbatim from schema.md §3.1."""
    row = conn.execute(
        """
        SELECT
         (SELECT COUNT(*) FROM startup        WHERE source_url IS NULL OR source_url NOT LIKE 'http%')
        +(SELECT COUNT(*) FROM product        WHERE source_url IS NULL OR source_url NOT LIKE 'http%')
        +(SELECT COUNT(*) FROM research_paper WHERE paper_url  IS NULL OR paper_url  NOT LIKE 'http%')
        +(SELECT COUNT(*) FROM job            WHERE source_url IS NULL OR source_url NOT LIKE 'http%')
        +(SELECT COUNT(*) FROM news           WHERE source_url IS NULL OR source_url NOT LIKE 'http%')
        """
    ).fetchone()
    return row[0]
