"""B-29/AC-16: pricing derivation is deterministic, code-only, never LLM-sourced."""
from __future__ import annotations

from src.pricing.rules import derive_pricing


def test_pr2_hf_spaces_always_free():
    r = derive_pricing(source_name="hf_spaces")
    assert r.pricingModel == "FREE" and r.pricing_source == "derived:PR-2" and r.rule_id == "PR-2"


def test_pr3_futuretools_confirmed_labels():
    assert derive_pricing(source_name="futuretools", futuretools_label="Free").pricingModel == "FREE"
    assert derive_pricing(source_name="futuretools", futuretools_label="Freemium").pricingModel == "FREEMIUM"
    assert derive_pricing(source_name="futuretools", futuretools_label="Paid").pricingModel == "PAID"
    assert derive_pricing(source_name="futuretools", futuretools_label="GitHub").pricingModel == "FREE"


def test_pr3_futuretools_unmapped_label_falls_to_pr6_not_a_derived_unknown():
    r = derive_pricing(source_name="futuretools", futuretools_label="Some Brand New Label")
    assert r.pricingModel == "UNKNOWN"
    assert r.pricing_source == "unknown"
    assert r.rule_id == "PR-6"  # never "derived:PR-3" with UNKNOWN


def test_pr4_product_hunt_always_unknown():
    r = derive_pricing(source_name="product_hunt")
    assert r.pricingModel == "UNKNOWN" and r.pricing_source == "unknown" and r.rule_id == "PR-4"


def test_pr6_default_when_nothing_applies():
    r = derive_pricing(source_name="some_unrecognized_source")
    assert r.pricingModel == "UNKNOWN" and r.pricing_source == "unknown" and r.rule_id == "PR-6"


def test_pricing_source_always_consistent_with_check_constraint_invariant():
    """Mirrors schema.md S3.2: (pricingModel=='UNKNOWN') == (pricing_source=='unknown')."""
    cases = [
        derive_pricing(source_name="hf_spaces"),
        derive_pricing(source_name="futuretools", futuretools_label="Paid"),
        derive_pricing(source_name="product_hunt"),
        derive_pricing(source_name="unknown_source"),
    ]
    for r in cases:
        assert (r.pricingModel == "UNKNOWN") == (r.pricing_source == "unknown")


def test_prompt_construction_never_mentions_pricing():
    """FR-96: the extraction prompt must never ask for/mention pricing."""
    from src.schemas.product import ProductLLMExtract

    field_names = set(ProductLLMExtract.model_fields.keys())
    assert "pricingModel" not in field_names
    assert "pricing_source" not in field_names
    assert not any("pric" in f.lower() for f in field_names)
