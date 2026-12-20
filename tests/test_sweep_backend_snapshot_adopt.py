"""BACKEND-P-001: adopting a freshly built snapshot payload skips the store-time deep copy."""

from collections.abc import Iterator
from contextlib import contextmanager
from copy import deepcopy as real_deepcopy
from typing import Any
from unittest.mock import patch

from react_frontend.coverage_engine import snapshot_store
from react_frontend.coverage_engine.snapshot_store import SnapshotKey, SnapshotRing


def _key() -> SnapshotKey:
    return SnapshotKey("lib", None, 1, 1, "st", (), "sig", "h", "w")


def _ring() -> SnapshotRing:
    return SnapshotRing(history_revision_fn=lambda: 1)


@contextmanager
def _count_deepcopies() -> Iterator[list[int]]:
    calls = [0]

    def counting(value: Any, *args: Any) -> Any:
        calls[0] += 1
        return real_deepcopy(value, *args)

    with patch.object(snapshot_store, "deepcopy", counting):
        yield calls


def test_adopt_stores_the_built_payload_without_a_deep_copy() -> None:
    ring, payload = _ring(), {"rows": [{"a": 1}], "n": {"x": [1, 2]}}
    with _count_deepcopies() as calls:
        entry = ring.get_or_build(_key(), lambda: payload, copy=False, adopt=True)
    assert calls[0] == 0
    assert entry.payload is payload
    assert ring.get(entry.revision, copy=False).payload == {"rows": [{"a": 1}], "n": {"x": [1, 2]}}


def test_default_still_copies_at_store() -> None:
    ring, payload = _ring(), {"rows": [{"a": 1}]}
    with _count_deepcopies() as calls:
        entry = ring.get_or_build(_key(), lambda: payload, copy=False)
    assert calls[0] == 1
    assert entry.payload is not payload


def test_copying_readers_stay_isolated_from_an_adopted_payload() -> None:
    ring = _ring()
    entry = ring.get_or_build(_key(), lambda: {"rows": [1]}, copy=False, adopt=True)
    ring.get(entry.revision).payload["rows"].append(2)
    ring.get_or_build(_key(), lambda: {"rows": []}).payload["rows"].append(3)
    assert ring.get(entry.revision, copy=False).payload == {"rows": [1]}
