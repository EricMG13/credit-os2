"""Frozen independent answer key for PR 1C: `react_frontend/market_match.py`
and `GET /connected/market/match` route contract.

Derived directly from `docs/superpowers/specs/2026-12-05-coverage-workbench.md` (§3.2, §8 PR 1C)
and `docs/rulings/2026-12-05-coverage-workbench-and-rv-book.md` (§3.3).
Expected values are hand-computed independently of production code. Production modules are
imported inside tests. The implementer MUST NOT edit this file."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from deploy_workflow.rv_book import (
    SCHEMA_TWO_TAB_V2,
    TAB_KIND_INDEX,
    TAB_KIND_LEGACY_PEER,
    TAB_KIND_UNIVERSE,
    RvBookRead,
    RvRow,
    RvValue,
    TabRead,
)

READ_AT = datetime(2026, 12, 5, 14, 0, tzinfo=UTC)


def _v2_book() -> RvBookRead:
    universe_rows = (
        RvRow(
            "Universe",
            3,
            {
                "Borrower Name": RvValue("Acme Telecom Holdings"),
                "Company": RvValue("Acme Group"),
                "FIGI": RvValue("BBG000ACME01"),
                "Bloomberg ID": RvValue("LX123456"),
                "Industry": RvValue("Communications"),
                "Sector": RvValue("Telecommunications"),
                "BICS_LEVEL_1_SECTOR_NAME": RvValue("Communications"),
                "BICS_LEVEL_2_INDUSTRY_GROUP_NAME": RvValue("Media"),
                "Sub-Sector": RvValue("Cable"),
                "Sub-Group": RvValue("Broadband"),
                "Desk Group": RvValue("US Telecoms"),
                "Bid": RvValue(Decimal("99.25")),
            },
        ),
        RvRow(
            "Universe",
            4,
            {
                "Borrower Name": RvValue("Conflict Corp"),
                "Company": RvValue("Conflict Parent"),
                "FIGI": RvValue("BBG000CONF01"),
                "Industry": RvValue("Industrials"),
                "Sector": RvValue("Aerospace"),
                "Bid": RvValue(Decimal("97.00")),
            },
        ),
        RvRow(
            "Universe",
            5,
            {
                "Borrower Name": RvValue("Conflict Corp"),
                "Company": RvValue("Conflict Parent"),
                "FIGI": RvValue("BBG000CONF02"),
                "Industry": RvValue("Technology"),
                "Sector": RvValue("Software"),
                "Bid": RvValue(Decimal("96.50")),
            },
        ),
        RvRow(
            "Universe",
            6,
            {
                "Borrower Name": RvValue("Dual Alpha Borrower"),
                "Company": RvValue("Shared Parent Co"),
                "FIGI": RvValue("BBG000DUAL01"),
                "Industry": RvValue("Energy"),
                "Sector": RvValue("Upstream"),
                "Bid": RvValue(Decimal("98.00")),
            },
        ),
        RvRow(
            "Universe",
            7,
            {
                "Borrower Name": RvValue("Dual Beta Borrower"),
                "Company": RvValue("Shared Parent Co"),
                "FIGI": RvValue("BBG000DUAL02"),
                "Industry": RvValue("Energy"),
                "Sector": RvValue("Upstream"),
                "Bid": RvValue(Decimal("98.50")),
            },
        ),
    )
    peer_rows = (
        RvRow(
            "Chemicals",
            2,
            {
                "Borrower Name": RvValue("Peer Only Chemicals"),
                "Company": RvValue("Peer Only Chemicals"),
                "Industry": RvValue("Materials"),
                "Sector": RvValue("Chemicals"),
                "Bid": RvValue(Decimal("100.0")),
            },
        ),
    )
    return RvBookRead(
        read_at=READ_AT,
        tabs=(
            TabRead(
                "Universe",
                "ok",
                universe_rows,
                {},
                False,
                READ_AT,
                (),
                (),
                (),
                TAB_KIND_UNIVERSE,
            ),
            TabRead(
                "Chemicals", "ok", peer_rows, {}, False, READ_AT, (), (), (), TAB_KIND_LEGACY_PEER
            ),
            TabRead("Index Statistics", "ok", (), {}, False, READ_AT, (), (), (), TAB_KIND_INDEX),
        ),
        schema_version=SCHEMA_TWO_TAB_V2,
        date_source="header",
    )


def test_match_suggestion_precedence_ambiguity_and_peer_exclusion() -> None:
    from deploy_workflow.rv_matching import Alias
    from react_frontend.market_match import match_issuer_suggestion

    book = _v2_book()
    aliases = (Alias("Acme Alias", "Acme Telecom Holdings"),)

    # 1. Unique match via FIGI takes precedence & preserves dual Industry/BICS/Desk Group
    by_figi = match_issuer_suggestion(book, name="Unrelated Name", figi="BBG000ACME01")
    assert by_figi["matchState"] == "unique"
    assert by_figi["matchedBy"] == "figi"
    assert by_figi["borrowerName"] == "Acme Telecom Holdings"
    cls = by_figi["classification"]
    assert cls is not None
    assert (cls["taxonomy"], cls["l1"], cls["l2"], cls["l3"], cls["subGroup"]) == (
        "bloomberg_industry",
        "Communications",
        "Telecommunications",
        "Cable",
        "Broadband",
    )
    assert (cls["bicsL1"], cls["bicsL2"], cls["deskGroup"]) == (
        "Communications",
        "Media",
        "US Telecoms",
    )
    assert cls["suggestedSector"] == "Communications / Telecommunications"

    # 2. Unique match via Borrower Name, Company, and Alias
    by_borrower = match_issuer_suggestion(book, name="Acme Telecom Holdings")
    assert by_borrower["matchState"] == "unique" and by_borrower["matchedBy"] == "borrower name"

    by_company = match_issuer_suggestion(book, name="Acme Group")
    assert by_company["matchState"] == "unique" and by_company["matchedBy"] == "company"

    by_alias = match_issuer_suggestion(book, name="Acme Alias", aliases=aliases)
    assert by_alias["matchState"] == "unique" and by_alias["matchedBy"] == "alias"

    # 3. Ambiguous matches (conflicting sectors across tranches OR two borrowers sharing Company)
    diff_sec = match_issuer_suggestion(book, name="Conflict Corp")
    assert diff_sec["matchState"] == "ambiguous"
    assert diff_sec["classification"] is None

    two_issuers = match_issuer_suggestion(book, name="Shared Parent Co")
    assert two_issuers["matchState"] == "ambiguous"
    assert two_issuers["classification"] is None

    # 4. Legacy peer tab is NOT matched for StartRun auto-prefill
    peer = match_issuer_suggestion(book, name="Peer Only Chemicals")
    assert peer["matchState"] == "unmatched"
    assert peer["classification"] is None

    # 5. Unavailable when RV book is absent
    absent = match_issuer_suggestion(None, name="Acme Telecom Holdings")
    assert absent["matchState"] == "unavailable"
    assert absent["classification"] is None
    assert absent["catalog"] == {"l1": [], "l2ByL1": {}}

    # 6. Catalog exposes distinct L1/L2 options from coverage-eligible Universe rows only
    catalog = by_borrower["catalog"]
    assert "Communications" in catalog["l1"]
    assert "Telecommunications" in catalog["l2ByL1"]["Communications"]
    assert "Materials" not in catalog["l1"]
