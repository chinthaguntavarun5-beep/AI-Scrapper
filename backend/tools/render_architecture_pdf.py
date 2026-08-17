#!/usr/bin/env python
"""Render `backend/architecture.md` -> `backend/architecture.pdf` (FR-88/AC-12).

The original PDF was produced with an ad-hoc `reportlab` invocation and no
script was committed, so this file exists to make the render reproducible and
to make the 3-page limit a hard, checked failure rather than something a human
has to eyeball.

Usage (from `backend/`):

    ./.venv/Scripts/python.exe tools/render_architecture_pdf.py

Exits non-zero and leaves the previous PDF in place if the rendered document
exceeds MAX_PAGES. Dependencies (`reportlab`, `pypdf`) are already pinned in
`requirements.txt` for exactly this purpose.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
from pypdf import PdfReader

MAX_PAGES = 3
HERE = Path(__file__).resolve().parent.parent
SOURCE = HERE / "architecture.md"
TARGET = HERE / "architecture.pdf"

BODY = ParagraphStyle(
    "body", fontName="Helvetica", fontSize=8.4, leading=10.4,
    alignment=TA_JUSTIFY, spaceAfter=4,
)
H1 = ParagraphStyle(
    "h1", parent=BODY, fontName="Helvetica-Bold", fontSize=13, leading=15,
    spaceBefore=0, spaceAfter=6, alignment=0,
)
H2 = ParagraphStyle(
    "h2", parent=BODY, fontName="Helvetica-Bold", fontSize=10, leading=12,
    spaceBefore=7, spaceAfter=3, alignment=0,
)
NOTE = ParagraphStyle(
    "note", parent=BODY, fontName="Helvetica-Oblique", fontSize=7.6, leading=9.4,
    leftIndent=10, textColor="#333333",
)


def inline(text: str) -> str:
    """Markdown inline -> reportlab mini-HTML. Escape first, then mark up.

    Code spans are protected behind placeholders before the bold regex runs,
    so a literal ``**`` inside backticks (e.g. `` `2**attempt` ``) can never
    be mistaken for a bold marker and pair up with an unrelated ``**`` later
    in the same paragraph, which previously produced mismatched <b>/<font>
    nesting and a hard reportlab parse error.
    """
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    code_spans: list[str] = []

    def stash(match: re.Match) -> str:
        code_spans.append(match.group(1))
        return f"\x00{len(code_spans) - 1}\x00"

    text = re.sub(r"`(.+?)`", stash, text, flags=re.S)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text, flags=re.S)
    text = re.sub(
        r"\x00(\d+)\x00",
        lambda m: f'<font face="Courier" size="7.6">{code_spans[int(m.group(1))]}</font>',
        text,
    )
    return text


def blocks(md: str):
    for raw in re.split(r"\n\s*\n", md.strip()):
        lines = [ln.rstrip() for ln in raw.strip().splitlines()]
        if not lines:
            continue
        if lines[0].startswith("# "):
            yield Paragraph(inline(lines[0][2:]), H1)
        elif lines[0].startswith("## "):
            yield Paragraph(inline(lines[0][3:]), H2)
        elif lines[0].startswith(">"):
            body = " ".join(ln.lstrip("> ").strip() for ln in lines)
            yield Paragraph(inline(body), NOTE)
            yield Spacer(1, 3)
        else:
            yield Paragraph(inline(" ".join(lines)), BODY)


def main() -> int:
    if not SOURCE.exists():
        print(f"missing source: {SOURCE}", file=sys.stderr)
        return 2

    tmp = TARGET.with_suffix(".pdf.tmp")
    doc = SimpleDocTemplate(
        str(tmp), pagesize=LETTER,
        leftMargin=0.62 * inch, rightMargin=0.62 * inch,
        topMargin=0.55 * inch, bottomMargin=0.55 * inch,
        title="AI-Scrapper architecture (S10.1-S10.4)",
    )
    doc.build(list(blocks(SOURCE.read_text(encoding="utf-8"))))

    pages = len(PdfReader(str(tmp)).pages)
    if pages > MAX_PAGES:
        tmp.unlink(missing_ok=True)
        print(
            f"REFUSING TO PUBLISH: rendered to {pages} pages, limit is {MAX_PAGES} "
            f"(FR-88). Trim architecture.md and re-run; the existing "
            f"architecture.pdf was left untouched.",
            file=sys.stderr,
        )
        return 1

    tmp.replace(TARGET)
    print(f"wrote {TARGET} ({pages} page(s), limit {MAX_PAGES})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
