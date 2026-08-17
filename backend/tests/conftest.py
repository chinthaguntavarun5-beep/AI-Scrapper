from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_ROOT.parent
MIGRATE_PY = PROJECT_ROOT / "db" / "migrate.py"


@pytest.fixture()
def test_db(tmp_path) -> str:
    """A fresh migrated+seeded sqlite db per test, isolated from backend/var/aig.db."""
    db_path = tmp_path / "test.db"
    result = subprocess.run(
        [sys.executable, str(MIGRATE_PY), "--db", str(db_path), "--seed"],
        cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, f"migration failed: {result.stdout}\n{result.stderr}"
    return str(db_path)


@pytest.fixture()
def conn(test_db):
    from src.storage.db import get_connection

    c = get_connection(test_db)
    yield c
    c.close()


@pytest.fixture()
def api_db(test_db):
    """B-api tests: point the process-wide SETTINGS singleton at an isolated,
    already-migrated test db (SETTINGS is a frozen dataclass module
    singleton shared by every `src.*`/`app.*` module that calls
    `get_connection()` with no argument -- this is the one legitimate place
    to mutate it, and it is restored after the test)."""
    from src.config.settings import SETTINGS

    original = SETTINGS.db_path
    object.__setattr__(SETTINGS, "db_path", test_db)
    try:
        yield test_db
    finally:
        object.__setattr__(SETTINGS, "db_path", original)


@pytest.fixture()
def api_client(api_db):
    """A TestClient over a freshly built app instance, bound to `api_db`.
    Runs the app's lifespan (so the on_startup reaper executes), but skips
    the startup migration subprocess step (already applied by the `test_db`
    fixture -- re-running it is harmless but adds a subprocess spawn per
    test) by pre-seeding the schema_migration ledger check to a no-op via
    monkeypatching `app.main._run_migrations`."""
    from starlette.testclient import TestClient

    import app.main as app_main

    original = app_main._run_migrations
    app_main._run_migrations = lambda: None
    try:
        application = app_main.create_app()
        with TestClient(application) as client:
            yield client
    finally:
        app_main._run_migrations = original
