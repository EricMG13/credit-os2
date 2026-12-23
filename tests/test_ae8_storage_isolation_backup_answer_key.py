"""AE-8 answer key: trust-zone storage, read-time revocation and the nine-store backup.

Tests without a marker hold today. Strict xfails freeze these interfaces for their builders, where
``files`` maps each of the nine store names in ``_Zones.files`` to its path:

* P2-16 ``storage_core.fact_publisher``: ``LibFact(...)``, ``publish_run_facts(files, run_dir,
  delivery_sha256, facts)``, ``read_signal(files, query)``, ``read_notes(files, query)`` and
  ``read_lib_facts(files, trust_zone, issuer_id)``. Reads return row mappings and write nothing.
* P2-16 ``storage_core.reconciler``: ``reconcile(files)`` changes projections, never authorities.
* P2-10 ``tools.backup_stores``: ``backup(files, destination, busy_seconds=...)`` holds the SQLite
  write lock of all nine stores at once and writes ``manifest.json`` as ``{"stores": {name:
  {"file": ..., "logical_sha256": ...}}}``; ``restore(destination, files)`` verifies, then
  reconciles. Refusals are ``storage_core.protocols.StoreError``.
* P4-02: a child started by ``inbox.runs.start`` receives no host-only store path.

Live authorities: ``signal.db`` permission and epochs, ``iq.db`` ``research_notes.status``, and the
``forecastWithheld`` reason in ``library.db``, which withholds the run's CP-MODEL facts. A fact's
``run_digest`` is its run's ``manifest_sha256`` and names the #1235 seal on disk,
``_engine/runs/<folder>/delivery-<sha256>.json``; a run without a valid seal shows no facts.
"""

from __future__ import annotations

import hashlib
import importlib
import itertools
import json
import os
import re
import sqlite3
import sys
import threading
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from iq_install_fixtures import CHAT_SHA256, make_slice_0

from deploy_workflow.accounts import store as account_store
from deploy_workflow.accounts.screens import Store as ScreenStore
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import (
    chat_schema,
    chat_store,
    install,
    notes_schema,
    release,
    step_holds_schema,
    thesis,
)
from deploy_workflow.signal import store as signal_store
from deploy_workflow.storage_core.fts import sanitize_fts5_query
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.protocols import StoreError, TrustZoneViolation
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog
from react_frontend import market_history

_PUBLISHER = "deploy_workflow.storage_core.fact_publisher"
_RECONCILER = "deploy_workflow.storage_core.reconciler"
_BACKUP = "tools.backup_stores"
_HOST_ONLY = ("accounts.db", "watchlists.db", "screens.db", "iq.db", "host_private.db")
_FIXED = "ro&immutable=1"  # reads a finished copy without making WAL sidecars beside it
_DIGEST = "a" * 64
_WITHHELD = "the forecast inputs state no scale"
_SEAL: dict[str, object] = {
    "signal_authority_schema": "signal_authority/1",
    "signal_authority": {"schema": "signal_authority/1", "signal_store_id": None, "items": []},
}
_PUBLISHED = "SELECT module, value_exact FROM {} WHERE lifecycle = 'published' ORDER BY module"
_PROJECTIONS = (
    ("shared_catalog.db", "SELECT item_id FROM fts_signal ORDER BY item_id"),
    ("host_private.db", "SELECT note_id FROM fts_notes ORDER BY note_id"),
    ("shared_catalog.db", _PUBLISHED.format("public_lib_facts")),
    ("host_private.db", _PUBLISHED.format("private_lib_facts")),
)
_STALE_FACTS = [("CP-2", "5.20"), ("CP-MODEL", "4.10")]
_STALE = [[("live",), ("repermitted",), ("revoked",)], [("1",), ("2",)], _STALE_FACTS, _STALE_FACTS]
_CLEAN = [[("live",)], [("2",)], [("CP-2", "5.20")], [("CP-2", "5.20")]]
_PROBE = "import json, os, sys; print(json.dumps([sys.argv, dict(os.environ)]))"


@dataclass(frozen=True)
class _Zones:
    root: Path
    shared_dir: Path
    accounts_dir: Path
    private_dir: Path

    def files(self) -> dict[str, Path]:
        engine = self.root / "_engine"
        return {
            "accounts.db": self.accounts_dir / "accounts.db",
            "watchlists.db": self.accounts_dir / "watchlists.db",
            "screens.db": self.accounts_dir / "screens.db",
            "iq.db": self.accounts_dir / "iq.db",
            "host_private.db": self.private_dir / "host_private.db",
            "library.db": engine / "library" / "library.db",
            "_engine/market.sqlite": engine / "market.sqlite",
            "signal.db": self.root / "signal" / "signal.db",
            "shared_catalog.db": self.shared_dir / "shared_catalog.db",
        }

    def run_dir(self) -> Path:
        return self.root / "_engine" / "runs" / "run-1"


@pytest.fixture(autouse=True)
def local_appdata(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))


def _module(name: str) -> Any:
    return importlib.import_module(name)


def _open(path: Path, mode: str = "rw") -> sqlite3.Connection:
    return sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True, timeout=30)


def _rows(path: Path, sql: str, mode: str = "ro") -> list[Any]:
    with closing(_open(path, mode)) as db:
        return db.execute(sql).fetchall()


def _digests(path: Path, mode: str = "ro") -> dict[str, str]:
    with closing(_open(path, mode)) as db:
        return install.table_digests(db)


def _projected(files: Mapping[str, Path]) -> list[list[Any]]:
    return [_rows(files[name], sql) for name, sql in _PROJECTIONS]


def _zones(base: Path) -> _Zones:
    root = base / "root"
    return _Zones(root, root / "shared", base / "accounts", base / "private")


def _make_nine(base: Path) -> _Zones:
    """Create the nine stores with their own landed code."""
    zones = _zones(base)
    zones.accounts_dir.mkdir(mode=0o700, parents=True)
    account_store.open_db(zones.accounts_dir).close()
    WatchlistStore(zones.accounts_dir)
    ScreenStore(zones.accounts_dir).listing(1)
    make_slice_0(zones.accounts_dir)
    for family in (chat_store.CHAT, thesis.FAMILY, step_holds_schema.FAMILY, notes_schema.FAMILY):
        install.ensure(zones.accounts_dir, family)
    open_host_private(zones.private_dir, shared_root=zones.root).close()
    open_shared_catalog(zones.shared_dir).close()
    signal_store.open_db(zones.root).close()
    library_store.open_db(zones.root / "_engine" / "library", create=True).close()
    with closing(sqlite3.connect(zones.files()["_engine/market.sqlite"])) as db, db:
        market_history.ensure_history_schema(db)
    return zones


def _publish_run(zones: _Zones, withheld: str | None) -> str:
    """Seal run-1 on disk, publish its library row and return the seal's digest."""
    sealed = _delivery(zones.run_dir(), _SEAL)
    run = {"folder": "run-1", **({"forecastWithheld": withheld} if withheld else {})}
    row = library_store.RunRow(
        folder="run-1",
        run_key="run-1",
        issuer_key="issuer",
        issuer_name="Issuer",
        publication_verified=1,
        latest=1,
        delivery_sha256=_DIGEST,
        workflow_sha256=_DIGEST,
        completion_sha256=_DIGEST,
        manifest_sha256=sealed,
        run_fingerprint_sha256=_DIGEST,
        catalogue_json="{}",
        run_summary_json=json.dumps({"payload": {"run": run}}),
        not_assessable_json="[]",
        delivered_with_gaps_json="[]",
        updated_at="now",
    )
    write = library_store.RunWrite(row, {"run": run})
    with closing(library_store.open_db(zones.files()["library.db"].parent)) as db:
        library_store.upsert_runs_atomic(db, upserts=[write], remove_folders=[], meta_updates={})
    return sealed


def _insert_facts(db: sqlite3.Connection, table: str, sealed: str) -> None:
    db.executemany(
        f"INSERT INTO {table} (issuer_id, run_folder, run_digest, module, metric_key, period, "
        "value_exact, unit, lifecycle, source_locator, updated_at) "
        "VALUES ('issuer', 'run-1', ?, ?, 'net_leverage', ?, ?, 'x', 'published', 'p1', 'now')",
        [(sealed, "CP-2", "FY26", "5.20"), (sealed, "CP-MODEL", "FY27", "4.10")],
    )


def _project(zones: _Zones) -> dict[str, int]:
    """Commit live authorities and their projections; return the Signal source ids."""
    sealed = _publish_run(zones, None)
    sources: dict[str, int] = {}
    signal_rows = []
    with closing(signal_store.open_db(zones.root)) as db:
        for name in ("live", "repermitted", "revoked"):
            url = f"https://{name}.example.test/feed"
            sources[name] = signal_store.propose_source(db, name, "news", url, "owner")
            signal_store.set_source_state(db, sources[name], "approved")
            policy = signal_store.set_source_policy(db, sources[name], ai_permitted=True)
            signal_rows.append((name, sources[name], policy["ai_epoch"], policy["excerpt_epoch"]))
    with closing(open_shared_catalog(zones.shared_dir)) as db, db:
        db.executemany(
            "INSERT INTO fts_signal (item_id, issuer_id, source_id, ai_epoch, excerpt_epoch, kind, "
            "title, excerpt) VALUES (?, 'issuer', ?, ?, ?, 'news', 'Covenant reset', 'Agreed')",
            signal_rows,
        )
        _insert_facts(db, "public_lib_facts", sealed)
    with closing(_open(zones.files()["iq.db"])) as db, db:
        db.executemany(
            "INSERT INTO ideas VALUES (?, 1, 'Note', '[]', 'published', 1, 'now', 'now')",
            [(1,), (2,)],
        )
        db.executemany(
            "INSERT INTO research_notes (idea_id, note_kind, mnpi_label, owner_id, status, "
            "created_at, updated_at) VALUES (?, 'note', 'public', 1, 'published', 'now', 'now')",
            [(1,), (2,)],
        )
    with closing(open_host_private(zones.private_dir, shared_root=zones.root)) as db, db:
        db.executemany("INSERT INTO note_publications VALUES (?, 'now')", [(1,), (2,)])
        db.executemany(
            "INSERT INTO fts_notes (note_id, issuer_id, mnpi_label, owner_id, title, body) "
            "VALUES (?, 'issuer', 'public', 1, 'Covenant view', 'Agreed')",
            [("1",), ("2",)],
        )
        _insert_facts(db, "private_lib_facts", sealed)
    return sources


def _crashed(base: Path) -> _Zones:
    """Move every authority after projection and stop, as a crash before the reconciler would."""
    zones = _make_nine(base)
    sources = _project(zones)
    with closing(signal_store.open_db(zones.root)) as db:
        for name in ("revoked", "repermitted"):
            signal_store.set_source_policy(db, sources[name], ai_permitted=False)
        # Permission returns, but the projected row still carries the revoked epoch.
        signal_store.set_source_policy(db, sources["repermitted"], ai_permitted=True)
    with closing(_open(zones.files()["iq.db"])) as db, db:
        db.execute("UPDATE research_notes SET status = 'withdrawn' WHERE idea_id = 1")
    _publish_run(zones, _WITHHELD)
    return zones


def _delivery(run_dir: Path, payload: Mapping[str, object]) -> str:
    raw = json.dumps(payload, sort_keys=True).encode()
    digest = hashlib.sha256(raw).hexdigest()
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / f"delivery-{digest}.json").write_bytes(raw)
    return digest


def _facts(publisher: Any) -> list[Any]:
    return [
        publisher.LibFact(
            issuer_id="issuer",
            module="CP-2",
            metric_key=metric,
            period="FY26",
            value_exact=value,
            unit="m",
            currency="GBP",
            source_locator="p1",
            mnpi_label=label,
        )
        for label, metric, value in (
            ("public", "capex", None),
            ("public", "revenue", "1234.50"),
            ("private", "headroom", "98765.4321"),
        )
    ]


def _manifest(destination: Path) -> dict[str, dict[str, str]]:
    manifest = json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
    stores: dict[str, dict[str, str]] = manifest["stores"]
    return stores


def _launch(zones: _Zones) -> tuple[list[str], dict[str, str]]:
    """Start a real child through the run launcher and return the arguments and environment."""
    layout = Layout(zones.root)
    layout.logs.mkdir(parents=True)
    record = runs.Record("r1", "lite_credit_assessment", "Acme", "queued", "t")
    launcher = (sys.executable, "-c", _PROBE)
    context = layout.drops / "r1" / "context.json"
    argv = runs.command(layout, record, context, launcher=launcher, ruling=None)
    with runs.start(layout, record, argv) as child:
        assert child.wait(timeout=60) == 0
    received = json.loads((layout.logs / "r1.log").read_text(encoding="utf-8"))
    return received[0], received[1]


def _host_only_mentions(zones: _Zones, texts: Iterable[str]) -> list[str]:
    private = (*_HOST_ONLY, str(zones.accounts_dir), str(zones.private_dir))
    return [text for text in texts if any(part in text for part in private)]


# Landed contracts: these pass today.


def test_host_private_store_never_opens_inside_the_shared_root(tmp_path: Path) -> None:
    shared = tmp_path / "shared"
    shared.mkdir()
    for folder in (shared, shared / "nested" / "private", shared / ".." / "shared"):
        with pytest.raises(TrustZoneViolation):
            open_host_private(folder, shared_root=shared)
    assert list(shared.iterdir()) == []
    open_host_private(tmp_path / "private", shared_root=shared).close()
    assert (tmp_path / "private" / "host_private.db").is_file()


@pytest.mark.skipif(os.name == "nt", reason="creating a symlink needs a Windows privilege")
def test_host_private_store_refuses_symlink_escapes(tmp_path: Path) -> None:
    shared, private, alias = tmp_path / "shared", tmp_path / "private", tmp_path / "alias"
    shared.mkdir()
    private.mkdir(mode=0o700)
    alias.symlink_to(shared, target_is_directory=True)
    (shared / "exit").symlink_to(private, target_is_directory=True)
    (private / "host_private.db").symlink_to(shared / "host_private.db")
    for folder in (alias, alias / "nested", shared / "exit", private):
        with pytest.raises(TrustZoneViolation):
            open_host_private(folder, shared_root=shared)
    assert [path.name for path in shared.iterdir()] == ["exit"]


def test_shared_catalog_read_only_open_creates_and_writes_nothing(tmp_path: Path) -> None:
    folder = tmp_path / "shared"
    with pytest.raises(StoreError):
        open_shared_catalog(folder, read_only=True)
    assert not folder.exists()
    with closing(open_shared_catalog(folder)) as db, db:
        db.execute("INSERT INTO issuers VALUES ('issuer', 'Issuer', NULL, NULL, 'now')")
    with closing(open_shared_catalog(folder, read_only=True)) as reader:
        reader.execute("PRAGMA query_only = OFF")
        for statement in (
            "INSERT INTO issuers VALUES ('other', 'Other', NULL, NULL, 'now')",
            "DELETE FROM issuers",
            "CREATE TABLE extra (id INTEGER)",
            "PRAGMA user_version = 9",
        ):
            with pytest.raises(sqlite3.OperationalError, match="readonly"):
                reader.execute(statement)
        assert reader.execute("SELECT issuer_id FROM issuers").fetchall() == [("issuer",)]


def test_iq_additions_leave_the_frozen_schema_without_views_or_triggers(tmp_path: Path) -> None:
    live = make_slice_0(tmp_path)
    for family in (chat_store.CHAT, thesis.FAMILY):
        install.ensure(tmp_path, family)
    schema = "SELECT type, name, tbl_name, sql FROM sqlite_schema"
    with install.connect(live, preserve_wal=True) as db:
        before = {tuple(row) for row in db.execute(schema)}
    for family in (step_holds_schema.FAMILY, notes_schema.FAMILY):
        install.ensure(tmp_path, family)
    with install.connect(live, preserve_wal=True) as db:
        after = {tuple(row) for row in db.execute(schema)}
        stored = db.execute("SELECT value FROM meta WHERE key = 'chat_schema_sha256'").fetchone()
    added = after - before
    assert before <= after
    new_tables = {"step_holds", "step_admin_settlements", "research_notes", "note_file_scans"}
    assert {row[2] for row in added} == new_tables
    assert {row[2] for row in added if row[0] == "trigger"} == {"step_admin_settlements"}
    assert [row for row in after if row[0] == "view"] == []
    ddl = "\n".join(chat_schema.DDL).encode()
    assert hashlib.sha256(ddl).hexdigest() == chat_schema.DDL_SHA256 == stored[0] == CHAT_SHA256


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("debt OR 1:1", '"debt" "OR" "1" "1"'),
        ("NEAR/3", '"NEAR" "3"'),
        ('debt" OR "', '"debt" "OR"'),
        ("title:debt* NOT near", '"title" "debt" "NOT" "near"'),
    ],
)
def test_fts5_operators_are_searched_as_plain_words(
    tmp_path: Path, query: str, expected: str
) -> None:
    assert sanitize_fts5_query(query) == expected
    with closing(open_host_private(tmp_path / "private")) as db, db:
        db.executemany(
            "INSERT INTO fts_notes (note_id, body) VALUES (?, ?)",
            [("every-word", "debt or not near 3 title 1 1"), ("decoy", "debt")],
        )
        search = "SELECT note_id FROM fts_notes WHERE fts_notes MATCH ?"
        assert db.execute(search, (sanitize_fts5_query(query),)).fetchall() == [("every-word",)]


def test_key_fixtures_match_the_landed_stores_and_run_seal(tmp_path: Path) -> None:
    """A broken fixture would also xfail, so prove the sealed keys' starting state here."""
    zones = _crashed(tmp_path)
    files = zones.files()
    assert len(files) == 9 and all(_digests(path) for path in files.values())
    assert _projected(files) == _STALE
    policy = "SELECT name, ai_permitted, ai_epoch FROM sources ORDER BY name"
    assert _rows(files["signal.db"], policy) == [
        ("live", 1, 1),
        ("repermitted", 1, 2),
        ("revoked", 0, 2),
    ]
    notes = "SELECT idea_id, status FROM research_notes ORDER BY idea_id"
    assert _rows(files["iq.db"], notes) == [(1, "withdrawn"), (2, "published")]
    reason = "SELECT json_extract(run_summary_json, '$.payload.run.forecastWithheld') FROM runs"
    assert _rows(files["library.db"], reason) == [(_WITHHELD,)]
    run_dir = zones.run_dir()
    [(sealed,)] = _rows(files["library.db"], "SELECT manifest_sha256 FROM runs")
    pins = "SELECT DISTINCT run_digest FROM {}"
    assert _rows(files["shared_catalog.db"], pins.format("public_lib_facts")) == [(sealed,)]
    assert _rows(files["host_private.db"], pins.format("private_lib_facts")) == [(sealed,)]
    assert release.run_sources(run_dir, sealed) == ()  # the seeded seal, before any rewrite
    assert release.run_sources(run_dir, _delivery(run_dir, _SEAL)) == ()
    with pytest.raises(release.RunWithheld):
        release.run_sources(run_dir, _delivery(run_dir, {"files": {}}))


def test_launch_arguments_name_no_host_only_store(tmp_path: Path) -> None:
    zones = _make_nine(tmp_path)
    argv, _ = _launch(zones)
    assert argv[argv.index("--signal-root") + 1] == str(zones.root)
    assert _host_only_mentions(zones, argv) == []


# Sealed keys: each fails until its named step lands.


@pytest.mark.xfail(strict=True, reason="AE-8 awaits P2-16")
def test_publisher_keeps_each_fact_in_its_trust_zone(tmp_path: Path) -> None:
    publisher = _module(_PUBLISHER)
    zones = _make_nine(tmp_path)
    files, run_dir = zones.files(), zones.run_dir()
    sealed = _delivery(run_dir, _SEAL)
    for _ in range(2):  # publishing again must not duplicate a fact
        publisher.publish_run_facts(files, run_dir, sealed, _facts(publisher))
    columns = "run_folder, run_digest, metric_key, value_exact, lifecycle"
    public = f"SELECT {columns} FROM public_lib_facts ORDER BY metric_key"
    assert _rows(files["shared_catalog.db"], public) == [
        ("run-1", sealed, "capex", None, "published"),
        ("run-1", sealed, "revenue", "1234.50", "published"),
    ]
    private = f"SELECT {columns} FROM private_lib_facts ORDER BY metric_key"
    assert _rows(files["host_private.db"], private) == [
        ("run-1", sealed, "headroom", "98765.4321", "published")
    ]
    shared_files = [path for path in zones.root.rglob("*") if path.is_file()]
    assert [path for path in shared_files if b"98765.4321" in path.read_bytes()] == []


@pytest.mark.xfail(strict=True, reason="AE-8 awaits P2-16")
def test_publisher_refuses_unsealed_and_altered_runs(tmp_path: Path) -> None:
    publisher = _module(_PUBLISHER)
    zones = _make_nine(tmp_path)
    files, run_dir = zones.files(), zones.run_dir()
    unsealed = _delivery(run_dir, {"files": {}})
    altered = _delivery(run_dir, {**_SEAL, "files": {}})
    (run_dir / f"delivery-{altered}.json").write_text(json.dumps(_SEAL), encoding="utf-8")
    for digest in (unsealed, altered):
        with pytest.raises(StoreError):
            publisher.publish_run_facts(files, run_dir, digest, _facts(publisher))
    assert _rows(files["shared_catalog.db"], "SELECT * FROM public_lib_facts") == []
    assert _rows(files["host_private.db"], "SELECT * FROM private_lib_facts") == []


@pytest.mark.xfail(strict=True, reason="AE-8 awaits P2-16")
def test_reads_hide_revoked_rows_before_the_reconciler_runs(tmp_path: Path) -> None:
    publisher = _module(_PUBLISHER)
    files = _crashed(tmp_path).files()
    assert [row["item_id"] for row in publisher.read_signal(files, "covenant")] == ["live"]
    assert [str(row["note_id"]) for row in publisher.read_notes(files, "covenant")] == ["2"]
    for zone in ("shared_catalog", "host_private"):
        rows = publisher.read_lib_facts(files, zone, "issuer")
        assert [(row["module"], row["value_exact"]) for row in rows] == [("CP-2", "5.20")], zone
    assert _projected(files) == _STALE  # the read hid the rows; nothing reconciled them
    files["signal.db"].unlink()
    assert list(publisher.read_signal(files, "covenant")) == []  # no authority, no rows


@pytest.mark.xfail(strict=True, reason="AE-8 awaits P2-16")
def test_reconciler_purges_stale_projections_and_repeats_safely(tmp_path: Path) -> None:
    reconciler = _module(_RECONCILER)
    files = _crashed(tmp_path).files()
    authorities = ("signal.db", "iq.db", "library.db")
    before = [_digests(files[name]) for name in authorities]
    for _ in range(2):
        reconciler.reconcile(files)
        assert _projected(files) == _CLEAN
    assert [_digests(files[name]) for name in authorities] == before


@pytest.mark.xfail(strict=True, reason="AE-8 awaits P2-10")
def test_backup_and_isolated_restore_keep_every_store(tmp_path: Path) -> None:
    tool = _module(_BACKUP)
    files, destination = _crashed(tmp_path / "live").files(), tmp_path / "backup"
    drill = _zones(tmp_path / "drill")
    live = {name: _digests(path) for name, path in files.items()}
    tool.backup(files, destination)
    stores = _manifest(destination)
    assert stores.keys() == files.keys()
    for name, entry in stores.items():
        copy = destination / entry["file"]
        assert re.fullmatch(r"[0-9a-f]{64}", entry["logical_sha256"]), name
        sidecars = [copy.with_name(copy.name + end) for end in ("-wal", "-shm", "-journal")]
        assert not any(path.exists() for path in sidecars), name
        # Header bytes 18-19 hold the journal mode: 1 is DELETE and 2 is WAL.
        mode = b"\x01\x01" if name == "iq.db" else files[name].read_bytes()[18:20]
        assert copy.read_bytes()[18:20] == mode, name
        assert _rows(copy, "PRAGMA integrity_check", _FIXED) == [("ok",)], name
        assert _digests(copy, _FIXED) == live[name], name
        assert os.name != "posix" or not copy.stat().st_mode & 0o077, name
    tool.restore(destination, drill.files())
    for name in files.keys() - {"host_private.db", "shared_catalog.db"}:
        assert _digests(drill.files()[name]) == live[name], name
    account_store.open_db(drill.accounts_dir, create=False).close()
    open_host_private(drill.private_dir, shared_root=drill.root, read_only=True).close()
    assert {name: _digests(path) for name, path in files.items()} == live


@pytest.mark.xfail(strict=True, reason="AE-8 awaits P2-10 and P2-16")
def test_restore_reconciles_revocations_before_it_returns(tmp_path: Path) -> None:
    tool = _module(_BACKUP)
    files, drill_zones = _crashed(tmp_path / "live").files(), _zones(tmp_path / "drill")
    drill = drill_zones.files()
    # Run folders are not one of the nine stores, so the drill supplies the run's seal itself.
    _delivery(drill_zones.run_dir(), _SEAL)
    tool.backup(files, tmp_path / "backup")
    tool.restore(tmp_path / "backup", drill)
    assert _projected(drill) == _CLEAN
    assert _projected(files) == _STALE  # the drill never reaches the live stores


@pytest.mark.xfail(strict=True, reason="AE-8 awaits P2-10")
def test_restore_checks_logical_content_not_file_bytes(tmp_path: Path) -> None:
    tool = _module(_BACKUP)
    destination = tmp_path / "backup"
    tool.backup(_crashed(tmp_path / "live").files(), destination)
    copy = destination / _manifest(destination)["shared_catalog.db"]["file"]
    with closing(_open(copy)) as db:
        db.execute("VACUUM")
    tool.restore(destination, _zones(tmp_path / "vacuumed").files())
    with closing(_open(copy)) as db, db:
        db.execute("UPDATE public_lib_facts SET value_exact = '0.00'")
    altered = _zones(tmp_path / "altered").files()
    with pytest.raises(StoreError):
        tool.restore(destination, altered)
    assert [path for path in altered.values() if path.exists()] == []


@pytest.mark.xfail(strict=True, reason="AE-8 awaits P2-10")
def test_backup_refuses_a_busy_store_and_a_shared_destination(tmp_path: Path) -> None:
    tool = _module(_BACKUP)
    zones = _make_nine(tmp_path)
    files = zones.files()
    for number, (name, path) in enumerate(files.items()):
        destination = tmp_path / f"backup-{number}"
        with closing(_open(path)) as writer:
            writer.execute("BEGIN IMMEDIATE")
            with pytest.raises(StoreError):
                tool.backup(files, destination, busy_seconds=0.1)
        assert not (destination / "manifest.json").exists(), name
    for shared in (zones.root / "backup", zones.shared_dir / "backup"):
        with pytest.raises(TrustZoneViolation):
            tool.backup(files, shared)
        assert not shared.exists()


@pytest.mark.xfail(strict=True, reason="AE-8 awaits P2-10")
def test_backup_is_one_cut_across_a_live_writer(tmp_path: Path) -> None:
    tool = _module(_BACKUP)
    files, destination = _make_nine(tmp_path).files(), tmp_path / "backup"
    started, stop = threading.Event(), threading.Event()

    def write() -> None:
        for tick in itertools.count(1):
            for path in files.values():
                with closing(_open(path)) as db:
                    # No store reads this header field, so the tick changes no schema or row.
                    db.execute(f"PRAGMA application_id = {tick}")
            started.set()
            if stop.is_set():
                return

    with ThreadPoolExecutor(1) as pool:
        writer = pool.submit(write)
        try:
            assert started.wait(30)
            tool.backup(files, destination)
        finally:
            stop.set()
        writer.result(timeout=60)  # raises if the backup left a store locked
    stores = _manifest(destination)
    copies = [destination / stores[name]["file"] for name in files]
    ticks = [_rows(copy, "PRAGMA application_id", _FIXED)[0][0] for copy in copies]
    assert ticks == sorted(ticks, reverse=True)
    assert ticks[0] - ticks[-1] <= 1


@pytest.mark.xfail(strict=True, reason="AE-8 awaits P4-02")
def test_launched_environment_names_no_host_only_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    zones = _make_nine(tmp_path)
    files = zones.files()
    monkeypatch.setenv("CREDIT_OS_ACCOUNTS_DIR", str(zones.accounts_dir))
    for number, name in enumerate(_HOST_ONLY):
        monkeypatch.setenv(f"AE8_STORE_{number}", str(files[name]))
    monkeypatch.setenv("AE8_CATALOG", str(files["shared_catalog.db"]))
    argv, environment = _launch(zones)
    texts = [*argv, *environment.values()]
    assert _host_only_mentions(zones, texts) == []
    catalog = [text for text in texts if "shared_catalog.db" in text]
    assert all(text.endswith("shared_catalog.db?mode=ro") for text in catalog)
