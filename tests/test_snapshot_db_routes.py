"""Seed SQLite independently of the publisher and compare against the legacy routes."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import quote, urlsplit

import credit_snapshot_case as cs
import pytest
from account_fixtures import account as account_value
from library_fixtures import make_run, method

from deploy_workflow import http_base, update_library
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from react_frontend import (
    _connected_reply,
    _library_issuers,
    _market_request,
    admission,
    market,
    sources,
)

CASE = replace(cs.CASES["full"], model_history=True)
CURRENT = CASE.run_id
PRIOR = "older-case"
HISTORY = "Rétained report"
HIDDEN = "pending-case"
DIGEST = "b" * 64
DATE = CASE.as_of
PRIOR_DATE = "2025-12-31"
PATHWAY = CASE.pathway
NAME = CASE.issuer_name
HISTORY_ANSWER = {"modules": ["CP-1"], "earlierFormat": True, "earlierMethods": True}


def _key(folder: str) -> str:
    return f"{folder}-key"


def _run(
    workspace: dict[str, Any], folder: str, issuer: str, name: str, date: str
) -> dict[str, Any]:
    key, oid = _key(folder), f"{folder}/CP-1.md"
    sha = hashlib.sha256(oid.encode()).hexdigest()
    run = {
        "folder": folder,
        "issuerKey": issuer,
        "issuer": name,
        "issuerTerms": [name, issuer],
        "pathway": PATHWAY,
        "asOf": date,
        "period": f"As of {date}",
        "publicationVerified": False,
        "modules": {"CP-1": {"default": oid, "outputs": [oid]}},
    }
    workspace["runs"][key] = run
    workspace["outputs"][oid] = {"id": oid, "run": key, "module": "CP-1", "sha256": sha}
    workspace["handoffs"][sha] = [
        {"heading": "Findings", "level": 2, "blocks": []},
        {"heading": "Summary" if folder == HISTORY else "Bottom line", "level": 3, "blocks": []},
    ]
    workspace["inputs"][f"{folder}/context"] = {"run": key, "source": "context"}
    return run


def _snapshot() -> dict[str, Any]:
    workspace: dict[str, Any] = {
        "runs": {},
        "outputs": {},
        "handoffs": {},
        "inputs": {},
        "pins": {"test": "pinned"},
        "visuals": [{"id": "risk-table"}],
        "issues": ["Workspace notice", "Workspace notice"],
        "models": [
            {"id": "current", "runId": CURRENT},
            {"id": "prior", "runFolder": PRIOR},
            {"id": "source", "sources": [{"run": _key(CURRENT)}]},
            {"id": "hidden-id", "runId": HIDDEN, "runFolder": CURRENT},
            {"id": "hidden-folder", "runId": CURRENT, "runFolder": HIDDEN},
            {"id": "unrelated", "runId": "a-first"},
            {"id": "history-only", "runId": HISTORY},
        ],
    }
    # Native order with a date tie and two different issuer keys carrying the same name.
    real = []
    for folder, issuer, name, date in [
        ("a-first", "alpha", "Alpha", "2025-01-01"),
        ("a-second", "alpha", "Alpha", "2025-01-01"),
        ("b-first", "beta", "Beta", "2025-01-01"),
        ("c-first", "gamma", "Gamma", "2025-01-01"),
        (CURRENT, "northbridge", NAME, DATE),
        (PRIOR, "northbridge", NAME, PRIOR_DATE),
        (HISTORY, "northbridge", NAME, "2025-09-30"),
        ("n-clone", "north", NAME, "2025-06-30"),
        (HIDDEN, "northbridge", NAME, "2025-06-30"),
        ("n-own", "north", "Twin Corp", "2025-01-01"),
    ]:
        _run(workspace, folder, issuer, name, date)
        real.append({"id": folder, "date": date, "name": name, "ticker": issuer, "files": ["CP-1"]})
    return {
        "catalogue": {
            "real": real,
            "built_at": "01 Dec 2026, 12:00:00 UTC",
            "illustrative": [],
            "sources": {"source": {"quote": "Filed to the public record."}},
            "issues": ["Catalogue notice"],
            "live": False,
            "policy_locked": False,
        },
        "workspace": workspace,
        "chips": {f"{oid}:1": [{"text": oid}] for oid in workspace["outputs"]},
        "activity": {"excluded": [["missing", "no delivery"]], "issues": ["Workspace notice"]},
    }


def _add_history(workspace: dict[str, Any]) -> None:
    workspace["runs"][_key(HISTORY)]["methodChanges"] = ["CP-1 updated"]
    workspace["outputs"][f"{HISTORY}/CP-1.md"]["state"] = {
        "declared": "Restricted",
        "established": True,
    }
    workspace["outputs"][f"{PRIOR}/CP-1.md"]["parseError"] = "Bad table"
    workspace["runs"][_key(CURRENT)]["changes"] = {
        "pack": {
            "prior": {"run": PRIOR, "pathway": PATHWAY, "as_of": PRIOR_DATE},
            "current": {"pathway": PATHWAY, "as_of": DATE},
        },
    }


def _write(
    snapshot: dict[str, Any], catalogue: dict[str, Any], *, missing_history: bool
) -> library_store.RunWrite:
    folder = catalogue["id"]
    key, workspace = _key(folder), snapshot["workspace"]
    record = workspace["runs"][key]
    summary = {
        field: record[field]
        for field in (
            "folder",
            "issuerKey",
            "issuerTerms",
            "pathway",
            "asOf",
            "period",
            "publicationVerified",
        )
    }
    if not (missing_history and folder == HISTORY):
        summary["history"] = (
            HISTORY_ANSWER
            if folder == HISTORY
            else {
                "modules": ["CP-1"],
                "earlierFormat": False,
                "earlierMethods": False,
            }
        )
    row = library_store.RunRow(
        folder=folder,
        run_key=key,
        issuer_key=record["issuerKey"],
        issuer_name=catalogue["name"],
        as_of=catalogue["date"],
        pathway=PATHWAY,
        publication_verified=0,
        latest=0,
        delivery_sha256="1" * 64,
        workflow_sha256="2" * 64,
        completion_sha256="3" * 64,
        run_fingerprint_sha256="4" * 64,
        catalogue_json=json.dumps(catalogue),
        run_summary_json=json.dumps(summary),
        updated_at="2026-12-01T12:00:00Z",
        not_assessable_json='["CP-1"]' if folder == PRIOR else "[]",
        delivered_with_gaps_json='["CP-1"]' if folder == HISTORY else "[]",
    )
    oid = f"{folder}/CP-1.md"
    output = workspace["outputs"][oid]
    sha = output["sha256"]
    return library_store.RunWrite(
        row,
        {
            "run": record,
            "outputs": {oid: output},
            "handoffs": {sha: workspace["handoffs"][sha]},
            "inputs": {f"{folder}/context": workspace["inputs"][f"{folder}/context"]},
            "chips": {f"{oid}:1": snapshot["chips"][f"{oid}:1"]},
            "catalogue": catalogue,
        },
    )


@dataclass
class Publication:
    layout: Layout
    snapshot: dict[str, Any]
    source: bytes
    artifact: bytes

    @property
    def library(self) -> Path:
        return self.layout.engine / "library"

    def source_path(self, folder: str) -> str:
        sha = hashlib.sha256(self.source).hexdigest()
        return f"/connected/sources/{quote(folder, safe='')}/{sha}/{cs.RV_NAME}"

    def publish_db(self, *, missing_history: bool = False, nested_built_at: bool = True) -> None:
        catalogue = self.snapshot["catalogue"]
        workspace = self.snapshot["workspace"]
        activity = self.snapshot["activity"]
        catalogue_meta = {
            k: v for k, v in catalogue.items() if k not in {"real", "sources", "built_at"}
        }
        if nested_built_at:
            catalogue_meta["built_at"] = catalogue["built_at"]
        meta = {
            "catalogue": catalogue_meta,
            "catalogue_sources": catalogue["sources"],
            "workspace_issues": workspace["issues"],
            **{k: workspace[k] for k in ("models", "pins", "visuals")},
            **activity,
        }
        writes = [
            _write(self.snapshot, entry, missing_history=missing_history)
            for entry in catalogue["real"]
        ]
        with closing(library_store.open_db(self.library, create=True)) as db:
            library_store.rebuild_atomic(
                db,
                runs=writes,
                meta_updates={
                    "catalogue_built_at": catalogue["built_at"],
                    **{f"{k}_json": json.dumps(v) for k, v in meta.items()},
                },
            )


@pytest.fixture
def published(tmp_path: Path) -> Publication:
    layout = Layout(tmp_path)
    build = cs.build_case(layout.engine, CASE)
    name, source = CASE.sources[0]
    raw = source.read_bytes()
    delivered = next(iter((build.folder / "deliveries").iterdir()))
    artifact = (delivered / "calculation.json").read_bytes()
    target = build.folder / "deliveries" / DIGEST
    target.mkdir(exist_ok=True)
    (target / "calculation.json").write_bytes(artifact)
    snapshot = _snapshot()
    workspace = snapshot["workspace"]
    _add_history(workspace)
    workspace["runs"][_key(CURRENT)]["evidence"] = {
        "sources": [{"name": name, "sha256": hashlib.sha256(raw).hexdigest()}],
        "downloads": [{"href": f"../runs/{CURRENT}/deliveries/{DIGEST}/calculation.json"}],
    }
    pending = runs.Record(
        id=HIDDEN, pathway=PATHWAY, folder=HIDDEN, status="running", claimed_at=""
    )
    layout.state.mkdir()
    runs.save(layout, pending)
    pub = Publication(layout, snapshot, raw, artifact)
    pub.library.mkdir()
    (pub.library / "data.js").write_text(f"window.CREDIT_OS_DATA={json.dumps(snapshot)};")
    assets = tmp_path / "snapshot-assets"
    assets.mkdir()
    (assets / "snapshot.js").write_text("void 0;\n", encoding="utf-8")
    (assets / "snapshot.css").write_text("body{}\n", encoding="utf-8")
    return pub


def _get(layout: Layout, path: str) -> tuple[int, Any, dict[str, str]]:
    assets = layout.root / "snapshot-assets"
    try:
        reply = _connected_reply(
            layout,
            urlsplit(path),
            {},
            {},
            snapshot_assets_dir=assets if assets.is_dir() else None,
        )
    except http_base.Reply as refusal:
        reply = refusal
    assert reply is not None
    body = (
        json.loads(reply.body)
        if reply.headers.get("Content-Type") == http_base.JSON
        else reply.body
    )
    return reply.status, body, reply.headers


def _paths(pub: Publication, folder: str) -> list[str]:
    return [
        f"/connected/snapshot?run={folder}",
        pub.source_path(folder),
        f"/connected/artifacts/{folder}",
        f"/connected/artifacts/{folder}/{DIGEST}/calculation.json",
        f"/connected/deliverables/{folder}/credit-snapshot.html",
        f"/connected/portfolio/{folder}",
        f"/connected/report/{folder}",
    ]


def _forbid_legacy(*args: object, **kwargs: object) -> None:
    raise AssertionError("SQLite route opened the legacy data.js publication")


def _assert_snapshot_html(body: bytes, issuer: str) -> None:
    assert body.startswith(b"<!doctype html>")
    match = re.search(
        rb'<script id="credit-snapshot-data" type="application/json">(.*?)</script>',
        body,
        re.DOTALL,
    )
    assert match is not None
    snapshot_payload = json.loads(match.group(1))
    assert snapshot_payload["schema"] == "credit-snapshot-html/1"
    assert snapshot_payload["meta"]["issuer"] == issuer


def _normalise_snapshot_nonce(
    response: tuple[int, Any, dict[str, str]],
) -> tuple[tuple[int, bytes, dict[str, str]], str]:
    status, body, headers = response
    assert isinstance(body, bytes)
    csp = headers["Content-Security-Policy"]
    match = re.search(r"script-src 'nonce-([A-Za-z0-9_-]{32})'", csp)
    assert match is not None
    nonce = match.group(1)
    assert f"style-src 'nonce-{nonce}'" in csp
    assert f'<style nonce="{nonce}">'.encode() in body
    assert f'<script nonce="{nonce}">'.encode() in body
    return (
        (
            status,
            body.replace(nonce.encode("ascii"), b"<NONCE>"),
            {key: value.replace(nonce, "<NONCE>") for key, value in headers.items()},
        ),
        nonce,
    )


def _assert_route_matches(
    path: str, fresh: tuple[int, Any, dict[str, str]], old: tuple[int, Any, dict[str, str]]
) -> None:
    if path.endswith("/credit-snapshot.html"):
        norm_fresh, fresh_nonce = _normalise_snapshot_nonce(fresh)
        norm_old, old_nonce = _normalise_snapshot_nonce(old)
        assert fresh_nonce != old_nonce, path
        assert norm_fresh == norm_old, path
    else:
        assert fresh == old, path


def test_routes_match_legacy_with_bounded_payload_reads(
    published: Publication, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = published.layout
    paths = [*_paths(published, CURRENT), "/connected/portfolio/absent", "/connected/reports"]
    legacy = [_get(layout, path) for path in paths]
    legacy_unscoped = _get(layout, "/connected/snapshot")
    legacy_issuers = _library_issuers(layout)
    assert all(status == 200 for status, _, _ in legacy)
    workspace = legacy[0][1]["workspace"]
    assert set(workspace["runs"]) == {_key(CURRENT), _key(PRIOR), _key(HISTORY)}
    assert set(workspace["inputs"]) == {f"{CURRENT}/context", f"{PRIOR}/context"}
    assert workspace["runs"][_key(HISTORY)]["history"] == HISTORY_ANSWER
    assert [model["id"] for model in workspace["models"]] == ["current", "prior", "source"]
    assert legacy[1][1] == published.source
    assert legacy[3][1] == published.artifact
    _assert_snapshot_html(legacy[4][1], NAME)
    assert legacy[-2][1] == {"basis": None}
    assert set(legacy_unscoped[1]["workspace"]["inputs"]) == {
        f"{run['folder']}/context"
        for run in published.snapshot["workspace"]["runs"].values()
        if run["folder"] != HIDDEN
    }
    listed = legacy[-1][1]["reports"]
    assert [row["id"] for row in listed][:2] == ["a-first", "a-second"]
    assert {row["id"]: row for row in listed}[PRIOR]["not_assessable"] == ["CP-1"]
    assert {row["id"]: row for row in listed}[HISTORY]["delivered_with_gaps"] == ["CP-1"]

    # SQLite adds the selected run's digest to the scoped snapshot.
    workspace["runs"][_key(CURRENT)]["deliveryDigest"] = "1" * 64
    published.publish_db()
    (published.library / "data.js").unlink()
    monkeypatch.setattr(admission, "published", _forbid_legacy)
    payloads: list[str] = []
    read_payload = library_store.get_run_payload
    open_db = library_store.open_db
    read_pins = sources._pins
    workflows: list[str] = []

    def counted(db: sqlite3.Connection, folder: str) -> dict[str, Any] | None:
        payloads.append(folder)
        return read_payload(db, folder)

    def read_only(folder: Path, **options: Any) -> sqlite3.Connection:
        assert options.get("read_only") is True
        return open_db(folder, **options)

    def counted_pins(root: Path, folder: str) -> dict[str, Any]:
        workflows.append(folder)
        return read_pins(root, folder)

    monkeypatch.setattr(library_store, "get_run_payload", counted)
    monkeypatch.setattr(library_store, "open_db", read_only)
    monkeypatch.setattr(sources, "_pins", counted_pins)
    assert _get(layout, paths[0]) == legacy[0]
    assert workflows == [CURRENT, PRIOR]
    expected = [[CURRENT, PRIOR], *([[CURRENT]] * 5), [], [], []]
    for path, old, reads in zip(paths, legacy, expected, strict=True):
        payloads.clear()
        _assert_route_matches(path, _get(layout, path), old)
        assert payloads == reads, path
    assert _library_issuers(layout) == legacy_issuers
    assert payloads == []
    assert _get(layout, "/connected/snapshot") == legacy_unscoped
    assert len(payloads) == 9 and HIDDEN not in payloads


@pytest.mark.parametrize("state", ["unfinished", "corrupt", "linked"])
def test_state_admission_refuses_scoped_routes(
    published: Publication, monkeypatch: pytest.MonkeyPatch, state: str
) -> None:
    layout = published.layout
    folder = HIDDEN
    if state == "corrupt":
        folder = PRIOR
        (layout.state / f"{folder.upper()}.json").write_text("{")
    elif state == "linked":
        displaced = layout.engine / "held-state"
        layout.state.rename(displaced)
        layout.state.symlink_to(displaced, target_is_directory=True)
        folder = CURRENT
    portfolio_path = f"/connected/portfolio/{folder}"
    expected = (200, {"basis": None}, {"Cache-Control": "no-store"})
    assert _get(layout, portfolio_path) == expected
    published.publish_db()
    monkeypatch.setattr(admission, "published", _forbid_legacy)
    with monkeypatch.context() as patch:
        patch.setattr(library_store, "get_run_payload", _forbid_legacy)
        assert _get(layout, portfolio_path) == expected
    for path in _paths(published, folder):
        if path != portfolio_path:
            assert _get(layout, path)[0] == 404, path
    listed = _get(layout, "/connected/reports")[1]["reports"]
    assert folder not in {row["id"] for row in listed}
    if state == "linked":
        assert listed == []
        assert _library_issuers(layout) == []
        assert _get(layout, "/connected/snapshot")[1]["workspace"]["runs"] == {}
    else:
        assert (
            _key(folder)
            not in _get(layout, f"/connected/snapshot?run={CURRENT}")[1]["workspace"]["runs"]
        )


def test_history_without_precomputed_summary_keeps_legacy_fields(
    published: Publication, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = f"/connected/snapshot?run={CURRENT}"
    expected = _get(published.layout, path)
    expected[1]["workspace"]["runs"][_key(CURRENT)]["deliveryDigest"] = "1" * 64
    published.publish_db(missing_history=True, nested_built_at=False)
    monkeypatch.setattr(admission, "published", _forbid_legacy)
    assert _get(published.layout, path) == expected


def test_prior_identity_must_match_before_its_payload_is_read(
    published: Publication, monkeypatch: pytest.MonkeyPatch
) -> None:
    current = published.snapshot["workspace"]["runs"][_key(CURRENT)]
    current["changes"]["pack"]["prior"]["as_of"] = "2025-12-30"
    published.publish_db()
    read = library_store.get_run_payload

    def selected(db: sqlite3.Connection, folder: str) -> dict[str, Any] | None:
        assert folder == CURRENT
        return read(db, folder)

    monkeypatch.setattr(library_store, "get_run_payload", selected)
    status, body, _ = _get(published.layout, f"/connected/snapshot?run={CURRENT}")
    assert status == 200
    workspace = body["workspace"]
    assert "history" in workspace["runs"][_key(PRIOR)]
    assert set(workspace["outputs"]) == {f"{CURRENT}/CP-1.md"}


def test_snapshot_pins_rows_and_metadata_during_republication(
    published: Publication, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = f"/connected/snapshot?run={CURRENT}"
    published.publish_db()
    first = _get(published.layout, path)
    read = library_store.get_run_payload
    models = [{"id": "new-model", "runFolder": CURRENT}]
    with closing(library_store.open_db(published.library)) as writer:

        def read_and_publish(db: sqlite3.Connection, folder: str) -> dict[str, Any] | None:
            payload = read(db, folder)
            if folder == CURRENT:
                library_store.upsert_runs_atomic(
                    writer,
                    upserts=[],
                    remove_folders=[PRIOR],
                    meta_updates={"models_json": json.dumps(models)},
                )
            return payload

        with monkeypatch.context() as patch:
            patch.setattr(library_store, "get_run_payload", read_and_publish)
            assert _get(published.layout, path) == first
    status, body, _ = _get(published.layout, path)
    assert status == 200
    assert _key(PRIOR) not in body["workspace"]["runs"]
    assert body["workspace"]["models"] == models


def test_present_invalid_db_never_falls_back_to_legacy(
    published: Publication, monkeypatch: pytest.MonkeyPatch
) -> None:
    library_store.db_path(published.library).write_bytes(b"not a SQLite database")
    monkeypatch.setattr(admission, "published", _forbid_legacy)
    with pytest.raises(library_store.LibraryStoreError):
        _get(published.layout, f"/connected/snapshot?run={CURRENT}")


@pytest.mark.parametrize(
    ("path", "status", "message"),
    [
        ("/connected/snapshot?run=..", 404, "unknown report"),
        ("/connected/snapshot?run=%", 400, "invalid report query"),
        ("/connected/sources/invalid", 404, "source unavailable"),
        (f"/connected/sources/%2e%2e/{DIGEST}/filing.txt", 404, "source unavailable"),
        ("/connected/artifacts/absent", 404, "unknown report"),
        ("/connected/deliverables/%2e%2e/credit-snapshot.html", 404, "unknown report"),
        ("/connected/report/absent", 404, "unknown report"),
    ],
)
def test_malformed_and_missing_routes_keep_legacy_errors(
    published: Publication, path: str, status: int, message: str
) -> None:
    expected = (status, {"error": message}, {})
    assert _get(published.layout, path) == expected
    published.publish_db()
    assert _get(published.layout, path) == expected


def test_db_scoped_returns_none_for_hidden_or_blocked_filter(published: Publication) -> None:
    published.publish_db()
    with closing(library_store.open_db(published.library, read_only=True)) as db:
        assert sources.db_scoped(db, admission._BLOCKED_ADMISSION, CURRENT) is None
        flt_unfinished = admission.AdmissionFilter(frozenset({CURRENT}), frozenset(), "hidden")
        assert sources.db_scoped(db, flt_unfinished, CURRENT) is None
        flt_unreadable = admission.AdmissionFilter(
            frozenset(), frozenset({CURRENT.casefold()}), "unreadable"
        )
        assert sources.db_scoped(db, flt_unreadable, CURRENT) is None


@pytest.mark.parametrize(
    ("stored_digest", "expected_digest"),
    [("1" * 64, "1" * 64), ("A" * 64, None), ("1" * 63, None), (b"1" * 64, None), ("", None)],
)
def test_db_scoped_projects_only_the_selected_run_delivery_digest(
    published: Publication, stored_digest: str | bytes, expected_digest: str | None
) -> None:
    published.publish_db()
    with closing(library_store.open_db(published.library)) as db:
        db.execute("UPDATE runs SET delivery_sha256 = ? WHERE folder = ?", (stored_digest, CURRENT))
        db.commit()
        flt = admission.AdmissionFilter(frozenset(), frozenset(), "open")
        scoped = sources.db_scoped(db, flt, CURRENT)
    assert scoped is not None
    records = scoped["workspace"]["runs"]
    assert records[_key(CURRENT)]["deliveryDigest"] == expected_digest
    assert "deliveryDigest" not in records[_key(HISTORY)]
    assert "deliveryDigest" not in records[_key(PRIOR)]


def test_db_scoped_catalogues_the_comparison_prior_outside_the_issuer_rows(
    published: Publication,
) -> None:
    """The legacy scope keeps the comparison prior in the catalogue wherever its row is filed."""
    published.publish_db()
    with closing(library_store.open_db(published.library)) as db:
        db.execute("UPDATE runs SET issuer_key = 'filed-elsewhere' WHERE folder = ?", (PRIOR,))
        db.commit()
    with closing(library_store.open_db(published.library, read_only=True)) as db:
        flt = admission.AdmissionFilter(frozenset(), frozenset(), "open")
        scoped = sources.db_scoped(db, flt, CURRENT)
    assert scoped is not None
    assert PRIOR in {run["folder"] for run in scoped["workspace"]["runs"].values()}
    ids = [entry["id"] for entry in scoped["catalogue"]["real"]]
    assert PRIOR in ids
    assert len(ids) == len(set(ids))


def test_market_request_uses_lightweight_db_issuer_scope(
    published: Publication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2026, 12, 1, tzinfo=UTC)
    desk = market.Desk(tmp_path / "desk", lambda: now)
    admin = account_value(1, "Admin", "a@b.c", "admin", created_at=now)
    handler = SimpleNamespace(_layout=published.layout, account=admin, command="GET", headers={})
    routes = SimpleNamespace(market_desk=desk, signal=None, accounts=None)
    with closing(desk):
        with pytest.raises(http_base.Reply) as legacy_reply:
            _market_request(handler, urlsplit(market.ADMIN_PATH), routes)  # type: ignore[arg-type]
        assert legacy_reply.value.status == 200
        published.publish_db()
        (published.library / "data.js").unlink()
        monkeypatch.setattr(admission, "published", _forbid_legacy)
        monkeypatch.setattr(library_store, "get_run_payload", _forbid_legacy)
        with pytest.raises(http_base.Reply) as sqlite_reply:
            _market_request(handler, urlsplit(market.ADMIN_PATH), routes)  # type: ignore[arg-type]
        assert sqlite_reply.value.status == 200
        assert sqlite_reply.value.body == legacy_reply.value.body
        expected_keys = {"northbridge", "north", "alpha", "beta", "gamma"}
        assert {row["issuer"] for row in sqlite_reply.value.body["unmatched"]} == expected_keys


def test_publisher_to_route_preserves_revisions_identically_to_legacy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("deploy_workflow.library_index.current_method", lambda: method())

    def seed_workspace(root: Path) -> Layout:
        layout = Layout(root)
        make_run(layout.engine, "prior-run", as_of="2024-12-31")
        current = make_run(layout.engine, "current-run", as_of="2025-03-31")
        (current / "research").mkdir()
        (current / "research" / "attachments.json").write_text(
            json.dumps({"supersedes": "nbg-2024-12-31-credit_snapshot"}), encoding="utf-8"
        )
        return layout

    legacy_layout = seed_workspace(tmp_path / "legacy")
    update_library.update_library(legacy_layout.engine, write_legacy_data_js=True)
    library_store.db_path(legacy_layout.engine / "library").unlink()
    legacy_scoped = _get(legacy_layout, "/connected/snapshot?run=current-run")
    legacy_unscoped = _get(legacy_layout, "/connected/snapshot")

    sqlite_layout = seed_workspace(tmp_path / "sqlite")
    update_library.update_library(sqlite_layout.engine)
    assert not (sqlite_layout.engine / "library" / "data.js").exists()
    monkeypatch.setattr(admission, "published", _forbid_legacy)

    sqlite_scoped = _get(sqlite_layout, "/connected/snapshot?run=current-run")
    sqlite_unscoped = _get(sqlite_layout, "/connected/snapshot")
    assert sqlite_scoped[0] == legacy_scoped[0] == 200
    assert sqlite_unscoped[0] == legacy_unscoped[0] == 200

    def current_run(reply_body: dict[str, Any]) -> dict[str, Any]:
        return next(
            run
            for run in reply_body["workspace"]["runs"].values()
            if run["folder"] == "current-run"
        )

    expected_revisions = [
        {"word": "Supersedes", "id": "nbg-2024-12-31-credit_snapshot", "run": "prior-run"}
    ]
    assert current_run(legacy_scoped[1])["revisions"] == expected_revisions
    assert current_run(sqlite_scoped[1])["revisions"] == expected_revisions
    assert current_run(sqlite_unscoped[1])["revisions"] == expected_revisions
    assert current_run(legacy_unscoped[1])["revisions"] == expected_revisions
