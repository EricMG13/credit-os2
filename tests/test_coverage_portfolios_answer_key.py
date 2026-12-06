"""Frozen independent answer key for PR 1B: Sector Taxonomy Namespaces (`sector_taxonomy.py`)
and Coverage Reference Portfolio Bridge (`coverage_portfolios.py`).

Derived directly from `docs/superpowers/specs/2026-12-05-coverage-workbench.md` (§2.3.3, §3.2,
§7 #1). Expected values are hand-computed independently of production code. Production modules
are imported inside tests. The implementer MUST NOT edit this file."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from deploy_workflow import reference_portfolios as rp

STORED_AT = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)


# --- 1. Sector Taxonomy precedence & dual Bloomberg Industry + BICS retention --------------------


def test_taxonomy_precedence_dual_bics_and_independent_desk_group() -> None:
    from deploy_workflow.rv_book import RvRow, RvValue
    from deploy_workflow.sector_taxonomy import classify_row

    mapping = {"software": ("Technology", "Software & Tech Services")}
    dual_row = RvRow(
        "Universe",
        2,
        {
            "Industry": RvValue("Communications"),
            "Sector": RvValue("Telecommunications"),
            "BICS_LEVEL_1_SECTOR_NAME": RvValue("Technology"),
            "BICS_LEVEL_2_INDUSTRY_GROUP_NAME": RvValue("Software & Tech Services"),
            "Sub-Sector": RvValue("Cable"),
            "Sub-Group": RvValue("Broadband"),
            "Desk Group": RvValue("US Telecoms"),
        },
    )
    c_dual = classify_row(dual_row, mapping, rv_snapshot_at="2026-12-05T09:00:00+00:00")
    assert c_dual.taxonomy == "bloomberg_industry"
    assert (c_dual.l1, c_dual.l2, c_dual.l3, c_dual.sub_group) == (
        "Communications",
        "Telecommunications",
        "Cable",
        "Broadband",
    )
    assert (c_dual.bics_l1, c_dual.bics_l2) == ("Technology", "Software & Tech Services")
    assert c_dual.desk_group == "US Telecoms"
    assert c_dual.match_state == "unique"

    # Analyst override wins while keeping Desk Group and BICS filterable
    c_over = classify_row(dual_row, mapping, override=("Industrials", "Aerospace"))
    assert (c_over.taxonomy, c_over.l1, c_over.l2, c_over.match_state) == (
        "analyst_override",
        "Industrials",
        "Aerospace",
        "overridden",
    )
    assert c_over.desk_group == "US Telecoms"
    assert c_over.bics_l1 == "Technology"

    # BICS fallback when Bloomberg Industry absent
    bics_only = RvRow(
        "software",
        3,
        {
            "BICS_LEVEL_1_SECTOR_NAME": RvValue("Financials"),
            "BICS_LEVEL_2_INDUSTRY_GROUP_NAME": RvValue("Banking"),
            "Sub-Sector": RvValue("Regional"),
        },
    )
    c_bics = classify_row(bics_only, mapping)
    assert (c_bics.taxonomy, c_bics.l1, c_bics.l2) == ("bics", "Financials", "Banking")

    # Admin mapping fallback & peer Group fallback
    mapped_only = RvRow("software", 4, {"Group": RvValue("SaaS Peers")})
    c_map = classify_row(mapped_only, mapping)
    assert (c_map.taxonomy, c_map.l1, c_map.l2, c_map.desk_group) == (
        "admin_mapping",
        "Technology",
        "Software & Tech Services",
        "SaaS Peers",
    )

    # Unclassified fallback
    c_none = classify_row(RvRow("unknown", 5, {}), mapping, match_state="unmatched")
    assert (c_none.taxonomy, c_none.l1, c_none.l2, c_none.match_state) == (
        "none",
        "Unclassified",
        None,
        "unmatched",
    )


# --- 2. 4-State compliance & exact-sector cross-sheet deduplication (no substring collision!) ----


def test_four_state_compliance_and_exact_sector_deduplication() -> None:
    from react_frontend.coverage_portfolios import classify_compliance_status, deduplicate_limits

    assert classify_compliance_status("No breach") == "compliant"
    assert classify_compliance_status("Not in breach") == "compliant"
    assert classify_compliance_status("Watch") == "watch"
    assert classify_compliance_status("Breach") == "breached"
    assert classify_compliance_status("In breach") == "breached"
    assert classify_compliance_status("Not assessed") == "unknown"
    assert classify_compliance_status("") == "unknown"

    # Spec §7 #1: 5 canonical limits including mirrored Technology limit on both sheets
    # PLUS "Clean Tech" vs "Tech" non-collision check!
    raw_limits = (
        rp.Limit(
            "Compliance_Monitor",
            2,
            "Sector",
            "Sector limit: Tech",
            "<= 15%",
            "Hard",
            "16.0%",
            "-1.0%",
            "Breach",
            "",
        ),
        rp.Limit(
            "Sector_Exposure", 7, "Sector", "Tech", "<= 15%", "Hard", "16.0%", "-1.0%", "Breach", ""
        ),
        rp.Limit(
            "Compliance_Monitor",
            3,
            "Sector",
            "Sector limit: Clean Tech",
            "<= 10%",
            "Hard",
            "8.0%",
            "+2.0%",
            "No breach",
            "",
        ),
        rp.Limit(
            "Compliance_Monitor",
            4,
            "Rating",
            "CCC bucket",
            "<= 7.5%",
            "Hard",
            "7.0%",
            "+0.5%",
            "Watch",
            "",
        ),
        rp.Limit(
            "Compliance_Monitor",
            5,
            "Issuer",
            "Single name",
            "<= 2.5%",
            "Hard",
            "1.5%",
            "+1.0%",
            "Not in breach",
            "",
        ),
        rp.Limit(
            "Compliance_Monitor",
            6,
            "Liquidity",
            "Min liquidity",
            ">= 1.5x",
            "Soft",
            "",
            "",
            "Not assessed",
            "",
        ),
    )
    deduped = deduplicate_limits(raw_limits)
    assert len(deduped) == 5  # Tech reconciled once; Clean Tech stayed distinct!
    tech = next(
        item
        for item in deduped
        if "clean" not in item.parameter.casefold() and "tech" in item.parameter.casefold()
    )
    assert tech.state == "breached"
    assert set(tech.sources) == {("Compliance_Monitor", 2), ("Sector_Exposure", 7)}
    clean_tech = next(item for item in deduped if "clean tech" in item.parameter.casefold())
    assert clean_tech.state == "compliant"
    assert clean_tech.sources == (("Compliance_Monitor", 3),)

    counts = {
        s: sum(1 for item in deduped if item.state == s)
        for s in ("compliant", "watch", "breached", "unknown")
    }
    assert counts == {"compliant": 2, "watch": 1, "breached": 1, "unknown": 1}


# --- 3. Portfolio bridge: matching, ambiguity withholding, denominators, and Store hydration -----


def test_portfolio_summary_matching_ambiguity_denominators_and_store_load(tmp_path: Path) -> None:
    from react_frontend.coverage_portfolios import (
        PortfolioRef,
        load_portfolio_ref,
        summarize_portfolio,
    )

    positions = (
        rp.Position(
            2,
            borrower="Alpha Holdings LLC",
            figi="BBG000ALPHA1",
            market_value=Decimal(300),
            market_value_currency="USD",
            mid_price=Decimal("99.5"),
        ),
        rp.Position(
            3,
            borrower="Alpha Holdings",
            market_value=None,
            market_value_currency="USD",
            mid_price=None,
        ),
        rp.Position(
            4,
            borrower="Shared Target Inc",
            figi="BBG000SHARE1",
            market_value=Decimal(200),
            market_value_currency="USD",
            mid_price=Decimal("98.0"),
        ),
        rp.Position(
            5,
            borrower="Uncovered Peer Corp",
            market_value=Decimal(500),
            market_value_currency="USD",
            mid_price=Decimal("100.0"),
        ),
    )
    portfolio = rp.Portfolio(
        key="clo",
        name="CLO Portfolio",
        kind="clo",
        as_of=date(2026, 12, 1),
        stored_at=STORED_AT,
        sources=(rp.SourceFile("holdings.xlsx", "a" * 64),),
        positions=positions,
        limits=(
            rp.Limit(
                "Compliance_Monitor",
                2,
                "Sector",
                "Software",
                "<= 15%",
                "Hard",
                "16%",
                "-1%",
                "Breach",
                "",
            ),
        ),
    )
    store = rp.Store(tmp_path / "standing")
    store.save(portfolio)
    loaded, hydrated = load_portfolio_ref(store, PortfolioRef("standing", "clo"))
    assert loaded.key == "clo" and hydrated.as_of == date(2026, 12, 1)
    assert hydrated.content_sha256 is not None and len(hydrated.content_sha256) == 64

    issuers = (
        ("id:alpha", ("Alpha Holdings Inc",), ("BBG000ALPHA1",)),
        ("id:claimant_a", ("Shared Target",), ()),
        ("id:claimant_b", ("Other Name",), ("BBG000SHARE1",)),
    )
    summary = summarize_portfolio(loaded, issuers, scope="standing")
    assert summary.weight_label == "% Priced MV"
    assert (
        summary.held_positions,
        summary.matched_positions,
        summary.priced_positions,
        summary.weighted_positions,
    ) == (4, 2, 3, 3)
    assert summary.partial_weight is True and summary.mixed_currency is False
    # Alpha matched rows 2 & 3 (300 / 1000 priced MV = 30%, 1 unweighted)
    alpha = summary.holdings["id:alpha"]
    assert (
        alpha.weight == Decimal(30)
        and alpha.unweighted_positions == 1
        and alpha.partial_weight is True
    )
    # Shared Target claimed by both claimant_a & claimant_b -> withheld as ambiguous!
    assert "id:claimant_a" not in summary.holdings and "id:claimant_b" not in summary.holdings
    assert len(summary.ambiguous_positions) == 1
    assert set(summary.ambiguous_positions[0].claimed_by) == {"id:claimant_a", "id:claimant_b"}
    assert [p.borrower for p in summary.uncovered_positions] == ["Uncovered Peer Corp"]

    # Stated weight vs template % NAV vs mixed currency MV
    stated_pf = rp.Portfolio(
        key="tpl",
        name="Template Fund",
        kind="custom",
        as_of=date(2026, 12, 1),
        stored_at=STORED_AT,
        sources=(rp.SourceFile("tpl.xlsx", "b" * 64),),
        positions=(rp.Position(2, borrower="Alpha Holdings LLC", weight=Decimal("12.5")),),
        columns_found=(("weight", "pct_nav"),),
    )
    tpl_sum = summarize_portfolio(stated_pf, issuers, scope="run", run_folder="run-1")
    assert tpl_sum.weight_label == "% NAV (template stated)"
    assert tpl_sum.holdings["id:alpha"].weight == Decimal("12.5")

    mixed_pf = rp.Portfolio(
        key="mix",
        name="Mixed FX Fund",
        kind="custom",
        as_of=date(2026, 12, 1),
        stored_at=STORED_AT,
        sources=(rp.SourceFile("mix.xlsx", "c" * 64),),
        positions=(
            rp.Position(
                2,
                borrower="Alpha Holdings LLC",
                market_value=Decimal(100),
                market_value_currency="USD",
            ),
            rp.Position(
                3, borrower="Beta GmbH", market_value=Decimal(100), market_value_currency="EUR"
            ),
        ),
    )
    mix_sum = summarize_portfolio(mixed_pf, issuers, scope="run", run_folder="run-1")
    assert mix_sum.weight_label is None and mix_sum.mixed_currency is True
    assert mix_sum.holdings["id:alpha"].weight is None
