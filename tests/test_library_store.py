"""Store contract examples with expected values independent of store calculations."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import stat
import zlib
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from deploy_workflow.credit_os import library_store as store
from react_frontend import library as react_library
from react_frontend import sources as react_sources
from react_frontend.library_evidence import _matches_evidence

KEYS = store.RunCacheKeys("d" * 64, "a" * 64, "b" * 64, "c" * 64)
SHA = "abc0" * 16


@pytest.fixture
def db(tmp_path: Path):
    with closing(store.open_db(tmp_path / "library", create=True)) as conn:
        yield conn


def _run(
    folder: str,
    date: str | None = "2026-06-30",
    *,
    key: str = "EXACT-Key",
    issuer: str = "Straße & Söhne",
    docs: tuple[store.EvidenceDocument, ...] = (),
) -> store.RunWrite:
    return store.RunWrite(
        row={
            "folder": folder,
            "run_id": folder,
            "run_key": "run:" + folder,
            "issuer_key": key,
            "issuer_name": issuer,
            "as_of": date,
            "publication_verified": 1,
            "latest": 0,
            "delivery_sha256": KEYS.delivery_sha256,
            "workflow_sha256": KEYS.workflow_sha256,
            "completion_sha256": KEYS.completion_sha256,
            "run_fingerprint_sha256": KEYS.run_fingerprint_sha256,
            "catalogue_json": '{"name":"Straße & Söhne"}',
            "run_summary_json": '{"latest":false}',
            "not_assessable_json": "[]",
            "delivered_with_gaps_json": "[]",
            "updated_at": "2026-12-14T09:00:00Z",
        },
        payload={
            "run": {"folder": folder},
            "handoffs": {"digest": "£12,650m"},
            "inputs": [0, None],
        },
        evidence_documents=docs,
    )


def _doc(
    name: str = "quarterly.pdf", *, dtype: str = "File", source: str = "Desk"
) -> store.EvidenceDocument:
    return store.EvidenceDocument(
        name, dtype, source, "used", "/report/issuer#evidence", "2026-03-31", ("CP-1",), SHA
    )


def test_initial_schema_and_publication_state(db: sqlite3.Connection) -> None:
    assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert db.execute("PRAGMA synchronous").fetchone()[0] == 1
    assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert db.execute("PRAGMA busy_timeout").fetchone()[0] == 30000
    assert store.read_meta(db) == {
        "schema_version": "1",
        "made_by": "credit-os-library/1",
        "publication_revision": "0",
        "publication_digest": hashlib.sha256(b'[[],["","","[]","[]"]]').hexdigest(),
        "method_specs_digest": "",
        "visuals_sha256": "",
        "preview_json": "null",
        "excluded_json": "[]",
        "issues_json": "[]",
        "visuals_json": "{}",
        "models_json": "[]",
        "pins_json": "[]",
        "catalogue_sources_json": "[]",
    }
    schema = db.execute("SELECT name FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*'")
    assert {row[0] for row in schema} == {
        "meta",
        "runs",
        "run_payloads",
        "evidence_documents",
        "run_cache",
        "idx_runs_issuer_as_of",
        "idx_runs_as_of_folder",
        "idx_runs_run_key",
        "idx_ev_sort",
        "idx_ev_folder",
        "idx_ev_issuer",
        "idx_ev_type",
        "idx_ev_source",
    }


@pytest.mark.parametrize("key", ["made_by", "schema_version"])
@pytest.mark.parametrize("read_only", [False, True])
def test_refuses_wrong_markers(tmp_path: Path, key: str, read_only: bool) -> None:
    with closing(store.open_db(tmp_path, create=True)) as db:
        db.execute("UPDATE meta SET value='wrong' WHERE key=?", (key,))
    with pytest.raises(store.LibraryStoreError, match="maker or schema"):
        store.open_db(tmp_path, create=True, read_only=read_only)


@pytest.mark.parametrize("schema", ["VACUUM", "CREATE TABLE unrelated(secret TEXT)"])
def test_refuses_foreign_database_before_setting_wal(tmp_path: Path, schema: str) -> None:
    path = tmp_path / "library.db"
    with closing(sqlite3.connect(path)) as foreign:
        foreign.execute(schema)
    before = path.read_bytes()
    with pytest.raises(store.LibraryStoreError):
        store.open_db(tmp_path, create=True)
    assert path.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["library.db"]


def test_read_only_connection_cannot_create_or_change_publication(tmp_path: Path) -> None:
    library = tmp_path / "library"
    with pytest.raises(store.LibraryStoreError):
        store.open_db(library, create=True, read_only=True)
    assert not library.exists()
    with closing(store.open_db(library, create=True)) as writer:
        state = store.rebuild_atomic(writer, runs=[_run("run")], meta_updates={})
        path = library / "library.db"
        wal = library / "library.db-wal"
        before = path.read_bytes(), wal.read_bytes()
        with closing(store.open_db(library, read_only=True)) as reader:
            assert store.get_publication_state(reader) == state
            assert reader.execute("PRAGMA busy_timeout").fetchone()[0] == 30000
            with pytest.raises(sqlite3.OperationalError, match="readonly"):
                reader.execute("DELETE FROM runs")
        assert (path.read_bytes(), wal.read_bytes()) == before
    with closing(store.open_db(library, read_only=True)) as reader:
        assert store.list_run_folders(reader) == ["run"]


@pytest.mark.skipif(os.name == "nt", reason="POSIX directory permissions")
def test_cold_read_only_open_creates_no_sidecars(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    library = tmp_path / "library"
    with closing(store.open_db(library, create=True)) as writer:
        store.rebuild_atomic(writer, runs=[_run("cold-run")], meta_updates={})
    before = (library / "library.db").read_bytes()
    assert sorted(p.name for p in library.iterdir()) == ["library.db"]
    library.chmod(0o555)
    try:
        if os.access(library, os.W_OK):
            # A privileged test process can write through 0555.
            monkeypatch.setattr(os, "access", lambda *_: False)
        with closing(store.open_db(library, read_only=True)) as reader:
            assert store.list_run_folders(reader) == ["cold-run"]
            assert sorted(p.name for p in library.iterdir()) == ["library.db"]
        assert sorted(p.name for p in library.iterdir()) == ["library.db"]
        assert (library / "library.db").read_bytes() == before
    finally:
        library.chmod(0o755)


def test_immutable_open_requires_a_checkpointed_publication(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path, create=True)) as writer:
        store.rebuild_atomic(writer, runs=[_run("checkpointed")], meta_updates={})
        assert (tmp_path / "library.db-wal").stat().st_size > 0
        with pytest.raises(store.LibraryStoreError, match="sidecars"):
            store.open_db(tmp_path, immutable=True)
    with closing(store.open_db(tmp_path, immutable=True)) as reader:
        assert store.list_run_folders(reader) == ["checkpointed"]
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            reader.execute("DELETE FROM runs")
        assert sorted(p.name for p in tmp_path.iterdir()) == ["library.db"]


@pytest.mark.skipif(os.name == "nt", reason="POSIX file permissions")
def test_create_sets_shared_modes_and_preserves_existing_modes(tmp_path: Path) -> None:
    library = tmp_path / "library"
    path = library / "library.db"
    original_umask = os.umask(0o077)
    try:
        with closing(store.open_db(library, create=True)) as writer:
            store.rebuild_atomic(writer, runs=[_run("shared")], meta_updates={})
            assert stat.S_IMODE(library.stat().st_mode) == 0o755
            for name in ("library.db", "library.db-wal", "library.db-shm"):
                assert stat.S_IMODE((library / name).stat().st_mode) == 0o644
        library.chmod(0o750)
        path.chmod(0o640)
        with closing(store.open_db(library, create=True)) as writer:
            assert store.list_run_folders(writer) == ["shared"]
            assert stat.S_IMODE(library.stat().st_mode) == 0o750
            assert stat.S_IMODE(path.stat().st_mode) == 0o640
    finally:
        os.umask(original_umask)


@pytest.mark.parametrize("path", [r"\\server\share\library", "//server/share/library"])
def test_unc_is_refused_before_resolve(path: str) -> None:
    with pytest.raises(store.LibraryStoreError, match="local path"):
        store.validate_local_library_dir(Path(path))


@pytest.mark.parametrize("drive", [1, 4])
def test_windows_refuses_nonlocal_drive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, drive: int
) -> None:
    calls = []

    def drive_type(root: str) -> int:
        calls.append(root)
        return drive

    monkeypatch.setattr(store, "_IS_WINDOWS", True)
    loader = SimpleNamespace(kernel32=SimpleNamespace(GetDriveTypeW=drive_type))
    monkeypatch.setattr(store.ctypes, "windll", loader, raising=False)
    with pytest.raises(store.LibraryStoreError, match="local Windows drive"):
        store.validate_local_library_dir(tmp_path)
    assert len(calls) == 1 and calls[0].endswith("\\")


@pytest.mark.parametrize(
    "child",
    ["", "library.db", "library.db-wal", "library.db-shm", "library.db-journal", "downloads"],
)
def test_refuses_links_even_when_dangling(tmp_path: Path, child: str) -> None:
    library = tmp_path / "library"
    path = library / child
    if child:
        library.mkdir()
    path.symlink_to(tmp_path / "missing", target_is_directory=child in {"", "downloads"})
    with pytest.raises(store.LibraryStoreError, match="Invalid library publication path"):
        store.open_db(library, create=True)
    with pytest.raises(store.LibraryStoreError, match="Invalid library publication path"):
        store.open_db(library, read_only=True)
    assert not (tmp_path / "missing").exists()


def test_refuses_junction(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    monkeypatch.setattr(Path, "is_junction", lambda path: path == downloads)
    with pytest.raises(store.LibraryStoreError, match="Invalid library publication path"):
        store.validate_local_library_dir(tmp_path)


def test_concurrent_initializers_agree(tmp_path: Path) -> None:
    library = tmp_path / "publication #1"

    def read_revision(_: int) -> tuple[int, str]:
        with closing(store.open_db(library, create=True)) as db:
            return store.get_publication_state(db).revision, db.execute(
                "PRAGMA journal_mode"
            ).fetchone()[0]

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(read_revision, range(8))) == [(0, "wal")] * 8


def test_incremental_refresh_and_cascade_match_rebuild(tmp_path: Path) -> None:
    now = _run("newest", "2026-09-30", docs=(_doc("new.pdf"),))
    kept = _run("retained", docs=(_doc(),))
    removed = _run("removed", docs=(_doc("removed.pdf"),))
    patch = store.RunSummaryPatch(
        "retained", "reclassified", "Neu Straße", 1, 2, "{}", '{"latest":true}'
    )
    target = tmp_path / "library"
    meta = {"method_specs_digest": "method", "visuals_sha256": "visual", "issues_json": '["gap"]'}
    with closing(store.open_db(target, create=True)) as db:
        one = store.upsert_runs_atomic(
            db, upserts=[removed, kept], remove_folders=(), meta_updates={}
        )
        for folder in ("retained", "removed"):
            assert store.put_cached(
                target, folder, "v2", extractor_version="1", keys=KEYS, payload=[1]
            )
        two = store.upsert_runs_atomic(
            db,
            upserts=[now],
            remove_folders=["removed"],
            meta_updates=meta,
            refresh_run_summaries=[patch],
        )
        payload = store.get_run_payload(db, "retained")
        assert payload == kept.payload
        assert store.get_run_payload(db, "removed") is None
        assert store.get_cached(
            db, "retained", "v2", extractor_version="1", expected_keys=KEYS
        ) == [1]
        assert db.execute("SELECT folder FROM run_cache").fetchall()[0][0] == "retained"
        assert db.execute("SELECT count(*) FROM run_cache").fetchone()[0] == 1
        assert store.query_evidence(db, q="reclassified")["totalCount"] == 1
        assert store.query_evidence(db, q="Neu STRASSE")["totalCount"] == 1
        assert store.query_evidence(db, q="Söhne")["totalCount"] == 1
        assert (one.revision, two.revision) == (1, 2)
        assert re.fullmatch(r"[0-9a-f]{64}", two.digest)
        assert (two.method_specs_digest, two.visuals_sha256) == ("method", "visual")
        saved_rows, saved_docs = store.list_runs(db), store.query_evidence(db)
        assert [row["folder"] for row in saved_rows] == ["newest", "retained"]
        assert (saved_rows[1]["latest"], saved_rows[1]["latest_shared_with"]) == (1, 2)
        assert saved_rows[1]["run_summary_json"] == '{"latest":true}'
        assert saved_docs["totalCount"] == 2
        kept.row.update(
            issuer_key="reclassified",
            issuer_name="Neu Straße",
            latest=1,
            latest_shared_with=2,
            catalogue_json="{}",
            run_summary_json='{"latest":true}',
        )
        three = store.rebuild_atomic(db, runs=[now, kept], meta_updates=meta)
        assert store.list_runs(db) == saved_rows
        assert store.query_evidence(db) == saved_docs
        assert store.get_run_payload(db, "retained") == payload
        assert three.revision == 3 and three.digest == two.digest
        assert db.execute("SELECT count(*) FROM run_cache").fetchone()[0] == 0


@pytest.mark.parametrize(
    "key", ["method_specs_digest", "visuals_sha256", "excluded_json", "issues_json"]
)
def test_digest_includes_each_global_input(db: sqlite3.Connection, key: str) -> None:
    initial = store.get_publication_state(db)
    state = store.rebuild_atomic(db, runs=[], meta_updates={key: '["new"]'})
    assert state.digest != initial.digest
    assert state.revision == 1


def test_failed_publication_rolls_back_all_changes(db: sqlite3.Connection) -> None:
    state = store.rebuild_atomic(db, runs=[_run("kept", docs=(_doc(),))], meta_updates={})
    bad = _run("bad")
    bad.row["latest"] = 2
    with pytest.raises(sqlite3.IntegrityError):
        store.upsert_runs_atomic(
            db,
            upserts=[_run("valid"), bad],
            remove_folders=["kept"],
            meta_updates={},
        )
    with pytest.raises(store.LibraryStoreError, match="managed"):
        store.rebuild_atomic(db, runs=[], meta_updates={"publication_revision": "0"})
    with pytest.raises(store.LibraryStoreError, match="missing publication"):
        store.upsert_runs_atomic(
            db,
            upserts=[],
            remove_folders=["kept"],
            meta_updates={},
            refresh_run_summaries=[
                store.RunSummaryPatch("missing", "key", "Name", 1, 0, "{}", "{}")
            ],
        )
    assert store.list_run_folders(db) == ["kept"]
    assert store.get_run_payload(db, "kept") == _run("kept").payload
    assert store.query_evidence(db)["totalCount"] == 1
    assert store.get_publication_state(db) == state


def test_reader_keeps_snapshot_across_commit(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path, create=True)) as writer:
        store.rebuild_atomic(writer, runs=[_run("old")], meta_updates={})
        with closing(store.open_db(tmp_path, read_only=True)) as reader:
            reader.execute("BEGIN")
            assert store.list_run_folders(reader) == ["old"]
            state = store.rebuild_atomic(writer, runs=[_run("new")], meta_updates={})
            assert store.list_run_folders(reader) == ["old"]
            assert store.get_run_row(reader, "new") is None
            reader.execute("COMMIT")
            assert store.list_run_folders(reader) == ["new"]
            assert store.get_publication_state(reader) == state


@pytest.fixture
def evidence(db: sqlite3.Connection) -> sqlite3.Connection:
    writes = [
        _run("z-tie", docs=(_doc("A_2026.pdf"),)),
        _run("a-tie", docs=(_doc("a_2026.PDF"), _doc("100% – Straße"), _doc("Zeta"))),
        _run(
            "middle",
            "2026-02-28",
            issuer="Ångström",
            key="angstrom",
            docs=(_doc("Budget.xlsx", dtype="Sheet", source="Uploaded"),),
        ),
        _run("no-date", None, docs=(_doc("unknown"),)),
        _run("bad-date", "2026-02-30", docs=(_doc("invalid"),)),
        _run("hidden", "2026-12-31", docs=(_doc(dtype="Hidden", source="Hidden"),)),
        _run("café.1", "2026-12-31", key="unreadable", docs=(_doc(dtype="Other"),)),
    ]
    store.rebuild_atomic(db, runs=writes, meta_updates={})
    return db


def test_evidence_page_and_unfiltered_admitted_facets(evidence: sqlite3.Connection) -> None:
    exclusions = {"exclude_folders": ["hidden"], "exclude_unreadable_stems": ["CAFE\u0301.1"]}
    page = store.query_evidence(evidence, limit=5, offset=1, **exclusions)
    assert page["totalCount"] == 7
    assert [(r["runFolder"], r["documentName"]) for r in page["documents"]] == [
        ("a-tie", "a_2026.PDF"),
        ("z-tie", "A_2026.pdf"),
        ("a-tie", "Zeta"),
        ("middle", "Budget.xlsx"),
        ("bad-date", "invalid"),
    ]
    assert page["documents"][0] == {
        "date": "2026-03-31",
        "documentName": "a_2026.PDF",
        "issuerKey": "EXACT-Key",
        "issuerName": "Straße & Söhne",
        "documentType": "File",
        "runAsOf": "2026-06-30",
        "runFolder": "a-tie",
        "source": "Desk",
        "usage": "used",
        "readBy": ["CP-1"],
        "evidenceUrl": "/report/issuer#evidence",
        "sha256": SHA,
    }
    expected_facets = {
        "documentTypes": ["File", "Sheet"],
        "sources": ["Desk", "Uploaded"],
        "issuers": [
            {"issuerKey": "EXACT-Key", "issuerName": "Straße & Söhne"},
            {"issuerKey": "angstrom", "issuerName": "Ångström"},
        ],
    }
    assert page["facets"] == expected_facets
    off_page = store.query_evidence(evidence, q="100%", offset=1, **exclusions)
    assert off_page == {"documents": [], "totalCount": 1, "facets": expected_facets}
    assert store.list_run_folders(evidence, **exclusions) == [
        "a-tie",
        "z-tie",
        "bad-date",
        "middle",
        "no-date",
    ]
    assert [r["folder"] for r in store.list_runs(evidence, **exclusions)] == store.list_run_folders(
        evidence, **exclusions
    )


@pytest.mark.parametrize(
    ("filters", "count"),
    [
        ({"q": "% "}, 1),
        ({"q": "_"}, 2),
        ({"q": "100% – STRASSE"}, 1),
        ({"q": "file desk"}, 0),
        ({"issuer": "EXACT-Key"}, 7),
        ({"issuer": "exact-key"}, 0),
        ({"issuer": " STRASSE & SÖHNE "}, 8),
        ({"issuer_key": "exact-key"}, 0),
        (
            {
                "issuer_key": "EXACT-Key",
                "source": " Desk ",
                "document_type": "fILE",
                "run_folder": "z-tie",
            },
            1,
        ),
        ({"run_folder": "no-date"}, 1),
    ],
)
def test_evidence_query_fields(
    evidence: sqlite3.Connection, filters: dict[str, str], count: int
) -> None:
    assert store.query_evidence(evidence, **filters)["totalCount"] == count


@pytest.mark.parametrize("query", ["used", "abc0abc0"])
@pytest.mark.parametrize("refresh", [False, True])
def test_evidence_search_excludes_usage_and_sha(
    db: sqlite3.Connection, query: str, refresh: bool
) -> None:
    store.rebuild_atomic(db, runs=[_run("evidence", docs=(_doc(),))], meta_updates={})
    if refresh:
        patch = store.RunSummaryPatch("evidence", "new-key", "New issuer", 1, 0, "{}", "{}")
        store.upsert_runs_atomic(
            db, upserts=(), remove_folders=(), meta_updates={}, refresh_run_summaries=[patch]
        )
    [document] = store.query_evidence(db)["documents"]
    assert document["issuerName"] == ("New issuer" if refresh else "Straße & Söhne")
    assert document["usage"] == "used" and document["sha256"] == SHA
    assert not _matches_evidence(document, {"q": query})
    assert store.query_evidence(db, q=query)["totalCount"] == 0


def test_evidence_document_omits_missing_sha(db: sqlite3.Connection) -> None:
    document = store.EvidenceDocument("unhashed.pdf", "File", "Desk", "used", "/evidence")
    store.rebuild_atomic(db, runs=[_run("evidence", docs=(document,))], meta_updates={})
    [result] = store.query_evidence(db)["documents"]
    assert result["documentName"] == "unhashed.pdf"
    assert "sha256" not in result


@pytest.mark.parametrize("changed_hash", [*KEYS._fields])
def test_cache_miss_and_invalidation_for_each_identity_hash(
    tmp_path: Path, changed_hash: str
) -> None:
    target = tmp_path / "library"
    with closing(store.open_db(target, create=True)) as db:
        run = _run("folder")
        store.rebuild_atomic(db, runs=[run], meta_updates={})
        result = {"zero": 0, "missing": None}
        assert store.put_cached(
            target, "folder", "v2", extractor_version="A", keys=KEYS, payload=result
        )
        assert (
            store.get_cached(db, "folder", "v2", extractor_version="A", expected_keys=KEYS)
            == result
        )
        assert (
            store.get_cached(db, "folder", "v2", extractor_version="B", expected_keys=KEYS) is None
        )
        changed = KEYS._replace(**{changed_hash: "f" * 64})
        assert (
            store.get_cached(db, "folder", "v2", extractor_version="A", expected_keys=changed)
            is None
        )
        assert not store.put_cached(
            target, "folder", "v2", extractor_version="A", keys=changed, payload=result
        )
        store.upsert_runs_atomic(db, upserts=[run], remove_folders=[], meta_updates={})
        assert (
            store.get_cached(db, "folder", "v2", extractor_version="A", expected_keys=KEYS)
            == result
        )
        run.row.update(dict(zip(KEYS._fields, changed, strict=True)))
        store.upsert_runs_atomic(db, upserts=[run], remove_folders=[], meta_updates={})
        assert (
            store.get_cached(db, "folder", "v2", extractor_version="A", expected_keys=KEYS) is None
        )
        assert not store.put_cached(
            target, "folder", "v2", extractor_version="A", keys=KEYS, payload=result
        )


def test_read_only_cache_option_returns_before_open(tmp_path: Path) -> None:
    path = tmp_path / "absent"
    assert not store.put_cached(
        path, "folder", "v2", extractor_version="v", keys=KEYS, payload=object(), read_only=True
    )
    assert not path.exists()


def test_cache_threads_and_late_result_after_delete(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path, create=True)) as db:
        state = store.rebuild_atomic(db, runs=[_run("folder")], meta_updates={})

        def save(i: int) -> bool:
            return store.put_cached(
                tmp_path, "folder", str(i), extractor_version="v1", keys=KEYS, payload=i
            )

        started, deleted = Event(), Event()

        def save_after_delete() -> bool:
            started.set()
            assert deleted.wait(5)
            return save(100)

        with ThreadPoolExecutor(max_workers=6) as pool:
            assert all(pool.map(save, range(12)))
            assert {r[0] for r in db.execute("SELECT cache_kind FROM run_cache")} == set(
                map(str, range(12))
            )
            assert store.get_publication_state(db) == state
            late = pool.submit(save_after_delete)
            assert started.wait(5)
            store.rebuild_atomic(db, runs=[], meta_updates={})
            deleted.set()
            assert not late.result(timeout=5)
        assert db.execute("SELECT count(*) FROM run_cache").fetchone()[0] == 0


@pytest.mark.parametrize("error", [sqlite3.OperationalError, sqlite3.IntegrityError])
def test_optional_cache_failure_is_logged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, error: type
) -> None:
    def fail(_: Path) -> sqlite3.Connection:
        raise error("injected failure")

    monkeypatch.setattr(store, "open_db", fail)
    assert not store.put_cached(
        tmp_path, "folder", "v2", extractor_version="v", keys=KEYS, payload=[]
    )
    assert f"Could not store library run cache: {error.__name__}" in caplog.text


def test_unpack_rejects_non_bytes_and_oversized_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "library"
    with closing(store.open_db(target, create=True)) as db:
        store.rebuild_atomic(db, runs=[_run("folder")], meta_updates={})
        assert store.put_cached(
            target, "folder", "library_meta", extractor_version="v1", keys=KEYS, payload={"ok": 1}
        )
        db.execute("UPDATE run_cache SET payload_zlib = 'not-bytes' WHERE folder = 'folder'")
        with pytest.raises(store.LibraryStoreError, match="Invalid compressed"):
            store.get_cached(
                db, "folder", "library_meta", extractor_version="v1", expected_keys=KEYS
            )
        assert react_library._read_run_cache(db, "folder", KEYS, "v1") is None

    assert store._MAX_UNPACK_BYTES == 128 * 1024 * 1024
    monkeypatch.setattr(store, "_MAX_UNPACK_BYTES", 64)
    exact_raw = json.dumps("a" * 62).encode("utf-8")
    assert len(exact_raw) == 64
    exact_blob = zlib.compress(exact_raw)
    assert store._unpack(exact_blob) == "a" * 62

    oversized_raw = json.dumps("a" * 63).encode("utf-8")
    assert len(oversized_raw) == 65
    with pytest.raises(store.LibraryStoreError, match="Invalid compressed"):
        store._unpack(zlib.compress(oversized_raw))
    with pytest.raises(store.LibraryStoreError, match="Invalid compressed"):
        store._unpack(exact_blob[:-2])


@pytest.mark.skipif(os.name == "nt", reason="POSIX hard-link publication")
def test_library_db_is_never_visible_before_its_schema_is_committed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    library = tmp_path / "library"
    original = store._create_schema
    seen: list[bool] = []

    def create_while_checking(conn: sqlite3.Connection) -> None:
        seen.append((library / "library.db").exists())
        original(conn)

    monkeypatch.setattr(store, "_create_schema", create_while_checking)
    with closing(store.open_db(library, create=True)) as writer:
        assert store.get_publication_state(writer).revision == 0
    assert seen == [False]
    with closing(store.open_db(library, read_only=True)) as reader:
        assert store.get_publication_state(reader).revision == 0


@pytest.mark.skipif(os.name == "nt", reason="POSIX hard-link publication")
def test_failed_first_publish_leaves_no_empty_library_db(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    library = tmp_path / "library"

    def fail(_: sqlite3.Connection) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(store, "_create_schema", fail)
    with pytest.raises(store.LibraryStoreError):
        store.open_db(library, create=True)
    assert list(library.iterdir()) == []


def _overlay_run(db: sqlite3.Connection, run: dict, summary: dict) -> dict:
    write = _run("f1")
    write.payload["run"] = {"folder": "f1", **run}
    write.row["run_summary_json"] = json.dumps(summary)
    store.rebuild_atomic(db, runs=[write], meta_updates={})
    payload = react_sources._db_payload(db, store.get_run_row(db, "f1"))
    assert payload is not None
    return payload["run"]


def test_run_overlay_follows_an_incrementally_patched_summary(db: sqlite3.Connection) -> None:
    run = _overlay_run(
        db,
        {
            "issuerKey": "Group A",
            "issuerName": "Old",
            "issuerHeading": "Old heading",
            "issuerTerms": ["old"],
            "revisions": [{"folder": "f0"}],
        },
        {"issuerKey": "f1", "issuerName": "New"},
    )
    assert run == {"folder": "f1", "issuerKey": None, "issuerName": "New"}


def test_run_overlay_keeps_grouping_and_current_cross_run_fields(db: sqlite3.Connection) -> None:
    run = _overlay_run(
        db,
        {"issuerKey": "Group A", "issuerName": "Old"},
        {"issuerKey": "Group B", "issuerName": "New", "issuerTerms": ["t"], "revisions": []},
    )
    assert run == {
        "folder": "f1",
        "issuerKey": "Group B",
        "issuerName": "New",
        "issuerTerms": ["t"],
        "revisions": [],
    }


def test_refuses_ancestor_symlink_and_junction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    linked = tmp_path / "linked"
    linked.symlink_to(outside, target_is_directory=True)
    target = linked / "nested" / "library"
    with pytest.raises(store.LibraryStoreError, match="Invalid library publication path"):
        store.validate_local_library_dir(target)
    with pytest.raises(store.LibraryStoreError, match="Invalid library publication path"):
        store.open_db(target, create=True)
    with pytest.raises(store.LibraryStoreError, match="Invalid library publication path"):
        store.open_db(target, read_only=True)

    parent = tmp_path / "parent"
    parent.mkdir()
    monkeypatch.setattr(Path, "is_junction", lambda path: path == parent)
    with pytest.raises(store.LibraryStoreError, match="Invalid library publication path"):
        store.validate_local_library_dir(parent / "library")


@pytest.mark.skipif(os.name == "nt", reason="POSIX directory permissions")
def test_read_only_query_avoids_immutable_on_mutable_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    library = tmp_path / "library"
    with closing(store.open_db(library, create=True)) as writer:
        store.rebuild_atomic(writer, runs=[_run("live")], meta_updates={})
    db_file = store.db_path(library)
    assert sorted(p.name for p in library.iterdir()) == ["library.db"]

    with monkeypatch.context() as patch:
        patch.setattr(os, "access", lambda *_: False)
        assert store._read_only_query(db_file, immutable=False) == "mode=ro"
        st_rdonly = int(getattr(os, "ST_RDONLY", 0))
        if st_rdonly and hasattr(os, "statvfs"):
            patch.setattr(os, "statvfs", lambda _p: SimpleNamespace(f_flag=st_rdonly))
            assert store._read_only_query(db_file, immutable=False) == "mode=ro&immutable=1"

    library.chmod(0o555)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(os, "access", lambda *_: False)
            assert store._read_only_query(db_file, immutable=False) == "mode=ro&immutable=1"
    finally:
        library.chmod(0o755)
