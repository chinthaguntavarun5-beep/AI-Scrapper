"""Full-text extraction (B-24 / FR-30): site-specific selectors for the three
summary-only feeds, generic readability fallback otherwise."""
from __future__ import annotations

from bs4 import BeautifulSoup

SITE_SELECTORS: dict[str, list[str]] = {
    "techcrunch.com": ["div.entry-content", "div.article-content"],
    "the-decoder.com": ["div.post-content", "article"],
    "huggingface.co": ["div.blog-content", "article"],
}


def extract_with_selector(html: str, host: str) -> str | None:
    selectors = next((v for k, v in SITE_SELECTORS.items() if k in host), None)
    if not selectors:
        return None
    soup = BeautifulSoup(html, "lxml")
    for sel in selectors:
        node = soup.select_one(sel)
        if node:
            for tag in node(["script", "style"]):
                tag.decompose()
            text = node.get_text(separator="\n").strip()
            if len(text) > 200:
                return text
    return None


def extract_readability(html: str) -> str | None:
    try:
        from readability import Document
    except ImportError:
        return None
    try:
        doc = Document(html)
        summary_html = doc.summary()
    except Exception:  # noqa: BLE001 -- fall through, never crash the run
        return None
    soup = BeautifulSoup(summary_html, "lxml")
    text = soup.get_text(separator="\n").strip()
    return text if len(text) > 200 else None


def extract_full_text(html: str, *, host: str) -> str | None:
    return extract_with_selector(html, host) or extract_readability(html)
