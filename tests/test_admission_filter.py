"""Admission uses scheduler state without reopening unchanged records."""

import json
import ntpath
import os
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from react_frontend import admission, preview


@pytest.fixture
def layout(tmp_path: Path) -> Layout:
    layout = Layout(tmp_path)
    layout.state.mkdir(parents=True)
    return layout


@pytest.fixture
def opened_records(monkeypatch: pytest.MonkeyPatch) -> Counter[str]:
    opens: Counter[str] = Counter()
    real_open = admission.regular_open

    def counted(path: Path, options: int) -> int:
        if path.parent.name == "state":
            opens[path.name] += 1
        return real_open(path, options)

    monkeypatch.setattr(admission, "regular_open", counted)
    return opens


def test_warm_requests_skip_100_unchanged_records(layout, opened_records):
    names = [f"run-{index}" for index in range(100)]
    for name in names:
        runs.save(layout, runs.Record(name, "full", name, "finished", ""))
    with ThreadPoolExecutor(max_workers=4) as pool:
        filters = list(pool.map(admission.admitted_filter, [layout] * 8))

    assert opened_records == {f"{name}.json": 1 for name in names}
    assert all(result == filters[0] for result in filters)
    assert not filters[0].state_blocked
    assert not filters[0].unfinished
    assert not filters[0].unreadable_stems
    assert all(not filters[0].is_hidden(name) for name in names)

    admission.clear_admission_cache()
    assert admission.admitted_filter(layout) == filters[0]
    assert opened_records == {f"{name}.json": 2 for name in names}


def test_same_size_edit_refreshes_only_changed_record_and_delete_forgets_it(layout, opened_records):
    runs.save(layout, runs.Record("run-a", "full", "run-a", "queued", ""))
    runs.save(layout, runs.Record("run-b", "full", "run-b", "finished", ""))
    record = layout.state / "run-a.json"
    initial = admission.admitted_filter(layout)
    assert initial.unfinished == {"run-a"}
    assert initial.is_hidden("run-a")
    assert not initial.is_hidden("RUN-A")
    before = record.stat()

    # Both states are unfinished, so the admission digest represents the same visible set.
    record.write_bytes(record.read_bytes().replace(b'"queued"', b'"failed"'))
    os.utime(record, ns=(before.st_atime_ns, before.st_mtime_ns + 2_000_000_000))
    assert record.stat().st_size == before.st_size
    assert admission.admitted_filter(layout) == initial
    assert opened_records == {"run-a.json": 2, "run-b.json": 1}

    runs.save(layout, runs.Record("run-a", "full", "run-a", "finished", ""))
    finished = admission.admitted_filter(layout)
    assert not finished.is_hidden("run-a")
    assert finished.digest != initial.digest
    assert opened_records == {"run-a.json": 3, "run-b.json": 1}

    record.write_text("{", encoding="utf-8")
    assert admission.admitted_filter(layout).unreadable_stems == {"run-a"}
    record.unlink()
    assert admission.admitted_filter(layout) == finished
    assert opened_records == {"run-a.json": 4, "run-b.json": 1}


def test_bad_state_is_cached_and_hides_only_the_matching_stem(layout, opened_records):
    records = {
        "CAFE\N{COMBINING ACUTE ACCENT}": "{",
        "bad-fields": '{"id":"bad-fields","folder":"bad-fields","pathway":"full",'
        '"status":"finished","claimed_at":"","pid":true}',
    }
    for stem, raw in records.items():
        (layout.state / f"{stem}.json").write_text(raw, encoding="utf-8")
    for name in ("issuers.json", "._ignored.json", "pending.json.tmp"):
        (layout.state / name).write_text("{", encoding="utf-8")

    result = admission.admitted_filter(layout)
    assert admission.admitted_filter(layout) == result
    assert opened_records == {f"{stem}.json": 1 for stem in records}
    assert result.unreadable_stems == {"café", "bad-fields"}
    assert result.is_hidden("Café")
    assert result.is_hidden("cafe\N{COMBINING ACUTE ACCENT}")
    assert not result.is_hidden("other")
    assert not result.is_hidden(None)
    assert not result.state_blocked


def test_decoder_recursion_error_hides_only_the_matching_stem(layout, opened_records, monkeypatch):
    raw = "[" * 600 + "0" + "]" * 600
    (layout.state / "deep.json").write_text(raw, encoding="utf-8")
    # Use the stdlib's Python scanner to exercise a bounded recursion limit on every platform.
    decoder = json.JSONDecoder()
    decoder.scan_once = json.scanner.py_make_scanner(decoder)
    monkeypatch.setattr(json, "_default_decoder", decoder)
    original_limit = sys.getrecursionlimit()
    try:
        sys.setrecursionlimit(500)
        with pytest.raises(RecursionError):
            json.loads(raw)
        result = admission.admitted_filter(layout)
    finally:
        sys.setrecursionlimit(original_limit)

    assert result.unreadable_stems == {"deep"}
    assert not result.state_blocked
    assert admission.admitted_filter(layout) == result
    assert opened_records == {"deep.json": 1}


def test_transient_read_failure_hides_only_its_run_and_retries(layout, monkeypatch):
    runs.save(layout, runs.Record("run-a", "full", "run-a", "finished", ""))
    real_open = admission.regular_open
    with monkeypatch.context() as failed:

        def unavailable(path: Path, options: int) -> int:
            raise PermissionError("temporarily unavailable")

        failed.setattr(admission, "regular_open", unavailable)
        result = admission.admitted_filter(layout)
        assert result.unreadable_stems == {"run-a"}
        assert not result.state_blocked
    assert admission.regular_open is real_open
    assert not admission.admitted_filter(layout).is_hidden("run-a")


@pytest.mark.parametrize("changes_during_read", [False, True])
def test_windows_admission_compares_descriptor_change_times_only_to_each_other(
    layout, monkeypatch, changes_during_read
):
    runs.save(layout, runs.Record("run-a", "full", "run-a", "finished", ""))
    path = layout.state / "run-a.json"
    path_info = path.lstat()
    birthtime = path_info.st_ctime_ns
    common = {
        "st_mode": path_info.st_mode,
        "st_ino": path_info.st_ino,
        "st_size": path_info.st_size,
        "st_mtime_ns": path_info.st_mtime_ns,
        "st_birthtime_ns": birthtime,
    }
    real_lstat = Path.lstat
    descriptor_times = iter((birthtime + 1, birthtime + 1 + changes_during_read))

    def lstat(candidate):
        if candidate == path:
            return SimpleNamespace(**common, st_ctime_ns=birthtime)
        return real_lstat(candidate)

    def fstat(_fd):
        return SimpleNamespace(**common, st_ctime_ns=next(descriptor_times))

    monkeypatch.setattr(Path, "lstat", lstat)
    monkeypatch.setattr(
        admission,
        "os",
        SimpleNamespace(name="nt", path=ntpath, scandir=os.scandir, fdopen=os.fdopen, fstat=fstat),
    )
    result = admission.admitted_filter(layout)

    assert not result.state_blocked
    assert result.is_hidden("run-a") == changes_during_read
    assert result.unreadable_stems == ({"run-a"} if changes_during_read else set())


def test_windows_scan_matches_uppercase_json_extension(layout, monkeypatch):
    path = layout.state / "run-a.json"
    runs.save(layout, runs.Record("run-a", "full", "run-a", "queued", ""))
    path.rename(path.with_suffix(".JSON"))
    for name in ("issuers.json", ".ignored.JSON"):
        (layout.state / name).write_text("{", encoding="utf-8")
    monkeypatch.setattr(
        admission,
        "os",
        SimpleNamespace(
            name="nt", path=ntpath, scandir=os.scandir, fdopen=os.fdopen, fstat=os.fstat
        ),
    )

    result = admission.admitted_filter(layout)
    assert result.unfinished == {"run-a"}
    assert not result.unreadable_stems


def test_admission_retries_concurrent_scheduler_saves(layout, monkeypatch):
    finished = [f"finished-{index}" for index in range(50)]
    for name in finished:
        runs.save(layout, runs.Record(name, "full", name, "finished", ""))
    real_stats = admission._record_stats
    with ThreadPoolExecutor(max_workers=1) as writer:
        for index in range(50):
            saved = False
            record = runs.Record("live-run", "full", "live-run", "running", str(index))

            def stats_with_save(state, record=record):
                nonlocal saved
                stats = real_stats(state)
                if not saved:
                    writer.submit(runs.save, layout, record).result(timeout=5)
                    saved = True
                return stats

            monkeypatch.setattr(admission, "_record_stats", stats_with_save)
            result = admission.admitted_filter(layout)
            assert not result.state_blocked
            assert result.unfinished == {"live-run"}
            assert all(not result.is_hidden(name) for name in finished)


def test_admission_retries_record_deleted_during_stat(layout, monkeypatch):
    for name in ("retained", "removed"):
        runs.save(layout, runs.Record(name, "full", name, "finished", ""))
    real_stats = admission._record_stats
    removed = layout.state / "removed.json"
    once = True

    def stats_with_deletion(state):
        nonlocal once
        if once:
            once = False
            removed.unlink()
            removed.lstat()
        return real_stats(state)

    monkeypatch.setattr(admission, "_record_stats", stats_with_deletion)

    result = admission.admitted_filter(layout)
    assert not result.state_blocked
    assert not result.is_hidden("retained")
    assert not result.unreadable_stems


@pytest.mark.parametrize(("replaced", "expected_scans"), [(True, 1), (False, 3)])
def test_admission_blocks_replaced_or_continuously_changing_state(
    layout, monkeypatch, replaced, expected_scans
):
    real_stats = admission._record_stats
    scans = 0

    def stats_with_change(state):
        nonlocal scans
        stats = real_stats(state)
        scans += 1
        if replaced:
            state.rename(state.with_name("retired"))
            state.mkdir()
        else:
            before = state.stat()
            os.utime(state, ns=(before.st_atime_ns, before.st_mtime_ns + 2_000_000_000))
        return stats

    monkeypatch.setattr(admission, "_record_stats", stats_with_change)

    assert admission.admitted_filter(layout).state_blocked
    assert scans == expected_scans


@pytest.mark.parametrize("raises", [False, True])
def test_link_detected_after_open_failure_blocks_state(layout, monkeypatch, raises):
    runs.save(layout, runs.Record("run-a", "full", "run-a", "finished", ""))
    before = admission._state_token(layout)
    target = layout.root / "target"
    target.write_text("{}", encoding="utf-8")

    def swapped_before_open(path):
        path.unlink()
        path.symlink_to(target)
        if raises:
            raise OSError("linked scheduler record")

    monkeypatch.setattr(admission, "_open_regular_reader", swapped_before_open)
    monkeypatch.setattr(admission, "_state_token", lambda _: before)

    result = admission.admitted_filter(layout)
    assert result.state_blocked
    assert result.is_hidden("historical")


def test_admission_cache_evicts_the_least_recently_used_workspace(tmp_path, opened_records):
    admission.clear_admission_cache()
    layouts = [
        Layout(tmp_path / str(index)) for index in range(admission._ADMISSION_CACHE_SIZE + 1)
    ]
    for index, workspace in enumerate(layouts):
        workspace.state.mkdir(parents=True)
        name = f"run-{index}"
        runs.save(workspace, runs.Record(name, "full", name, "finished", ""))
    for workspace in layouts[:-1]:
        admission.admitted_filter(workspace)
    admission.admitted_filter(layouts[0])
    admission.admitted_filter(layouts[-1])

    admission.admitted_filter(layouts[0])
    admission.admitted_filter(layouts[1])

    assert opened_records["run-0.json"] == 1
    assert opened_records["run-1.json"] == 2


def test_missing_state_and_nonregular_record(layout, opened_records):
    empty = admission.admitted_filter(layout)
    layout.state.rmdir()
    assert admission.admitted_filter(layout) == empty
    assert len(empty.digest) == 64
    layout.state.mkdir()
    (layout.state / "directory.json").mkdir()
    if hasattr(os, "mkfifo"):
        os.mkfifo(layout.state / "pipe.json")

    result = admission.admitted_filter(layout)
    assert result.is_hidden("DIRECTORY")
    assert result.is_hidden("pipe") == hasattr(os, "mkfifo")
    assert not result.state_blocked
    assert not result.is_hidden("other")
    assert not opened_records


@pytest.mark.parametrize("link_part", ["root", "engine", "state", "record"])
def test_linked_state_blocks_all_runs(layout, opened_records, link_part):
    path = {
        "root": layout.root,
        "engine": layout.engine,
        "state": layout.state,
        "record": layout.state / "run-a.json",
    }[link_part]
    runs.save(layout, runs.Record("run-a", "full", "run-a", "finished", ""))
    assert not admission.admitted_filter(layout).is_hidden("run-a")
    target = path.with_name(f"{path.name}-target")
    is_dir = path.is_dir()
    path.rename(target)
    path.symlink_to(target, target_is_directory=is_dir)
    opened_records.clear()

    result = admission.admitted_filter(layout)
    assert result.state_blocked and result.digest == "state-blocked"
    assert result.is_hidden("run-a") and result.is_hidden("historical")
    snapshot = {
        "catalogue": {"real": [{"id": "historical"}]},
        "workspace": {"runs": {"historical": {"folder": "historical"}}},
        "chips": {},
    }
    assert not admission.admitted(snapshot, layout)["workspace"]["runs"]
    assert not opened_records


def test_preview_keeps_snapshot_and_downloads_but_excludes_library_db(tmp_path):
    engine = tmp_path / "engine"
    run = engine / "runs/case"
    library = engine / "library"
    nested = Path("downloads/library.db-replay/CP-1.md")
    for folder in (run / "inputs", run / "deliveries", (library / nested).parent):
        folder.mkdir(parents=True)
    (run / "workflow.json").write_text("{}", encoding="utf-8")
    (library / "data.js").write_text("original publication", encoding="utf-8")
    (library / "downloads/handoff.md").write_text("retained handoff", encoding="utf-8")
    (library / nested).write_text("retained analysis", encoding="utf-8")
    databases = ("library.db", "library.db-wal", "library.db-shm", "library.db-journal")
    for filename in databases:
        (library / filename).write_bytes(b"publication bytes")
    data = {"preview": {"reason": "Retained replay"}, "workspace": {"runs": {"case": {}}}}
    snapshot = tmp_path / "snapshot.json"
    snapshot.write_text(json.dumps(data), encoding="utf-8")

    root = tmp_path / "staged"
    preview.stage(engine, snapshot, "case", root)

    staged = root / "_engine/library"
    assert {path.name for path in staged.iterdir()} == {"data.js", "downloads"}
    assert (staged / "data.js").read_text(encoding="utf-8") == (
        f"window.CREDIT_OS_DATA={json.dumps(data)};\n"
    )
    assert (staged / "downloads/handoff.md").read_text(encoding="utf-8") == "retained handoff"
    assert (staged / nested).read_text(encoding="utf-8") == "retained analysis"
    assert all((library / filename).read_bytes() == b"publication bytes" for filename in databases)
