"""B-30/AC-10: exact/fuzzy/unresolved boundaries, incl. deliberate false-merge cases (OQ-13)."""
from __future__ import annotations

from src.resolution.entity_resolver import normalize_entity_name, resolve

SRC_URL = "https://example-test.invalid/probe"  # never inserted as a record; only used as the
# entity_mapping_log's required source_url column for these unit tests.


def test_normalize_entity_name_contract():
    assert normalize_entity_name("  OpenAI, Inc.  ") == "openai, inc"
    assert normalize_entity_name("Open   AI") == "open ai"
    assert normalize_entity_name('"Anthropic"') == "anthropic"


def test_exact_match(conn):
    r = resolve(conn, "OpenAI", record_type="STARTUP", field_name="entityName", source_url=SRC_URL)
    assert r.method == "exact"
    assert r.confidence == 1.0
    assert r.canonical_name is not None


def test_fuzzy_match_legal_suffix_variant(conn):
    r = resolve(conn, "openai inc.", record_type="STARTUP", field_name="entityName", source_url=SRC_URL)
    assert r.method in ("exact", "fuzzy")  # either is acceptable depending on seed aliases
    assert r.canonical_name is not None


def test_unresolved_never_merges_completely_unknown_name(conn):
    r = resolve(conn, "Zzyzx Quantum Toaster Corp", record_type="STARTUP", field_name="entityName", source_url=SRC_URL)
    assert r.method == "unresolved"
    assert r.canonical_name is None
    assert r.unresolved is True


def test_false_merge_near_miss_rejected(conn):
    """Deliberate false-merge candidates: similar-looking but genuinely different names
    must NOT be merged into an unrelated canonical entity (FR-6)."""
    r = resolve(conn, "Anthromorphic", record_type="STARTUP", field_name="entityName", source_url=SRC_URL)
    # Must not silently become "Anthropic" -- either unresolved or, if it matches
    # something, it must not be the wrong canonical entity via a low-confidence guess.
    if r.method == "fuzzy":
        assert r.canonical_name != "Anthropic"
    else:
        assert r.method == "unresolved"


def test_every_decision_is_logged_including_unresolved(conn):
    resolve(conn, "OpenAI", record_type="STARTUP", field_name="entityName", source_url=SRC_URL)
    resolve(conn, "Totally Novel Name Co", record_type="STARTUP", field_name="entityName", source_url=SRC_URL)
    rows = conn.execute("SELECT method FROM entity_mapping_log").fetchall()
    methods = {r["method"] for r in rows}
    assert "exact" in methods
    assert "unresolved" in methods


def test_unresolved_log_row_has_null_canonical_name(conn):
    resolve(conn, "Definitely Not A Seeded Entity Ltd", record_type="STARTUP", field_name="entityName", source_url=SRC_URL)
    row = conn.execute(
        "SELECT canonical_name, method FROM entity_mapping_log WHERE raw_string = ?",
        ("Definitely Not A Seeded Entity Ltd",),
    ).fetchone()
    assert row["method"] == "unresolved"
    assert row["canonical_name"] is None
