"""B1.3: the RV Book consumers of spec 2.2 on a parsed v3 book (`rv_v3_min`, spec 2.3). Expected
values are the fixture's literals (`tests/rv_book_workbook.py`), never computed by production
code. The service-level replay is `tests/test_live_builder.py::test_v3_loans_row_...`."""

from __future__ import annotations

from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from rv_book_workbook import v3_book

from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.rv_book import read_rv_book
from react_frontend import coverage_market
from react_frontend.coverage_engine import live_market
from react_frontend.market import DEFAULT_BANDS, Desk, Options

NOW = datetime(2026, 12, 8, 12, tzinfo=UTC)


def _desk_on(root: Path, book: Path) -> Desk:
    desk = Desk(root, lambda: NOW)
    desk.configure(Options(str(book), 60, True))
    desk.refresh_due()
    return desk


def test_coverage_market_reads_row_7_of_the_v3_fixture(tmp_path: Path) -> None:
    with closing(_desk_on(tmp_path / "root", v3_book(tmp_path / "rv.xlsx"))) as desk:
        snapshot = desk.snapshot()
    issuer = MarketIssuer("synth1", "Synth 1 Holdco LLC")
    reply = coverage_market.market_reply(snapshot, dict(DEFAULT_BANDS), (issuer,), {})
    assert reply["matched"] == ["synth1"]
    (found,) = reply["instruments"]
    assert (found["tab"], found["line"], found["instrument"]) == ("Loans", 7, "TLB")
    assert (found["seniority"], found["seniorityGroup"]) == ("1L Sr. Secd", "1L")
    assert [(r["agency"], r["rating"]) for r in found["ratings"]] == [
        ("Moody's", "B2"),
        ("S&P", "B"),
    ]
    assert (found["composite"], found["compositeBucket"], found["tenor"]) == (
        "B",
        "B",
        "3 to 5 years",
    )
    assert found["size"] == {"text": "1000", "unit": "$Mn"}
    assert found["yield"] == {"text": "7.1", "unit": "%"}
    assert found["dm"] == {"text": "410", "unit": "bps"}


def test_ak_r13_row_6_through_the_live_builders_path_is_a_b_loan(tmp_path: Path) -> None:
    publication = {
        "workspace": {"runs": {"f0": {"folder": "f0", "issuer": "Synth 0", "issuerKey": "synth0"}}},
        "catalogue": {"real": [{"id": "f0", "name": "Synth 0 Holdco LLC"}]},
    }
    with closing(_desk_on(tmp_path / "root", v3_book(tmp_path / "rv.xlsx"))) as desk:
        snapshot = desk.snapshot()
    fields, _ = live_market.market_fields(publication, snapshot, ())
    (leg,) = fields["synth0"]["tranches"]
    assert (leg["tab"], leg["line"], leg["tabKind"]) == ("Loans", 6, "loans")
    assert leg["rv"].get("Asset Class") is None  # the v3 sheet has none (R10)
    instrument = live_market._recommendation_instrument(leg)
    assert instrument is not None
    assert (instrument.key, instrument.asset_type, instrument.rating_bucket) == (
        "figi:SYNFIGI00000",
        "loan",
        "B",
    )
    assert instrument.level_bp == Decimal(410)


def test_a_stored_loans_v3_book_reloads_unchanged_from_a_fresh_desk(tmp_path: Path) -> None:
    path = v3_book(tmp_path / "rv.xlsx")
    with closing(_desk_on(tmp_path / "root", path)):
        pass
    with closing(Desk(tmp_path / "root", lambda: NOW)) as fresh:  # decodes the store
        stored = fresh.snapshot().book
    assert stored is not None and stored.schema_version == "loans_v3"
    assert [t.tab for t in stored.tabs if t.rows] == ["Loans"]
    loans = stored.tab("Loans")
    assert [row.line for row in loans.rows] == [6, 7, 8]
    values = loans.rows[0].values
    assert (values["Bid"].value, values["Ask"].value) == (Decimal("99.25"), Decimal("99.75"))
    assert values["FIGI"].value == "SYNFIGI00000" and values["Rating"].value == "B2 / B"
    parsed = read_rv_book(path, read_at=NOW).tab("Loans")
    assert [row.values for row in loans.rows] == [row.values for row in parsed.rows]
