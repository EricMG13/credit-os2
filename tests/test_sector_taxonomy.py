from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from typing import Literal, cast

import pytest

from deploy_workflow import reference_portfolios as rp
from deploy_workflow.rv_book import BICS_HEADERS, RvRow, RvValue
from deploy_workflow.sector_taxonomy import classify_row
from react_frontend import coverage_portfolios as cp


def test_incomplete_bics_remains_filterable_with_tab_mapping() -> None:
    values = {"Industry": "   ", "Sector": "Telecommunications", "Group": "Peer Group"}
    values.update({BICS_HEADERS[1]: "Banking", "Desk Group": "   "})
    row = RvRow("Desk Loans", 7, {key: RvValue(value) for key, value in values.items()})
    pair, stamp = ("Technology", "Software & Tech Services"), "2026-12-05T10:00:00Z"
    result = classify_row(row, {" DESK  loans ": pair}, rv_snapshot_at=stamp, match_state="stale")
    assert result.taxonomy == "admin_mapping" and (result.l1, result.l2) == pair
    assert (result.bics_l1, result.bics_l2, result.desk_group) == (None, "Banking", "Peer Group")
    assert result.source_field == "tab_mapping"
    assert (result.rv_snapshot_at, result.match_state) == (stamp, "stale")


def test_industry_without_sector_stays_in_bloomberg_namespace() -> None:
    values = dict.fromkeys(BICS_HEADERS, RvValue("Materials"))
    values.update(Industry=RvValue("Energy"), Sector=RvValue(None, token="#N/A"))
    result = classify_row(RvRow("Universe", 3, values))
    assert (result.taxonomy, result.l1, result.l2) == ("bloomberg_industry", "Energy", None)
    assert result.bics_l1 == result.bics_l2 == "Materials"
    assert result.source_field == "Industry"


def test_taxonomy_cleans_subfields_and_validates_overrides() -> None:
    row = RvRow("Universe", 2, {"Sub-Sector": RvValue("   "), "Sub-Group": RvValue("#N/A N/A")})
    result = classify_row(row, override=(" Energy ", "#N/A"))
    assert (result.l1, result.l2, result.l3, result.sub_group) == ("Energy", None, None, None)
    for invalid in ("", "   ", "#N/A"):
        with pytest.raises(ValueError, match="override l1 must be non-empty"):
            classify_row(row, override=(invalid, None))


def test_compliance_status_with_and_without_exposure() -> None:
    for status in ("Fail", "Failed", "Non-compliant", "Not compliant"):
        assert cp.classify_compliance_status(status, " #N/A ") == "breached"
    assert cp.classify_compliance_status("Pass", " #N/A ") == "unknown"
    assert cp.classify_compliance_status("Watch", "#N/A") == "watch"
    assert cp.classify_compliance_status("Pass", "") == "compliant"


def test_mirrored_sector_limits_keep_the_breach() -> None:
    sector = "Leisure Facilities & Services"
    tab, status = "Compliance_Monitor", "Non-compliant"
    monitor = rp.Limit(tab, 2, "Sector Limit", "", "10%", "", "11%", "", status, "")
    sheet = "workbook.xlsx [Sector_Exposure]"
    exposure = rp.Limit(sheet, 3, "Sector", sector, "10%", "", "9%", "", "Pass", "")
    for parameter in (
        "Max single sector: {}",
        "Max single sector exposure: {}",
        "Sector concentration limit: {}",
        "Sector limit (% NAV): {}",
        "(Candidate's sector: {})",
        "Max single sector (candidate's sector: {})",
        "{} - exposure",
        "{} (% NAV)",
        "{} sector",
        "{} sector (% NAV)",
    ):
        row = replace(monitor, parameter=parameter.format(sector))
        (limit,) = cp.deduplicate_limits((row, exposure))
        assert (limit.state, limit.observed_status) == ("breached", status)
    assert cp._sector_key(replace(exposure, parameter="Max Media"), cp._EXPOSURE) == "max media"


def test_run_portfolio_pin_tracks_source_less_limits(tmp_path: Path) -> None:
    standing, run = rp.Store(tmp_path / "standing"), rp.Store(tmp_path / "run")
    limit = rp.Limit("Compliance_Monitor", 2, "Sector", "Tech", "10%", "", "9%", "", "Pass", "")
    alpha = rp.Position(2, borrower="Alpha LLC", weight=Decimal(12))
    positions = (alpha, rp.Position(3, borrower="Alpha Inc"))
    stamp = datetime(2026, 12, 5, tzinfo=UTC)
    portfolio = rp.Portfolio("custom", "Fund", "custom", None, stamp, (), positions, (limit,))
    run.save(portfolio)
    digest = cp.portfolio_content_sha256(portfolio)
    ref = cp.PortfolioRef("run", "custom", "run", content_sha256=digest)
    loaded = cp.load_portfolio_ref(standing, ref, run_store=run)
    assert loaded == (portfolio, replace(ref, stored_at=stamp))
    scope = cast(Literal["standing", "run"], "invalid_scope")
    for store in (None, run):
        with pytest.raises(ValueError, match="unsupported portfolio scope: 'invalid_scope'"):
            cp.load_portfolio_ref(standing, replace(ref, scope=scope), run_store=store)
    with pytest.raises(ValueError, match="a run store is required"):
        cp.load_portfolio_ref(standing, ref)
    with pytest.raises(ValueError, match="a run folder is required"):
        cp.load_portfolio_ref(standing, replace(ref, run_folder=" "), run_store=run)
    run.save(replace(portfolio, limits=(replace(limit, observed_status="Fail"),)))
    with pytest.raises(ValueError, match="portfolio content hash mismatch"):
        cp.load_portfolio_ref(standing, ref, run_store=run)
    summary = cp.summarize_portfolio(portfolio, [("alpha", ("Alpha LLC",), ())])
    assert summary.weight_label == "% Stated Weight"
    assert summary.holdings["alpha"].positions == (alpha,)


def test_sector_suffix_scan_stays_bounded() -> None:
    start, text = perf_counter(), cp.folded(" concentration ) (concentration" * 20 + "!")
    assert cp._SECTOR_SUFFIX.sub("", text) == text
    assert perf_counter() - start < 0.25
