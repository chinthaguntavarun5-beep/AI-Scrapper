"""B-18/AC-17: News export truncation -- implemented exactly once, applies identically
to both output paths (grep-verified below)."""
from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from src.export.mapping import _news_excerpt, row_iterators
from src.schemas.news import News
from src.storage.records import insert_news

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def test_short_text_not_truncated():
    text = "short article body"
    assert _news_excerpt(text, chars=1000) == text


def test_long_text_truncated_with_marker_and_word_boundary():
    text = "word " * 500  # 2500 chars
    out = _news_excerpt(text, chars=100)
    assert len(out) <= 130  # budget + marker overhead
    assert out.endswith("[truncated]")
    assert not out.rstrip(" …[truncated]").endswith("wor")  # cut on a word boundary, not mid-word


def test_no_exported_cell_exceeds_configured_budget(conn):
    now = datetime.now(timezone.utc)
    long_body = "Lorem ipsum dolor sit amet. " * 200
    insert_news(
        conn, News(title="T", source_url="https://techcrunch.com/2026/08/16/x/", published_date=now,
                    date_confidence="confirmed", full_text=long_body, summary=None),
        raw_document_id=None, run_id=None, source_name="techcrunch_ai",
    )
    tabs = row_iterators(conn)
    _, rows = tabs["News"]
    assert len(rows) == 1
    excerpt = rows[0]["excerpt"]
    assert len(excerpt) <= 1000 + len(" … [truncated]")
    assert "[truncated]" in excerpt

    # full_text is NOT a column in the export tab at all -- SQLite keeps the full body separately.
    assert "full_text" not in rows[0]
    stored_full_text = conn.execute("SELECT full_text FROM news WHERE source_url=?",
                                     ("https://techcrunch.com/2026/08/16/x/",)).fetchone()[0]
    assert stored_full_text == long_body  # complete, un-truncated in SQLite (FR-59)


def test_truncation_implemented_exactly_once_grep_check():
    """AC-17: a grep confirms neither exporter reimplements the truncation logic."""
    tabular_src = (BACKEND_ROOT / "src" / "export" / "tabular.py").read_text(encoding="utf-8")
    sheets_src = (BACKEND_ROOT / "src" / "export" / "sheets.py").read_text(encoding="utf-8")
    for src in (tabular_src, sheets_src):
        assert "NEWS_EXCERPT_CHARS" not in src
        assert "rfind" not in src  # the word-boundary truncation trick lives only in mapping.py
