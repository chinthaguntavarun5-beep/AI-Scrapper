"""
B-33 / FR-3 / AC-4 -- INVARIANT. AST-walks src/ and fails if any module
imports fastapi, uvicorn, starlette, or any app.* module. Written early,
before backend/app/ exists, so the boundary is enforced from day one.
"""
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = BACKEND_ROOT / "src"

FORBIDDEN_MODULES = {"fastapi", "uvicorn", "starlette"}


def _iter_py_files():
    return sorted(SRC_ROOT.rglob("*.py"))


def _imported_names(tree: ast.Module) -> list[str]:
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                names.append(node.module)
    return names


def test_no_forbidden_imports_anywhere_in_src():
    violations = []
    for path in _iter_py_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for name in _imported_names(tree):
            top = name.split(".")[0]
            if top in FORBIDDEN_MODULES:
                violations.append((str(path), name))
            if top == "app":
                violations.append((str(path), name))
    assert not violations, f"src/ must never import fastapi/uvicorn/starlette/app.*: {violations}"


def test_papers_scraper_runs_without_fastapi_importable():
    """
    Runs `python -m src.scrapers.papers --help` as a subprocess with
    `fastapi` absent from sys.modules (a fresh interpreter never imports it
    unless src/ does) -- proves headless runnability, not just import hygiene.
    """
    result = subprocess.run(
        [sys.executable, "-m", "src.scrapers.papers", "--help"],
        cwd=str(BACKEND_ROOT),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"stdout={result.stdout}\nstderr={result.stderr}"
    assert "fastapi" not in (result.stdout + result.stderr).lower()
