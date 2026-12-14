"""Admission uses scheduler state without reopening unchanged records."""

import json
import os
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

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
    for folder in (run / "inputs", run / "deliveries", library / "downloads"):
        folder.mkdir(parents=True)
    (run / "workflow.json").write_text("{}", encoding="utf-8")
    (library / "data.js").write_text("original publication", encoding="utf-8")
    (library / "downloads/handoff.md").write_text("retained handoff", encoding="utf-8")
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
    assert all((library / filename).read_bytes() == b"publication bytes" for filename in databases)
