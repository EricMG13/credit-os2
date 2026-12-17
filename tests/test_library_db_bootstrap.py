"""Exercise the cutover through the connected server and real publication output."""

from __future__ import annotations

import builtins
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from urllib.parse import quote, urlsplit

import pytest
from library_fixtures import (
    CITED,
    SOURCE_NAME,
    SOURCE_PAGES,
    inventory_text,
    make_run,
    method,
    rewrite_completion,
    with_changes,
)
from test_coverage_http_answer_key import _Client

from deploy_workflow import changes, update_library
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from proof import launcher_command
from react_frontend import Server, _connected_reply, admission, make_server, screens
from react_frontend.coverage_engine.authz import Principal
from react_frontend.signal_companions import CompanionDeps, build_signal_companions

FOLDER = "retained-run"
ISSUER = "Northbridge Synthetic Group"
SOURCE_SHA = hashlib.sha256(SOURCE_PAGES).hexdigest()


@pytest.fixture
def workspace(tmp_path: Path) -> Iterator[tuple[Layout, Path]]:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text(
        """<html><head><meta http-equiv="Content-Security-Policy" content="connect-src 'none'">"""
        "</head><body></body></html>",
        encoding="utf-8",
    )
    assets = web / "snapshot-assets"
    assets.mkdir()
    (assets / "snapshot.js").write_text("void 0;\n", encoding="utf-8")
    (assets / "snapshot.css").write_text("body{}\n", encoding="utf-8")
    with TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as root:
        yield Layout(Path(root).resolve()), web


@contextmanager
def serving(layout: Layout, web: Path, **options: Any) -> Iterator[Server]:
    with make_server(layout.root, web=web, environ={}, **options) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


def retained_run(layout: Layout) -> None:
    run = make_run(layout.engine, FOLDER, cp0_extra=inventory_text(SOURCE_SHA), cp1_extra=CITED)
    pin = f"inputs/{SOURCE_SHA}"
    (run / "inputs").mkdir(exist_ok=True)
    (run / pin).write_bytes(SOURCE_PAGES)
    workflow = run / "workflow.json"
    record = json.loads(workflow.read_bytes())
    record["sources"] = {SOURCE_NAME: {"path": pin, "sha256": SOURCE_SHA}}
    workflow.write_text(json.dumps(record), encoding="utf-8")
    workflow_sha = hashlib.sha256(workflow.read_bytes()).hexdigest()
    rewrite_completion(run, lambda completion: completion.update(workflow_sha256=workflow_sha))
    (run / "source-text").mkdir()
    (run / "source-text" / SOURCE_NAME).write_bytes(SOURCE_PAGES)


def get(client: _Client, route: str) -> dict[str, Any]:
    status, body, _ = client.send("GET", route)
    assert status == 200, (route, body)
    return body


def assert_analyst_routes(client: _Client) -> None:
    cards = get(client, "/connected/library")
    assert [run["id"] for run in cards["catalogue"]["real"]] == [FOLDER]
    evidence = get(client, f"/connected/library/evidence?issuer={quote(ISSUER)}")
    assert [(doc["runFolder"], doc["documentName"]) for doc in evidence["documents"]] == [
        (FOLDER, SOURCE_NAME)
    ]
    assert evidence["totalCount"] == 1
    snapshot = get(client, f"/connected/snapshot?run={FOLDER}")
    assert snapshot["reportFolder"] == FOLDER
    assert [run["folder"] for run in snapshot["workspace"]["runs"].values()] == [FOLDER]
    assert [row["name"] for row in get(client, "/connected/coverage")["issuers"]] == [ISSUER]
    assert get(client, "/connected/coverage/meta")["schemaVersion"] == 2
    status, query, _ = client.send("POST", "/connected/coverage/query", {})
    assert status == 200
    assert query["schemaVersion"] == 2 and ISSUER in str(query)


def forbid_legacy_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    def unexpected(*_args: object, **_kwargs: object) -> None:
        pytest.fail("SQLite publication dispatched through legacy data.js")

    monkeypatch.setattr(admission, "published", unexpected)

    def checked_open(real_open):
        def read(path: Any, *args: Any, **kwargs: Any) -> Any:
            if not isinstance(path, int) and os.path.basename(os.fsdecode(path)) == "data.js":
                unexpected()
            return real_open(path, *args, **kwargs)

        return read

    for module in (os, io, builtins):
        monkeypatch.setattr(module, "open", checked_open(module.open))


def test_live_bootstraps_once_and_dispatches_from_sqlite(
    workspace: tuple[Layout, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, web = workspace
    retained_run(layout)
    library = layout.engine / "library"
    db = library_store.db_path(library)
    assert not db.exists()
    real_publish = update_library.update_library
    calls = []

    def recorded_publish(engine: Path) -> update_library.Library:
        calls.append(engine)
        return real_publish(engine)

    monkeypatch.setattr(update_library, "update_library", recorded_publish)
    real_notifications = screens.notifications
    probed = []

    @contextmanager
    def probe_notifications(store: Any, sources: screens.Sources, **options: Any) -> Iterator[None]:
        def unexpected_scope() -> None:
            pytest.fail("Screens probe requested the full publication")

        probed.append(screens.probe(replace(sources, scope=unexpected_scope)))
        with real_notifications(store, sources, **options):
            yield

    monkeypatch.setattr(screens, "notifications", probe_notifications)
    with serving(
        layout, web, local_user="Cutover Analyst", accounts_dir=web.parent / "accounts"
    ) as server:
        assert db.is_file()
        assert not (library / "data.js").exists()
        forbid_legacy_reads(monkeypatch)
        client = _Client(server)
        assert_analyst_routes(client)
        direct = _connected_reply(layout, urlsplit("/connected/library"), {}, {})
        assert direct is not None and direct.status == 200
        assert [run["id"] for run in direct.body["catalogue"]["real"]] == [FOLDER]
        reports = get(client, "/connected/reports")["reports"]
        assert [report["id"] for report in reports] == [FOLDER]
        assert get(client, f"/connected/report/{FOLDER}") == reports[0]
        source = f"/connected/sources/{FOLDER}/{SOURCE_SHA}/{quote(SOURCE_NAME, safe='')}"
        assert client.raw("GET", source)[:2] == (200, SOURCE_PAGES)
        assert get(client, f"/connected/artifacts/{FOLDER}") == {"files": []}
        assert get(client, f"/connected/portfolio/{FOLDER}") == {"basis": None}
        status, html_body, _ = client.raw(
            "GET", f"/connected/deliverables/{FOLDER}/credit-snapshot.html"
        )
        assert status == 200 and html_body.startswith(b"<!doctype html>")
        match = re.search(
            rb'<script id="credit-snapshot-data" type="application/json">(.*?)</script>',
            html_body,
            re.DOTALL,
        )
        assert match is not None
        snapshot_payload = json.loads(match.group(1))
        assert snapshot_payload["schema"] == "credit-snapshot-html/1"
        assert snapshot_payload["meta"]["issuer"] == ISSUER
        review_status, review_body, review_headers = client.send(
            "GET", f"/connected/deliverables/{FOLDER}/recommendation-review.json"
        )
        assert review_status == 200
        assert review_headers.get("content-type") == "application/json; charset=utf-8"
        assert review_headers.get("cache-control") == "no-store"
        assert review_body == {
            "label": "proposed",
            "ran": False,
            "not_run": ["Liquidity", "Maturity profile"],
            "contradictions": [],
        }
    with serving(layout, web):
        assert calls == [layout.engine]
    assert len(probed) == 1 and probed[0]


def _meta(layout: Layout) -> dict[str, str]:
    with closing(library_store.open_db(layout.engine / "library", read_only=True)) as db:
        return library_store.read_meta(db)


def _record_publishes(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    real_publish = update_library.update_library
    calls: list[Path] = []

    def recorded(engine: Path) -> update_library.Library:
        calls.append(engine)
        return real_publish(engine)

    monkeypatch.setattr(update_library, "update_library", recorded)
    return calls


@pytest.mark.parametrize("key", ["publisher_code_digest", "method_specs_digest"])
def test_live_start_republishes_an_index_built_by_other_digests(
    workspace: tuple[Layout, Path], monkeypatch: pytest.MonkeyPatch, key: str
) -> None:
    layout, web = workspace
    retained_run(layout)
    update_library.update_library(layout.engine)
    current = _meta(layout)[key]
    with closing(library_store.open_db(layout.engine / "library")) as db:
        db.execute("UPDATE meta SET value=? WHERE key=?", ("0" * 64, key))
    calls = _record_publishes(monkeypatch)

    with serving(layout, web) as server:
        assert calls == [layout.engine]
        assert _meta(layout)[key] == current
        cards = get(_Client(server), "/connected/library")
        assert [run["id"] for run in cards["catalogue"]["real"]] == [FOLDER]
    with serving(layout, web):
        assert calls == [layout.engine]


def test_live_start_republishes_an_index_that_cannot_be_checked(
    workspace: tuple[Layout, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, web = workspace
    retained_run(layout)
    update_library.update_library(layout.engine)
    library_store.db_path(layout.engine / "library").write_bytes(b"not a database")
    calls = _record_publishes(monkeypatch)

    with serving(layout, web) as server:
        assert calls == [layout.engine]
        cards = get(_Client(server), "/connected/library")
        assert [run["id"] for run in cards["catalogue"]["real"]] == [FOLDER]


def test_failed_startup_republish_is_logged_and_the_server_still_starts(
    workspace: tuple[Layout, Path],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    layout, web = workspace
    retained_run(layout)
    update_library.update_library(layout.engine)
    with closing(library_store.open_db(layout.engine / "library")) as db:
        db.execute("UPDATE meta SET value=? WHERE key='publisher_code_digest'", ("0" * 64,))

    def broken(_engine: Path) -> update_library.Library:
        raise RuntimeError("publisher broke on this workspace")

    monkeypatch.setattr(update_library, "update_library", broken)
    with serving(layout, web) as server:
        cards = get(_Client(server), "/connected/library")
        assert [run["id"] for run in cards["catalogue"]["real"]] == [FOLDER]
    assert "Could not bootstrap the library publication" in caplog.text
    assert "publisher broke on this workspace" in caplog.text


def test_empty_live_workspace_does_not_publish(workspace: tuple[Layout, Path]) -> None:
    layout, web = workspace
    with serving(layout, web) as server:
        assert _Client(server).send("GET", "/connected/library")[:2] == (200, None)
        assert not (layout.engine / "library").exists()


def test_legacy_file_triggers_live_bootstrap_without_run_directories(
    workspace: tuple[Layout, Path],
) -> None:
    layout, web = workspace
    layout.engine.mkdir()
    update_library.update_library(layout.engine, write_legacy_data_js=True)
    library = layout.engine / "library"
    db = library_store.db_path(library)
    db.unlink()
    assert (library / "data.js").is_file()

    with serving(layout, web) as server:
        assert get(_Client(server), "/connected/library")["catalogue"]["real"] == []
        assert db.is_file()
    assert not (library / "data.js").exists()


def _seed_populated_legacy_without_db(layout: Layout) -> tuple[Path, Path]:
    retained_run(layout)
    update_library.update_library(layout.engine, write_legacy_data_js=True)
    library = layout.engine / "library"
    db = library_store.db_path(library)
    db.unlink()
    assert (library / "data.js").is_file()
    return library, db


def test_populated_legacy_bootstraps_and_removes_stale_data_js_when_runs_emptied(
    workspace: tuple[Layout, Path],
) -> None:
    layout, web = workspace
    library, db = _seed_populated_legacy_without_db(layout)
    shutil.rmtree(layout.runs)
    layout.runs.mkdir()

    with serving(layout, web) as server:
        assert db.is_file()
        assert not (library / "data.js").exists()
        assert get(_Client(server), "/connected/library")["catalogue"]["real"] == []
    with closing(library_store.open_db(library, read_only=True)) as conn:
        assert library_store.list_run_folders(conn) == []


def test_populated_legacy_bootstraps_and_excludes_symlinked_run_folder(
    workspace: tuple[Layout, Path], tmp_path: Path
) -> None:
    layout, web = workspace
    library, db = _seed_populated_legacy_without_db(layout)
    outside = tmp_path / FOLDER
    shutil.move(str(layout.runs / FOLDER), str(outside))
    (layout.runs / FOLDER).symlink_to(outside, target_is_directory=True)

    with serving(layout, web) as server:
        assert db.is_file()
        assert not (library / "data.js").exists()
        assert get(_Client(server), "/connected/library")["catalogue"]["real"] == []
    with closing(library_store.open_db(library, read_only=True)) as conn:
        assert library_store.list_run_folders(conn) == []
        excluded = json.loads(library_store.read_meta(conn)["excluded_json"])
    assert any(folder == FOLDER for folder, _ in excluded)


def test_deeply_nested_legacy_data_js_upgrades_without_parsing_or_pinning_cache(
    workspace: tuple[Layout, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(admission, "_kept", None)
    layout, web = workspace
    retained_run(layout)
    library = layout.engine / "library"
    library.mkdir(parents=True, exist_ok=True)
    deep = '{"a":' * 2000 + "0" + "}" * 2000
    (library / "data.js").write_text(f"window.CREDIT_OS_DATA={deep};", encoding="utf-8")
    db = library_store.db_path(library)
    assert not db.exists()

    with serving(layout, web) as server:
        assert db.is_file()
        assert not (library / "data.js").exists()
        assert admission._kept is None
        cards = get(_Client(server), "/connected/library")
        assert [run["id"] for run in cards["catalogue"]["real"]] == [FOLDER]
    assert admission._kept is None


def test_hidden_dot_directory_in_empty_workspace_does_not_bootstrap(
    workspace: tuple[Layout, Path],
) -> None:
    layout, web = workspace
    hidden = layout.runs / ".hidden"
    hidden.mkdir(parents=True)
    (hidden / "workflow.json").write_text(json.dumps({"run_id": "hidden"}), encoding="utf-8")

    with serving(layout, web) as server:
        assert _Client(server).send("GET", "/connected/library")[:2] == (200, None)
        assert not library_store.db_path(layout.engine / "library").exists()
        assert not (layout.engine / "library").exists()


@pytest.mark.parametrize("failure", [PermissionError, sqlite3.OperationalError])
def test_refused_bootstrap_logs_and_serves_the_legacy_publication(
    workspace: tuple[Layout, Path],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failure: type[Exception],
) -> None:
    layout, web = workspace
    retained_run(layout)
    update_library.update_library(layout.engine, write_legacy_data_js=True)
    library = layout.engine / "library"
    db = library_store.db_path(library)
    db.unlink()
    legacy = (library / "data.js").read_bytes()
    real_replace = os.replace

    def checked_replace(source: Path, destination: Path) -> None:
        if destination == db:
            raise failure("library database could not be installed")
        real_replace(source, destination)

    monkeypatch.setattr(os, "replace", checked_replace)
    with serving(layout, web) as server:
        cards = get(_Client(server), "/connected/library")
        assert [run["id"] for run in cards["catalogue"]["real"]] == [FOLDER]
    assert "Could not bootstrap the library publication" in caplog.text
    assert "library database could not be installed" in caplog.text
    assert not db.exists()
    assert (library / "data.js").read_bytes() == legacy


@pytest.mark.parametrize("synthetic", [False, True])
def test_preview_modes_preserve_legacy_publication(
    workspace: tuple[Layout, Path], synthetic: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, web = workspace
    retained_run(layout)
    update_library.update_library(layout.engine, write_legacy_data_js=True)
    library = layout.engine / "library"
    library_store.db_path(library).unlink()
    before = {p.relative_to(library): p.stat() for p in library.rglob("*")}

    def unexpected(*_args: object, **_kwargs: object) -> None:
        pytest.fail("Preview attempted to publish")

    monkeypatch.setattr(update_library, "update_library", unexpected)
    options = (
        {"synthetic": True, "launcher": launcher_command()} if synthetic else {"read_only": True}
    )
    with serving(layout, web, **options) as server:
        assert_analyst_routes(_Client(server))

    after = {p.relative_to(library): p.stat() for p in library.rglob("*")}
    assert after.keys() == before.keys()
    for path, old in before.items():
        new = after[path]
        assert (old.st_ino, old.st_size, old.st_mtime_ns, old.st_ctime_ns) == (
            new.st_ino,
            new.st_size,
            new.st_mtime_ns,
            new.st_ctime_ns,
        )


def _seed_distressed_cp8_workspace(layout: Layout) -> None:
    cp8_text = (
        "## Findings\n"
        "### Bottom line\n"
        "Liquidity runway narrowed under distressed restructuring terms.\n\n"
        "### Key findings\n"
        "- Senior net leverage widened from 4.8x to 5.4x.\n"
        "Basis: Annual report, p. 12.\n\n"
        "### Contrary evidence and what would change the view\n"
        "Asset sale proceeds could restore covenant cushion.\n\n"
        "### Limitations\n"
        "Working capital schedule unaudited.\n\n"
        "## Sources\n"
        "- fixture\n"
    )
    cp1_prior = (
        "# CP-1 handoff\n\n## Request\nNorthbridge, as of 2024-09-30.\n\n"
        "## Findings\n\n### Bottom line\nPrior cash stood at USD 120.0m.\n\n"
        "### Key findings\n- Cash was USD 120.0m.\n\n### Limitations\nSynthetic.\n\n"
        "### Chart data: liquidity\n\n"
        "| Period | Cash | Undrawn committed facilities | Reporting unit | "
        "Basis and limitation |\n|---|---|---|---|---|\n"
        "| FY2023 | 120.00 | Not supplied: bank unavailable | USD millions | Note 4 |\n\n"
        "## Sources\n- fixture\n"
    )
    cp1_current = (
        "# CP-1 handoff\n\n## Request\nNorthbridge, as of 2025-03-31.\n\n"
        "## Findings\n\n### Bottom line\nCash fell to USD 95.0m.\n\n"
        "### Key findings\n- Cash fell to USD 95.0m.\n\n### Limitations\nSynthetic.\n\n"
        "### Chart data: liquidity\n\n"
        "| Period | Cash | Undrawn committed facilities | Reporting unit | "
        "Basis and limitation |\n|---|---|---|---|---|\n"
        "| FY2024 | 95.00 | Not supplied: bank unavailable | USD millions | Note 4 |\n\n"
        "## Sources\n- fixture\n"
    )
    prior_folder = "nbg-2024-09-30-distressed_restructuring"
    current_folder = "nbg-2025-03-31-distressed_restructuring"
    prior_dir = make_run(
        layout.engine,
        prior_folder,
        as_of="2024-09-30",
        pathway="distressed_restructuring",
        modules=("CP-0", "CP-1", "CP-2"),
        preset_requested=("CP-0", "CP-1", "CP-2"),
        report_page=False,
        answers={"CP-1": cp1_prior},
    )
    prior_wf_sha = hashlib.sha256((prior_dir / "workflow.json").read_bytes()).hexdigest()
    rewrite_completion(prior_dir, lambda comp: comp.update(workflow_sha256=prior_wf_sha))
    current = make_run(
        layout.engine,
        current_folder,
        as_of="2025-03-31",
        pathway="distressed_restructuring",
        modules=("CP-0", "CP-1", "CP-2", "CP-8"),
        preset_requested=("CP-0", "CP-1", "CP-2"),
        report_page=False,
        cp8=cp8_text,
        answers={"CP-1": cp1_current},
    )
    current_wf_sha = hashlib.sha256((current / "workflow.json").read_bytes()).hexdigest()
    rewrite_completion(current, lambda comp: comp.update(workflow_sha256=current_wf_sha))
    prior = changes.PriorRun(
        folder=prior_folder,
        run_id=prior_folder,
        as_of="2024-09-30",
        pathway="distressed_restructuring",
        earlier_format=False,
        issuer_id="nbg",
        case_kind="public",
        methods_changed=(),
        started_at=None,
        modules=("CP-0", "CP-1", "CP-2"),
        selection="preset",
    )
    snap = changes.history_snapshot(prior, {"CP-1": cp1_prior.encode("utf-8")})
    pack = changes.pack_builder(
        prior,
        "2025-03-31",
        "distressed_restructuring",
        "preset",
        history=[snap],
        current_run=current_folder,
        issuer_id="nbg",
        case_kind="public",
    )({"prior/CP-1.md": cp1_prior.encode("utf-8")}, {"CP-1": cp1_current.encode("utf-8")})
    with_changes(current, pack=pack)
    layout.state.mkdir(parents=True, exist_ok=True)
    ts = "2026-12-06T09:00:00+00:00"
    for folder in (prior_folder, current_folder):
        runs.save(layout, runs.Record(folder, "distressed_restructuring", "nbg", "finished", ts))


def test_signal_run_changes_reads_from_sqlite_without_data_js(
    workspace: tuple[Layout, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("deploy_workflow.library_index.current_method", lambda: method())
    legacy_root = tmp_path / "legacy"
    legacy_layout = Layout(legacy_root)
    _seed_distressed_cp8_workspace(legacy_layout)
    update_library.update_library(legacy_layout.engine, write_legacy_data_js=True)
    library_store.db_path(legacy_layout.engine / "library").unlink()
    assert (legacy_layout.engine / "library" / "data.js").is_file()
    expected = build_signal_companions(Principal(None, "local_user"), CompanionDeps(legacy_layout))

    layout, web = workspace
    _seed_distressed_cp8_workspace(layout)
    update_library.update_library(layout.engine)
    library = layout.engine / "library"
    assert library_store.db_path(library).is_file()
    assert not (library / "data.js").exists()

    data_js_opens = 0
    forbid_legacy_reads(monkeypatch)
    for mod in (os, io, builtins):
        real_open = mod.open

        def count_opens(path: Any, *args: Any, _real: Any = real_open, **kwargs: Any) -> Any:
            nonlocal data_js_opens
            if not isinstance(path, int) and os.path.basename(os.fsdecode(path)) == "data.js":
                data_js_opens += 1
            return _real(path, *args, **kwargs)

        monkeypatch.setattr(mod, "open", count_opens)
    with serving(
        layout, web, local_user="Cutover Analyst", accounts_dir=web.parent / "accounts"
    ) as server:
        status, body, _ = _Client(server).send("GET", "/connected/signal/run-changes")
    assert status == 200
    assert data_js_opens == 0
    assert len(body["runChanges"]) == 1
    assert body == expected


def test_live_restart_reconciles_offline_added_and_removed_runs(
    workspace: tuple[Layout, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, web = workspace
    retained_run(layout)
    calls = _record_publishes(monkeypatch)

    with serving(layout, web) as server:
        assert calls == [layout.engine]
        cards = get(_Client(server), "/connected/library")
        assert [run["id"] for run in cards["catalogue"]["real"]] == [FOLDER]
    assert update_library.published_by_current_inputs(layout.engine)

    make_run(layout.engine, "offline-run", issuer_id="off", issuer_name="Offline Issuer")
    assert not update_library.published_by_current_inputs(layout.engine)

    with serving(layout, web) as server:
        assert calls == [layout.engine, layout.engine]
        cards = get(_Client(server), "/connected/library")
        assert {run["id"] for run in cards["catalogue"]["real"]} == {FOLDER, "offline-run"}
    assert update_library.published_by_current_inputs(layout.engine)

    with serving(layout, web):
        assert calls == [layout.engine, layout.engine]

    shutil.rmtree(layout.runs / "offline-run")
    assert not update_library.published_by_current_inputs(layout.engine)

    with serving(layout, web) as server:
        assert calls == [layout.engine, layout.engine, layout.engine]
        cards = get(_Client(server), "/connected/library")
        assert [run["id"] for run in cards["catalogue"]["real"]] == [FOLDER]


def test_publish_after_discover_toctou_detects_added_run(
    workspace: tuple[Layout, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, web = workspace
    retained_run(layout)
    calls = _record_publishes(monkeypatch)
    real_new_publication = update_library._new_publication
    added = False

    def add_run_before_commit(
        engine: Path,
        discovered: update_library.Discovered,
        old: update_library.PriorPublication,
        build: update_library.BuildOptions,
    ) -> update_library.Publication:
        nonlocal added
        if not added:
            added = True
            make_run(engine, "late-run", issuer_id="late", issuer_name="Late Issuer")
        return real_new_publication(engine, discovered, old, build)

    monkeypatch.setattr(update_library, "_new_publication", add_run_before_commit)

    with serving(layout, web) as server:
        assert calls == [layout.engine]
        cards = get(_Client(server), "/connected/library")
        assert [run["id"] for run in cards["catalogue"]["real"]] == [FOLDER]
    assert not update_library.published_by_current_inputs(layout.engine)

    with serving(layout, web) as server:
        assert calls == [layout.engine, layout.engine]
        cards = get(_Client(server), "/connected/library")
        assert {run["id"] for run in cards["catalogue"]["real"]} == {FOLDER, "late-run"}
    assert update_library.published_by_current_inputs(layout.engine)
