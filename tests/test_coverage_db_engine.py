"""SQLite Coverage compared with the same publication served through data.js."""

import json
from contextlib import closing, contextmanager
from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
from unittest.mock import patch

import pytest
from test_coverage_intrinsic_cache import LOCAL, NOW, PREVIEW, _publish
from test_coverage_intrinsic_cache import published as proof_publication
from test_coverage_service import KESTREL, _desk
from test_screens_v2_evaluator_answer_key import _make_accounts, _v2_screen

import react_frontend
from deploy_workflow import reference_portfolios as portfolios
from deploy_workflow.accounts import screens as screen_store
from deploy_workflow.credit_os import library_store as store
from deploy_workflow.inbox import runs
from deploy_workflow.run_start import reference_portfolio
from react_frontend import admission, coverage, screens
from react_frontend.coverage_engine import live_builder as live
from react_frontend.coverage_engine import screens_v2_eval

CACHE_KIND = "coverage_v2_issuer"
published = proof_publication


def _write(key, run, entry, workspace):
    folder = run["folder"]
    issuer_key = run.get("issuerKey") or folder
    outputs = {code: out for code, out in workspace["outputs"].items() if out["run"] == key}
    handoffs = {out["sha256"]: workspace["handoffs"][out["sha256"]] for out in outputs.values()}
    digest = sha256(folder.encode()).hexdigest()
    summary = {
        name: run[name]
        for name in (
            "folder",
            "runId",
            "pathway",
            "assessmentScope",
            "forecastWithheld",
            "issuerHeading",
        )
        if name in run
    }
    summary.update(
        issuerKey=issuer_key,
        issuerName=entry["name"],
        publicationVerified=run.get("publicationVerified", False),
    )
    row = store.RunRow(
        folder=folder,
        run_key=key,
        issuer_key=issuer_key,
        issuer_name=entry["name"],
        recorded_name=entry["name"],
        as_of=entry["date"],
        publication_verified=int(summary["publicationVerified"]),
        latest=1,
        delivery_sha256=digest,
        workflow_sha256=digest,
        completion_sha256=digest,
        run_fingerprint_sha256=digest,
        catalogue_json=json.dumps(entry),
        run_summary_json=json.dumps(summary),
        not_assessable_json="[]",
        delivered_with_gaps_json="[]",
        updated_at=NOW.isoformat(),
    )
    return store.RunWrite(
        row, {"run": run, "catalogue": entry, "outputs": outputs, "handoffs": handoffs}
    )


def _add_run(snapshot, folder, issuer, name, *, as_of="2025-12-31"):
    snapshot["workspace"]["runs"][folder] = {"folder": folder, "issuerKey": issuer}
    entry = {"id": folder, "name": name, "date": as_of}
    snapshot["catalogue"]["real"].append(entry)
    return _write(folder, snapshot["workspace"]["runs"][folder], entry, snapshot["workspace"])


@pytest.fixture
def publication(published):
    layout, snapshot = published
    workspace = snapshot["workspace"]
    _add_run(snapshot, "older-alpha", "a", "Acme (AAA US)", as_of="2024-12-31")
    _add_run(snapshot, "hidden", "hidden", "Hidden")
    _add_run(snapshot, "corrupt", "corrupt", "Unreadable")
    snapshot["catalogue"]["real"].sort(key=lambda entry: entry["name"])
    layout.state.mkdir()
    runs.save(layout, runs.Record("hidden", "credit_snapshot", "hidden", "queued", NOW.isoformat()))
    (layout.state / "CORRUPT.json").write_text("{", encoding="utf-8")
    data_js, _ = _publish(layout, snapshot)
    writes = [
        _write(entry["id"], workspace["runs"][entry["id"]], entry, workspace)
        for entry in snapshot["catalogue"]["real"]
    ]
    return layout, snapshot, data_js, writes


def _install(publication):
    layout, snapshot, data_js, writes = publication
    data_js.unlink()
    library_dir = data_js.parent
    with closing(store.open_db(library_dir, create=True)) as db:
        store.rebuild_atomic(
            db,
            runs=writes,
            meta_updates={
                "catalogue_order_json": json.dumps(
                    [entry["id"] for entry in snapshot["catalogue"]["real"]]
                ),
                "models_json": json.dumps(snapshot["workspace"]["models"]),
            },
        )
    return layout, library_dir


def _update(directory, *upserts, **meta):
    with closing(store.open_db(directory)) as db:
        return store.upsert_runs_atomic(db, upserts=upserts, remove_folders=(), meta_updates=meta)


def _cache_folders(directory):
    with closing(store.open_db(directory, read_only=True)) as db:
        return [
            row[0]
            for row in db.execute(
                "SELECT folder FROM run_cache WHERE cache_kind=? ORDER BY folder", (CACHE_KIND,)
            )
        ]


def _poison_legacy(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("SQLite Coverage accessed data.js")

    monkeypatch.setattr(admission, "published", unexpected)
    monkeypatch.setattr(live, "_read_library", unexpected)


def _universe(layout, principal=LOCAL, **options):
    with closing(live.SignalProjectionReader()) as reader:
        return live.build_live_universe(
            live.LiveDeps(layout, clock=lambda: NOW, **options), principal, reader
        )


def test_warm_restart_uses_only_intrinsics(publication, monkeypatch):
    legacy = _universe(publication[0])
    layout, directory = _install(publication)
    _poison_legacy(monkeypatch)
    live.clear_intrinsic_cache()

    with patch.object(store, "get_run_payload", wraps=store.get_run_payload) as payload:
        cold = _universe(layout)
        assert [call.args[1] for call in payload.call_args_list] == ["alpha", "beta"]
    assert cold == legacy
    assert _cache_folders(directory) == ["alpha", "beta"]

    live.clear_intrinsic_cache()
    with (
        patch.object(store, "get_run_payload", side_effect=AssertionError("warm payload")),
        patch.object(live, "extract_run_intrinsic", side_effect=AssertionError("warm AST")),
    ):
        assert _universe(layout) == cold
        service, reader = live.make_coverage_service(live.LiveDeps(layout, clock=lambda: NOW))
        with closing(reader):
            assert service.meta(LOCAL)["data"]["totalCount"] == 2


def test_coverage_for_layout_matches_legacy(publication, monkeypatch):
    layout, snapshot, _, _ = publication
    expected = coverage.coverage(admission.admitted(snapshot, layout))
    assert coverage.coverage_for_layout(layout) == expected
    _install(publication)
    _poison_legacy(monkeypatch)
    assert coverage.coverage_for_layout(layout) == expected


def _service_replies(deps):
    svc, reader = live.make_coverage_service(deps)
    with closing(reader):
        meta = svc.meta(LOCAL)
        revision = meta["snapshotRevision"]
        ref = {"kind": "standing", "key": "clo"}
        issuer = svc.issuer(LOCAL, "a", rec_ref=ref)
        assert issuer is not None and issuer["data"]["tranches"]
        assert issuer["data"]["status"] == "proposed"
        trace = svc.trace(LOCAL, issuer["data"]["traceId"], requested_revision=revision)
        assert trace is not None and trace["data"]["totalOperands"] > 0
        series = svc.series(
            LOCAL, {"entities": ["a"], "metrics": ["revenue"], "includeForecast": True}
        )
        series_id = series["data"]["series"][0].pop("traceId")
        series_trace = svc.trace(LOCAL, series_id, requested_revision=revision)
        assert series_trace is not None
        assert series_trace["data"].pop("traceId") == series_id
        replies = {
            "meta": meta,
            "query": svc.query(LOCAL, {"columns": ["issuer.name"]}),
            "series": series,
            "series_trace": series_trace,
            "compare": svc.compare(LOCAL, {"ids": ["a", "b"]}),
            "issuer": issuer,
            "trace": trace,
        }
        for response in replies.values():
            assert response.pop("snapshotRevision") == revision
        csv = svc.export_csv(
            LOCAL, {"recommendationReference": ref, "columns": ["issuer.name", "rec.final"]}
        )
    return revision, replies, csv


def test_service_parity_with_rv_book_and_portfolios(publication, monkeypatch):
    layout, snapshot, _, _ = publication
    positions = tuple(
        portfolios.Position(
            i,
            borrower=f"Borrower {i}",
            asset_type="loan",
            rating_bucket="B",
            discount_margin=Decimal(300),
            mid_price=Decimal(99),
        )
        for i in range(1, 6)
    )
    standing = portfolios.Portfolio("clo", "CLO", "clo", NOW.date(), NOW, (), positions)
    portfolios.Store(reference_portfolio.standing_root(layout)).save(standing)
    reference_portfolio.run_store(layout, "alpha").save(
        replace(standing, key=reference_portfolio.KEY, kind="custom")
    )
    with closing(_desk(layout.root, read=True)) as desk:
        desk.set_aliases([{"name": "Acme (AAA US)", "borrower_name": KESTREL}])
        deps = live.LiveDeps(layout, desk, clock=lambda: NOW)
        legacy = _service_replies(deps)
        old_coverage = coverage.coverage(admission.admitted(snapshot, layout), desk=desk)
        _install(publication)
        _poison_legacy(monkeypatch)
        actual = _service_replies(deps)
        assert actual[0] != legacy[0]
        assert actual[1:] == legacy[1:]
        assert coverage.coverage_for_layout(layout, desk=desk) == old_coverage


def test_run_cache_invalidation_and_dynamic_assembly(publication, monkeypatch):
    layout, snapshot, _, writes = publication
    _, directory = _install(publication)
    models = json.dumps(snapshot["workspace"]["models"])
    alpha = next(write for write in writes if write.row["folder"] == "alpha")
    _universe(layout)
    monkeypatch.setattr(live, "extractor_version", lambda: "changed-extractor")
    with patch.object(store, "get_run_payload", wraps=store.get_run_payload) as payload:
        _universe(layout)
        assert [call.args[1] for call in payload.call_args_list] == ["alpha", "beta"]
        payload.reset_mock()

        changed = dict(alpha.row, delivery_sha256="changed", run_fingerprint_sha256="changed")
        _update(directory, replace(alpha, row=changed))
        _universe(layout)
        assert [call.args[1] for call in payload.call_args_list] == ["alpha"]
        payload.reset_mock()

        gamma = _add_run(snapshot, "gamma", "c", "Acme (000 US)")
        _update(directory, gamma, catalogue_order_json='["gamma","alpha","beta"]', models_json="[]")
        result = _universe(layout)
        assert [call.args[1] for call in payload.call_args_list] == ["gamma"]
        names = {row["key"]: row["name"] for row in result["universe"]}
        assert names == {"c": "Acme", "a": "Acme · 2", "b": "Acme · 3"}
        without = next(row for row in result["universe"] if row["key"] == "a")
        assert without["completeness"]["forecast"] is False
        payload.reset_mock()

        _update(directory, models_json=models)
        result = _universe(layout)
        restored = next(row for row in result["universe"] if row["key"] == "a")
        assert restored["completeness"]["forecast"] is True
        assert (
            len(restored["cp1"]["series"]["revenue"])
            == len(without["cp1"]["series"]["revenue"]) + 1
        )
        payload.assert_not_called()
    assert _cache_folders(directory) == ["alpha", "beta", "gamma"]


def test_issuer_regroup_rebinds_cached_statement_provenance(publication):
    _, directory = _install(publication)
    layout, _, _, writes = publication
    _universe(layout)
    alpha_runs = [write.row for write in writes if write.row["issuer_key"] == "a"]
    patches = [
        store.RunSummaryPatch(
            row["folder"],
            "regrouped",
            row["issuer_name"],
            row["latest"],
            0,
            row["catalogue_json"],
            json.dumps(dict(json.loads(row["run_summary_json"]), issuerKey="regrouped")),
        )
        for row in alpha_runs
    ]
    with closing(store.open_db(directory)) as db:
        store.upsert_runs_atomic(
            db, upserts=(), remove_folders=(), meta_updates={}, refresh_run_summaries=patches
        )
    with patch.object(store, "get_run_payload", side_effect=AssertionError("regroup read AST")):
        result = _universe(layout)
    row = result["universe"][0]
    assert row["key"] == "regrouped"
    assert row["traceId"] != "issuer-ca978112ca1bbdca"
    operands = result["traces"][row["traceId"]]["operands"]
    assert {item["issuer_key"] for item in operands if "physical_line" in item} == {"regrouped"}
    assert result["_trace_meta"]["regrouped"]["ebitda"]["FY:2024-Q3"]["issuer_key"] == "regrouped"


def test_concurrent_publication_never_caches_an_old_run_under_new_keys(publication):
    layout, directory = _install(publication)
    alpha = publication[3][0]
    old_read = store.get_run_payload
    summary = dict(json.loads(alpha.row["run_summary_json"]), assessmentScope="partial")
    row = dict(alpha.row, completion_sha256="after-commit", run_summary_json=json.dumps(summary))

    def publish_while_reading(db, folder):
        if folder == "alpha":
            _update(directory, replace(alpha, row=row))
        return old_read(db, folder)

    with patch.object(store, "get_run_payload", side_effect=publish_while_reading):
        assert _universe(layout)["universe"][0]["runState"] == "Delivered"
    assert _cache_folders(directory) == ["beta"]
    assert _universe(layout)["universe"][0]["runState"] == "Partial"
    assert _cache_folders(directory) == ["alpha", "beta"]


@pytest.mark.parametrize("issuer", ["a", "alpha", None])
def test_restored_forecast_uses_current_model_link_and_surfaces_parse_error(publication, issuer):
    layout, snapshot, _, writes = publication
    workspace = snapshot["workspace"]
    run = workspace["runs"]["alpha"]
    run["issuerKey"] = issuer
    if issuer is None:
        run["issuerHeading"] = None
    entry = snapshot["catalogue"]["real"][0]
    writes[0] = _write("alpha", run, entry, workspace)
    _, directory = _install(publication)
    previous = _universe(layout)
    assert previous["universe"][0]["completeness"]["forecast"]
    source = snapshot["workspace"]["runs"]["alpha"]["evidence"]["downloads"][0]["href"]
    new_link = source.replace("a" * 64, "b" * 64)
    path = layout.runs / new_link.removeprefix("../runs/")
    path.parent.mkdir()
    models = [
        {
            "id": "replacement",
            "issuerKey": issuer,
            "runId": None,
            "runFolder": "alpha",
            "sources": [],
            "files": [{"name": path.name, "href": new_link}],
            "download": "",
        }
    ]
    _update(directory, models_json=json.dumps(models))
    with (
        patch.object(live, "extract_run_intrinsic", side_effect=AssertionError("forecast AST")),
        patch.object(store, "get_run_payload", side_effect=AssertionError("forecast payload")),
    ):
        missing = _universe(layout)["universe"][0]
        assert missing["completeness"]["forecast"] is True
        assert len(missing["cp1"]["series"]["revenue"]) == 2
        path.write_bytes(b"{")
        path.with_name("delivery.json").write_text(
            json.dumps({"files": {path.name: sha256(b"{").hexdigest()}})
        )
        with pytest.raises(json.JSONDecodeError):
            _universe(layout)
        _update(directory, models_json="[]")
        assert _universe(layout)["universe"][0]["completeness"]["forecast"] is False


@pytest.mark.parametrize(
    ("principal", "options"),
    [(LOCAL, {"preview": True}), (PREVIEW, {}), (LOCAL, {"read_only": True})],
)
def test_disabled_cache_in_read_only_directory(publication, principal, options):
    layout, directory = _install(publication)
    previous = directory.stat().st_mode & 0o777
    directory.chmod(0o555)
    try:
        with (
            patch.object(store, "get_cached", side_effect=AssertionError("cache read")),
            patch.object(store, "put_cached", side_effect=AssertionError("cache write")),
        ):
            result = _universe(layout, principal, **options)
        assert len(result["universe"]) == 2
        assert _cache_folders(directory) == []
    finally:
        directory.chmod(previous)


def test_snapshot_key_tracks_sqlite_identity_and_admission(publication, monkeypatch):
    layout, directory = _install(publication)
    _poison_legacy(monkeypatch)
    for folder in ("alpha", "hidden", "corrupt", "unlisted"):
        ref = reference_portfolio.run_store(layout, folder)
        ref.root.mkdir(parents=True)
        (ref.root / "custom.json").write_text("{}")
    deps = live.LiveDeps(layout, clock=lambda: NOW)
    with (
        closing(live.SignalProjectionReader()) as reader,
        patch.object(store, "get_run_payload", side_effect=AssertionError("key loaded payload")),
    ):
        first = live.build_snapshot_key(deps, LOCAL, reader)
        assert live.build_snapshot_key(deps, LOCAL, reader) == first
        assert live._run_portfolio_revisions(layout, False) == (
            ("alpha", sha256(b"{}").hexdigest()),
        )
        assert first.run_portfolio_revisions == live._run_portfolio_revisions(layout, False)
        state = _update(directory)
        second = live.build_snapshot_key(deps, LOCAL, reader)
        assert second.library_revision != first.library_revision
        changed = _update(directory, method_specs_digest="new-method")
        assert changed.digest != state.digest
        third = live.build_snapshot_key(deps, LOCAL, reader)
        assert third.library_revision != second.library_revision

        runs.save(
            layout,
            runs.Record(
                "hidden", "credit_snapshot", "hidden", "finished", NOW.isoformat(), account_id=42
            ),
        )
        assert live.run_owner_lookup(layout)("hidden") == 42
        fourth = live.build_snapshot_key(deps, LOCAL, reader)
        assert fourth.library_revision != third.library_revision
        assert [folder for folder, _ in fourth.run_portfolio_revisions] == ["alpha", "hidden"]
        assert live.build_snapshot_key(deps, LOCAL, reader) == fourth
        with pytest.raises(live.SnapshotExpired):
            live.build_live_universe(deps, LOCAL, reader, snapshot_key=third)

        (layout.state / "linked.json").symlink_to(layout.state / "hidden.json")
        assert live._run_portfolio_revisions(layout, False) == ()
        blocked = live.build_live_universe(deps, LOCAL, reader)
        assert blocked["universe"] == []
        assert blocked["publicationLoaded"] is False
        assert coverage.coverage_for_layout(layout)["issuers"] == []


def test_symlink_in_state_preserves_saved_screen_baseline(publication, tmp_path):
    layout, _ = _install(publication)
    accounts = tmp_path / "accounts"
    owner, _ = _make_accounts(accounts)
    saved = screen_store.Store(accounts)
    screen = saved.create(
        owner.id,
        admin=False,
        schema=2,
        now=NOW,
        record=_v2_screen(
            {"kind": "all"}, notify={"membership": True, "levels": [], "news": False}
        ),
    )
    service, reader = live.make_coverage_service(live.LiveDeps(layout, clock=lambda: NOW))
    with closing(reader):
        evaluator = screens.Evaluator(
            saved,
            probe=lambda: admission.admitted_filter(layout).digest,
            build=lambda: (None, None),
            clock=lambda: NOW,
            v2_service=service,
            account_lookup={owner.id: owner}.get,
            local_user_id=owner.id,
        )
        assert evaluator.tick() == 0
        baseline = saved.to_evaluate()[0]["baseline"]
        assert baseline["members"] == ["a"]

        (layout.state / "linked.json").symlink_to(layout.state / "hidden.json")
        assert admission.admitted_filter(layout).state_blocked
        alerts = evaluator.tick()
        assert saved.notifications(owner.id) == []
        assert alerts == 0
        assert saved.to_evaluate()[0]["baseline"] == baseline
        assert (
            screens_v2_eval._outage(screen, {"run.state"}, _universe(layout), None)
            == "publication unavailable"
        )


def test_legacy_publication_returns_unloaded_when_state_blocked(publication, tmp_path):
    layout, _, _, _ = publication
    assert live._publication(layout)["publicationLoaded"] is True

    accounts = tmp_path / "accounts"
    owner, _ = _make_accounts(accounts)
    saved = screen_store.Store(accounts)
    screen = saved.create(
        owner.id,
        admin=False,
        schema=2,
        now=NOW,
        record=_v2_screen(
            {"kind": "all"}, notify={"membership": True, "levels": [], "news": False}
        ),
    )
    service, reader = live.make_coverage_service(live.LiveDeps(layout, clock=lambda: NOW))
    with closing(reader):
        evaluator = screens.Evaluator(
            saved,
            probe=lambda: admission.admitted_filter(layout).digest,
            build=lambda: (None, None),
            clock=lambda: NOW,
            v2_service=service,
            account_lookup={owner.id: owner}.get,
            local_user_id=owner.id,
        )
        assert evaluator.tick() == 0
        baseline = saved.to_evaluate()[0]["baseline"]
        assert baseline["members"] == ["a"]

        # Replace state with a plain file so _library_file symlink checks alone do not catch it.
        displaced = layout.engine / "moved-state"
        layout.state.rename(displaced)
        layout.state.write_text("not a directory", encoding="utf-8")
        assert admission.admitted_filter(layout).state_blocked

        blocked_pub = live._publication(layout)
        assert blocked_pub["publicationLoaded"] is False
        assert blocked_pub["catalogue"]["real"] == []
        assert blocked_pub["workspace"]["runs"] == {}

        assert evaluator.tick() == 0
        assert saved.notifications(owner.id) == []
        assert saved.to_evaluate()[0]["baseline"] == baseline
        assert (
            screens_v2_eval._outage(screen, {"run.state"}, _universe(layout), None)
            == "publication unavailable"
        )


@pytest.mark.parametrize("use_v2_service", [True, False])
@pytest.mark.parametrize("sqlite_mode", [False, True])
def test_v1_saved_screen_preserves_baseline_with_production_sources_when_state_blocked(
    publication, tmp_path, monkeypatch, sqlite_mode, use_v2_service
):
    layout, snapshot, data_js, writes = publication
    if sqlite_mode:
        full_writes = [replace(w, payload={**w.payload, "inputs": {}, "chips": {}}) for w in writes]
        _install((layout, snapshot, data_js, full_writes))
        _poison_legacy(monkeypatch)
    accounts = tmp_path / "accounts"
    owner, _ = _make_accounts(accounts)
    saved = screen_store.Store(accounts)
    saved.create(
        owner.id,
        admin=False,
        now=NOW,
        record={
            "name": "All v1",
            "view": "grid",
            "columns": ["cp-1/coverage-data/net-leverage"],
            "sort": None,
            "shared": False,
            "filters": {
                "rating": None,
                "sector": [],
                "tenor": [],
                "ranges": {},
                "trend": None,
                "pathway": [],
                "state": [],
                "news7d": False,
            },
            "notify": {"membership": True, "levels": [], "news": False},
        },
    )
    captured: list[screens.Sources] = []

    @contextmanager
    def capture_sources(_store, sources, **_options):
        captured.append(sources)
        yield

    monkeypatch.setattr(screens, "notifications", capture_sources)
    desk = _desk(tmp_path / "desk", read=True)
    service, reader = live.make_coverage_service(
        live.LiveDeps(layout, market_desk=desk, clock=lambda: NOW)
    )
    with (
        closing(desk),
        closing(reader),
        react_frontend._screen_notifications(
            saved,
            layout,
            desk,
            None,
            v2_service=service if use_v2_service else None,
            account_lookup={owner.id: owner}.get,
            local_user_id=owner.id,
        ),
    ):
        (sources,) = captured
        evaluator = screens.Evaluator(
            saved,
            probe=lambda: screens.probe(sources),
            build=lambda: screens.inputs(sources),
            clock=lambda: NOW,
            v2_service=service if use_v2_service else None,
            account_lookup={owner.id: owner}.get if use_v2_service else None,
            local_user_id=owner.id if use_v2_service else None,
        )
        assert evaluator.tick() == 0
        baseline = saved.to_evaluate()[0]["baseline"]
        assert baseline["members"] == ["a", "b"]

        (layout.state / "linked.json").symlink_to(layout.state / "hidden.json")
        assert admission.admitted_filter(layout).state_blocked
        assert sources.scope() is None
        alerts = evaluator.tick()
        assert alerts == 0
        assert saved.notifications(owner.id) == []
        assert saved.to_evaluate()[0]["baseline"]["members"] == ["a", "b"]


@pytest.mark.parametrize("sqlite_mode", [False, True])
def test_single_scan_admission_prevents_torn_publication_and_scope(
    publication, tmp_path, monkeypatch, sqlite_mode
):
    layout, snapshot, _, writes = publication
    if not sqlite_mode:
        with patch.object(
            admission,
            "admitted_filter",
            side_effect=[admission._EMPTY_ADMISSION, admission._BLOCKED_ADMISSION],
        ) as flt_mock:
            pub = live._admitted_publication(layout, snapshot)
        assert flt_mock.call_count == 1
        assert pub["publicationLoaded"] is True
        assert set(pub["workspace"]["runs"]) == set(snapshot["workspace"]["runs"])

        with patch.object(
            admission,
            "admitted_filter",
            side_effect=[admission._EMPTY_ADMISSION, admission._BLOCKED_ADMISSION],
        ) as flt_mock:
            pub = live._publication(layout)
        assert flt_mock.call_count == 1
        assert pub["publicationLoaded"] is True
        assert set(pub["workspace"]["runs"]) == set(snapshot["workspace"]["runs"])
    else:
        full_writes = [replace(w, payload={**w.payload, "inputs": {}, "chips": {}}) for w in writes]
        _install((layout, snapshot, publication[2], full_writes))
        _poison_legacy(monkeypatch)

    accounts = tmp_path / "accounts"
    owner, _ = _make_accounts(accounts)
    saved = screen_store.Store(accounts)
    captured: list[screens.Sources] = []

    @contextmanager
    def capture_sources(_store, sources, **_options):
        captured.append(sources)
        yield

    monkeypatch.setattr(screens, "notifications", capture_sources)
    desk = _desk(tmp_path / "desk", read=True)
    with (
        closing(desk),
        react_frontend._screen_notifications(
            saved,
            layout,
            desk,
            None,
            account_lookup={owner.id: owner}.get,
            local_user_id=owner.id,
        ),
    ):
        (sources,) = captured
        with patch.object(
            admission,
            "admitted_filter",
            side_effect=[admission._EMPTY_ADMISSION, admission._BLOCKED_ADMISSION],
        ) as flt_mock:
            scoped = sources.scope()
        assert flt_mock.call_count == 1
        assert scoped is not None
        assert set(scoped["workspace"]["runs"]) == set(snapshot["workspace"]["runs"])

        with patch.object(
            admission,
            "admitted_filter",
            side_effect=[admission._BLOCKED_ADMISSION, admission._EMPTY_ADMISSION],
        ) as flt_mock:
            assert sources.scope() is None
        assert flt_mock.call_count == 1


def test_legacy_service_expires_snapshot_on_admission_race_instead_of_poisoning_ring(
    publication,
):
    layout, _, _, _ = publication
    service, reader = live.make_coverage_service(live.LiveDeps(layout, clock=lambda: NOW))
    with closing(reader):
        with (
            patch.object(
                admission,
                "admitted_filter",
                side_effect=[admission._EMPTY_ADMISSION, admission._BLOCKED_ADMISSION],
            ) as flt_mock,
            pytest.raises(live.SnapshotExpired),
        ):
            service.meta(LOCAL)
        assert flt_mock.call_count == 2
        assert service.ring.latest_revision() == ""

        meta = service.meta(LOCAL)
        query = service.query(LOCAL, {"columns": ["issuer.name"]})
        assert service.ring.get(meta["snapshotRevision"]).payload["publicationLoaded"] is True
        assert meta["data"]["totalCount"] == 2
        assert [row["key"] for row in query["data"]["rows"]] == ["a", "b"]
