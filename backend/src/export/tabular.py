"""
Always-works CSV/XLSX exporter (B-19 -- END-TO-END MILESTONE). Requires no
credentials. Driven entirely by export/mapping.py -- defines zero tab/column
logic of its own. Idempotently re-runnable: writing the same output path
twice overwrites with identical content, never duplicates rows (the source
data itself is the source of truth; this just re-renders it).
"""
from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

from openpyxl import Workbook

from src.export.mapping import row_iterators
from src.observability.logger import get_logger, log_event

logger = get_logger("export.tabular")


def export_csv(conn: sqlite3.Connection, out_dir: str) -> list[str]:
    """One CSV file per tab (CSV has no multi-sheet concept)."""
    out_dir_path = Path(out_dir)
    out_dir_path.mkdir(parents=True, exist_ok=True)
    tabs = row_iterators(conn)
    written: list[str] = []
    for tab_name, (columns, rows) in tabs.items():
        safe_name = tab_name.replace(" ", "_")
        path = out_dir_path / f"{safe_name}.csv"
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=columns)
            writer.writeheader()
            for row in rows:
                writer.writerow({k: row.get(k, "") for k in columns})
        written.append(str(path))
    log_event(logger, 20, "csv_export_complete", files=written, row_counts={k: len(v[1]) for k, v in tabs.items()})
    return written


def export_xlsx(conn: sqlite3.Connection, out_path: str) -> str:
    """One workbook, six sheets (one per tab), matching FR-70's six-tab spec."""
    tabs = row_iterators(conn)
    wb = Workbook()
    wb.remove(wb.active)
    for tab_name, (columns, rows) in tabs.items():
        ws = wb.create_sheet(title=tab_name[:31])  # Excel sheet name limit
        ws.append(columns)
        for row in rows:
            ws.append([row.get(c, "") for c in columns])
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    log_event(logger, 20, "xlsx_export_complete", path=out_path, row_counts={k: len(v[1]) for k, v in tabs.items()})
    return out_path
