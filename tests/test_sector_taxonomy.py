"""Boundary coverage for the classification namespaces."""

from pathlib import Path
from typing import Literal, cast

import pytest

from deploy_workflow.reference_portfolios import Store
from deploy_workflow.rv_book import RvRow, RvValue
from deploy_workflow.sector_taxonomy import classify_row
from react_frontend.coverage_portfolios import PortfolioRef, load_portfolio_ref


def test_incomplete_bics_remains_filterable_with_tab_mapping() -> None:
    row = RvRow(
        "Desk Loans",
        7,
        {
            "Industry": RvValue("   "),
            "BICS_LEVEL_2_INDUSTRY_GROUP_NAME": RvValue("Banking"),
            "Sector": RvValue("Telecommunications"),
            "Desk Group": RvValue("   "),
            "Group": RvValue("Peer Group"),
        },
    )
    result = classify_row(
        row,
        {" DESK  loans ": ("Technology", "Software & Tech Services")},
        rv_snapshot_at="2026-12-05T10:00:00Z",
        match_state="stale",
    )
    assert (result.taxonomy, result.l1, result.l2) == (
        "admin_mapping",
        "Technology",
        "Software & Tech Services",
    )
    assert (result.bics_l1, result.bics_l2, result.desk_group) == (
        None,
        "Banking",
        "Peer Group",
    )
    assert (result.source_field, result.rv_snapshot_at, result.match_state) == (
        "tab_mapping",
        "2026-12-05T10:00:00Z",
        "stale",
    )


def test_industry_without_sector_stays_in_bloomberg_namespace() -> None:
    row = RvRow(
        "Universe",
        3,
        {
            "Industry": RvValue("Energy"),
            "Sector": RvValue(None, token="#N/A"),
            "BICS_LEVEL_1_SECTOR_NAME": RvValue("Materials"),
            "BICS_LEVEL_2_INDUSTRY_GROUP_NAME": RvValue("Materials"),
        },
    )
    result = classify_row(row)
    assert (result.taxonomy, result.l1, result.l2) == ("bloomberg_industry", "Energy", None)
    assert (result.bics_l1, result.bics_l2, result.source_field) == (
        "Materials",
        "Materials",
        "Industry",
    )


def test_load_portfolio_ref_validates_scope(tmp_path: Path) -> None:
    standing = Store(tmp_path / "standing")
    bad_ref = PortfolioRef(cast(Literal["standing", "run"], "invalid_scope"), "custom")
    for run_store in (None, Store(tmp_path / "run")):
        with pytest.raises(ValueError, match="unsupported portfolio scope: 'invalid_scope'"):
            load_portfolio_ref(standing, bad_ref, run_store=run_store)
    with pytest.raises(ValueError, match="a run store is required to load a run portfolio"):
        load_portfolio_ref(standing, PortfolioRef("run", "custom"))
