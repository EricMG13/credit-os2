"""SQLite publication tests with retained synthetic CP-OS records."""

import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from library_fixtures import make_run, method
from test_publication_reuse import FixedClock

from deploy_workflow import library_index, update_library
from deploy_workflow.credit_os import library_store


@pytest.fixture(autouse=True)
def fixture_method(monkeypatch):
    monkeypatch.setattr(library_index, "current_method", method)


def database(workspace):
    return closing(library_store.open_db(workspace / "library", read_only=True))


def contents(workspace):
    with database(workspace) as db:
        rows = library_store.list_runs(db)
        for row in rows:
            del row["updated_at"]
        documents = [
            tuple(row)[1:]  # SQLite allocates this internal rowid on insert.
            for row in db.execute(
                "SELECT * FROM evidence_documents ORDER BY run_folder, document_name, usage"
            )
        ]
        meta = library_store.read_meta(db)
        del meta["publication_revision"]
        del meta["catalogue_built_at"]
        catalogue = json.loads(meta["catalogue_json"])
        del catalogue["built_at"]
        meta["catalogue_json"] = catalogue
        payloads = [library_store.get_run_payload(db, row["folder"]) for row in rows]
        return rows, payloads, documents, meta


def test_new_run_preserves_unchanged_downloads_and_matches_rebuild(tmp_path, monkeypatch):
    folders = [f"run-{i:03}" for i in range(100)]
    for folder in folders:
        make_run(tmp_path, folder, supplied=(f"{folder}.pdf",))
    update_library.publish(tmp_path)
    root = tmp_path / "library"
    before = {p: p.stat() for p in (root / "downloads").iterdir()}
    root_inode = root.stat().st_ino
    make_run(tmp_path, "f", as_of="2025-09-30", issuer_name="Another Northbridge spelling")
    staged = []
    original = update_library.handoff_zip

    def observed(stage, workspace, run, store):
        staged.append(run["folder"])
        return original(stage, workspace, run, store)

    monkeypatch.setattr(update_library, "handoff_zip", observed)
    update_library.publish(tmp_path)
    assert staged == ["f"]
    assert root.stat().st_ino == root_inode
    assert all(
        (p.stat().st_ino, p.stat().st_mtime_ns) == (info.st_ino, info.st_mtime_ns)
        for p, info in before.items()
    )
    incremental = contents(tmp_path)
    rows, payloads, _, _ = incremental
    assert [(row["folder"], row["latest"]) for row in rows] == [
        ("f", 1),
        *((folder, 0) for folder in folders),
    ]
    for payload in payloads:
        assert payload["run"]["issuerTerms"] == [
            "Another Northbridge spelling",
            "Northbridge Synthetic Group",
            "nbg",
        ]
    with database(tmp_path) as db:
        packed = dict(db.execute("SELECT folder, payload_zlib FROM run_payloads"))
    update_library.publish(tmp_path, rebuild=True)
    assert contents(tmp_path) == incremental
    with database(tmp_path) as db:
        assert dict(db.execute("SELECT folder, payload_zlib FROM run_payloads")) == packed


def test_cli_disables_legacy_and_missing_downloads_are_restored(tmp_path):
    make_run(tmp_path, "a")
    update_library.publish(tmp_path)
    folder = tmp_path / "library/downloads/a"
    archive = (folder / "handoffs.zip").read_bytes()
    shutil.rmtree(folder)
    assert update_library.main(["--workspace", str(tmp_path), "--no-legacy-data-js"]) == 0
    assert (folder / "handoffs.zip").read_bytes() == archive
    assert not (tmp_path / "library/data.js").exists()
    with database(tmp_path) as db:
        assert [r["folder"] for r in library_store.list_runs(db)] == ["a"]


@pytest.mark.parametrize(
    "name", ["library", "library.db", "downloads", "library.db-wal", "library.db-shm"]
)
def test_publication_paths_refuse_symlinks(tmp_path, name):
    root = tmp_path / "library"
    root.mkdir()
    target = root / name if name != "library" else root
    if target == root:
        root.rmdir()
    target.symlink_to(tmp_path / "missing")
    with pytest.raises(library_index.Refused):
        update_library.publish(tmp_path)


def test_event_change_invalidates_only_its_cache_and_removal_cascades(tmp_path):
    run = make_run(tmp_path, "a", supplied=("a.pdf",))
    make_run(tmp_path, "b", supplied=("b.pdf",))
    make_run(tmp_path, "c", supplied=("c.pdf",))
    update_library.publish(tmp_path)
    root = tmp_path / "library"
    with database(tmp_path) as db:
        old_rows = {row["folder"]: row for row in library_store.list_runs(db)}
    for folder, row in old_rows.items():
        keys = library_store.RunCacheKeys(*(row[key] for key in library_store.RunCacheKeys._fields))
        assert library_store.put_cached(
            root, folder, "test", extractor_version="1", keys=keys, payload={"folder": folder}
        )
    events = {"event": "module_started", "module": "CP-0", "at": "2025-04-01T10:00:00Z"}
    (run / "events.jsonl").write_text(json.dumps(events) + "\n")
    shutil.rmtree(tmp_path / "runs/c")
    update_library.publish(tmp_path)
    with database(tmp_path) as db:
        assert [row[0] for row in db.execute("SELECT folder FROM run_cache")] == ["b"]
        assert {row[0] for row in db.execute("SELECT folder FROM run_payloads")} == {"a", "b"}
        evidence = db.execute("SELECT run_folder FROM evidence_documents")
        assert {row[0] for row in evidence} == {"a", "b"}
        assert library_store.get_run_payload(db, "a")["run"]["record"]["timed"]
    assert not (root / "downloads/c").exists()


def test_revision_link_changes_without_staging_the_existing_run(tmp_path):
    current = make_run(tmp_path, "current")
    (current / "research").mkdir()
    (current / "research/attachments.json").write_text(
        json.dumps({"supersedes": "nbg-2024-12-31-credit_snapshot"})
    )
    update_library.publish(tmp_path)
    with database(tmp_path) as db:
        before = library_store.get_run_payload(db, "current")
        assert before["run"]["revisions"] == [
            {"word": "Supersedes", "id": "nbg-2024-12-31-credit_snapshot", "run": None}
        ]
    archive = tmp_path / "library/downloads/current/handoffs.zip"
    existing_inode = archive.stat().st_ino
    make_run(tmp_path, "earlier", as_of="2024-12-31")
    update_library.publish(tmp_path)
    with database(tmp_path) as db:
        after = library_store.get_run_payload(db, "current")
        assert after["run"]["revisions"] == [
            {"word": "Supersedes", "id": "nbg-2024-12-31-credit_snapshot", "run": "earlier"}
        ]
    assert archive.stat().st_ino == existing_inode


def test_failed_commit_restores_downloads_and_preserves_old_publication(tmp_path, monkeypatch):
    run = make_run(tmp_path, "a")
    make_run(tmp_path, "b")
    update_library.publish(tmp_path, write_legacy_data_js=True)
    root = tmp_path / "library"
    before = contents(tmp_path)
    archive = root / "downloads/a/handoffs.zip"
    stamp = archive.stat()
    legacy = (root / "data.js").read_bytes()
    (run / "events.jsonl").write_text(
        '{"event":"module_started","module":"CP-0","at":"2025-04-01T10:00:00Z"}\n'
    )
    shutil.rmtree(tmp_path / "runs/b")
    make_run(tmp_path, "c")

    def cannot_commit(*args, **kwargs):
        assert not (root / "downloads/c").exists()
        assert (root / "downloads/b/handoffs.zip").is_file()
        raise OSError("simulated commit failure")

    monkeypatch.setattr(library_store, "upsert_runs_atomic", cannot_commit)
    monkeypatch.setattr(update_library, "_exchange_directories", lambda *_: False)
    with pytest.raises(OSError, match="simulated commit failure"):
        update_library.publish(tmp_path)
    assert contents(tmp_path) == before
    assert archive.stat().st_ino == stamp.st_ino
    assert (root / "downloads/b/handoffs.zip").is_file()
    assert not (root / "downloads/c").exists()
    assert (root / "data.js").read_bytes() == legacy
    assert not list(root.glob(".downloads-stage-*"))


def test_rebuild_keeps_the_live_database_inode_and_recovers_an_invalid_database(tmp_path):
    make_run(tmp_path, "a")
    update_library.publish(tmp_path)
    file = tmp_path / "library/library.db"
    file_inode = file.stat().st_ino
    before = contents(tmp_path)
    with database(tmp_path) as reader:
        reader.execute("BEGIN")
        assert library_store.get_run_payload(reader, "a") is not None
        update_library.publish(tmp_path, rebuild=True)
        assert file.stat().st_ino == file_inode
        assert library_store.get_run_payload(reader, "a") is not None
    file.write_bytes(b"This is not SQLite.")
    update_library.publish(tmp_path)
    assert contents(tmp_path) == before


def test_partial_database_is_replaced_and_downloads_are_restored(tmp_path):
    make_run(tmp_path, "a")
    update_library.publish(tmp_path)
    root = tmp_path / "library"
    before = contents(tmp_path)
    with closing(sqlite3.connect(root / "library.db")) as db:
        db.execute("DROP TABLE runs")
    (root / "downloads/a/CP-1.md").unlink()
    update_library.publish(tmp_path)
    assert contents(tmp_path) == before
    assert (root / "downloads/a/CP-1.md").is_file()


def test_a_damaged_payload_is_rebuilt_when_legacy_export_needs_it(tmp_path):
    make_run(tmp_path, "a")
    update_library.publish(tmp_path)
    file = tmp_path / "library/library.db"
    inode = file.stat().st_ino
    before = contents(tmp_path)
    with closing(sqlite3.connect(file)) as db, db:
        db.execute("UPDATE run_payloads SET payload_zlib=? WHERE folder='a'", (b"damaged",))
    update_library.publish(tmp_path, write_legacy_data_js=True)
    assert file.stat().st_ino == inode
    assert contents(tmp_path) == before


def test_rebuild_removes_obsolete_library_entries_in_place(tmp_path):
    make_run(tmp_path, "a")
    update_library.publish(tmp_path)
    root = tmp_path / "library"
    stale = root / "stale.txt"
    stale.write_text("former static output")
    extra = root / "downloads/a/instructions/obsolete.md"
    extra.parent.mkdir(exist_ok=True)
    extra.write_text("former instruction")
    identities = [p.stat().st_ino for p in (root, root / "library.db")]
    update_library.publish(tmp_path, rebuild=True)
    assert [p.stat().st_ino for p in (root, root / "library.db")] == identities
    assert not stale.exists() and not extra.exists()


def test_run_download_path_refuses_a_dangling_symlink(tmp_path):
    make_run(tmp_path, "a")
    root = tmp_path / "library/downloads"
    root.mkdir(parents=True)
    (root / "a").symlink_to(tmp_path / "missing")
    with pytest.raises(library_index.Refused, match="not a run download folder"):
        update_library.publish(tmp_path)


def test_replacing_a_live_download_keeps_it_visible_after_commit(tmp_path, monkeypatch):
    run = make_run(tmp_path, "a")
    update_library.publish(tmp_path)
    root = tmp_path / "library"
    live = root / "downloads/a/CP-1.md"
    original = live.read_bytes()
    with database(tmp_path) as db:
        revision = library_store.get_publication_state(db).revision
    shutil.rmtree(run)
    make_run(tmp_path, "a", cp1_extra="\nDifferent verified bytes.\n")
    replace = update_library.os.replace
    observed = []

    def observe(staged, dest):
        if dest == live:
            with database(tmp_path) as db:
                assert library_store.get_publication_state(db).revision == revision + 1
            assert live.read_bytes() == original
            observed.append(staged.read_bytes())
        return replace(staged, dest)

    monkeypatch.setattr(update_library.os, "replace", observe)
    update_library.publish(tmp_path)
    assert observed == [live.read_bytes()]
    assert b"Different verified bytes." in observed[0]


def test_method_or_visual_change_forces_full_rebuild(tmp_path, monkeypatch):
    make_run(tmp_path, "a")
    update_library.publish(tmp_path)
    with database(tmp_path) as db:
        before = library_store.read_meta(db)
    archive = tmp_path / "library/downloads/a/handoffs.zip"
    a = archive.stat().st_ino
    monkeypatch.setattr(library_index, "current_method", lambda: method(" Updated."))
    update_library.publish(tmp_path)
    b = archive.stat().st_ino
    assert a != b
    monkeypatch.setattr(update_library, "visual_catalogue", lambda: [{"id": "visual-change"}])
    update_library.publish(tmp_path)
    assert archive.stat().st_ino != b
    with database(tmp_path) as db:
        after = library_store.read_meta(db)
        assert before["method_specs_digest"] != after["method_specs_digest"]
        assert before["visuals_sha256"] != after["visuals_sha256"]


def test_export_matches_the_standalone_legacy_builder(tmp_path, monkeypatch):
    import deploy_workflow.credit_os_catalogue as cat

    monkeypatch.setattr(cat, "datetime", FixedClock)
    make_run(tmp_path, "a")
    make_run(tmp_path, "b", issuer_id="elm", issuer_name="Elmstead")
    update_library.publish(tmp_path, write_legacy_data_js=True)
    target = tmp_path / "library"
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    library = library_index.build_library(tmp_path, target)
    update_library.build_into(legacy, tmp_path, library)
    assert (target / "data.js").read_bytes() == (legacy / "data.js").read_bytes()


def test_unc_workspace_is_refused_before_opening_publication():
    from pathlib import Path

    with pytest.raises(library_index.Refused, match="requires a local path"):
        update_library.publish(Path("//server/share"))


def test_cleanup_failure_does_not_hide_a_staging_refusal(tmp_path, monkeypatch, caplog):
    make_run(tmp_path, "a")

    def refused(*args):
        raise library_index.Refused("run changed during staging")

    def cleanup_failed(*args):
        raise OSError("simulated cleanup failure")

    monkeypatch.setattr(update_library, "_stage_downloads", refused)
    monkeypatch.setattr(update_library, "remove_folder", cleanup_failed)
    with pytest.raises(library_index.Refused, match="run changed during staging"):
        update_library.publish(tmp_path)
    assert "Could not remove staging" in caplog.text
    assert not (tmp_path / "library/library.db").exists()


def _raw_publication(workspace):
    """Compare the original rows, including BLOBs, Evidence IDs and publication identity."""
    with database(workspace) as db:
        return (
            list(db.execute("SELECT * FROM meta ORDER BY key")),
            list(db.execute("SELECT * FROM runs ORDER BY folder")),
            list(db.execute("SELECT * FROM run_payloads ORDER BY folder")),
            list(db.execute("SELECT * FROM evidence_documents ORDER BY id")),
            list(db.execute("SELECT * FROM run_cache ORDER BY folder, cache_kind")),
        )


def _download_tree(root):
    return {
        p.relative_to(root): None if p.is_dir() else p.read_bytes()
        for p in (root / "downloads").rglob("*")
    }


def test_download_replace_permission_error_rolls_back_db_and_downloads(tmp_path, monkeypatch):
    run = make_run(tmp_path, "a", supplied=("a.pdf",))
    make_run(tmp_path, "b", supplied=("b.pdf",))
    update_library.publish(tmp_path, write_legacy_data_js=True)
    root = tmp_path / "library"
    with database(tmp_path) as db:
        rows = library_store.list_runs(db)
    for row in rows:
        keys = library_store.RunCacheKeys(*(row[key] for key in library_store.RunCacheKeys._fields))
        assert library_store.put_cached(
            root, row["folder"], "test", extractor_version="1", keys=keys, payload={"saved": True}
        )
    before, downloads = _raw_publication(tmp_path), _download_tree(root)
    legacy = (root / "data.js").read_bytes()
    inode = library_store.db_path(root).stat().st_ino
    shutil.rmtree(run)
    shutil.rmtree(tmp_path / "runs/b")
    make_run(tmp_path, "a", cp0_extra="\nUpdated CP-0.\n", cp1_extra="\nUpdated CP-1.\n")
    make_run(tmp_path, "c")
    replace = update_library.os.replace
    locked = root / "downloads/a/CP-1.md"
    attempts = []

    def blocked(src, dest):
        if dest == locked:
            attempts.append(src)
            assert b"Updated CP-0." in (dest.parent / "CP-0.md").read_bytes()
            with database(tmp_path) as db:
                assert set(library_store.list_run_folders(db)) == {"a", "c"}
            raise PermissionError("CP-1 is locked")
        return replace(src, dest)

    with monkeypatch.context() as fault:
        fault.setattr(update_library.os, "replace", blocked)
        with pytest.raises(PermissionError, match="CP-1 is locked"):
            update_library.publish(tmp_path)
    assert len(attempts) == 1
    assert _raw_publication(tmp_path) == before
    assert library_store.db_path(root).stat().st_ino == inode
    assert _download_tree(root) == downloads
    assert (root / "data.js").read_bytes() == legacy
    assert not list(root.glob(".downloads-stage-*"))

    update_library.publish(tmp_path)
    with database(tmp_path) as db:
        assert set(library_store.list_run_folders(db)) == {"a", "c"}
        assert not list(db.execute("SELECT folder FROM run_cache"))
    assert b"Updated CP-1." in locked.read_bytes()
    assert not (root / "downloads/b").exists()
    assert (root / "downloads/c/handoffs.zip").is_file()


@pytest.mark.parametrize("state", ["rebuild", "initial", "corrupt"])
def test_rebuild_and_initial_download_replace_permission_error_stay_consistent(
    tmp_path, monkeypatch, state
):
    run = make_run(tmp_path, "a", supplied=("a.pdf",))
    update_library.publish(tmp_path, write_legacy_data_js=True)
    root = tmp_path / "library"
    path = library_store.db_path(root)
    if state == "initial":  # The old publication consists of downloads and data.js only.
        path.unlink()
    if state == "corrupt":
        path.write_bytes(b"Invalid database header")
    original_db = _raw_publication(tmp_path) if state == "rebuild" else None
    original_db_bytes = path.read_bytes() if state == "corrupt" else None
    downloads, legacy = _download_tree(root), (root / "data.js").read_bytes()
    shutil.rmtree(run)
    make_run(tmp_path, "a", cp0_extra="\nUpdated CP-0.\n")
    replace = update_library.os.replace

    def blocked(src, dest):
        if dest == root / "downloads/a/CP-1.md":
            raise PermissionError("CP-1 is locked")
        return replace(src, dest)

    with monkeypatch.context() as fault:
        fault.setattr(update_library.os, "replace", blocked)
        with pytest.raises(PermissionError, match="CP-1 is locked"):
            update_library.publish(tmp_path, rebuild=state == "rebuild")
    if state == "rebuild":
        assert _raw_publication(tmp_path) == original_db
    elif state == "corrupt":
        assert path.read_bytes() == original_db_bytes
    else:
        assert not path.exists()
    assert _download_tree(root) == downloads
    assert (root / "data.js").read_bytes() == legacy
    assert not list(root.glob(".downloads-stage-*"))


@pytest.mark.parametrize("name", ["CP-1.md", "handoffs.zip", "stray.md", "instructions/CP-0.md"])
def test_tampered_staged_download_is_refused_before_commit(tmp_path, monkeypatch, name):
    run = make_run(tmp_path, "a")
    update_library.publish(tmp_path, write_legacy_data_js=True)
    root = tmp_path / "library"
    before, downloads = _raw_publication(tmp_path), _download_tree(root)
    legacy = (root / "data.js").read_bytes()
    shutil.rmtree(run)
    run = make_run(tmp_path, "a", cp1_extra="\nUpdated CP-1.\n")
    stage_downloads = update_library._stage_downloads

    def tamper(stage, *args):
        stage_downloads(stage, *args)
        (stage / "downloads/a" / name).write_bytes(b"foreign bytes")

    with monkeypatch.context() as fault:
        fault.setattr(update_library, "_stage_downloads", tamper)
        with pytest.raises(library_index.Refused):
            update_library.publish(tmp_path)
    assert _raw_publication(tmp_path) == before
    assert _download_tree(root) == downloads
    assert (root / "data.js").read_bytes() == legacy
    assert not list(root.glob(".downloads-stage-*"))

    update_library.publish(tmp_path)
    (original,) = run.glob("deliveries/*/CP-1.md")
    assert (root / "downloads/a/CP-1.md").read_bytes() == original.read_bytes()
    assert not (root / "downloads/a/stray.md").exists()


def test_data_js_replace_permission_error_rolls_back_db_and_downloads(tmp_path, monkeypatch):
    run = make_run(tmp_path, "a", supplied=("a.pdf",))
    make_run(tmp_path, "b", supplied=("b.pdf",), as_of="2025-09-30")
    update_library.publish(tmp_path, write_legacy_data_js=True)
    root = tmp_path / "library"
    obsolete = root / "downloads/a/obsolete"
    (obsolete / "empty").mkdir(parents=True)
    (obsolete / "old.md").write_bytes(b"Previous publication bytes")
    before, downloads = _raw_publication(tmp_path), _download_tree(root)
    with database(tmp_path) as db:
        assert db.execute("SELECT latest FROM runs WHERE folder='b'").fetchone()[0] == 1
    legacy = (root / "data.js").read_bytes()
    shutil.rmtree(run)
    make_run(tmp_path, "a", cp1_extra="\nUpdated CP-1.\n")
    make_run(tmp_path, "c", as_of="2026-01-01")
    replace = update_library.os.replace

    def blocked(src, dest):
        if dest == root / "data.js":
            assert (root / "downloads/c/handoffs.zip").is_file()
            assert not obsolete.exists()
            with database(tmp_path) as db:
                assert db.execute("SELECT latest FROM runs WHERE folder='b'").fetchone()[0] == 0
            raise PermissionError("data.js is locked")
        return replace(src, dest)

    monkeypatch.setattr(update_library.os, "replace", blocked)
    with pytest.raises(PermissionError, match="data.js is locked"):
        update_library.publish(tmp_path, write_legacy_data_js=True)
    assert _raw_publication(tmp_path) == before
    assert _download_tree(root) == downloads
    assert (root / "data.js").read_bytes() == legacy
    assert not list(root.glob(".downloads-stage-*"))


@pytest.mark.parametrize("write_legacy", [True, False])
def test_initial_database_replace_failure_restores_legacy_and_downloads(
    tmp_path, monkeypatch, write_legacy
):
    run = make_run(tmp_path, "a")
    update_library.publish(tmp_path, write_legacy_data_js=True)
    root = tmp_path / "library"
    db_path = library_store.db_path(root)
    db_path.unlink()
    downloads, legacy = _download_tree(root), (root / "data.js").read_bytes()
    shutil.rmtree(run)
    make_run(tmp_path, "a", cp1_extra="\nUpdated CP-1.\n")
    replace = update_library.os.replace

    def blocked(src, dest):
        if dest == db_path:
            assert b"Updated CP-1." in (root / "downloads/a/CP-1.md").read_bytes()
            if write_legacy:
                assert (root / "data.js").read_bytes() != legacy
            else:
                assert not (root / "data.js").exists()
            raise PermissionError("library.db is locked")
        return replace(src, dest)

    monkeypatch.setattr(update_library.os, "replace", blocked)
    with pytest.raises(PermissionError, match="library.db is locked"):
        update_library.publish(tmp_path, write_legacy_data_js=write_legacy)
    assert not db_path.exists()
    assert _download_tree(root) == downloads
    assert (root / "data.js").read_bytes() == legacy
    assert not list(root.glob(".downloads-stage-*"))


@pytest.mark.parametrize("bad_hashes", ["missing", None, ["CP-0.md"], {"CP-0.md": 0}])
def test_malformed_download_hashes_rebuild_the_publication(tmp_path, bad_hashes):
    make_run(tmp_path, "a")
    update_library.publish(tmp_path)
    root = tmp_path / "library"
    with closing(library_store.open_db(root)) as db:
        summary = json.loads(db.execute("SELECT run_summary_json FROM runs").fetchone()[0])
        expected = summary["_publisher"]["download_hashes"]
        if bad_hashes == "missing":
            del summary["_publisher"]["download_hashes"]
        else:
            summary["_publisher"]["download_hashes"] = bad_hashes
        db.execute("UPDATE runs SET run_summary_json=?", (json.dumps(summary),))

    assert [run["id"] for run in update_library.publish(tmp_path).runs] == ["a"]
    with database(tmp_path) as db:
        summary = json.loads(db.execute("SELECT run_summary_json FROM runs").fetchone()[0])
        assert summary["_publisher"]["download_hashes"] == expected


def test_extended_sqlite_corrupt_errorcode_triggers_rebuild(tmp_path, monkeypatch):
    make_run(tmp_path, "a")
    update_library.publish(tmp_path)
    before = contents(tmp_path)
    real_open = library_store.open_db
    target = tmp_path / "library"
    triggered = False

    def corrupt_index_open(directory, *args, **kwargs):
        nonlocal triggered
        if not triggered and directory == target:
            triggered = True
            err = sqlite3.DatabaseError("database disk image is malformed")
            err.sqlite_errorcode = 779  # SQLITE_CORRUPT_INDEX (extended code for SQLITE_CORRUPT)
            raise library_store.LibraryStoreError("Could not open the library publication") from err
        return real_open(directory, *args, **kwargs)

    monkeypatch.setattr(library_store, "open_db", corrupt_index_open)
    update_library.publish(tmp_path)
    assert triggered
    assert contents(tmp_path) == before


def test_publisher_digest_tracks_methodology_json(tmp_path, monkeypatch):
    import deploy_vii

    pkg = tmp_path / "deploy_vii"
    shutil.copytree(Path(deploy_vii.__file__).parent, pkg)
    monkeypatch.setattr(update_library.deploy_vii, "__file__", str(pkg / "__init__.py"))
    before = update_library._publisher_digest()
    method_file = pkg / "methodology.json"
    method_file.write_bytes(method_file.read_bytes() + b"\n")
    assert update_library._publisher_digest() != before
