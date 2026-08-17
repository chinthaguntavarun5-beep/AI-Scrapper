#!/usr/bin/env python3
"""AI Intelligence Graph migration runner (D-1).

Applies the versioned .sql files in ./migrations to a single-file SQLite
database, in order, exactly once each, recording what was applied. Optionally
applies the versioned reference data in ./seeds (idempotent by construction).

Deliberately stdlib-only (sqlite3 + hashlib + pathlib): bootstrapping the
database must not depend on the backend service, an ORM, FastAPI, or any
third-party package (FR-3 headless purity, NFR-1), and there is no database
server to install (NFR-3).

Forward-only: migrations are immutable once applied. Editing an applied file is
an error; add a new file instead.

Usage:
    python db/migrate.py --db backend/var/aig.db            # apply pending migrations
    python db/migrate.py --db backend/var/aig.db --seed     # ... then apply db/seeds/*.sql
    python db/migrate.py --db backend/var/aig.db --status   # show applied/pending
    python db/migrate.py --db backend/var/aig.db --check    # integrity + FK check only

Exit codes:
    0 ok | 1 usage/unexpected | 2 checksum drift | 3 FK violation | 4 integrity failure
"""

from __future__ import annotations

import argparse
import hashlib
import sqlite3
import sys
from pathlib import Path

DB_DIR = Path(__file__).resolve().parent
MIGRATIONS_DIR = DB_DIR / "migrations"
SEEDS_DIR = DB_DIR / "seeds"

# Durability / concurrency settings for the embedded engine (D-1, D-15, D-16).
# journal_mode is persistent in the database file; the others are per-connection
# and must ALSO be set by the backend on every connection it opens.
PERSISTENT_PRAGMAS = [
    ("journal_mode", "WAL"),
]
CONNECTION_PRAGMAS = [
    ("foreign_keys", "ON"),
    ("synchronous", "NORMAL"),
    ("busy_timeout", "5000"),
    ("trusted_schema", "OFF"),
]


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, isolation_level=None)  # explicit transactions
    for name, value in PERSISTENT_PRAGMAS + CONNECTION_PRAGMAS:
        conn.execute(f"PRAGMA {name} = {value}")
    return conn


def ensure_ledger(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migration (
            version     TEXT NOT NULL PRIMARY KEY,
            filename    TEXT NOT NULL,
            checksum    TEXT NOT NULL,
            applied_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
        ) STRICT
        """
    )


def discover(directory: Path) -> list[tuple[str, Path]]:
    files = sorted(directory.glob("*.sql"))
    return [(f.name.split("_", 1)[0], f) for f in files]


def applied(conn: sqlite3.Connection) -> dict[str, str]:
    return {
        row[0]: row[1]
        for row in conn.execute("SELECT version, checksum FROM schema_migration")
    }


def q(value: str) -> str:
    """Quote a SQL string literal (needed because executescript takes no params)."""
    return "'" + value.replace("'", "''") + "'"


def checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(conn: sqlite3.Connection) -> int:
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        print(f"ERROR: foreign key violations: {violations}", file=sys.stderr)
        return 3
    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    if integrity != "ok":
        print(f"ERROR: integrity_check = {integrity}", file=sys.stderr)
        return 4
    return 0


def apply_seeds(conn: sqlite3.Connection) -> None:
    """Apply db/seeds/*.sql.

    Seeds are versioned REFERENCE DATA (D-13), not migrations: they are not
    ledgered and are re-run on every --seed invocation. Every seed file must
    therefore be written idempotently (INSERT ... ON CONFLICT DO UPDATE/NOTHING).
    """
    seeds = discover(SEEDS_DIR)
    if not seeds:
        print("  (no seed files)")
        return
    for _version, path in seeds:
        script = "BEGIN;\n" + path.read_text(encoding="utf-8") + "\nCOMMIT;\n"
        try:
            conn.executescript(script)
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            print(f"FAILED seeding {path.name}", file=sys.stderr)
            raise
        print(f"  ->  seeded {path.name}")


def migrate(
    db_path: Path,
    status_only: bool = False,
    check_only: bool = False,
    seed: bool = False,
) -> int:
    conn = connect(db_path)
    try:
        if check_only:
            rc = verify(conn)
            if rc == 0:
                print(f"OK: integrity_check and foreign_key_check clean -> {db_path}")
            return rc

        ensure_ledger(conn)
        done = applied(conn)
        pending = []

        found = discover(MIGRATIONS_DIR)
        if not found:
            raise SystemExit(f"no migrations found in {MIGRATIONS_DIR}")

        for version, path in found:
            digest = checksum(path)
            if version in done:
                if done[version] != digest:
                    print(
                        f"ERROR: migration {path.name} changed after being applied "
                        f"(recorded {done[version][:12]}, on disk {digest[:12]}). "
                        f"Migrations are immutable once applied; add a new file.",
                        file=sys.stderr,
                    )
                    return 2
                print(f"  applied  {path.name}")
            else:
                pending.append((version, path, digest))
                print(f"  pending  {path.name}")

        if status_only:
            print(f"\n{len(done)} applied, {len(pending)} pending -> {db_path}")
            return 0

        for version, path, digest in pending:
            # executescript() implicitly commits any open transaction, so the
            # BEGIN/COMMIT must live inside the script itself for each migration
            # to be applied atomically.
            script = (
                "BEGIN;\n"
                + path.read_text(encoding="utf-8")
                + "\nINSERT INTO schema_migration (version, filename, checksum) VALUES "
                + f"({q(version)}, {q(path.name)}, {q(digest)});\n"
                + "COMMIT;\n"
            )
            try:
                conn.executescript(script)
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                print(f"FAILED applying {path.name}", file=sys.stderr)
                raise
            print(f"  ->  applied {path.name}")

        if seed:
            apply_seeds(conn)

        rc = verify(conn)
        if rc:
            return rc

        print(f"\nOK: {len(done) + len(pending)} migrations applied -> {db_path}")
        return 0
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Apply AI Intelligence Graph SQLite migrations."
    )
    parser.add_argument("--db", required=True, type=Path,
                        help="path to the single-file SQLite database")
    parser.add_argument("--status", action="store_true",
                        help="report applied/pending without applying")
    parser.add_argument("--check", action="store_true",
                        help="run integrity_check and foreign_key_check only")
    parser.add_argument("--seed", action="store_true",
                        help="apply db/seeds/*.sql after migrating (idempotent)")
    args = parser.parse_args()
    return migrate(args.db, status_only=args.status, check_only=args.check,
                   seed=args.seed)


if __name__ == "__main__":
    raise SystemExit(main())
