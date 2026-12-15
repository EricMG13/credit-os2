"""AK-V10..V16 (not the two set changes) of `docs/superpowers/specs/2026-12-14-rv-sheet-update.md`
section 6, through the real parse, desk and service. Expected values are the spec's literals; the
builder MUST NOT edit them. The level test calls `screens._check_v2_levels` directly."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import closing
from csv import reader as csv_reader
from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
from io import StringIO
from pathlib import Path
from typing import Any

import pytest
from rv_book_workbook import v4_book
from test_live_builder import LOCAL, NOW, _publish
from test_rv_book_v3_consumers import _desk_on

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import http_base, rv_book
from deploy_workflow.coverage_vocabulary import resolve
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.rv_book import read_rv_book
from deploy_workflow.rv_dimensions import seniority_group
from react_frontend import coverage_market, market_history, screens
from react_frontend.coverage_engine import analytics as an
from react_frontend.coverage_engine import live_builder as live
from react_frontend.coverage_engine import live_market
from react_frontend.coverage_engine import query_engine as qe
from react_frontend.coverage_engine import service_projections as project
from react_frontend.coverage_engine.signal_projection import SignalProjectionPublisher
from react_frontend.market import DEFAULT_BANDS, Desk, Options

DESK = ("Peer 3Y DM", "Peer Basis", "DM vs Peer", "RV Signal")
DESK_IDS = [f"rv.{name}" for name in DESK]
SHARED = {2: {"Borrower Name": "Syn 1 Holdco LLC"}}  # loans 1 and 2 are one issuer


def _publication(*numbers: int) -> dict[str, Any]:
    runs = {f"f{n}": {"folder": f"f{n}", "issuerKey": f"syn{n}"} for n in numbers}
    real = [{"id": f"f{n}", "name": f"Syn {n} Holdco LLC"} for n in numbers]
    return {"workspace": {"runs": runs}, "catalogue": {"real": real}}


@pytest.fixture(scope="module")
def service(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Any]:
    root = tmp_path_factory.mktemp("v4")
    layout = Layout(root)
    _publish(layout)
    identities = {"identities": [{"library_key": "acme", "name": "Syn 1 Holdco LLC"}]}
    assert SignalProjectionPublisher(root).publish_candidate(3, identities)
    with closing(Desk(root, lambda: NOW)) as desk:
        desk.configure(Options(str(v4_book(root / "rv.xlsx", edits=SHARED)), enabled=True))
        desk.refresh_due()
        desk.set_aliases([])
        svc, rows = live.make_coverage_service(
            live.LiveDeps(layout, desk, root, None, clock=lambda: NOW)
        )
        with closing(rows):
            yield svc


def test_ak_v10_a_dash_loan_type_or_name_leaves_the_loan_named_by_the_next_label(
    tmp_path: Path,
) -> None:
    book = v4_book(tmp_path / "rv.xlsx", edits={4: {"Borrower Name": "Syn 3 Holdco LLC"}})
    with closing(_desk_on(tmp_path / "root", book)) as desk:
        snapshot = desk.snapshot()
    issuers = tuple(MarketIssuer(f"syn{n}", f"Syn {n} Holdco LLC") for n in (1, 3, 6))
    reply = coverage_market.market_reply(snapshot, dict(DEFAULT_BANDS), issuers, {})
    names = {6: "SYN1 TL B 1L USD", 8: "SYN3 TL B 1L USD", 9: "SYN4 TL B 1L USD", 11: "B"}
    assert {i["line"]: i["instrument"] for i in reply["instruments"]} == names
    fields, _ = live_market.market_fields(_publication(1, 3, 6), snapshot, ())
    legs = [leg for issuer in fields.values() for leg in issuer["tranches"]]
    found = {leg["line"]: live_market._recommendation_instrument(leg) for leg in legs}
    named = {line: (i.name, i.asset_type) for line, i in found.items() if i is not None}
    assert named == {line: (name, "loan") for line, name in names.items()}
    ranking = {line: i.ranking_name or i.name for line, i in found.items() if i is not None}
    assert ranking[8] != ranking[9] and found[6] is not None and found[6].ranking_name is None


def test_ak_v10_near_miss_a_legacy_issuer_row_without_a_loan_type_is_not_a_loan() -> None:
    rv = {"Borrower Name": "Acme Inc", "Mid": "99"}
    leg = {
        "key": "figi:ABC",
        "tabKind": rv_book.TAB_KIND_LEGACY_ISSUER,
        "ratingBucket": "B",
        "rv": rv,
    }
    assert live_market._recommendation_instrument(leg) is None


@pytest.mark.parametrize(
    ("field", "kind", "unit"),
    [(f"rv.{n}", "string", None) for n in ("Loan Name", "Sponsor", "Domiciled", *DESK[1::2])]
    + [("rv.Issue Date", "date", None), ("rv.Peer 3Y DM", "number", "bps")]
    + [("rv.DM vs Peer", "number", "bps")],
)
def test_ak_v11_the_eight_new_fields_resolve_and_only_the_desk_four_are_instruments_only(
    field: str, kind: str, unit: str | None
) -> None:
    spec = resolve(field)
    assert (spec.kind, spec.unit) == (kind, unit)
    desk = field in DESK_IDS
    assert tuple(spec.modes) == (("instruments",) if desk else ("issuers", "instruments"))
    assert not (desk and spec.v1_column)


def _pair(mid: int, versus: int, peer: int) -> dict[str, Any]:
    units = dict.fromkeys(("rv.mid_3y_dm", "rv.DM vs Peer", "rv.Peer 3Y DM"), "bps")
    rv = {"Currency": "USD", "mid_3y_dm": mid, "DM vs Peer": versus, "Peer 3Y DM": peer}
    return {"units": units, "rv": rv}


def test_ak_v12_delta_never_compares_the_desk_figures() -> None:
    row, bench = _pair(340, -120, 460), _pair(250, 100, 400)

    def plain(r: dict[str, Any]) -> dict[str, Any]:
        return {**r, "rv": {k: v for k, v in r["rv"].items() if k not in DESK}}

    result = project.delta(row, bench, None)
    assert result == project.delta(plain(row), plain(bench), None)
    assert result["rv.mid_3y_dm"] == Decimal(90)
    assert not set(DESK_IDS) & result.keys()


def test_ak_v13_the_desk_columns_never_reach_the_stored_history(tmp_path: Path) -> None:
    book = read_rv_book(v4_book(tmp_path / "rv.xlsx"), read_at=NOW)
    texts = [f for obs in market_history._instruments(book) for f in obs[0] if isinstance(f, str)]
    assert any("Mid 3Y DM" in text for text in texts)  # the history does store the pricing metrics
    assert not [t for t in texts if "Peer 3Y DM" in t or "DM vs Peer" in t]


def test_ak_v13_a_euro_loan_is_not_a_d13_peer_of_a_usd_target(tmp_path: Path) -> None:
    rows = read_rv_book(v4_book(tmp_path / "rv.xlsx"), read_at=NOW).tab("Loans").rows

    def tranche(row: rv_book.RvRow) -> an.BenchmarkTranche:
        v = {name: str(cell.value) for name, cell in row.values.items()}  # grain: B, 3 to 5 years
        group = seniority_group(v["Ranking"])
        level = Decimal(v["Mid 3Y DM"])
        args = (v["Company"], str(row.line), group, "3 to 5 years", "B", v["Currency"], "mid_3y_dm")
        return an.BenchmarkTranche(*args, level)

    target, *peers = map(tranche, rows)
    kept = {p["issuer_key"] for p in an.dynamic_benchmark(target, peers).operands}
    assert kept == {"Syn 2", "Syn 3", "Syn 4", "Syn 6"}
    swapped = [replace(p, currency="USD") if p.issuer_key == "Syn 5" else p for p in peers]
    assert "Syn 5" in {p["issuer_key"] for p in an.dynamic_benchmark(target, swapped).operands}


@pytest.mark.parametrize("field", ["rv.DM vs Peer", "rv.RV Signal"])
def test_ak_v14_issuers_mode_refuses_a_desk_field_in_a_filter_or_a_sort(field: str) -> None:
    for spec in (
        {"filter": {"field": field, "op": "is_missing"}},
        {"sort": [{"field": field, "dir": "asc"}]},
    ):
        with pytest.raises(qe.QueryError) as error:
            qe.validate_query_spec(spec | {"mode": "issuers"})
        assert error.value.code == "field_requires_instruments_mode"
        qe.validate_query_spec(spec | {"mode": "instruments"})
    qe.validate_query_spec(
        {"mode": "issuers", "filter": {"field": "rv.Loan Name", "op": "is_missing"}}
    )


def _header(service: Any, mode: str) -> list[str]:
    columns = ["issuer.name", *DESK_IDS, "rv.Loan Name"]
    data, _ = service.export_csv(LOCAL, {"mode": mode, "columns": columns})
    return next(csv_reader(StringIO(data.decode("utf-8-sig"))))


def test_ak_v14_issuers_mode_export_and_replies_carry_none_of_the_desk_four(service: Any) -> None:
    assert _header(service, "issuers") == ["issuer.name", "rv.Loan Name"]
    assert set(DESK_IDS) <= set(_header(service, "instruments"))
    (row,) = service.query(LOCAL, {"mode": "issuers"})["data"]["rows"]
    detail = service.issuer(LOCAL, "acme")["data"]
    for found in (row, *row["tranches"], detail, *detail["tranches"]):
        assert not set(DESK) & found["rv"].keys() and "Loan Name" in found["rv"]
    instruments = service.query(LOCAL, {"mode": "instruments"})["data"]["rows"]
    assert all(set(DESK) <= instrument["rv"].keys() for instrument in instruments)


@pytest.mark.parametrize("field", ["rv.DM vs Peer", "rv.Peer 3Y DM"])
def test_ak_v15_a_screen_level_on_a_desk_field_is_refused_at_save(field: str) -> None:
    body = {"notify": {"levels": [{"field": field, "op": "above", "level": "3"}]}}
    with pytest.raises(http_base.Reply) as refused:
        screens._check_v2_levels(body)
    assert refused.value.status == 400
    assert refused.value.body["error"] == "invalid_screen"


def test_ak_v15_an_instruments_filter_on_the_desk_signal_returns_loan_2_only(service: Any) -> None:
    query = {"mode": "instruments"}
    leaf = {"field": "rv.RV Signal", "op": "eq", "value": "CHEAP"}
    both = service.query(LOCAL, query)["data"]["rows"]
    only = service.query(LOCAL, query | {"filter": leaf})["data"]["rows"]
    assert [row["line"] for row in both] == [6, 7] and [row["line"] for row in only] == [7]


def test_ak_v16_a_dash_figi_and_bloomberg_id_are_no_identifiers(tmp_path: Path) -> None:
    raw = v4_book(tmp_path / "rv.xlsx", edits={1: {"FIGI": "-"}}).read_bytes()
    digest = sha256(raw).hexdigest()
    (tmp_path / "inputs").mkdir()
    (tmp_path / "inputs" / digest).write_bytes(raw)
    (sheet, *_) = snap._market_sheets(tmp_path, {"rv.xlsx": {"path": "rv.xlsx", "sha256": digest}})
    first, _, both_dashes = sheet.rows[:3]
    assert snap._present(both_dashes) == {}
    assert snap._present(first) == {"Bloomberg ID": "BL99001"}
    assert snap._rv_loan(first)  # a Loan Type of `-` still makes the row a loan, as before


def _snapshot(tmp_path: Path, **options: Any) -> Any:
    with closing(_desk_on(tmp_path / "root", v4_book(tmp_path / "rv.xlsx", **options))) as desk:
        return desk.snapshot()


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        (("#N/A N/A", "#N/A N/A"), ("B2", "B"), {"indexRating": "B2 / B"}),
        (("#N/A N/A", "#N/A N/A"), None, {}),
        (("-", "#N/A N/A"), None, {}),
        (("#N/A N/A", "B"), None, {"indexRating": "#N/A N/A / B"}),
        (("B2", "-"), None, {"indexRating": "B2 / -"}),
    ],
)
def test_an_unreadable_rating_pair_supplies_no_index_rating(
    tmp_path: Path,
    first: tuple[str, str],
    second: tuple[str, str] | None,
    expected: dict[str, str],
) -> None:
    halves = ("Moody's Rating", "S&P Rating")
    edits: dict[int, dict[str, Any]] = {1: dict(zip(halves, first, strict=True))}
    if second:  # loan 2 is a second loan of the same borrower
        edits[2] = {"Borrower Name": "Syn 1 Holdco LLC", **dict(zip(halves, second, strict=True))}
    snapshot = _snapshot(tmp_path, edits=edits)
    found = coverage_market.issuer_index_ratings(
        snapshot, (MarketIssuer("syn1", "Syn 1 Holdco LLC"),)
    )
    assert found == {"syn1": expected}


def test_the_older_reply_leaves_the_four_desk_fields_out_and_the_workbench_keeps_them(
    tmp_path: Path,
) -> None:
    book = v4_book(tmp_path / "rv.xlsx")
    row = read_rv_book(book, read_at=NOW).tab("Loans").rows[0]
    assert {name: row.values[name].value for name in DESK} == {
        "Peer 3Y DM": Decimal(460),
        "Peer Basis": "Sector+Rtg (11)",
        "DM vs Peer": Decimal(-120),
        "RV Signal": "RICH",
    }
    snapshot = _snapshot(tmp_path)
    issuers = (MarketIssuer("syn1", "Syn 1 Holdco LLC"),)
    reply = coverage_market.market_reply(snapshot, dict(DEFAULT_BANDS), issuers, {})
    assert reply["instruments"]
    for instrument in reply["instruments"]:
        assert not set(DESK) & instrument["rv"].keys() and "Loan Name" in instrument["rv"]
    fields, _ = live_market.market_fields(_publication(1), snapshot, ())
    legs = [leg for issuer in fields.values() for leg in issuer["tranches"]]
    assert legs and all(set(DESK) <= leg["rv"].keys() for leg in legs)


def test_two_sibling_loans_with_refused_names_rank_under_their_own_loan_names(
    tmp_path: Path,
) -> None:
    """`**` and `****` draw no display name, so both fall to the borrower; ranking keeps them."""
    edits = {
        1: {"Loan Name": "**", "Loan Type": "-"},
        2: {"Loan Name": "****", "Loan Type": "-", "Borrower Name": "Syn 1 Holdco LLC"},
    }
    snapshot = _snapshot(tmp_path, edits=edits, count=2)
    fields, _ = live_market.market_fields(_publication(1), snapshot, ())
    legs = [leg for issuer in fields.values() for leg in issuer["tranches"]]
    found = [live_market._recommendation_instrument(leg) for leg in legs]
    assert [i.name for i in found if i] == ["Syn 1 Holdco LLC"] * 2
    assert [i.ranking_name for i in found if i] == ["**", "****"]


@pytest.mark.parametrize(("loan_type", "expected"), [("TL B", "loan"), (None, None)])
def test_r10_a_legacy_issuer_row_with_no_asset_class_is_a_loan_only_with_a_loan_type(
    loan_type: str | None, expected: str | None
) -> None:
    rv = {"Borrower Name": "Acme Inc", "Mid": "99", "Loan Type": loan_type}
    leg = {
        "key": "figi:ABC",
        "tabKind": rv_book.TAB_KIND_LEGACY_ISSUER,
        "ratingBucket": "B",
        "rv": rv,
    }
    found = live_market._recommendation_instrument(leg)
    assert (found.asset_type if found else None) == expected
