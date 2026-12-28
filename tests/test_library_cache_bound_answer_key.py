"""Independent W5 answer key for cold Library cache memory and result parity."""

from __future__ import annotations

import json
import sqlite3
import tracemalloc
from base64 import b64encode
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from hashlib import shake_256
from pathlib import Path
from typing import Any

import pytest
from test_library_db_routes import _cache_count, _mw, _pub, _publish, _reply, _unexpected_payload

from deploy_workflow.credit_os import library_store as store
from deploy_workflow.inbox.layout import Layout
from react_frontend import admission, library

# Budget allowance for the memory bound, independent of any production batch size.
_PERSISTENCE_BATCH = 500
_RUN_COUNT = 640
_EXPANDED_RUN_COUNT = 1280
_SOURCE_BYTES = 16 * 1024


@pytest.fixture(autouse=True)
def _clear_library_cache() -> Iterator[None]:
    library.clear_meta_cache()
    yield
    library.clear_meta_cache()


def _publish_payload_fixture(root: Path, name: str, source_bytes: int, run_count: int) -> Layout:
    writes = []
    for index in range(run_count):
        folder = f"run-{index:03d}"
        run = _mw(folder, f"Issuer {index:03d}", "Liquidity covers near-term maturities.")
        # Vary source bytes independently of the Library projection, with no random seed or I/O.
        source = b64encode(shake_256(folder.encode()).digest(source_bytes)).decode("ascii")
        writes.append(replace(run, payload={**run.payload, "inputs": {"filing.txt": source}}))
    return _pub(root, name, *writes)


def _cold_peak(
    layout: Layout, run_count: int
) -> tuple[int, tuple[dict[str, Any], dict[str, dict[str, Any]]]]:
    library.clear_meta_cache()
    assert _cache_count(layout) == 0
    tracemalloc.start()
    tracemalloc.reset_peak()
    try:
        index = library._sqlite_library(layout, read_only=False)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert len(index[0]["catalogue"]["real"]) == run_count
    assert _cache_count(layout) == run_count
    return peak, index


def _assert_index_order(actual: dict[str, Any], expected: dict[str, Any]) -> None:
    assert list(actual["workspace"]["runs"]) == list(expected["workspace"]["runs"])
    assert [row["id"] for row in actual["catalogue"]["real"]] == [
        row["id"] for row in expected["catalogue"]["real"]
    ]


def test_cold_library_retains_at_most_one_batch_of_source_payloads(tmp_path: Path) -> None:
    compact = _publish_payload_fixture(tmp_path, "small", 0, _RUN_COUNT)
    bulky = _publish_payload_fixture(tmp_path, "large", _SOURCE_BYTES, _RUN_COUNT)
    with closing(admission.open_library_ro(bulky)) as db:
        smallest, largest = db.execute(
            "SELECT min(length(payload_zlib)), max(length(payload_zlib)) FROM run_payloads"
        ).fetchone()
    assert smallest >= _SOURCE_BYTES

    compact_peak, compact_index = _cold_peak(compact, _RUN_COUNT)
    bulky_peak, bulky_index = _cold_peak(bulky, _RUN_COUNT)
    assert bulky_index == compact_index
    disabled_index = library._sqlite_library(compact, read_only=True)
    assert compact_index == disabled_index
    _assert_index_order(compact_index[0], disabled_index[0])

    # Subtract the same cold build's ordinary row and metadata allocations. Allow for the
    # current source read and transient decompression in addition to the pending batch.
    budget = (_PERSISTENCE_BATCH + 1) * largest + 256 * 1024
    excess_640 = bulky_peak - compact_peak
    assert excess_640 <= budget, (
        f"source payloads added {excess_640:,} traced bytes (budget {budget:,})"
    )

    expanded_compact = _publish_payload_fixture(tmp_path, "compact-1280", 0, _EXPANDED_RUN_COUNT)
    expanded_bulky = _publish_payload_fixture(
        tmp_path, "bulky-1280", _SOURCE_BYTES, _EXPANDED_RUN_COUNT
    )
    expanded_compact_peak, _ = _cold_peak(expanded_compact, _EXPANDED_RUN_COUNT)
    expanded_bulky_peak, _ = _cold_peak(expanded_bulky, _EXPANDED_RUN_COUNT)
    excess_1280 = expanded_bulky_peak - expanded_compact_peak
    growth = excess_1280 - excess_640
    assert growth <= 2 * largest + 64 * 1024, f"doubling the library added {growth:,} traced bytes"


@pytest.mark.parametrize("allowed_writes", [0, 1], ids=["all-refused", "after-first"])
def test_large_cold_library_closes_reads_and_isolates_refused_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, allowed_writes: int
) -> None:
    compact = _publish_payload_fixture(tmp_path, "compact", 0, _RUN_COUNT)
    disabled = library.library_index_reply(
        compact, library_ctx=library.LibraryContext(read_only=True)
    )
    assert disabled.status == 200
    assert _cache_count(compact) == 0
    events: list[str] = []
    active_readers = 0
    write_attempts = 0
    open_db = store.open_db

    class _TrackedRead:
        def __init__(self, inner: sqlite3.Connection) -> None:
            self._inner = inner

        def close(self) -> None:
            nonlocal active_readers
            self._inner.close()
            active_readers -= 1
            events.append("close")

        def __getattr__(self, name: str) -> Any:
            return getattr(self._inner, name)

    def open_tracked(directory: Path, **kwargs: Any) -> sqlite3.Connection | _TrackedRead:
        nonlocal active_readers, write_attempts
        if kwargs.get("read_only") or kwargs.get("immutable"):
            db = open_db(directory, **kwargs)
            active_readers += 1
            return _TrackedRead(db)
        assert active_readers == 0, "Opened a cache writer while a Library reader was open"
        write_attempts += 1
        events.append("rw_open")
        if write_attempts > allowed_writes:
            raise store.LibraryStoreError("Cache write connection refused")
        return open_db(directory, **kwargs)

    payload_reads = 0
    get_run_payload = store.get_run_payload

    def count_payload(db: sqlite3.Connection, folder: str) -> dict[str, Any] | None:
        nonlocal payload_reads
        payload_reads += 1
        return get_run_payload(db, folder)

    with monkeypatch.context() as mp:
        mp.setattr(store, "open_db", open_tracked)
        refused = library.library_index_reply(compact)
        assert events.index("close") < events.index("rw_open")
        assert active_readers == 0
        assert _reply(refused) == _reply(disabled)
        _assert_index_order(refused.body, disabled.body)

        missing = _RUN_COUNT - _cache_count(compact)
        mp.setattr(store, "get_run_payload", count_payload)
        for clear_cache in (False, True):
            if clear_cache:
                library.clear_meta_cache()
            payload_reads = 0
            retried = library.library_index_reply(compact)
            assert payload_reads == missing
            assert _reply(retried) == _reply(disabled)
            _assert_index_order(retried.body, disabled.body)


def test_library_reply_agrees_across_disabled_cold_warm_and_refused_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    layout = Layout(tmp_path)
    _publish(
        layout,
        _mw("alpha", "Alpha Co", "Alpha has ample liquidity."),
        _mw("beta", "Beta Co", "Beta faces a debt maturity."),
        _mw("gamma", "Gamma Co", "Gamma's leverage is stable."),
        models_json="[]",
        run_order_json=json.dumps(["beta-key", "gamma-key", "alpha-key"]),
        catalogue_order_json=json.dumps(["gamma", "alpha", "beta"]),
    )
    disabled = library.library_index_reply(
        layout, library_ctx=library.LibraryContext(read_only=True)
    )
    assert disabled.status == 200
    catalogue = disabled.body["catalogue"]["real"]
    assert [(row["id"], row["name"]) for row in catalogue] == [
        ("gamma", "Gamma Co"),
        ("alpha", "Alpha Co"),
        ("beta", "Beta Co"),
    ]
    cards = disabled.body["workspace"]["runs"]
    expected_cards = [
        ("beta-key", "Beta faces a debt maturity."),
        ("gamma-key", "Gamma's leverage is stable."),
        ("alpha-key", "Alpha has ample liquidity."),
    ]
    assert [(key, card["lead"]["text"]) for key, card in cards.items()] == expected_cards
    assert _cache_count(layout) == 0

    open_db = store.open_db

    def open_with_writes_refused(directory: Path, **kwargs: Any) -> sqlite3.Connection:
        kwargs["read_only"] = True
        return open_db(directory, **kwargs)

    with monkeypatch.context() as mp:
        mp.setattr(store, "open_db", open_with_writes_refused)
        refused = library.library_index_reply(layout)
    assert "Could not store library run cache" in caplog.text
    assert _cache_count(layout) == 0

    library.clear_meta_cache()
    cold = library.library_index_reply(layout)
    assert _cache_count(layout) == len(expected_cards)
    library.clear_meta_cache()
    with monkeypatch.context() as mp:
        mp.setattr(store, "get_run_payload", _unexpected_payload)
        warm = library.library_index_reply(layout)
        memory_warm = library.library_index_reply(layout)

    for actual in (refused, cold, warm, memory_warm):
        assert _reply(actual) == _reply(disabled)
        assert list(actual.body["workspace"]["runs"]) == [key for key, _ in expected_cards]
