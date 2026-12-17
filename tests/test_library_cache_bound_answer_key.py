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

_PERSISTENCE_BATCH = 500
_RUN_COUNT = 640
_SOURCE_BYTES = 16 * 1024


@pytest.fixture(autouse=True)
def _clear_library_cache() -> Iterator[None]:
    library.clear_meta_cache()
    yield
    library.clear_meta_cache()


def _publish_payload_fixture(root: Path, name: str, source_bytes: int) -> Layout:
    writes = []
    for index in range(_RUN_COUNT):
        folder = f"run-{index:03d}"
        run = _mw(folder, f"Issuer {index:03d}", "Liquidity covers near-term maturities.")
        # Vary source bytes independently of the Library projection, with no random seed or I/O.
        source = b64encode(shake_256(folder.encode()).digest(source_bytes)).decode("ascii")
        writes.append(replace(run, payload={**run.payload, "inputs": {"filing.txt": source}}))
    return _pub(root, name, *writes)


def _cold_peak(layout: Layout) -> tuple[int, object]:
    library.clear_meta_cache()
    assert _cache_count(layout) == 0
    tracemalloc.start()
    try:
        index = library._sqlite_library(layout, read_only=False)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert len(index[0]["catalogue"]["real"]) == _RUN_COUNT
    assert _cache_count(layout) == _RUN_COUNT
    return peak, index


def test_cold_library_retains_at_most_one_batch_of_source_payloads(tmp_path: Path) -> None:
    compact = _publish_payload_fixture(tmp_path, "small", 0)
    bulky = _publish_payload_fixture(tmp_path, "large", _SOURCE_BYTES)
    with closing(admission.open_library_ro(bulky)) as db:
        smallest, largest = db.execute(
            "SELECT min(length(payload_zlib)), max(length(payload_zlib)) FROM run_payloads"
        ).fetchone()
    assert smallest >= _SOURCE_BYTES

    compact_peak, compact_index = _cold_peak(compact)
    bulky_peak, bulky_index = _cold_peak(bulky)
    assert bulky_index == compact_index

    # Subtract the same cold build's ordinary row and metadata allocations. Allow for the
    # current source read and transient decompression in addition to the pending batch.
    budget = (_PERSISTENCE_BATCH + 1) * largest + 256 * 1024
    excess = bulky_peak - compact_peak
    assert excess <= budget, f"source payloads added {excess:,} traced bytes (budget {budget:,})"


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

    for actual in (refused, cold, warm):
        assert _reply(actual) == _reply(disabled)
        assert list(actual.body["workspace"]["runs"]) == [key for key, _ in expected_cards]
