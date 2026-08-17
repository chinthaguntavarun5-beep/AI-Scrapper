"""
Google Sheets exporter (B-31 / FR-70, FR-73). gspread + service account.
Six tabs, driven entirely by export/mapping.py. Does NOT create the sheet
-- GOOGLE_SHEET_ID must already exist and be shared with the service
account's email (OQ-12). Fails loudly and honestly when credentials are
absent -- never implies success (FR-73).
"""
from __future__ import annotations

import json
import sqlite3

from src.config.settings import SETTINGS
from src.export.mapping import get_tabs, row_iterators
from src.observability.logger import get_logger, log_event

logger = get_logger("export.sheets")


class SheetsExportUnavailable(RuntimeError):
    """Raised when GOOGLE_SERVICE_ACCOUNT_JSON / GOOGLE_SHEET_ID are missing -- caller must
    report this plainly, never silently skip or imply success (FR-73)."""


def is_configured() -> bool:
    return bool(SETTINGS.google_service_account_json) and bool(SETTINGS.google_sheet_id)


def export_to_sheets(conn: sqlite3.Connection) -> dict:
    """
    Returns {"status": "success", "tabs": {...counts...}} on success, or
    raises SheetsExportUnavailable with a clear message when credentials are
    absent. Everything up to the final gspread auth call is exercised by
    tests/test_export_sheets_offline.py WITHOUT credentials (payload shape
    only) -- the actual write is unverified until credentials arrive.
    """
    if not is_configured():
        raise SheetsExportUnavailable(
            "GOOGLE_SERVICE_ACCOUNT_JSON and/or GOOGLE_SHEET_ID are not set. "
            "The Sheets export path is UNVERIFIED until service-account credentials arrive "
            "(FR-73) -- use the CSV/XLSX exporter (src/export/tabular.py) in the meantime."
        )

    import gspread
    from google.oauth2.service_account import Credentials

    scopes = ["https://www.googleapis.com/auth/spreadsheets"]
    info = json.loads(SETTINGS.google_service_account_json)
    creds = Credentials.from_service_account_info(info, scopes=scopes)
    client = gspread.authorize(creds)
    sheet = client.open_by_key(SETTINGS.google_sheet_id)

    tabs = row_iterators(conn)
    result_counts = {}
    for tab_name, (columns, rows) in tabs.items():
        try:
            ws = sheet.worksheet(tab_name)
            ws.clear()
        except gspread.WorksheetNotFound:
            ws = sheet.add_worksheet(title=tab_name, rows=str(max(100, len(rows) + 10)), cols=str(len(columns) + 2))

        values = [columns] + [[str(row.get(c, "")) for c in columns] for row in rows]
        ws.update(values)
        result_counts[tab_name] = len(rows)
        log_event(logger, 20, "sheets_tab_written", tab=tab_name, rows=len(rows))

    log_event(logger, 20, "sheets_export_complete", counts=result_counts)
    return {"status": "success", "tabs": result_counts}


def build_payload_offline(conn: sqlite3.Connection) -> dict:
    """
    Testable WITHOUT credentials: builds the exact {tab: (columns, rows)}
    payload that export_to_sheets() would write, so the row-shape logic is
    verified even though the final gspread auth call cannot be (B-31 risk
    mitigation -- everything except the last auth call is testable).
    """
    tabs = row_iterators(conn)
    return {name: {"columns": cols, "row_count": len(rows)} for name, (cols, rows) in tabs.items()}
