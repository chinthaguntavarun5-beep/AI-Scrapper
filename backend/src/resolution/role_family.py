"""
Job.role_family normalization (OQ-5 / B-25). `role_family` is a FREE STRING,
not an enum -- this is a small, documented mapping table; unmapped values
pass through verbatim (never dropped, never forced into a bucket).
"""
from __future__ import annotations

ROLE_FAMILY_MAP: dict[str, str] = {
    "software dev": "Engineering",
    "software development": "Engineering",
    "software engineering": "Engineering",
    "programming": "Engineering",
    "dev": "Engineering",
    "engineering": "Engineering",
    "data science": "Research",
    "machine learning": "Research",
    "ai": "Research",
    "research": "Research",
    "product": "Product",
    "product management": "Product",
    "design": "Design",
    "devops & sysadmin": "Engineering",
    "devops": "Engineering",
    "customer support": "Support",
    "customer success": "Support",
    "sales": "Sales",
    "marketing": "Marketing",
}


def normalize_role_family(raw: str | None) -> str:
    if not raw or not raw.strip():
        return "Unspecified"
    key = raw.strip().lower()
    return ROLE_FAMILY_MAP.get(key, raw.strip())
