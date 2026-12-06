"""The sector the Start Run RV pre-fill suggests is the Level 2 value only (owner ruling
2026-12-06), so a sector limit named for it reads as that sector's limit in the recommendation."""

from __future__ import annotations

from datetime import UTC, datetime

from deploy_workflow import recommendation as rec
from deploy_workflow.reference_portfolios import Limit
from deploy_workflow.rv_book import (
    SCHEMA_TWO_TAB_V2,
    TAB_KIND_UNIVERSE,
    RvBookRead,
    RvRow,
    RvValue,
    TabRead,
)
from react_frontend.market_match import match_issuer_suggestion

READ_AT = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)


def _book(industry: str, sector: str) -> RvBookRead:
    row = RvRow(
        "Universe",
        3,
        {
            "Borrower Name": RvValue("Softco Holdings"),
            "Company": RvValue("Softco Group"),
            "Industry": RvValue(industry),
            "Sector": RvValue(sector),
        },
    )
    tab = TabRead("Universe", "ok", (row,), {}, False, READ_AT, (), (), (), TAB_KIND_UNIVERSE)
    return RvBookRead(
        read_at=READ_AT, tabs=(tab,), schema_version=SCHEMA_TWO_TAB_V2, date_source="header"
    )


def _limit() -> Limit:
    return Limit(
        source="constraints.xlsx",
        row=5,
        category="Sector",
        parameter="Software",
        limit="≤ 15.0% NAV",
        breach_type="Hard",
        current_exposure="16.0%",
        headroom="-1.0%",
        observed_status="Breach",
        notes="",
    )


def _prefilled_sector(industry: str, sector: str) -> str:
    found = match_issuer_suggestion(_book(industry, sector), name="Softco Holdings")
    assert found["matchState"] == "unique"
    return str(found["classification"]["suggestedSector"])


def test_prefilled_sector_is_level_two_only_and_breached_limit_reads_breached() -> None:
    sector = _prefilled_sector("Technology", "Software")
    assert sector == "Software"
    assert rec._kind(_limit(), sector) == "sector"
    assert rec._sector_reading(_limit(), sector)[0] == "breached"


def test_prefilled_sector_without_level_two_is_level_one() -> None:
    assert _prefilled_sector("Technology", "") == "Technology"
