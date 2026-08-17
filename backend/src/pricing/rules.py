"""
Pricing derivation rule table (B-29 / FR-96..FR-99 -- INVARIANT). A single
rule table in code, stable rule IDs, PRD S4.2.1 verbatim. `pricingModel` is
NEVER produced by the LLM -- callers pass only deterministic, non-LLM
signals (a parsed label string, or nothing) into `derive_pricing()`.

CHECK constraint reminder (schema.md S3.2): `(pricingModel='UNKNOWN') ==
(pricing_source='unknown')`. Every branch below satisfies that by
construction -- there is no way to reach UNKNOWN with a non-'unknown'
pricing_source or vice versa.
"""
from __future__ import annotations

from dataclasses import dataclass

from src.schemas.product import PricingModel

# --- PR-3: futuretools.io label vocabulary -----------------------------
# CONFIRMED LIVE 2026-08-16 by sampling ~65 real tool detail pages
# (https://futuretools.io/tools/<slug>) across three sitemap shards and
# reading the page's own `<dt>Pricing</dt><dd>...</dd>` field. The observed
# vocabulary is exactly: "Free", "Freemium", "Paid", "GitHub" -- the last
# one is the site's own convention for open-source tools (it appears IN THE
# PRICING FIELD in place of a tier), which we map to FREE since an
# open-source tool is free to access by definition.
FUTURETOOLS_LABEL_MAP: dict[str, PricingModel] = {
    "free": "FREE",
    "freemium": "FREEMIUM",
    "paid": "PAID",
    "github": "FREE",
}

# --- PR-5: theresanaiforthat.com badge vocabulary (only if FR-13 built) --
# NOT YET CONFIRMED LIVE -- FR-13 (Playwright, Cloudflare-fronted) was not
# built in this pass (see final report). Left here, empty, so a future
# implementer adds a row rather than inventing a mapping without live
# confirmation, matching PR-5's stated requirement.
THERESANAIFORTHAT_BADGE_MAP: dict[str, PricingModel] = {}


@dataclass
class PricingResult:
    pricingModel: PricingModel
    pricing_source: str
    rule_id: str


def pr1_stated(explicit_label: str | None, mapper: dict[str, PricingModel]) -> PricingResult | None:
    """PR-1: any source with an explicit, deterministically-parsed pricing field/label."""
    if not explicit_label:
        return None
    mapped = mapper.get(explicit_label.strip().lower())
    if mapped is None:
        return None
    return PricingResult(pricingModel=mapped, pricing_source="stated", rule_id="PR-1")


def pr2_hf_spaces(source_name: str) -> PricingResult | None:
    """PR-2: HF Spaces -- platform semantics, publicly listed Spaces are free to view/use."""
    if source_name != "hf_spaces":
        return None
    return PricingResult(pricingModel="FREE", pricing_source="derived:PR-2", rule_id="PR-2")


def pr3_futuretools(label: str | None) -> PricingResult | None:
    """PR-3: futuretools.io's own label vocabulary, confirmed live (see FUTURETOOLS_LABEL_MAP)."""
    if not label:
        return None
    mapped = FUTURETOOLS_LABEL_MAP.get(label.strip().lower())
    if mapped is None:
        return None  # unmapped label -> falls through to PR-6, NEVER a derived UNKNOWN
    return PricingResult(pricingModel=mapped, pricing_source="derived:PR-3", rule_id="PR-3")


def pr4_product_hunt(source_name: str) -> PricingResult | None:
    """PR-4: Product Hunt GraphQL exposes no reliable pricing field."""
    if source_name != "product_hunt":
        return None
    return PricingResult(pricingModel="UNKNOWN", pricing_source="unknown", rule_id="PR-4")


def pr5_theresanaiforthat(badge: str | None) -> PricingResult | None:
    """PR-5: theresanaiforthat.com badge vocabulary -- only meaningful if FR-13 is built."""
    if not badge:
        return None
    mapped = THERESANAIFORTHAT_BADGE_MAP.get(badge.strip().lower())
    if mapped is None:
        return None
    return PricingResult(pricingModel=mapped, pricing_source="derived:PR-5", rule_id="PR-5")


def pr6_default() -> PricingResult:
    """PR-6: anti-fabrication default of last resort -- no applicable rule, no stated signal."""
    return PricingResult(pricingModel="UNKNOWN", pricing_source="unknown", rule_id="PR-6")


def derive_pricing(
    *, source_name: str, explicit_label: str | None = None, futuretools_label: str | None = None,
    theresanaiforthat_badge: str | None = None,
) -> PricingResult:
    """
    Adding a product source requires adding a rule row/branch here -- never
    scattering pricing logic per-scraper. Tried in PR-1..PR-6 order; the
    first applicable rule wins; PR-6 is the anti-fabrication floor.
    """
    for candidate in (
        pr1_stated(explicit_label, FUTURETOOLS_LABEL_MAP),
        pr2_hf_spaces(source_name),
        pr3_futuretools(futuretools_label),
        pr4_product_hunt(source_name),
        pr5_theresanaiforthat(theresanaiforthat_badge),
    ):
        if candidate is not None:
            return candidate
    return pr6_default()
