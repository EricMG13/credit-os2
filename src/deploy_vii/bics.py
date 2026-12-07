"""The owner's BICS level 1 / level 2 list (ruling G-20), shared by the context contract and the
RV book sector assignment (``deploy_workflow.bics_sectors`` re-exports it)."""

from __future__ import annotations

from collections.abc import Mapping

BICS: Mapping[str, tuple[str, ...]] = {
    "Communications": ("Media", "Telecommunications"),
    "Consumer Discretionary": (
        "Consumer Discretionary Products",
        "Consumer Discretionary Services",
        "Retail & Wholesale - Discretionary",
    ),
    "Consumer Staples": ("Consumer Staple Products", "Retail & Wholesale - Staples"),
    "Energy": ("Oil & Gas", "Renewable Energy"),
    "Financials": ("Banking", "Financial Services", "Insurance"),
    "Health Care": ("Health Care", "Pharmaceuticals & Biotechnology"),
    "Industrials": ("Industrial Products", "Industrial Services", "Transportation & Logistics"),
    "Materials": ("Materials",),
    "Real Estate": ("Real Estate",),
    "Technology": ("Software & Tech Services", "Tech Hardware & Semiconductors"),
    "Utilities": ("Utilities",),
}
