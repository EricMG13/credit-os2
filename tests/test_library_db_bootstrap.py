"""Exercise the cutover through the connected server and real publication output."""

from __future__ import annotations

import builtins
import hashlib
import io
import json
import os
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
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
    rewrite_completion,
)
from test_coverage_http_answer_key import _Client

from deploy_workflow import update_library
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from proof import launcher_command
from react_frontend import Server, _connected_reply, admission, make_server, screens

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
        status, workbook, _ = client.raw(
            "GET", f"/connected/deliverables/{FOLDER}/credit-snapshot.xlsx"
        )
        assert status == 200 and workbook.startswith(b"PK\x03\x04")
    with serving(layout, web):
        assert calls == [layout.engine]
    assert len(probed) == 1 and probed[0]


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
