"""Offline integration checks for the Coverage live snapshot sources."""

import hashlib
import json
import os
import sqlite3
from contextlib import closing
from csv import reader as csv_reader
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from io import StringIO
from pathlib import Path
from threading import Event
from time import monotonic
from types import SimpleNamespace as S
from typing import Any
from urllib.parse import urlsplit

import pytest
from account_fixtures import account as value_account
from openpyxl import load_workbook
from rv_book_workbook import build_rv_book, loan_row, v3_book

from deploy_workflow import reference_portfolios as portfolios
from deploy_workflow import rv_book
from deploy_workflow.accounts import screens, screens_v2
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.cp2_scorecard import ASSESSMENTS, FACTORS, Scorecard
from deploy_workflow.credit_os.source import sections_of
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.run_start import reference_portfolio, standing_portfolios
from deploy_workflow.rv_book import RvValue
from react_frontend.coverage_engine import http_routes, statements
from react_frontend.coverage_engine import live_builder as live
from react_frontend.coverage_engine import query_engine as qe
from react_frontend.coverage_engine import signal_projection as signal
from react_frontend.coverage_engine.authz import Principal
from react_frontend.coverage_engine.signal_projection import SignalProjectionPublisher
from react_frontend.coverage_engine.snapshot_store import SnapshotExpired, SnapshotKey
from react_frontend.market import Desk, Options

NOW = datetime.fromisoformat("2026-12-05T13:20:00+01:00")
LOCAL = Principal(None, "local_user")
type StandingCase = tuple[Layout, portfolios.Store, portfolios.Portfolio]


def _record(folder: str, **values: Any) -> runs.Record:
    return runs.Record(folder, "credit_snapshot", folder, "finished", NOW.isoformat(), **values)


def _publish(layout: Layout, scorecard: str = "") -> bytes:
    name = "Acme (ACME US)"
    ratings = [{"agency": "Moody's", "label": "Baa2", "scope": "issuer"}]
    handoff = (
        "## Findings\n### Bottom line\nCash conversion held up.\nBasis: internal-evidence\n\n"
        "### Key findings\nLiquidity improved.\n\n"
        + scorecard
        + "\n## Next module\nDo not index this handoff instruction.\n"
    )
    digest = hashlib.sha256(handoff.encode()).hexdigest()
    output = {"id": "out", "module": "CP-2", "run": "latest", "sha256": digest}
    record = {"issuerKey": "acme", "publicationVerified": True, "assessmentScope": "standard"}
    modules = {"CP-2": {"default": "out", "outputs": ["out"]}}
    snapshot = {
        "catalogue": {
            "real": [
                {"id": "old", "name": "Acme (ACME US)", "date": "2025-06-30"},
                {"id": "latest", "name": name, "date": "2026-06-30", "ratings": ratings},
                {"id": "queued", "name": "Hidden", "date": "2026-12-01"},
            ]
        },
        "workspace": {
            "runs": {
                "old": dict(record, folder="old"),
                "latest": dict(record, folder="latest", modules=modules, pathway="credit_snapshot"),
                "queued": {"folder": "queued", "issuerKey": "hidden"},
            },
            "outputs": {"out": output},
            "handoffs": {digest: sections_of(handoff)},
        },
        "activity": {},
        "chips": {},
    }
    path = layout.engine / "library" / "data.js"
    path.parent.mkdir(parents=True)
    layout.state.mkdir()
    runs.save(layout, replace(_record("queued"), status="queued"))
    raw = ("window.CREDIT_OS_DATA=" + json.dumps(snapshot) + ";\n").encode()
    path.write_bytes(raw)
    return raw


def _hash_json(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


@pytest.mark.parametrize(
    ("predicate", "negated", "keys"),
    [
        ({"op": "eq", "value": "Negative"}, True, []),
        ({"op": "neq", "value": "Negative"}, False, []),
        ({"op": "not_in", "values": ["Negative"]}, False, []),
        ({"op": "eq", "value": "Negative"}, False, ["acme"]),
        ({"op": "in", "values": ["Negative"]}, False, ["acme"]),
        ({"op": "eq", "value": "Watch positive"}, False, ["acme"]),
        ({"op": "in", "values": ["Watch positive"]}, False, ["acme"]),
    ],
)
def test_issuer_matches_its_outlook_and_representative_bond_watch(
    tmp_path: Path, predicate: dict[str, Any], negated: bool, keys: list[str]
) -> None:
    layout = Layout(tmp_path)
    raw = _publish(layout).decode()
    snapshot = json.loads(raw.removeprefix("window.CREDIT_OS_DATA=").removesuffix(";\n"))
    snapshot["catalogue"]["real"][1]["ratings"][0]["outlook"] = "Negative"
    (layout.engine / "library/data.js").write_text(
        "window.CREDIT_OS_DATA=" + json.dumps(snapshot) + ";\n"
    )
    book = build_rv_book(tmp_path / "rv.xlsx", edits={"telecoms": {(0, "Ratings"): "B3 / B- *+"}})
    assert SignalProjectionPublisher(tmp_path).publish_candidate(
        3, {"identities": [{"library_key": "acme", "name": "Amber Field Lux Sarl"}]}
    )
    with closing(Desk(tmp_path, lambda: NOW)) as desk:
        desk.configure(Options(str(book), enabled=True))
        desk.refresh_due()
        desk.set_aliases([])
        svc, reader = live.make_coverage_service(
            live.LiveDeps(layout, desk, tmp_path, None, clock=lambda: NOW)
        )
        with closing(reader):
            leaf = {"field": "rating.outlook_watch", **predicate}
            node = {"op": "not", "child": leaf} if negated else leaf
            rows = svc.query(LOCAL, {"filter": node})["data"]["rows"]
            assert [row["key"] for row in rows] == keys


@pytest.mark.parametrize("name", [None, "", "   "], ids=["missing", "empty", "spaces"])
def test_nameless_published_runs_draw_distinct_issuer_keys(
    tmp_path: Path, name: str | None
) -> None:
    layout = Layout(tmp_path)
    keys = ("acme", "bolt")
    name_field = {} if name is None else {"name": name}
    snapshot = {
        "catalogue": {"real": [{"id": key, "date": "2026-06-30", **name_field} for key in keys]},
        "workspace": {
            "runs": {
                key: {
                    "folder": key,
                    "issuerKey": key,
                    "publicationVerified": True,
                    "assessmentScope": "standard",
                }
                for key in keys
            },
            "outputs": {},
            "handoffs": {},
        },
        "activity": {},
        "chips": {},
    }
    path = layout.engine / "library" / "data.js"
    path.parent.mkdir(parents=True)
    path.write_text("window.CREDIT_OS_DATA=" + json.dumps(snapshot) + ";\n", encoding="utf-8")
    with closing(Desk(tmp_path, lambda: NOW)) as desk:
        svc, reader = live.make_coverage_service(
            live.LiveDeps(layout, desk, tmp_path, None, clock=lambda: NOW)
        )
        with closing(reader):
            rows = svc.query(LOCAL, {})["data"]["rows"]
            assert {row["key"]: row["name"] for row in rows} == {"acme": "acme", "bolt": "bolt"}


@pytest.mark.parametrize(
    ("fallback_key", "expected_names"),
    [
        ("bolt", ["A", "A · 2", "bolt", "BL1234567"]),
        ("A", ["A · 2", "A · 3", "A", "BL1234567"]),
        ("B / BL1234567", ["A", "A · 2", "B / BL1234567", "BL1234567"]),
    ],
)
def test_published_names_reserve_fallbacks_when_numbering_codes(
    tmp_path: Path, fallback_key: str, expected_names: list[str]
) -> None:
    layout = Layout(tmp_path)
    published_names = {
        "one": "A / BL1234567",
        "two": "A, BL7654321 Corp",
        fallback_key: "   ",
        "code": "BL1234567",
    }
    snapshot = {
        "catalogue": {
            "real": [
                {"id": key, "name": name, "date": "2026-06-30"}
                for key, name in published_names.items()
            ],
        },
        "workspace": {
            "runs": {
                key: {
                    "folder": key,
                    "issuerKey": key,
                    "publicationVerified": True,
                    "assessmentScope": "standard",
                }
                for key in published_names
            },
        },
        "activity": {},
        "chips": {},
    }
    path = layout.engine / "library/data.js"
    path.parent.mkdir(parents=True)
    path.write_text(f"window.CREDIT_OS_DATA={json.dumps(snapshot)};\n")
    svc, reader = live.make_coverage_service(live.LiveDeps(layout))
    with closing(reader):
        rows = svc.query(LOCAL, {})["data"]["rows"]
    assert {row["key"]: row["name"] for row in rows} == dict(
        zip(published_names, expected_names, strict=True)
    )


def test_run_owner_lookup(tmp_path: Path) -> None:
    layout = Layout(tmp_path)
    layout.state.mkdir(parents=True)
    runs.save(layout, _record("owned", account_id=7))
    runs.save(layout, _record("legacy"))
    (layout.state / "broken.json").write_text("{", encoding="utf-8")
    lookup = live.run_owner_lookup(layout)
    assert lookup("OWNED") == 7
    for folder in ("legacy", "missing", "broken", "", "..", "../owned", "owned\\child"):
        assert lookup(folder) is None
    link = layout.state / "owned.json"
    link.symlink_to(link.rename(tmp_path / "record"))
    assert lookup("OWNED") is None
    layout.state.symlink_to(layout.state.rename(tmp_path / "state"))
    assert lookup("owned") is None


@pytest.mark.parametrize(("rating", "pair"), [("B3 / B-", ("B", 16)), ("NR", ("BBB and above", 9))])
def test_rating_and_history_purge(tmp_path: Path, rating: str, pair: tuple[str, int]) -> None:
    layout = Layout(tmp_path)
    library = hashlib.sha256(_publish(layout)).hexdigest()
    account = value_account(
        7, "A", "a@example.test", "analyst", tenant_id="tenant", object_id="oid", created_at=NOW
    )
    principal = Principal(account, "account")
    accounts = tmp_path / "accounts"
    accounts.mkdir(mode=0o700)
    watchlists = WatchlistStore(accounts)
    watchlists.create(
        account, {"name": "Desk", "kind": "issuers", "shared": False, "items": ["acme"]}, now=NOW
    )
    holdings = (portfolios.Position(2, figi="SYN01SXS88NT"),)
    stored = portfolios.Portfolio(
        "custom", "Case fund", "custom", None, NOW.astimezone(UTC), (), holdings
    )
    run_file = reference_portfolio.run_store(layout, "latest").save(stored)
    reference_portfolio.run_store(layout, "queued").save(stored)
    desk = Desk(tmp_path, lambda: NOW)
    maturity = "03" + " " * 40 + "May 2030" if rating == "NR" else date(2029, 11, 5)
    edits = {"telecoms": {(0, "Ratings"): rating, (0, "Maturity"): maturity}}
    desk.configure(Options(str(build_rv_book(tmp_path / "rv.xlsx", edits=edits)), enabled=True))
    desk.refresh_due()
    desk.set_aliases([])
    assert SignalProjectionPublisher(tmp_path).publish_candidate(
        3, {"identities": [{"library_key": "acme", "name": "Amber Field Lux Sarl"}]}
    )
    deps = live.LiveDeps(layout, desk, tmp_path, watchlists, clock=lambda: NOW)
    svc, reader = live.make_coverage_service(deps)
    with closing(desk), closing(reader):
        key = live.build_snapshot_key(deps, principal, reader)
        assert key == SnapshotKey(
            library,
            NOW.isoformat(),
            1,
            0,
            _hash_json(standing_portfolios.listing(layout)),
            (("latest", hashlib.sha256(run_file.read_bytes()).hexdigest()),),
            f"empty:{json.loads(signal.projection_path(tmp_path).read_bytes())['epoch']}:3:4f53cda18c2baa0c",
            "2026-12-05T12",
            _hash_json(watchlists.list_for(account)),
            market_history_state=(False, 0, None, None),
            market_book_version=1,
        )
        rev_1 = svc.meta(principal)["snapshotRevision"]
        assert svc.query(principal, {})["data"]["excludedCounts"]["marketOnly"] > 0
        detail = svc.issuer(principal, "acme", requested_revision=rev_1)
        assert detail is not None
        row = detail["data"]
        assert (
            row["tranches"][0]["maturity"]["value"] == (None if rating == "NR" else "2029-11-05")
            and row["rv"]["size_unit"] == "$Mn"
        )
        assert (row["ratingBucket"], row["ratingRank"]) == pair and row["rv"]["Size"] == "1055"
        exp = [("Moody's", "Baa2")] if rating == "NR" else [("Moody's", "B3"), ("S&P", "B-")]
        assert row["composite"] == ("BBB" if rating == "NR" else "B-")
        assert row["ratings"] == [
            {"agency": a, "symbol": s, "date": None, "watch": None} for a, s in exp
        ]
        trace = row["traceId"]
        assert trace == "issuer-822b33ad87c148a0"
        assert svc.trace(principal, trace, requested_revision=rev_1) is not None
        assert desk.pinned_signal_identities()
        signal.projection_path(tmp_path).unlink()
        assert svc.issuer(principal, "acme")["data"]["tranches"] == row["tranches"]
        assert desk.purge_history() == 1 and not svc._traces
        with pytest.raises(SnapshotExpired):
            svc.trace(principal, trace, requested_revision=rev_1)
        assert live.build_snapshot_key(deps, principal, reader).market_history_revision == 1
        members = live.build_live_universe(deps, principal, reader)["portfolioMembers"]
        assert {key: value for key, value in members.items() if key[0] == "run"} == {
            ("run", "latest", "custom"): ["acme"]
        }
        runs_root = run_file.parent.parent
        runs_root.symlink_to(runs_root.rename(tmp_path / "relocated"))
        assert not live.build_snapshot_key(deps, LOCAL, reader).run_portfolio_revisions
        assert all(p["portfolioScope"] == "standing" for p in svc.meta(LOCAL)["data"]["portfolios"])


@pytest.fixture
def standing_case(tmp_path: Path) -> StandingCase:
    """Replay the frozen profile example: credit 2, B loan at 400 bp, five names at 300 bp."""
    layout = Layout(tmp_path)
    scorecard = (
        "### T2.13 - Credit scorecard\n"
        "| Factor | Level | Basis |\n"
        "| --- | --- | --- |\n"
        + "".join(f"| {name} | 2 | Synthetic evidence |\n" for name in FACTORS)
        + "\n### T2.14 - Credit assessment\n"
        "| Assessment | View | Basis |\n"
        "| --- | --- | --- |\n"
        + "".join(
            f"| {name} | {views[0]} | Synthetic evidence |\n" for name, views in ASSESSMENTS.items()
        )
    )
    _publish(layout, scorecard)
    positions = tuple(
        portfolios.Position(
            i + 1,
            borrower=f"Borr {i}",
            asset_type="loan",
            rating_bucket="B",
            discount_margin=Decimal(300),
            mid_price=Decimal(99),
        )
        for i in range(5)
    )
    store = portfolios.Store(reference_portfolio.standing_root(layout))
    portfolio = portfolios.Portfolio(
        "clo", "CLO", "clo", NOW.date(), NOW.astimezone(UTC), (), positions
    )
    store.save(portfolio)
    assert SignalProjectionPublisher(tmp_path).publish_candidate(
        3, {"identities": [{"library_key": "acme", "name": "Amber Field Lux Sarl"}]}
    )
    return layout, store, portfolio


def _standing_desk(
    layout: Layout,
    *,
    edits: dict[tuple[int, str], Any] | None = None,
    percent: str | None = None,
) -> Desk:
    rv = build_rv_book(
        layout.root / "rv.xlsx",
        extra_columns={"telecoms": {"Mid": {0: 99, 1: 99}}},
        edits={"telecoms": {(0, "Loan Type"): "TL B", (0, "Mid 3Y DM"): 400} | (edits or {})},
    )
    if percent:
        workbook = load_workbook(rv)
        with closing(workbook):
            sheet = workbook["telecoms"]
            column = next(cell.column for cell in sheet[1] if cell.value == percent)
            cell = sheet.cell(row=2, column=column, value=0.04)
            cell.number_format = "0.00%"
            workbook.save(rv)
    desk = Desk(layout.root, lambda: NOW)
    desk.configure(Options(str(rv), enabled=True))
    desk.refresh_due()
    return desk


def _standing_deps(layout: Layout, desk: Desk) -> live.LiveDeps:
    return live.LiveDeps(layout, desk, signal_root=layout.root, clock=lambda: NOW)


def test_loaded_standing_reference_proposes_modest_ow(standing_case: StandingCase) -> None:
    layout, store, portfolio = standing_case
    desk = _standing_desk(layout)
    deps = _standing_deps(layout, desk)
    svc, reader = live.make_coverage_service(deps)
    with closing(desk), closing(reader):
        unselected = svc.issuer(LOCAL, "acme")
        assert unselected is not None and "finalRecommendation" not in unselected["data"]
        reference = {"kind": "standing", "key": "clo"}
        selected = svc.issuer(LOCAL, "acme", rec_ref=reference)
        assert selected is not None
        row = selected["data"]
        assert row["ratingBucket"] == "B" and row["rv"]["mid_3y_dm"] == "400"
        assert set(row["factors"].values()) == {2}
        assert (row.get("status"), row.get("finalRecommendation")) == ("proposed", "Modest OW")
        assert (row["creditScore"], row["valuationScore"], row["capped"]) == (2, 1, False)
        rec_filter = {"op": "eq", "field": "rec.final", "value": "Modest OW"}
        matched = svc.query(LOCAL, {"recommendationReference": reference, "filter": rec_filter})
        assert [item["key"] for item in matched["data"]["rows"]] == ["acme"]
        with pytest.raises(qe.QueryError, match="^field_not_available$"):
            svc.query(LOCAL, {"filter": rec_filter})
        tenor_filter = {"op": "eq", "field": "rv.tenor_bucket", "value": "under 3 years"}
        tenor = svc.query(LOCAL, {"filter": tenor_filter})
        assert [item["key"] for item in tenor["data"]["rows"]] == ["acme"]
        # Replacing the holdings with the same listing metadata must refresh the valuation.
        changed = tuple(
            replace(position, discount_margin=Decimal(400)) for position in portfolio.positions
        )
        store.save(replace(portfolio, positions=changed))
        updated = svc.issuer(LOCAL, "acme", rec_ref=reference)
        assert updated is not None
        assert updated["snapshotRevision"] != selected["snapshotRevision"]
        assert updated["data"]["finalRecommendation"] == "MW"
        assert updated["data"]["referenceContentSha256"] != row["referenceContentSha256"]
        pinned = svc.issuer(
            LOCAL, "acme", rec_ref=reference, requested_revision=selected["snapshotRevision"]
        )
        assert pinned is not None and pinned["data"]["finalRecommendation"] == "Modest OW"


_CLO = {"kind": "standing", "key": "clo"}


@pytest.mark.parametrize("retained", [False, True], ids=["workbook", "retained-marker"])
def test_standing_valuation_withholds_a_sub_bp_discount_margin(
    standing_case: StandingCase, retained: bool
) -> None:
    layout, _, _ = standing_case
    with closing(_standing_desk(layout, edits={(0, "Mid 3Y DM"): 0.035})) as desk:
        if retained:
            with closing(sqlite3.connect(desk._store)) as db, db:
                (saved,) = db.execute(
                    "SELECT rows_json FROM tabs WHERE tab = 'telecoms'"
                ).fetchone()
                rows = json.loads(saved)
                rows[0]["mid_3y_dm_non_percent"] = True  # An earlier reader marked this cell.
                db.execute(
                    "UPDATE tabs SET rows_json = ? WHERE tab = 'telecoms'", (json.dumps(rows),)
                )
                db.execute("UPDATE state SET book_version = book_version + 1 WHERE id = 1")
        svc, reader = live.make_coverage_service(_standing_deps(layout, desk))
        with closing(reader):
            result = svc.issuer(LOCAL, "acme", rec_ref=_CLO)
    assert result is not None
    row = result["data"]
    assert row["rv"]["mid_3y_dm"] == "0.035" and row["creditScore"] == 2
    assert (row["status"], row["valuationScore"], row["finalRecommendation"]) == (
        "blank",
        None,
        None,
    )


def test_standing_valuation_uses_one_basis_point_exactly(standing_case: StandingCase) -> None:
    layout, _, _ = standing_case
    with closing(_standing_desk(layout, edits={(0, "Mid 3Y DM"): 1})) as desk:
        svc, reader = live.make_coverage_service(_standing_deps(layout, desk))
        with closing(reader):
            result = svc.issuer(LOCAL, "acme", rec_ref=_CLO)
    assert result is not None
    row = result["data"]
    assert row["rv"]["mid_3y_dm"] == "1"
    assert (row["status"], row["valuationScore"], row["finalRecommendation"]) == (
        "proposed",
        5,
        "Modest UW",
    )
    assert "-299 bp from the B median of 300 bp" in row["statusReason"]


def test_saved_screen_market_fields_on_live_rows(standing_case: StandingCase) -> None:
    layout, _, _ = standing_case
    store = screens.Store(layout.root)
    body = screens_v2.migrate_v1_to_v2(
        screens.validate({"name": "Loan marks", "view": "grid", "columns": []})
    )
    leaf = {"op": "gte", "field": "rv.Mid", "value": 99}
    saved = store.create(1, admin=False, now=NOW, schema=2, record=body | {"filter": leaf})
    with closing(_standing_desk(layout)) as desk:
        svc, reader = live.make_coverage_service(_standing_deps(layout, desk))
        with closing(reader):
            assert svc.issuer(LOCAL, "acme")["data"]["rv"]["Mid"] == "99"
            query = {"filter": saved["filter"]}
            assert [row["key"] for row in svc.query(LOCAL, query)["data"]["rows"]] == ["acme"]
            unsupported = leaf | {"field": "rv.Mid Price"}
            saved = store.create(
                1, admin=False, now=NOW, schema=2, record=body | {"filter": unsupported}
            )
            with pytest.raises(qe.QueryError) as refused:
                svc.query(LOCAL, {"filter": saved["filter"]})
            assert (refused.value.status, refused.value.code, refused.value.detail) == (
                400,
                "unknown_field",
                "rv.Mid Price",
            )


@pytest.mark.parametrize("percent", ["Margin", "Mid 3Y DM"])
def test_standing_valuation_withholds_a_non_bp_margin(
    standing_case: StandingCase, percent: str
) -> None:
    layout, _, _ = standing_case
    with closing(_standing_desk(layout, edits={(0, "Mid 3Y DM"): None}, percent=percent)) as desk:
        svc, reader = live.make_coverage_service(_standing_deps(layout, desk))
        with closing(reader):
            result = svc.issuer(LOCAL, "acme", rec_ref=_CLO)
    assert result is not None
    row = result["data"]
    assert row["ratingBucket"] == "B" and row["creditScore"] == 2
    assert (row["status"], row["valuationScore"], row["finalRecommendation"]) == (
        "blank",
        None,
        None,
    )


@pytest.mark.parametrize("round_one_wire", [False, True])
def test_standing_discount_margin_round_trips_as_a_neutral_value(
    standing_case: StandingCase, round_one_wire: bool
) -> None:
    layout, _, _ = standing_case
    with closing(_standing_desk(layout)) as desk, closing(sqlite3.connect(desk._store)) as db, db:
        (saved,) = db.execute("SELECT rows_json FROM tabs WHERE tab = 'telecoms'").fetchone()
        rows = json.loads(saved)
        if round_one_wire:
            rows[0].pop("mid_3y_dm_non_percent", None)
            rows[0]["values"]["Mid 3Y DM"] = ["bp", "400"]
            db.execute("UPDATE tabs SET rows_json = ? WHERE tab = 'telecoms'", (json.dumps(rows),))

    with closing(Desk(layout.root, lambda: NOW)) as desk:
        book = desk.snapshot().book
        assert book is not None
        row = book.tab("telecoms").rows[0]
        assert row.values["Mid 3Y DM"] == RvValue(Decimal(400))
        if not round_one_wire:
            assert rows[0]["values"]["Mid 3Y DM"] == ["n", "400"]
            assert rows[0]["mid_3y_dm_non_percent"] is True
        svc, reader = live.make_coverage_service(_standing_deps(layout, desk))
        with closing(reader):
            result = svc.issuer(LOCAL, "acme", rec_ref=_CLO)

    assert result is not None
    proposal = result["data"]
    assert proposal["rv"]["mid_3y_dm"] == "400"
    assert (proposal["status"], proposal["valuationScore"], proposal["finalRecommendation"]) == (
        "proposed",
        1,
        "Modest OW",
    )


def test_standing_valuation_withholds_an_untyped_retained_dm(standing_case: StandingCase) -> None:
    layout, _, _ = standing_case
    with closing(_standing_desk(layout)) as desk:
        with closing(sqlite3.connect(desk._store)) as db, db:
            (saved,) = db.execute("SELECT rows_json FROM tabs WHERE tab = 'telecoms'").fetchone()
            rows = json.loads(saved)
            # The old storage format could encode either 4 bp or 4% in exactly this way.
            rows[0]["values"]["Mid 3Y DM"] = ["n", "4"]
            rows[0].pop("mid_3y_dm_non_percent", None)
            db.execute("UPDATE tabs SET rows_json = ? WHERE tab = 'telecoms'", (json.dumps(rows),))
            db.execute("UPDATE state SET book_version = book_version + 1 WHERE id = 1")
        svc, reader = live.make_coverage_service(_standing_deps(layout, desk))
        with closing(reader):
            result = svc.issuer(LOCAL, "acme", rec_ref=_CLO)
    assert result is not None
    row = result["data"]
    assert row["rv"]["mid_3y_dm"] == "4" and row["creditScore"] == 2
    assert (row["status"], row["valuationScore"], row["finalRecommendation"]) == (
        "blank",
        None,
        None,
    )


def test_standing_cold_build_pins_holdings(
    standing_case: StandingCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, store, original = standing_case
    changed = tuple(
        replace(position, discount_margin=Decimal(400)) for position in original.positions
    )
    market_fields = live.live_market.market_fields
    replaced = False

    def replace_during_build(*args: Any, **kwargs: Any) -> tuple[dict[str, Any], int]:
        nonlocal replaced
        fields = market_fields(*args, **kwargs)
        store.save(replace(original, positions=changed))
        replaced = True
        return fields

    with closing(_standing_desk(layout)) as desk:
        svc, reader = live.make_coverage_service(_standing_deps(layout, desk))
        with closing(reader):
            with monkeypatch.context() as patch:
                patch.setattr(live.live_market, "market_fields", replace_during_build)
                during = svc.issuer(LOCAL, "acme", rec_ref=_CLO)
                assert replaced
            store.save(original)
            restored = svc.issuer(LOCAL, "acme", rec_ref=_CLO)
    assert during is not None and restored is not None
    assert restored["data"]["finalRecommendation"] == "Modest OW"
    if during["snapshotRevision"] == restored["snapshotRevision"]:
        assert during["data"]["finalRecommendation"] == "Modest OW"


def test_standing_proposal_identifies_the_winning_tranche(standing_case: StandingCase) -> None:
    layout, _, _ = standing_case
    edits = {
        (1, "Company"): "Amber Field",
        (1, "Borrower Name"): "Amber Field Lux Sarl",
        (1, "Loan Type"): "TL B",
        (1, "Ratings"): "B3 / B-",
        (1, "Mid 3Y DM"): 250,
    }
    with closing(_standing_desk(layout, edits=edits)) as desk:
        svc, reader = live.make_coverage_service(_standing_deps(layout, desk))
        with closing(reader):
            result = svc.issuer(LOCAL, "acme", rec_ref=_CLO)
    assert result is not None
    row = result["data"]
    assert {leg["rv"]["Loan Type"] for leg in row["tranches"]} == {"TL B"}
    assert {leg["key"] for leg in row["tranches"]} == {"figi:SYN01SXS88NT", "figi:SYN01T2ZH3CW"}
    assert (row["chosenInstrumentId"], row["chosenInstrumentName"]) == ("figi:SYN01SXS88NT", "TL B")


@pytest.mark.parametrize(
    ("borrower", "expected_name"), [("Acme Inc", "Acme Inc"), ("   ", "figi:ABC")]
)
def test_recommendation_instrument_draws_the_next_usable_label(
    borrower: str, expected_name: str
) -> None:
    leg = {
        "key": "figi:ABC",
        "ratingBucket": "B",
        "rv": {"Asset Class": "bond", "Loan Type": "   ", "Borrower Name": borrower, "Mid": "99"},
    }
    instrument = live.live_market._recommendation_instrument(leg)
    assert instrument is not None
    assert (instrument.key, instrument.asset_type, instrument.rating_bucket) == (
        "figi:ABC",
        "bond",
        "B",
    )
    assert (instrument.price, instrument.level_bp) == (Decimal(99), None)
    assert instrument.name == expected_name


def test_ak_r13_loans_tab_row_with_a_loan_type_is_a_loan() -> None:
    """AK-R13 (spec 2.3): a `loans` row with a Loan Type, no Asset Class, is a loan (R10)."""
    leg = {
        "key": "figi:ABC",
        "tabKind": "loans",
        "ratingBucket": "B",
        "rv": {"Loan Type": "TLB", "Borrower Name": "Acme Inc", "Mid": "99"},
    }
    instrument = live.live_market._recommendation_instrument(leg)
    assert instrument is not None
    assert (instrument.key, instrument.asset_type, instrument.rating_bucket) == (
        "figi:ABC",
        "loan",
        "B",
    )


def test_v3_loans_row_gives_the_standing_valuation_through_the_service(
    standing_case: StandingCase,
) -> None:
    """B1.3: the standing replay of `test_loaded_standing_reference_proposes_modest_ow` (B loan at
    400 bp against five at 300 bp: Modest OW, credit 2, valuation 1) with the loan on a `Loans`
    row of a v3 book, through the live builder, the service and the snapshot store."""
    layout, _, _ = standing_case
    book = v3_book(
        layout.root / "rv_v3.xlsx",
        [loan_row(0, **{"Borrower Name": "Amber Field Lux Sarl", "Mid 3Y DM": 400})],
    )
    desk = Desk(layout.root, lambda: NOW)
    desk.configure(Options(str(book), enabled=True))
    desk.refresh_due()
    svc, reader = live.make_coverage_service(_standing_deps(layout, desk))
    with closing(desk), closing(reader):
        result = svc.issuer(LOCAL, "acme", rec_ref=_CLO)
    assert result is not None
    row = result["data"]
    assert row["ratingBucket"] == "B" and row["rv"]["mid_3y_dm"] == "400"
    assert (row["status"], row["finalRecommendation"]) == ("proposed", "Modest OW")
    assert (row["creditScore"], row["valuationScore"], row["capped"]) == (2, 1, False)


def test_standing_proposal_preserves_tranche_and_score_with_a_blank_label(
    standing_case: StandingCase,
) -> None:
    layout, _, _ = standing_case
    equal_value = {
        (1, "Company"): "Amber Field",
        (1, "Borrower Name"): "Amber Field Lux Sarl",
        (1, "Loan Type"): "AAA",
        (1, "Ratings"): "B3 / B-",
        (1, "Mid 3Y DM"): 400,
    }
    with (
        closing(_standing_desk(layout, edits=equal_value)) as desk,
        closing(sqlite3.connect(desk._store)) as db,
        db,
    ):
        (saved,) = db.execute("SELECT rows_json FROM tabs WHERE tab = 'telecoms'").fetchone()
        rows = json.loads(saved)
        rows[0]["values"]["Loan Type"] = ["s", "   "]
        db.execute("UPDATE tabs SET rows_json = ? WHERE tab = 'telecoms'", (json.dumps(rows),))

    with closing(Desk(layout.root, lambda: NOW)) as desk:
        svc, reader = live.make_coverage_service(_standing_deps(layout, desk))
        with closing(reader):
            result = svc.issuer(LOCAL, "acme", rec_ref=_CLO)
    assert result is not None
    row = result["data"]
    assert {leg["key"] for leg in row["tranches"]} == {"figi:SYN01SXS88NT", "figi:SYN01T2ZH3CW"}
    assert (row["creditScore"], row["valuationScore"], row["finalRecommendation"]) == (
        2,
        1,
        "Modest OW",
    )
    assert (row["chosenInstrumentId"], row["chosenInstrumentName"]) == (
        "figi:SYN01SXS88NT",
        "Amber Field Lux Sarl",
    )


def test_standing_csv_labels_proposed_recommendations(standing_case: StandingCase) -> None:
    layout, _, _ = standing_case
    with closing(_standing_desk(layout)) as desk:
        svc, reader = live.make_coverage_service(_standing_deps(layout, desk))
        with closing(reader):
            csv, _ = svc.export_csv(
                LOCAL, {"recommendationReference": _CLO, "columns": ["issuer.name", "rec.final"]}
            )
    header, row = csv_reader(StringIO(csv.decode()))
    assert header == ["issuer.name", "rec.final"]
    assert row == ["Acme", "Modest OW (Proposed)"]


def test_stalled_signal_is_read_once_per_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    release = Event()
    calls = []

    def stall(path: Path) -> None:
        calls.append(path)
        release.wait(1)

    monkeypatch.setattr(signal, "_load_projection", stall)
    svc, reader = live.make_coverage_service(live.LiveDeps(Layout(tmp_path), signal_root=tmp_path))
    with closing(reader):
        for count in (1, 2):  # cold build and resident cache hit
            start = monotonic()
            assert svc.meta(LOCAL)["data"]["signalState"] == "locked"
            assert monotonic() - start <= 0.250
            assert calls == [signal.projection_path(tmp_path)] * count
        release.set()


def test_preview_omits_private_store_reads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    layout = Layout(tmp_path)
    _publish(layout)

    def unexpected(*args: Any) -> None:
        pytest.fail("preview read a private store")

    monkeypatch.setattr(standing_portfolios, "capture", unexpected)
    monkeypatch.setattr(reference_portfolio, "run_store", unexpected)
    monkeypatch.setattr(WatchlistStore, "list_for", unexpected)
    deps = live.LiveDeps(layout, watchlist_store=WatchlistStore(tmp_path), preview=True)
    svc, reader = live.make_coverage_service(deps)
    with closing(reader):
        assert svc.authorizer._watchlists is svc.authorizer._run_owner_lookup is None
        meta = svc.meta(LOCAL)["data"]
        assert meta["watchlists"] == meta["portfolios"] == meta["recReferences"] == []
        assert not live.build_live_universe(deps, LOCAL, reader).get("portfolioMembers")


@pytest.mark.parametrize("as_of", ["2026-06-30T00:00:00Z", "20260630", "2026-02-31"])
def test_malformed_maturity_date_is_withheld(as_of: str) -> None:
    result = live._risks({"CP-1": []}, as_of)
    assert result["maturities"]["coverage_24m_gap"] == "as_of date not supplied"


def test_issuer_collision_and_malformed_scorecard(tmp_path: Path) -> None:
    layout = Layout(tmp_path)
    raw = _publish(layout).removeprefix(b"window.CREDIT_OS_DATA=").removesuffix(b";\n")
    pub = json.loads(raw)
    pub["catalogue"]["real"][0]["name"] = "Acme (ACME LN)"
    workspace = pub["workspace"]
    workspace["models"] = None
    workspace["runs"]["old"].update(
        issuerKey="another",
        sector="Unclassified",
        modules={"CP-2": {"default": "broken", "outputs": ["broken"]}},
    )
    workspace["runs"]["old"]["modules"]["CP-1"] = {"default": "missing", "outputs": ["missing"]}
    workspace["outputs"]["missing"] = {"module": "CP-1"}
    workspace["outputs"]["broken"] = {"id": "broken", "module": "CP-2", "sha256": "bad-card"}
    workspace["handoffs"]["bad-card"] = sections_of("### T2.13 - Credit scorecard\nMalformed.\n")
    (layout.engine / "library" / "data.js").write_text(f"window.CREDIT_OS_DATA={json.dumps(pub)};")
    store = portfolios.Store(reference_portfolio.standing_root(layout))
    holdings = (portfolios.Position(2, borrower="Acme"),)
    store.save(
        portfolios.Portfolio("clo", "CLO", "clo", NOW.date(), NOW.astimezone(UTC), (), holdings)
    )
    with closing(signal.SignalProjectionReader()) as reader:
        result = live.build_live_universe(live.LiveDeps(layout), LOCAL, reader)
        bad, good = result["universe"]
        assert {bad["name"], good["name"]} == {"Acme", "Acme · 2"}
        clo = next(item for item in result["portfolios"] if item["key"] == "clo")
        assert clo["ambiguousPositions"] == 1
        assert result["portfolioMembers"]["standing", "", "clo"] == []
        summary = result["portfolioSummaries"]["standing", "", "clo"]
        assert (summary["heldPositions"], summary["matchedPositions"]) == (1, 0)
        assert good["qualitativeText"].startswith("Cash conversion")
        assert bad["factors"] == bad["assessments"] == {} and bad["runSector"] is None
        assert bad["scorecardGap"] == "Malformed CP-2 scorecard."
        assert "maturities" not in bad


def test_empty_and_populated_universe(tmp_path: Path) -> None:
    deps = live.LiveDeps(Layout(tmp_path), signal_root=tmp_path)
    svc, reader = live.make_coverage_service(deps)
    tdg = (Path(__file__).parent / "fixtures/live_2026_11_25/CP-1-replay-tdg.md").read_text()
    with closing(reader):
        empty = live.build_live_universe(deps, LOCAL, reader)
        assert empty["universe"] == [] and empty["signalState"] == "disconnected"
        disabled = live.build_live_universe(replace(deps, signal_root=None), LOCAL, reader)
        assert disabled["signalState"] == "disabled"
        meta, query = svc.meta(LOCAL), svc.query(LOCAL, {})
        assert meta["schemaVersion"] == query["schemaVersion"] == 2
        assert meta["data"]["totalCount"] == 0 and query["data"]["rows"] == []
        _publish(deps.layout)
        news = {"acme": {"count7d": 1, "stories": [{"title": "Credit update"}]}}
        assert SignalProjectionPublisher(tmp_path).publish_candidate(7, {"news": news})
        data = live.build_live_universe(deps, LOCAL, reader)
        (row,) = data["universe"]
        assert (row["name"], row["runFolder"], row["runState"]) == ("Acme", "latest", "Delivered")
        assert row["qualitativeText"] == "Cash conversion held up.\nLiquidity improved."
        assert data["signalState"] == "ok" and data["signalGeneration"] == 7
        assert data["signalStories"] == news and row["completeness"]["signal"]
        js = deps.layout.engine / "library/data.js"
        js.write_bytes(js.read_bytes().replace(b'"acme"', b'"name:Example A/S"'))
        u = "/connected/coverage/issuer?issuerKey="
        rs = [
            http_routes.reply(S(command=c, headers={}), urlsplit(f"{u}{q}"), svc, LOCAL)
            for c, q in (("GET", "name%3AExample%20A%2FS"), ("GET", ".."), ("POST", "a"))
        ]
        assert [r and r.status for r in rs] == [200, 400, 405]
        b = js.read_bytes().replace(b'"Acme (ACME US)"', b'""')
        js.write_bytes(b.replace(b'"name:Example A/S"', b'"id:tdg"'))
        assert live.build_live_universe(deps, LOCAL, reader)["universe"][0]["name"] == "id:tdg"

    cp1 = statements.extract_statements(
        issuer_key="tdg", run_folder="case", run_as_of="2024-09-30", markdown=tdg
    )
    projected = {"key": "tdg", "cp1": live._financials(cp1)}
    legacy = {"key": "legacy", "cp1": {"ratio": {"net_leverage": "4.88"}}}
    for ratio, value in {"net_lev": "4.88", "gross_lev": "6.53", "int_cov": "3.29"}.items():
        node = {"field": f"cp1.ratio.{ratio}", "op": "eq", "value": value}
        rows = qe.evaluate_query([projected, legacy], {"filter": node}).rows
        assert rows == ((legacy, projected) if ratio == "net_lev" else (projected,))
    assert cp1.ratio("net_debt_to_ebitda", "FY2023").note is None
    ps = (("id:tdg", ""), ("k0", "I0"), ("k1", "I1"))
    cr = [{"ratios": projected["cp1"]["ratios"], "key": k, "name": n} for k, n in ps]
    qr = qe.evaluate_query(cr, {"periodKey": "FY:2024-Q3", "cohortMetric": "net_debt_to_ebitda"})
    got = [o.get("issuerName") for o in qr.traces[qr.cohort_trace_id]["operands"]]
    assert got == [None, "I0", "I1"]


def test_trace_units_and_notes() -> None:
    run = {"folder": "r", "modules": {"CP-1": {"default": "c", "outputs": ["c"]}}}
    c = {"id": "c", "module": "CP-1", "run": "r", "sha256": "h"}
    ks = ("written_heading", "period_label", "raw_text")

    def ops(rel: str) -> dict[tuple[Any, ...], dict[str, Any]]:
        h = sections_of((Path(__file__).parent / "fixtures" / rel).read_text())
        ws: dict[str, Any] = {"outputs": {"c": c}, "handoffs": {"h": h}, "models": {}}
        row = live._issuer_row(ws, ("r", run, {}), ("tdg", "TDG"), preview=False)[1]
        return {tuple(o.get(k) for k in ks): o for o in row["operands"]}

    by = ops("live_2026_11_25/CP-1-replay-tdg.md")
    eby = ops("live_2026_11_15/earnings_update-CP-1-draft3-accepted.md")
    assert by[("Net debt / EBITDA", "FY2024", "4.88")]["unit"] == "x"
    assert by[("Net sales", "FY2024", "7940")]["unit"] == "USD millions"
    est = by[("EBITDA / next-year scheduled interest", "FY2024", "2.50")]
    assert (est["unit"], est["gap_reason"]) == ("", "Estimated") and "Term SOFR" in est["note"]
    assert eby[("Gross margin fraction", "FY2024", "0.59")]["unit"] == ""
    assert eby[("Capex / revenue", "FY2024", "0.02")]["unit"] == ""
    assert eby[("Net debt / EBITDA", "FY2024", "4.88")]["unit"] == "x"
    assert eby[("NET SALES", "FY2024", "7940")]["unit"] == "USD millions"


def test_live_rv_book_populates_monitor_medians_without_units_dict(tmp_path: Path) -> None:
    layout = Layout(tmp_path)
    _publish(layout)
    data_js = layout.engine / "library" / "data.js"
    pub = json.loads(data_js.read_text().removeprefix("window.CREDIT_OS_DATA=").removesuffix(";\n"))
    issuers = [
        ("field", "Amber Field Lux Sarl"),
        ("point", "Amber Point Holdings Inc"),
        ("aurvear", "Aurvear Lux Sarl"),
    ]
    pub["catalogue"]["real"] = [{"id": k, "name": n, "date": "2026-06-30"} for k, n in issuers]
    pub["workspace"]["runs"] = {
        k: {"folder": k, "issuerKey": k, "publicationVerified": True, "assessmentScope": "standard"}
        for k, _ in issuers
    }
    data_js.write_text(f"window.CREDIT_OS_DATA={json.dumps(pub)};\n", encoding="utf-8")
    desk = Desk(tmp_path, lambda: NOW)
    desk.configure(Options(str(build_rv_book(tmp_path / "rv.xlsx")), enabled=True))
    desk.refresh_due()
    desk.set_aliases([])
    SignalProjectionPublisher(tmp_path).publish_candidate(
        1, {"identities": [{"library_key": k, "name": n} for k, n in issuers]}
    )
    deps = live.LiveDeps(layout, desk, tmp_path, clock=lambda: NOW)
    svc, reader = live.make_coverage_service(deps)
    with closing(desk), closing(reader):
        monitor = svc.query(LOCAL, {})["data"]["monitor"]
        assert monitor["medianDm"] == "503" and monitor["medianChange"] == "0.3125"


def _extract(*rows: tuple[str, str]) -> Any:
    from react_frontend.coverage_engine import statements

    labels = "".join(f"| {label} | 2024-01-01 | 2024-12-31 |\n" for label, _ in rows)
    dates = f"### Period table\n| Period | Start | End |\n| --- | --- | --- |\n{labels}"
    head = "| Line item | " + " | ".join(label for label, _ in rows) + " | Unit |\n"
    sep = "| --- |" + " --- |" * (len(rows) + 1) + "\n"
    revenue = "| Revenue | " + " | ".join("100" for _ in rows) + " | USD millions |\n"
    profit = "| Gross profit | " + " | ".join(p for _, p in rows) + " | USD millions |\n"
    income = f"### T4.4 Income statement\n{head}{sep}{revenue}{profit}"
    return statements.extract_statements(
        issuer_key="x", run_folder="r", run_as_of="2024-12-31", markdown=dates + income
    )


def test_financials_exclude_pro_forma_labels_from_the_reported_period() -> None:
    cp1 = live._financials(_extract(("FY2024", "40"), ("FY2024 PF", "60")))
    assert list(cp1["ratios"]) == ["FY:2024-Q4"]
    assert cp1["ratios"]["FY:2024-Q4"]["gross_margin"]["value"] == Decimal("40.00")
    assert [gap["period"] for gap in cp1["periodGaps"]] == ["FY2024 PF"]
    assert "not grouped" in cp1["periodGaps"][0]["reason"]


def test_financials_report_duplicate_period_keys_as_a_conflict() -> None:
    cp1 = live._financials(_extract(("FY2024", "40"), ("FY2024 restated", "50")))
    assert "FY:2024-Q4" not in cp1["ratios"]
    (gap,) = cp1["periodGaps"]
    assert gap["period"] == "FY:2024-Q4" and "conflict" in gap["reason"].casefold()


def test_tranche_keys_are_durable_identities_not_tab_and_line() -> None:

    from deploy_workflow.rv_book import RvRow, RvValue
    from react_frontend.coverage_engine import live_market

    def row(tab: str, line: int, name: str, **extra: Any) -> RvRow:
        base = {"Company": name, "Borrower Name": name, "Loan Type": "TLB"}
        base |= {"Ranking": "1L", "Maturity": date(2030, 6, 15), "FIGI": None, "Bloomberg": None}
        return RvRow(tab, line, {k: RvValue(v) for k, v in (base | extra).items()})

    rows = (
        row("Universe", 2, "Alpha", FIGI="SYNFIGI01"),
        row("Universe", 3, "Beta", Bloomberg="SYNBBG02"),
        row("Universe", 4, "Gamma"),
    )
    keys = live_market.tranche_keys(rows)
    assert keys["Universe", 2][:2] == ("figi:SYNFIGI01", "figi")
    assert keys["Universe", 3][:2] == ("bbg:SYNBBG02", "bloomberg_id")
    assert keys["Universe", 4][0].startswith("ephemeral:")
    assert keys["Universe", 4][1] == "unresolved_ephemeral"
    moved = live_market.tranche_keys((row("Other", 99, "Alpha", FIGI="SYNFIGI01"),))
    assert moved["Other", 99][0] == "figi:SYNFIGI01"


def test_financials_name_the_ungrouped_kind_in_the_exclusion_reason() -> None:
    cp1 = live._financials(_extract(("YTD2024", "40")))
    assert [(g["period"], g["reason"]) for g in cp1["periodGaps"]] == [
        ("YTD2024", "YTD periods are not grouped")
    ]


def test_tranche_keys_never_share_a_durable_key_within_a_snapshot() -> None:

    from deploy_workflow.rv_book import RvRow, RvValue
    from react_frontend.coverage_engine import live_market

    def row(line: int, **extra: Any) -> RvRow:
        base = {"Company": "Alpha", "Borrower Name": "Alpha", "Loan Type": "TLB"}
        base |= {"Ranking": "1L", "Maturity": date(2030, 6, 15), "FIGI": "SYNFIGI01"}
        return RvRow("Universe", line, {k: RvValue(v) for k, v in (base | extra).items()})

    keys = live_market.tranche_keys((row(2), row(3), row(4, FIGI="SYNFIGI02")))
    first, second, other = keys["Universe", 2], keys["Universe", 3], keys["Universe", 4]
    assert first[0] != second[0]
    assert first[0].startswith("id_conflict:") and second[0].startswith("id_conflict:")
    assert first[1] == second[1] == "id_conflict"
    assert first[2] and "SYNFIGI01" in first[2]
    assert other[:2] == ("figi:SYNFIGI02", "figi")


def _publish_monitor_issuers(layout: Layout) -> None:
    publication = json.loads(
        _publish(layout).decode().removeprefix("window.CREDIT_OS_DATA=").removesuffix(";\n")
    )
    entries = ("Alpha", "Beta", "Gamma")
    publication["catalogue"]["real"] = [
        {
            "id": name.lower(),
            "name": name,
            "date": "2026-09-30",
            "ratings": [{"agency": "Moody's", "label": "B2", "scope": "issuer"}],
        }
        for name in entries
    ]
    publication["workspace"]["runs"] = {
        name.lower(): {
            "folder": name.lower(),
            "issuerKey": name.lower(),
            "publicationVerified": True,
            "assessmentScope": "standard",
            "sector": "Telecoms",
        }
        for name in entries
    }
    scorecard = (Path(__file__).resolve().parents[1] / "proof/handoffs/CP-2.md").read_text()
    for i, (key, run) in enumerate(publication["workspace"]["runs"].items()):
        leverage = ("4.00", "5.00", "6.00")[i]
        cp1 = f"""### Period table
| Period | Start | End |
| --- | --- | --- |
| FY2025 | 2025-01-01 | 2025-12-31 |
| FY2024 | 2024-01-01 | 2024-12-31 |

### T4.9 Calculation register
| Metric Name | Period | Currency | Unit | Calculated Value | Calculation Status | Limitations |
| --- | --- | --- | --- | --- | --- | --- |
| Net debt / EBITDA | FY2025 | USD | x | {leverage} | Stated | |
| Total debt / EBITDA | FY2025 | USD | x | 7.00 | Stated | |
| EBITDA / Cash Interest | FY2025 | USD | x | 2.00 | Stated | |
| EBITDA margin | FY2025 | USD | % | 15.00 | Stated | |
| Net debt / EBITDA | FY2024 | USD | x | 8.00 | Stated | |
"""
        cp2 = scorecard.replace("| Scale | 3 |", f"| Scale | {(2, 2, 3)[i]} |", 1)
        run["modules"] = {}
        for module, content in (("CP-1", cp1), ("CP-2", cp2)):
            digest = hashlib.sha256(content.encode()).hexdigest()
            out = f"{key}:{module}"
            publication["workspace"]["outputs"][out] = {
                "id": out,
                "module": module,
                "run": key,
                "sha256": digest,
            }
            publication["workspace"]["handoffs"][digest] = sections_of(content)
            run["modules"][module] = {"default": out, "outputs": [out]}
    (layout.engine / "library/data.js").write_text(
        f"window.CREDIT_OS_DATA={json.dumps(publication)};\n"
    )


def test_published_display_names_reach_workbench_surfaces(tmp_path: Path) -> None:
    layout = Layout(tmp_path)
    _publish_monitor_issuers(layout)
    path = layout.engine / "library/data.js"
    publication = json.loads(
        path.read_text().removeprefix("window.CREDIT_OS_DATA=").removesuffix(";\n")
    )
    acme, bolt, _ = publication["catalogue"]["real"]
    acme["name"], bolt["name"] = "   ", "** / BL1234567"
    published_runs = publication["workspace"]["runs"]
    published_runs["alpha"].update(issuerKey="acme", issuerName="Acme Display", issuer="Acme Inc")
    published_runs["beta"].update(issuerKey="bolt", issuerName="", issuer="Bolt Inc")
    path.write_text(f"window.CREDIT_OS_DATA={json.dumps(publication)};\n")
    news = {"acme": {"count7d": 1, "stories": [{"title": "Credit update"}]}}
    assert SignalProjectionPublisher(tmp_path).publish_candidate(7, {"news": news})
    svc, reader = live.make_coverage_service(live.LiveDeps(layout, signal_root=tmp_path))
    scope = {"kind": "sector", "values": ["Telecoms"]}
    expected = {"acme": "Acme Display", "bolt": "Bolt Inc", "gamma": "Gamma"}
    with closing(reader):
        reply = svc.query(
            LOCAL, {"scope": scope, "periodKey": "FY:2025-Q4", "cohortMetric": "net_debt_to_ebitda"}
        )
        query = reply["data"]
        trace = svc.trace(
            LOCAL, query["cohortTraceId"], requested_revision=reply["snapshotRevision"]
        )
        assert trace is not None
        operands = {op["issuerKey"]: op.get("issuerName") for op in trace["data"]["operands"]}
        details = {key: svc.issuer(LOCAL, key) for key in ("acme", "bolt")}
        csv, _ = svc.export_csv(LOCAL, {"scope": scope, "columns": ["issuer.name"]})
    assert {row["key"]: row["name"] for row in query["rows"]} == expected
    assert all(detail is not None for detail in details.values())
    assert {key: detail["data"]["name"] for key, detail in details.items() if detail} == {
        "acme": "Acme Display",
        "bolt": "Bolt Inc",
    }
    header, *records = csv_reader(StringIO(csv.decode()))
    assert header == ["issuer.name"]
    assert sorted(records) == [["Acme Display"], ["Bolt Inc"], ["Gamma"]]
    assert operands["acme"] == "Acme Display"
    assert query["signalStories"]["acme"]["name"] == "Acme Display"


@pytest.fixture
def monitor_history_desk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from test_market_history_answer_key import _book, _row

    _publish_monitor_issuers(Layout(tmp_path))
    figis = ("BBG000ALPHA1", "BBG000BETA01", "BBG000GAMM01")
    names = ("Alpha", "Beta", "Gamma")
    # Frozen September/December observations and ranks. September 4 and November 4
    # additionally exercise the practical calendar cutoffs of the Monitor tabs.
    old = (("320", "B1"), ("380", "B2"), ("900", "SD"))
    current = (("368", "B2"), ("405", "B3"), ("950", "D"))
    points = (
        ("2026-09-04", old),
        ("2026-09-30", old),
        ("2026-11-04", current),
        ("2026-11-16", (("340", "B1"), ("380", "B2"), ("900", "SD"))),
        ("2026-12-05", current),
    )
    tick = [NOW]
    book = tmp_path / "rv.xlsx"
    book.touch()
    with closing(Desk(tmp_path, lambda: tick[0])) as desk:
        desk.configure(Options(str(book), interval_minutes=15, enabled=True))
        desk.set_retain_history(True)
        for stamp, values in points:
            day = date.fromisoformat(stamp)
            tick[0] = datetime(day.year, day.month, day.day, 12, tzinfo=UTC)
            market_rows = tuple(
                _row(i, name, dm, figi=figi, rating=rating)
                for i, (name, figi, (dm, rating)) in enumerate(
                    zip(names, figis, values, strict=True), start=3
                )
            )
            market_rows = tuple(
                replace(
                    row,
                    values=dict(row.values)
                    | {
                        "Mid YTM": rv_book.RvValue(Decimal(6 + i)),
                        "Δ1M": rv_book.RvValue(Decimal(f"0.{i + 2}")),
                    },
                )
                for i, row in enumerate(market_rows)
            )
            captured = _book(day, tick[0], market_rows)
            monkeypatch.setattr(
                rv_book, "read_rv_book", lambda path, *, read_at, captured=captured: captured
            )
            desk.refresh_due()
        desk.set_aliases([])
        yield desk


def test_monitor_stored_history_windows_scope_retention_and_purge(
    tmp_path: Path, monitor_history_desk: Desk
) -> None:
    desk = monitor_history_desk
    svc, reader = live.make_coverage_service(
        live.LiveDeps(Layout(tmp_path), desk, clock=lambda: NOW)
    )
    with closing(reader):
        reply = svc.query(LOCAL, {})
        rev = reply["snapshotRevision"]
        model = reply["data"]["monitor"]["ratingTransitions"]
        assert model["historyRetained"] is True and model["snapshotCount"] == 5
        three, one = (model["windows"][window] for window in ("3M", "1M"))
        assert [
            three[key] for key in ("upgrades", "downgrades", "unchanged", "matched", "total")
        ] == [0, 3, 0, 3, 3]
        assert (three["priorMedianLabel"], three["latestMedianLabel"]) == ("B2", "B3")
        assert (one["unchanged"], one["downgrades"], one["priorMedianLabel"]) == (3, 0, "B3")
        assert len(one["trendPoints"]) < len(three["trendPoints"])
        alpha = next(row for row in reply["data"]["rows"] if row["key"] == "alpha")
        delta = alpha["storedDeltas"]
        assert (delta["dmSinceAsOf"], delta["dm1M"]) == ("48.0", "0.0")
        assert delta["details"]["dm1W"]["gapReason"] == "No stored RV snapshot in window"
        assert delta["details"]["oas1M"]["gapReason"] == "Measure missing from snapshots"
        trace = delta["details"]["dmSinceAsOf"]["traceId"]
        page = svc.trace(LOCAL, trace, requested_revision=rev)
        assert page is not None
        assert [(op["period"], op["value"], op["unit"]) for op in page["data"]["operands"]] == [
            ("2026-09-30", "320", "bps"),
            ("2026-12-05", "368", "bps"),
        ]
        narrowed = svc.query(
            LOCAL,
            {
                "filter": {
                    "op": "not",
                    "child": {
                        "op": "eq",
                        "field": "issuer.key",
                        "value": "gamma",
                    },
                }
            },
        )["data"]["monitor"]["ratingTransitions"]["windows"]["3M"]
        assert (narrowed["downgrades"], narrowed["matched"], narrowed["priorMedianLabel"]) == (
            2,
            2,
            None,
        )
        narrow_trace = svc.trace(LOCAL, narrowed["traceId"], requested_revision=rev)
        assert narrow_trace is not None
        assert {op["issuerKey"] for op in narrow_trace["data"]["operands"]} == {"alpha", "beta"}
        desk.set_retain_history(False)
        off = svc.query(LOCAL, {})
        assert off["snapshotRevision"] != rev
        assert off["data"]["monitor"]["ratingTransitions"]["historyRetained"] is False
        assert off["data"]["monitor"]["ratingTransitions"]["snapshotCount"] == 5
        assert all("storedDeltas" not in row for row in off["data"]["rows"])
        assert svc.query(LOCAL, {"snapshotRevision": rev})["data"] == reply["data"]
        assert svc.trace(LOCAL, trace, requested_revision=rev) == page
        desk.set_retain_history(True)
        desk.purge_history()
        assert svc.query(LOCAL, {})["data"]["monitor"]["ratingTransitions"]["snapshotCount"] == 0
        with pytest.raises(SnapshotExpired):
            svc.trace(LOCAL, trace, requested_revision=rev)
        endpoint = urlsplit(f"/connected/coverage/trace/{trace}?snapshotRevision={rev}")
        expired = http_routes.reply(S(command="GET", headers={}), endpoint, svc, LOCAL)
        assert expired is not None and expired.status == 410


def test_monitor_aggregate_operands_paged_exact_and_bound(
    tmp_path: Path, monitor_history_desk: Desk
) -> None:
    svc, reader = live.make_coverage_service(
        live.LiveDeps(Layout(tmp_path), monitor_history_desk, clock=lambda: NOW)
    )
    with closing(reader):
        reply = svc.query(LOCAL, {"periodKey": "FY:2025-Q4", "page": {"limit": 1}})
        monitor = reply["data"]["monitor"]
        rev = reply["snapshotRevision"]
        assert reply["data"]["totalCount"] == 3 and len(reply["data"]["rows"]) == 1
        (sector,) = monitor["sectors"]
        factor = next(item for item in sector["factors"] if item["label"] == "Scale")
        assert factor["value"] == "2.33" and factor["count"] == 3
        assert {key: cell["value"] for key, cell in sector["medians"].items()} == {
            "net_lev": "5",
            "ebitda_margin": "15",
            "market_1m": "0.3",
        }
        (bucket,) = monitor["ratingBuckets"]
        assert {key: cell["value"] for key, cell in bucket["medians"].items()} == {
            "netLev": "5",
            "grossLev": "7",
            "interestCover": "2",
            "dm": "405",
            "ytm": "7",
        }
        focus = svc.trace(LOCAL, factor["traceId"], requested_revision=rev)
        point = svc.trace(LOCAL, factor["traceId"], requested_revision=rev, limit=2)
        tail = svc.trace(LOCAL, factor["traceId"], requested_revision=rev, offset=2, limit=2)
        assert point and tail and focus
        _assert_scorecard_trace(point["data"], tail["data"])
        tid = sector["medians"]["net_lev"]["traceId"]
        leverage = svc.trace(LOCAL, tid, requested_revision=rev)
        assert leverage
        assert [
            (op["period"], op["value"], op["unit"], op["source"])
            for op in leverage["data"]["operands"]
        ] == [
            ("FY:2025-Q4", v, "x", f"{issuer} · CP-1 · {issuer}:CP-1")
            for issuer, v in zip(("alpha", "beta", "gamma"), ("4.00", "5.00", "6.00"), strict=True)
        ]
        previous = svc.query(LOCAL, {"periodKey": "FY:2024-Q4"})["data"]["monitor"]["sectors"][0]
        assert previous["medians"]["net_lev"]["value"] == "8"
        assert previous["medians"]["net_lev"]["traceId"] != tid
        with pytest.raises(SnapshotExpired):
            svc.trace(Principal(None, "preview"), tid, requested_revision=rev)
        monitor_history_desk.set_retain_history(False)
        new_revision = svc.meta(LOCAL)["snapshotRevision"]
        assert new_revision != rev
        assert svc.trace(LOCAL, tid, requested_revision=new_revision) is None
        if path := os.environ.get("WORKBENCH_MONITOR_REPLY"):
            monitor_reply = svc.query(LOCAL, {"snapshotRevision": rev, "periodKey": "FY:2025-Q4"})
            Path(path).write_text(
                json.dumps(
                    {
                        "query": monitor_reply,
                        "trace": focus,
                        "traceId": factor["traceId"],
                        "sectorTrace": leverage,
                        "sectorTraceId": tid,
                    }
                ),
                encoding="utf-8",
            )


def _assert_scorecard_trace(first: dict[str, Any], last: dict[str, Any]) -> None:
    assert (first["totalOperands"], len(first["operands"]), len(last["operands"])) == (3, 2, 1)
    assert first["result"] == {"exactNumerator": "7", "exactDenominator": "3"}
    assert first["formula"] == "Sum of issuer subfactor scores ÷ number of scored issuers"
    assert first["rounding"] == "ROUND_HALF_UP to 2 decimal places"
    assert [
        (op["issuerKey"], op["value"], op["unit"]) for op in first["operands"] + last["operands"]
    ] == [
        ("alpha", "2", "score"),
        ("beta", "2", "score"),
        ("gamma", "3", "score"),
    ]


def test_monitor_portfolio_weight_basis_is_shared_with_the_matched_holdings(
    tmp_path: Path, monitor_history_desk: Desk
) -> None:
    layout = Layout(tmp_path)
    positions = tuple(
        portfolios.Position(i, borrower=name, weight=weight, currency="USD")
        for i, (name, weight) in enumerate(
            [
                ("Alpha", Decimal(30)),
                ("Beta", Decimal(20)),
                ("Gamma", Decimal(50)),
                ("Uncovered", None),
            ],
            start=2,
        )
    )
    portfolio = portfolios.Portfolio(
        "clo", "Case fund", "clo", NOW.date(), NOW.astimezone(UTC), (), positions
    )
    portfolios.Store(reference_portfolio.standing_root(layout)).save(portfolio)
    scope = {"kind": "portfolio", "portfolioScope": "standing", "key": "clo"}
    svc, reader = live.make_coverage_service(
        live.LiveDeps(layout, monitor_history_desk, clock=lambda: NOW)
    )
    with closing(reader):
        reply = svc.query(LOCAL, {"scope": scope})
        model = reply["data"]["monitor"]["ratingTransitions"]
        assert model["partialWeight"] is True
        window = model["windows"]["3M"]
        assert (window["portfolioWeightedPriorRank"], window["portfolioWeightedLatestRank"]) == (
            18,
            19,
        )
        page = svc.trace(
            LOCAL,
            window["portfolioWeightedLatestTraceId"],
            requested_revision=reply["snapshotRevision"],
        )
        assert page
        assert [
            (op["issuerKey"], op["value"], op["weight"], op["weightLabel"])
            for op in page["data"]["operands"]
        ] == [
            ("alpha", 15, "30", "% Stated Weight"),
            ("beta", 16, "20", "% Stated Weight"),
            ("gamma", 23, "50", "% Stated Weight"),
        ]


def test_monitor_withholds_incompatible_grouped_cells(
    tmp_path: Path, monitor_history_desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_row = live._issuer_row
    real_market = live.live_market.market_fields

    def issuer_row(
        *args: Any, **kwargs: Any
    ) -> tuple[dict[str, Any], dict[str, Any], Scorecard | None]:
        row, trace, scorecard = real_row(*args, **kwargs)
        if row["key"] == "gamma":
            ratios = row["ratios"]["FY:2025-Q4"]
            ratios["net_debt_to_ebitda"]["cohort_key"] = None
            gross = ratios["total_debt_to_ebitda"]
            gross["cohort_key"] = (*gross["cohort_key"][:4], "EUR")
        return row, trace, scorecard

    def market_fields(*args: Any, **kwargs: Any) -> tuple[dict[str, Any], int]:
        rows, count = real_market(*args, **kwargs)
        rows["gamma"]["rv"]["Currency"] = "EUR"
        return rows, count

    monkeypatch.setattr(live, "_issuer_row", issuer_row)
    monkeypatch.setattr(live.live_market, "market_fields", market_fields)
    svc, reader = live.make_coverage_service(
        live.LiveDeps(Layout(tmp_path), monitor_history_desk, clock=lambda: NOW)
    )
    with closing(reader):
        monitor = svc.query(LOCAL, {"periodKey": "FY:2025-Q4"})["data"]["monitor"]
        (sector,) = monitor["sectors"]
        (bucket,) = monitor["ratingBuckets"]
        assert sector["medians"]["net_lev"] == {"value": None, "count": 2}
        assert sector["medians"]["market_1m"] == {"value": None, "count": 3}
        assert sector["medians"]["ebitda_margin"]["value"] == "15"
        for field in ("grossLev", "dm", "ytm"):
            assert bucket["medians"][field] == {"value": None, "count": 3}
        assert bucket["medians"]["interestCover"]["value"] == "2"


def test_monitor_refuses_a_history_policy_race_during_capture(
    tmp_path: Path, monitor_history_desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = monitor_history_desk
    capture = live.live_market.capture_history

    def toggle(*args: Any, **kwargs: Any) -> dict[str, Any]:
        desk.set_retain_history(False)
        return capture(*args, **kwargs)

    monkeypatch.setattr(live.live_market, "capture_history", toggle)
    svc, reader = live.make_coverage_service(
        live.LiveDeps(Layout(tmp_path), desk, clock=lambda: NOW)
    )
    with closing(reader):
        with pytest.raises(SnapshotExpired):
            svc.query(LOCAL, {})
        summary = svc.query(LOCAL, {})["data"]["monitor"]["ratingTransitions"]
        assert summary["historyRetained"] is False and summary["historyAvailable"] is True
        assert "windows" not in summary


def test_live_universe_emits_events_and_withheld_counts(tmp_path: Path) -> None:
    layout = Layout(tmp_path)
    _publish(layout)
    data_js = layout.engine / "library" / "data.js"
    pub = json.loads(data_js.read_text().removeprefix("window.CREDIT_OS_DATA=").removesuffix(";\n"))
    handoff = (
        "## Findings\n### Bottom line\nCash held up.\n\n"
        "### Key findings\nRefers to CP-1 register T1.2.\n\n"
        "### Events: Financing\n"
        "| Event | Status | Source | Event date |\n| --- | --- | --- | --- |\n"
        "| Refinancing | Scheduled | Filing p. 3 | 2026-09-30 |\n"
        "| Secret swap | Withheld | Filing p. 4 | 2026-10-15 |\n"
        "| Amendment | Refers to CP-4 | Filing p. 5 | 2026-11-01 |\n"
    )
    digest = hashlib.sha256(handoff.encode()).hexdigest()
    pub["workspace"]["outputs"]["out"]["sha256"] = digest
    pub["workspace"]["handoffs"][digest] = sections_of(handoff)
    data_js.write_text(f"window.CREDIT_OS_DATA={json.dumps(pub)};\n", encoding="utf-8")
    deps = live.LiveDeps(layout, signal_root=tmp_path)
    with closing(signal.SignalProjectionReader()) as reader:
        (row,) = live.build_live_universe(deps, LOCAL, reader)["universe"]
    assert row["events"] == [
        {"Event": "Refinancing", "Status": "Scheduled", "Event date": "2026-09-30"}
    ]
    assert row["withheldEventCount"] == 1
    assert row["excludedSourceBearingCount"] == 2
