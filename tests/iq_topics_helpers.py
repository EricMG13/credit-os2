"""Shared fixtures and builders of the IQ membership tests (Task 7b)."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any, cast

import pytest

from deploy_workflow.iq import inputs
from deploy_workflow.iq.inputs import RunRef
from deploy_workflow.rv_book import (
    TAB_KIND_LOANS,
    RvBookRead,
    RvRow,
    RvValue,
    TabRead,
)
from react_frontend import iq_topics, market


def _row(line: int, name: str, cells: dict[str, str], tab: str = "Example Desk") -> RvRow:
    values = {"Borrower Name": RvValue(name)} | {h: RvValue(v) for h, v in cells.items()}
    return RvRow(tab, line, values)


def _tab(rows: tuple[RvRow, ...], *, kept: bool = False, tab: str = "Example Desk") -> TabRead:
    return TabRead(tab, "READ", rows, {}, kept, None, (), (), tab_kind=TAB_KIND_LOANS)


def _book(*tabs: TabRead) -> RvBookRead:
    return RvBookRead(datetime(2026, 12, 1, tzinfo=UTC), tabs)


class _Desk:
    def __init__(self, snap: market.Snapshot | Exception) -> None:
        self.snap = snap

    def snapshot(self) -> market.Snapshot:
        if isinstance(self.snap, Exception):
            raise self.snap
        return self.snap


def _desk(snap: market.Snapshot | Exception) -> market.Desk:
    return cast("market.Desk", _Desk(snap))


A1 = {"Industry": "Industry A", "Sector": "Sector A1"}


# ---- Task 7b: membership in Coverage's identity order, bindings read admitted-only ---
FIGI1, FIGI2, FIGI9 = "BBG000000001", "BBG000000002", "BBG000000009"


SECTOR_A2 = {"Industry": "Industry A", "Sector": "Sector A2"}


B1 = (_row(2, "Example R", A1 | {"FIGI": FIGI1}), _row(3, "Example P", SECTOR_A2 | {"FIGI": FIGI2}))


A1_BY_P = {"industry:Industry A": ("id:p",), "sector:Sector A1": ("id:p",)}


A2_BY_P = {"industry:Industry A": ("id:p",), "sector:Sector A2": ("id:p",)}


_BANNED = (
    "Borrower Name",
    FIGI1,
    FIGI2,
    FIGI9,
    *(f"Example {c}" for c in "PQRSTUZ"),
    "Example Admin",
    "Other Name",
    *(f"id:{c}" for c in ("p", "q", "r", "s", "t", "u1", "u2", "x", "z", "lib", "other")),
    "name:Example P",
    "name:Example Q",
    "name:Example U",
    "run:f1",
    *("fp", "fp2", "fq", "fn", "fa", "fb", "fz", "fu0", "fu1", "fu2", "a1", "a2", "q1"),
    *(f"f{n}" for n in range(8)),
)


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


@pytest.fixture(autouse=True)
def _no_identifier_is_logged() -> Iterator[None]:
    """R-66: no record made while any test of this file runs holds an identifier."""
    root, capture, level = logging.getLogger(), _Capture(), logging.getLogger().level
    root.addHandler(capture)
    root.setLevel(logging.DEBUG)
    yield
    root.removeHandler(capture)
    root.setLevel(level)
    text = " ".join(logging.Formatter().format(record) for record in capture.records)
    held = [bit for bit in _BANNED if re.search(rf"(?<![\w]){re.escape(bit)}(?![\w])", text)]
    assert not held, f"a log record holds {held}"


def _rr(folder: str, name: str | None = None, issuer_id: str | None = None) -> RunRef:
    return RunRef(folder, issuer_id, name, None, None, "d" * 8, None, "public")


def _library(*runs: RunRef) -> dict[str, inputs.Issuer]:
    return inputs.issuers(list(runs))


def _pub(*specs: tuple[str, str, str | None, list[str]]) -> dict[str, Any]:
    """Coverage's snapshot form from hand-written (folder, name, Library key, Library terms).
    The name is both the record's `issuer` text and the catalogue entry's name."""
    return {
        "workspace": {
            "runs": {
                f"run-{folder}": {
                    "folder": folder,
                    "issuer": name,
                    "issuerKey": key,
                    "issuerTerms": terms,
                }
                for folder, name, key, terms in specs
            }
        },
        "catalogue": {"real": [{"id": folder, "name": name} for folder, name, _, _ in specs]},
    }


def _desk_of(rows: tuple[RvRow, ...], **bound: tuple[str, tuple[str, ...] | None]) -> market.Desk:
    held = {
        key: market.BoundFigis(frozenset({figi}), names) for key, (figi, names) in bound.items()
    }
    return _desk(market.Snapshot(None, False, book=_book(_tab(rows)), bound=held))


P_NAMES = ("example p", "p")


def _run_members(
    issuers: dict[str, inputs.Issuer],
    publication: dict[str, Any],
    rows: tuple[RvRow, ...] = B1,
    **bound: tuple[str, tuple[str, ...] | None],
) -> iq_topics.Membership:
    got = iq_topics.members(issuers, _desk_of(rows, **bound), publication, None)
    assert got.status == "ready"
    return got


P_PUB = _pub(("fp", "Example P", "id:p", ["Example P", "p"]))


# ---- R-60 to R-66, R-72, R-73 ---
def _wrap(monkeypatch: pytest.MonkeyPatch, owner: Any, name: str) -> list[tuple[Any, ...]]:
    calls: list[tuple[Any, ...]] = []
    real = getattr(owner, name)

    def wrapped(*args: Any, **kwargs: Any) -> Any:
        result = real(*args, **kwargs)
        calls.append((args, kwargs, result))
        return result

    monkeypatch.setattr(owner, name, wrapped)
    return calls
