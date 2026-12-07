"""Offline integration checks for the Coverage live snapshot sources."""

import hashlib
import json
import sqlite3
from contextlib import closing
from csv import reader as csv_reader
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from io import StringIO
from pathlib import Path
from threading import Event
from time import monotonic
from typing import Any

import pytest
from openpyxl import load_workbook
from rv_book_workbook import build_rv_book

from deploy_workflow import reference_portfolios as portfolios
from deploy_workflow.accounts import screens, screens_v2
from deploy_workflow.accounts.store import Account
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.cp2_scorecard import ASSESSMENTS, FACTORS
from deploy_workflow.credit_os.source import sections_of
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.run_start import reference_portfolio, standing_portfolios
from deploy_workflow.rv_book import RvValue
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
                {"id": "latest", "name": "Acme (ACME US)", "date": "2026-06-30"},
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


def test_snapshot_key_and_synchronous_history_purge(tmp_path: Path) -> None:
    layout = Layout(tmp_path)
    library = hashlib.sha256(_publish(layout)).hexdigest()
    account = Account(7, "tenant", "oid", "A", "a@example.test", None, None, "analyst", NOW, False)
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
    desk.configure(Options(str(build_rv_book(tmp_path / "rv.xlsx")), enabled=True))
    desk.refresh_due()
    desk.set_aliases([])
    assert SignalProjectionPublisher(tmp_path).publish_candidate(
        3, {"identities": [{"library_key": "acme", "name": "Amber Field Lux Sarl"}]}
    )
    deps = live.LiveDeps(layout, desk, tmp_path, watchlists, clock=lambda: NOW)
    svc, reader = live.make_coverage_service(deps)
    with closing(desk), closing(reader):
        key = live.build_snapshot_key(deps, principal, reader)
        epoch = json.loads(signal.projection_path(tmp_path).read_bytes())["epoch"]
        no_pins = hashlib.sha256(b"[]").hexdigest()[:16]  # the digest of an empty pin list
        assert key == SnapshotKey(
            library,
            NOW.isoformat(),
            1,
            0,
            _hash_json(standing_portfolios.listing(layout)),
            (("latest", hashlib.sha256(run_file.read_bytes()).hexdigest()),),
            f"empty:{epoch}:3:{no_pins}",
            "2026-12-05T12",
            _hash_json(watchlists.list_for(account)),
        )
        rev_1 = svc.meta(principal)["snapshotRevision"]
        detail = svc.issuer(principal, "acme", requested_revision=rev_1)
        assert detail is not None
        row = detail["data"]
        assert row["ratingBucket"] == "B" and row["rv"]["Size"] == "1055"
        trace = row["traceId"]
        assert trace == "issuer-acme"
        assert svc.trace(principal, trace, requested_revision=rev_1) is not None
        assert desk.pinned_signal_identities()
        signal.projection_path(tmp_path).unlink()
        outage = svc.issuer(principal, "acme")["data"]
        assert outage["tranches"] == row["tranches"]
        assert desk.purge_history() == 1
        assert not svc._traces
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

    def replace_during_build(*args: Any, **kwargs: Any) -> dict[str, Any]:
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
        assert good["qualitativeText"].startswith("Cash conversion")
        assert bad["factors"] == bad["assessments"] == {} and bad["runSector"] is None
        assert bad["scorecardGap"] == "Malformed CP-2 scorecard."
        assert "maturities" not in bad


def test_empty_and_populated_universe(tmp_path: Path) -> None:
    deps = live.LiveDeps(Layout(tmp_path), signal_root=tmp_path)
    svc, reader = live.make_coverage_service(deps)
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
    from datetime import date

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
    from datetime import date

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
