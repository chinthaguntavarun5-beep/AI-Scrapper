"""
413 / context-overflow handling (B-15). Applied BEFORE any provider call in
this order: (1) strip boilerplate with the HTML parser, never the LLM;
(2) estimate size and check against the rung's context limit; (3) priority
truncation -- keep title/byline/date/first-N-paragraphs over mid-document
content when a truncate is still needed after stripping.
"""
from __future__ import annotations

from dataclasses import dataclass

from bs4 import BeautifulSoup

CHARS_PER_TOKEN_ESTIMATE = 4


def strip_boilerplate(html_or_text: str) -> str:
    """Deterministic HTML parser stripping -- never the LLM (FR-44 step 1)."""
    if "<" not in html_or_text:
        return html_or_text  # already plain text
    soup = BeautifulSoup(html_or_text, "lxml")
    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "form", "noscript"]):
        tag.decompose()
    for el in soup.select('[class*="cookie"], [id*="cookie"], [class*="banner"], [class*="newsletter"]'):
        el.decompose()
    text = soup.get_text(separator="\n")
    lines = [ln.strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // CHARS_PER_TOKEN_ESTIMATE)


@dataclass
class TruncationResult:
    text: str
    truncated: bool
    original_chars: int
    final_chars: int
    context_limit: int


def priority_truncate(
    text: str, *, context_limit_tokens: int, title: str | None = None, byline: str | None = None,
    date: str | None = None, reserve_tokens_for_output: int = 2000,
) -> TruncationResult:
    """
    Priority order when truncation is unavoidable: title, byline/authors,
    date, then the first N paragraphs -- mid/late-document content is
    dropped first. Stated explicitly here (and in architecture.pdf) per
    B-15's acceptance criterion.
    """
    original_chars = len(text)
    budget_tokens = max(500, context_limit_tokens - reserve_tokens_for_output)
    budget_chars = budget_tokens * CHARS_PER_TOKEN_ESTIMATE

    if original_chars <= budget_chars:
        return TruncationResult(text=text, truncated=False, original_chars=original_chars,
                                 final_chars=original_chars, context_limit=context_limit_tokens)

    header_parts = [p for p in (title, byline, date) if p]
    header = "\n".join(header_parts)
    remaining_budget = max(200, budget_chars - len(header) - 50)

    paragraphs = [p for p in text.split("\n\n") if p.strip()]
    kept: list[str] = []
    used = 0
    for p in paragraphs:
        if used + len(p) > remaining_budget:
            break
        kept.append(p)
        used += len(p) + 2

    body = "\n\n".join(kept)
    final_text = f"{header}\n\n{body}".strip() if header else body
    return TruncationResult(
        text=final_text, truncated=True, original_chars=original_chars,
        final_chars=len(final_text), context_limit=context_limit_tokens,
    )
