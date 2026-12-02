"""Answer key for L-S5c part b: the Library index reply's `rv` field (S5 Library r2, plan items 1a-1h).

`_library_index(layout, market_desk=None, signal_root=None)` (keyword-only) adds a top-level
`rv = {"desk": <status>, "issuers": {<identity key>: {...}}}` to the compact reply, and
`_connected_reply` passes its `market_desk` and `signal_root` to it at `/connected/library`.

* desk: "not configured" (no desk), "unreadable" (a desk that never read a book, or any store
  failure), "last good" (a stale book), "configured".
* issuers: one entry per identity key, `issuerKey or folder` of the folder's LAST workspace record;
  per entry `sectorL1`, `sectorL2`, and `indexRating` or `ratingReason`.
* Desk and Signal store failures give "unreadable", `issuers` {}, the rest of the reply intact, and
  are logged by `react_frontend.library_cards` once per failure streak.

Expected values are written from the fixture book (built by `rv_book_workbook.build_rv_book`, rows
chosen by their data-row index), not computed by the production readers. The implementer does not
edit this file.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from rv_book_workbook import build_rv_book

from deploy_workflow import http_base
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.signal import issuers, store
from deploy_workflow.signal.issuers import Form
from deploy_workflow.signal.store import StoreError
from react_frontend import _connected_reply, _library_index, admission, library_cards
from react_frontend import market as market_desk
from react_frontend.market import Desk, MarketStoreCorrupt, Options, Snapshot

START = datetime(2026, 12, 1, 12, tzinfo=UTC)
UNCLASSIFIED = "Unclassified"
DIFFER = "instruments rated differently"
MAPPING = [
    {"tab": "telecoms", "l1": "Communications", "l2": "Telecommunications"},
    {"tab": "software", "l1": "Technology", "l2": "Software & Tech Services"},
]
# Data-row indexes of the issuers' rows in the built book's sheets (the CSV line less the header).
RIDGE = (15, 16)  # telecoms: Kestrel Ridge Finco Inc
POINT = 14  # telecoms: Kestrel Point Holdco LLC
HARROW = 10  # telecoms: Harrow Bay Intermediate Holdings LLC
CREST = (19, 20, 21)  # software: Kestrel Crest Holdco LLC
EDITS = {
    "telecoms": {
        (RIDGE[0], "Ratings"): "Ba3 / BB-",
        (RIDGE[1], "Ratings"): "Ba3 / BB-",
        (POINT, "Ratings"): "Ba2 / BB",
        (HARROW, "Ratings"): "B1 / B+",
    },
    "software": {
        (CREST[0], "Ratings"): "B2 / B",
        (CREST[1], "Ratings"): "B3 / B-",
        (CREST[2], "Ratings"): "B2 / B",
    },
}
# The fixture's identity keys: issuerKey or, with none or an empty one, the folder.
RIDGE_KEY = "id:kestrel-ridge"
CREST_KEY = "crest-run"  # the run has no issuerKey
ZEPHYR_KEY = "zephyr-run"  # the run's issuerKey is ""
HARROW_KEY = "id:harrow-new"  # the folder's last record; the first record says "id:harrow-old"
NIGHT_KEY = "night-run"  # not in the book by its own name; a Signal link names it Kestrel Point
ALL_KEYS = {RIDGE_KEY, CREST_KEY, ZEPHYR_KEY, HARROW_KEY, NIGHT_KEY}

HELD = {"sectorL1": "Communications", "sectorL2": "Telecommunications"}
RIDGE_ENTRY = {**HELD, "indexRating": "Ba3 / BB-"}
CREST_ENTRY = {
    "sectorL1": "Technology",
    "sectorL2": "Software & Tech Services",
    "ratingReason": DIFFER,
}
HARROW_ENTRY = {**HELD, "indexRating": "B1 / B+"}
POINT_ENTRY = {**HELD, "indexRating": "Ba2 / BB"}


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


def _run(folder: str, name_terms: list[str], **identity: str) -> dict[str, Any]:
    return {
        "folder": folder,
        **identity,
        "pathway": "credit_snapshot",
        "issuerTerms": name_terms,
        "modules": {},
    }


def _layout(tmp_path: Path) -> Layout:
    """A layout whose published library holds the five-issuer fixture."""
    runs = {
        "ridge-key": _run("ridge-run", ["Kestrel Ridge Finco Inc"], issuerKey=RIDGE_KEY),
        "crest-key": _run("crest-run", ["Kestrel Crest Holdco LLC"]),  # no issuerKey at all
        "zephyr-key": _run("zephyr-run", ["Zephyr Quay Holdings Ltd"], issuerKey=""),
        "harrow-first": _run("harrow-run", ["Harrow Bay Intermediate Holdings LLC"])
        | {"issuerKey": "id:harrow-old"},
        "harrow-last": _run("harrow-run", ["Harrow Bay Intermediate Holdings LLC"])
        | {"issuerKey": HARROW_KEY},
        "night-key": _run("night-run", ["Nightquay Group plc"]),
    }
    names = {
        "ridge-run": "Kestrel Ridge Finco Inc",
        "crest-run": "Kestrel Crest Holdco LLC",
        "zephyr-run": "Zephyr Quay Holdings Ltd",
        "harrow-run": "Harrow Bay Intermediate Holdings LLC",
        "night-run": "Nightquay Group plc",
    }
    snapshot = {
        "catalogue": {
            "real": [{"id": f, "name": n, "date": "2026-11-16"} for f, n in names.items()]
        },
        "workspace": {"runs": runs, "outputs": {}, "handoffs": {}, "models": []},
        "chips": {},
        "activity": {},
    }
    layout = Layout(tmp_path / "layout")
    library = layout.engine / "library"
    library.mkdir(parents=True)
    (library / "data.js").write_text(f"window.CREDIT_OS_DATA={json.dumps(snapshot)};")
    return layout


def _desk(tmp_path: Path, clock: Clock | None = None, *, read: bool = True) -> Desk:
    """A real desk over a built RV book; with `read` it has read the book once and holds the tab
    mapping, so held issuers get sectors."""
    folder = tmp_path / "books"
    folder.mkdir(exist_ok=True)
    book = build_rv_book(folder / "book.xlsx", edits=EDITS)
    desk = Desk(tmp_path / "desk", clock or Clock())
    desk.configure(Options(str(book), 60, True))
    desk.set_mapping(MAPPING)
    if read:
        desk.refresh_due()
    return desk


def _stale_desk(tmp_path: Path) -> Desk:
    """A good read, then the book is replaced by junk and a refresh falls due: last good."""
    clock = Clock()
    desk = _desk(tmp_path, clock)
    (tmp_path / "books" / "book.xlsx").write_bytes(b"not a workbook")
    clock.now += timedelta(minutes=61)
    desk.refresh_due()
    snapshot = desk.snapshot()
    assert snapshot.read_at is not None
    assert snapshot.stale is True
    return desk


def _signal_root(tmp_path: Path) -> Path:
    """A Signal store with an explicit Admin link: the issuer "Kestrel Point Holdco LLC" is
    linked to the Library issuer of the run `night-run`."""
    root = tmp_path / "signal-root"
    with closing(store.open_db(root)) as db:
        issuers.add_issuer(
            db, Form("Kestrel Point Holdco LLC", (), library_key=NIGHT_KEY), "Mara L"
        )
    return root


VIAS = ("index", "route")


def _body(layout: Layout, via: str, **wiring: Any) -> dict[str, Any]:
    reply: http_base.Reply | None
    if via == "index":
        reply = _library_index(layout, **wiring)
    else:
        reply = _connected_reply(layout, urlsplit("/connected/library"), {}, {}, **wiring)
    assert reply is not None and reply.status == 200
    return reply.body  # type: ignore[no-any-return]


@pytest.fixture
def layout(tmp_path: Path) -> Layout:
    return _layout(tmp_path)


# --- 1a. no desk ----------------------------------------------------------------------------------


@pytest.mark.parametrize("via", VIAS)
def test_no_desk_is_not_configured_with_no_issuers(layout: Layout, via: str) -> None:
    assert _body(layout, via)["rv"] == {"desk": "not configured", "issuers": {}}
    assert _body(layout, via, market_desk=None, signal_root=None)["rv"] == {
        "desk": "not configured",
        "issuers": {},
    }


# --- 1b. never read -------------------------------------------------------------------------------


@pytest.mark.parametrize("via", VIAS)
def test_a_desk_that_never_read_a_book_is_unreadable(
    tmp_path: Path, layout: Layout, via: str
) -> None:
    desk = _desk(tmp_path, read=False)
    assert desk.snapshot().read_at is None
    assert _body(layout, via, market_desk=desk)["rv"] == {"desk": "unreadable", "issuers": {}}


class _FixedSnapshotDesk:
    """A desk whose snapshot is one real `Snapshot` value, for a state a real desk never gives
    (stale with no read)."""

    def __init__(self, snapshot: Snapshot) -> None:
        self._snapshot = snapshot

    def snapshot(self) -> Snapshot:
        return self._snapshot


@pytest.mark.parametrize("via", VIAS)
def test_a_never_read_snapshot_is_unreadable_even_when_stale(layout: Layout, via: str) -> None:
    desk = _FixedSnapshotDesk(Snapshot(None, True))
    body = _body(layout, via, market_desk=desk)
    assert body["rv"] == {"desk": "unreadable", "issuers": {}}


# --- 1c. configured: literal values ---------------------------------------------------------------


def _assert_configured(rv: dict[str, Any]) -> None:
    assert rv["desk"] == "configured"
    issuers_ = rv["issuers"]
    assert issuers_[RIDGE_KEY] == RIDGE_ENTRY  # held, one rating text on both rows
    assert issuers_[CREST_KEY] == CREST_ENTRY  # held, no issuerKey: the folder is the key
    assert issuers_[HARROW_KEY] == HARROW_ENTRY  # held; the folder's last record names the key
    for unheld in (ZEPHYR_KEY, NIGHT_KEY):  # not in the book (an empty issuerKey: the folder)
        entry = issuers_[unheld]
        assert entry["sectorL1"] == UNCLASSIFIED
        assert entry["sectorL2"] == UNCLASSIFIED
        assert "indexRating" not in entry and "ratingReason" not in entry


@pytest.mark.parametrize("via", VIAS)
def test_a_configured_desk_gives_sectors_and_ratings_per_identity_key(
    tmp_path: Path, layout: Layout, via: str
) -> None:
    desk = _desk(tmp_path)
    rv = _body(layout, via, market_desk=desk, signal_root=None)["rv"]
    _assert_configured(rv)
    # The same values as the readers give over the same snapshot and identities.
    snapshot = desk.snapshot()
    visible = admission.admitted(admission.published(layout) or {}, layout)
    ids = market_desk.issuer_identities(visible, None)
    from react_frontend.coverage_market import issuer_index_ratings, issuer_sectors

    assert rv == library_cards.library_sectors(
        library_cards.library_desk(snapshot),
        issuer_sectors(snapshot, ids),
        issuer_index_ratings(snapshot, ids),
    )


# --- 1d. stale ------------------------------------------------------------------------------------


@pytest.mark.parametrize("via", VIAS)
def test_a_stale_book_is_last_good_with_its_values_kept(tmp_path: Path, via: str) -> None:
    layout = _layout(tmp_path)
    rv = _body(layout, via, market_desk=_stale_desk(tmp_path))["rv"]
    assert rv["desk"] == "last good"
    _assert_configured({**rv, "desk": "configured"})


# --- 1e. the Signal link --------------------------------------------------------------------------


@pytest.mark.parametrize("via", VIAS)
def test_a_signal_link_changes_the_match_and_the_route_passes_signal_root(
    tmp_path: Path, layout: Layout, via: str
) -> None:
    desk = _desk(tmp_path)
    root = _signal_root(tmp_path)
    without = _body(layout, via, market_desk=desk, signal_root=None)["rv"]["issuers"]
    linked = _body(layout, via, market_desk=desk, signal_root=root)["rv"]["issuers"]
    assert without[NIGHT_KEY]["sectorL1"] == UNCLASSIFIED
    assert linked[NIGHT_KEY] == POINT_ENTRY  # matched through the linked Signal issuer's name
    for key in ALL_KEYS - {NIGHT_KEY}:  # nothing else moves
        assert linked[key] == without[key]


# --- 1f. failures ---------------------------------------------------------------------------------


class _FaultDesk:
    """A desk that fails or reads as the test says (a plain class: it has a `__dict__`, where the
    library holds its failure streak)."""

    def __init__(self, good: Desk) -> None:
        self.good = good
        self.error: Exception | None = None
        self.reads = 0

    def snapshot(self) -> Snapshot:
        self.reads += 1
        if self.error is not None:
            raise self.error
        return self.good.snapshot()


ERRORS = [
    pytest.param(sqlite3.OperationalError("database is locked"), id="sqlite3"),
    pytest.param(OSError("disk"), id="oserror"),
    pytest.param(StoreError("store"), id="storeerror"),
    pytest.param(MarketStoreCorrupt("corrupt"), id="corrupt"),
]


def _library_errors(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [
        r
        for r in caplog.records
        if r.name == "react_frontend.library_cards" and r.levelno == logging.ERROR
    ]


@pytest.mark.parametrize("via", VIAS)
@pytest.mark.parametrize("error", ERRORS)
def test_a_desk_failure_is_unreadable_with_the_reply_intact(
    tmp_path: Path, layout: Layout, via: str, error: Exception
) -> None:
    desk = _FaultDesk(_desk(tmp_path))
    baseline = dict(_body(layout, via))
    baseline.pop("rv")
    desk.error = error
    body = _body(layout, via, market_desk=desk)
    assert body["rv"] == {"desk": "unreadable", "issuers": {}}
    assert {k: v for k, v in body.items() if k != "rv"} == baseline


@pytest.mark.parametrize("error", ERRORS)
def test_a_repeating_failure_logs_one_error_and_a_new_streak_one_more(
    tmp_path: Path, layout: Layout, caplog: pytest.LogCaptureFixture, error: Exception
) -> None:
    desk = _FaultDesk(_desk(tmp_path))
    caplog.set_level(logging.DEBUG)
    desk.error = error
    for _ in range(2):
        assert _body(layout, "index", market_desk=desk)["rv"]["desk"] == "unreadable"
    assert len(_library_errors(caplog)) == 1
    desk.error = None
    desk.reads = 0
    assert _body(layout, "index", market_desk=desk)["rv"]["desk"] == "configured"
    assert desk.reads == 1  # one desk read per reply, shared by the desk status and both readers
    assert len(_library_errors(caplog)) == 1
    desk.error = error
    assert _body(layout, "index", market_desk=desk)["rv"]["desk"] == "unreadable"
    assert len(_library_errors(caplog)) == 2


@pytest.mark.parametrize("via", VIAS)
def test_an_unreadable_signal_store_is_unreadable_and_names_the_signal_store(
    tmp_path: Path, layout: Layout, caplog: pytest.LogCaptureFixture, via: str
) -> None:
    root = tmp_path / "signal-root"
    (root / "signal").mkdir(parents=True)
    (root / "signal" / "signal.db").write_bytes(b"this is not a sqlite database" * 20)
    desk = _desk(tmp_path)
    baseline = dict(_body(layout, via))
    baseline.pop("rv")
    caplog.set_level(logging.DEBUG)
    body = _body(layout, via, market_desk=desk, signal_root=root)
    assert body["rv"] == {"desk": "unreadable", "issuers": {}}
    assert {k: v for k, v in body.items() if k != "rv"} == baseline
    errors = _library_errors(caplog)
    assert len(errors) == 1
    assert "Signal" in errors[0].getMessage()


# --- 1g. keys -------------------------------------------------------------------------------------


@pytest.mark.parametrize("via", VIAS)
def test_rv_issuer_keys_are_the_identity_key_of_each_folders_last_record(
    tmp_path: Path, layout: Layout, via: str
) -> None:
    rv = _body(layout, via, market_desk=_desk(tmp_path))["rv"]
    # issuerKey or folder: none and "" fall back to the folder; two records, the last one's key.
    assert set(rv["issuers"]) == ALL_KEYS
    assert "id:harrow-old" not in rv["issuers"]


# --- 1h. no deeper fields -------------------------------------------------------------------------


def _all_keys(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from _all_keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _all_keys(inner)


@pytest.mark.parametrize("via", VIAS)
def test_rv_carries_no_tab_l3_sub_group_or_source(tmp_path: Path, layout: Layout, via: str) -> None:
    rv = _body(layout, via, market_desk=_desk(tmp_path))["rv"]
    assert set(rv) == {"desk", "issuers"}
    assert rv["issuers"]
    assert not {"tab", "l3", "subGroup", "source"} & set(_all_keys(rv))
    for entry in rv["issuers"].values():
        assert set(entry) <= {"sectorL1", "sectorL2", "sectorReason", "indexRating", "ratingReason"}
