"""Synthetic regressions for IQ membership and issuer-list resolution (R-17, R-18, R-38)."""

from __future__ import annotations

import logging
import sqlite3
from datetime import UTC, datetime
from typing import cast

import pytest

from deploy_workflow import rv_matching
from deploy_workflow.iq import inputs
from deploy_workflow.iq.inputs import RunRef
from deploy_workflow.rv_book import (
    BICS_HEADERS,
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


def _run(label: str = "public", name: str | None = None, folder: str = "f1") -> RunRef:
    return RunRef(folder, None, name, None, None, "d" * 8, None, cast("inputs.Label", label))


def _issuer(key: str, name: str, *runs: RunRef) -> inputs.Issuer:
    return inputs.Issuer(key, name, runs or (_run(),))


ISSUERS = {
    "id:p": _issuer("id:p", "Example P"),
    "id:q": _issuer("id:q", "Example Q"),
    "id:r": _issuer("id:r", "Example R"),
    "id:s": _issuer("id:s", "Example S"),
    "id:t": _issuer("id:t", "Example T"),
    "id:u": _issuer("id:u", "Shared Name"),
    "id:v": _issuer("id:v", "Shared Name"),
}
A1 = {"Industry": "Industry A", "Sector": "Sector A1"}
ROWS = (
    _row(2, "Example P", A1),
    _row(3, "Example Q", A1),
    _row(4, "Example Q", {"Industry": "Industry A", "Sector": "Sector A2"}),
    _row(5, "Example R", dict(zip(BICS_HEADERS, ("Bics L1", "Bics L2"), strict=True))),
    _row(6, "Shared Name", A1),
)


def _snap(*rows: RvRow, kept: bool = False, stale: bool = False) -> market.Snapshot:
    return market.Snapshot(None, stale, book=_book(_tab(rows, kept=kept)))


def test_r17_membership_from_matched_rows() -> None:
    got = iq_topics.members(ISSUERS, _desk(_snap(*ROWS)))
    assert got.status == "ready"
    assert got.by_topic == {"industry:Industry A": ("id:p",), "sector:Sector A1": ("id:p",)}
    assert got.unclassified == ("id:q", "id:r")  # rows differ; BICS only
    assert got.catalogue.industries == ("Industry A",)
    assert got.catalogue.sectors == ("Sector A1", "Sector A2")
    assert not got.stale


def test_r17_industry_without_sector_is_industry_member_only() -> None:
    rows = (_row(2, "Example P", {"Industry": "Industry A"}),)
    got = iq_topics.members({"id:p": ISSUERS["id:p"]}, _desk(_snap(*rows)))
    assert got.by_topic == {"industry:Industry A": ("id:p",)}


def test_r17_text_is_as_written_not_mapped() -> None:
    mapped = market.Snapshot(
        None,
        False,
        book=_book(_tab((_row(2, "Example P", {}),))),
        mapping={"Example Desk": ("Mapped Industry", "Mapped Sector")},
    )
    got = iq_topics.members({"id:p": ISSUERS["id:p"]}, _desk(mapped))
    assert got.by_topic == {}
    assert got.unclassified == ("id:p",)


def test_r17_alias_from_a_run_name_matches() -> None:
    issuer = _issuer("id:p", "Other Name", _run(name="Example P"), _run(name="Example P"))
    got = iq_topics.members({"id:p": issuer}, _desk(_snap(*ROWS[:1])))
    assert got.by_topic["sector:Sector A1"] == ("id:p",)


def test_r17_conflicting_names_are_members_of_none() -> None:
    got = iq_topics.members(ISSUERS, _desk(_snap(*ROWS)))
    members_ = {key for keys in got.by_topic.values() for key in keys}
    assert not members_ & {"id:s", "id:t", "id:u", "id:v"}
    assert not {"id:s", "id:t", "id:u", "id:v"} & set(got.unclassified)


def test_stale_from_snapshot_or_kept_matched_tab() -> None:
    assert iq_topics.members(ISSUERS, _desk(_snap(*ROWS, stale=True))).stale
    assert iq_topics.members(ISSUERS, _desk(_snap(*ROWS, kept=True))).stale


def test_one_match_call_for_all_issuers(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    real = rv_matching.match_issuers

    def wrapped(rows, issuers, *args, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(len(issuers))
        return real(rows, issuers, *args, **kwargs)

    monkeypatch.setattr(rv_matching, "match_issuers", wrapped)
    iq_topics.members(ISSUERS, _desk(_snap(*ROWS)))
    assert calls == [len(ISSUERS)]


@pytest.mark.parametrize("error", [sqlite3.OperationalError("x"), OSError("x")])
def test_r18_snapshot_errors_are_unavailable_and_logged_by_name(
    error: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        got = iq_topics.members(ISSUERS, _desk(error))
    assert got.status == "unavailable"
    assert got.by_topic == {}
    text = " ".join(r.getMessage() for r in caplog.records)
    assert type(error).__name__ in text
    assert not any(name in text for name in ("id:p", "Example"))


def test_r18_corrupt_store_is_unavailable() -> None:
    corrupt = market.MarketStoreCorrupt("x")
    assert iq_topics.members(ISSUERS, _desk(corrupt)).status == "unavailable"


def test_r18_no_desk_and_no_book_are_unavailable() -> None:
    assert iq_topics.members(ISSUERS, None).status == "unavailable"
    assert iq_topics.members(ISSUERS, _desk(market.Snapshot(None, False))).status == "unavailable"


def test_r18_empty_read_book_is_ready_with_empty_catalogue() -> None:
    got = iq_topics.members(ISSUERS, _desk(_snap()))
    assert got.status == "ready"
    assert got.by_topic == {}
    assert got.catalogue.industries == got.catalogue.sectors == ()


def test_r38_labels() -> None:
    issuers = {
        "id:p": _issuer("id:p", "Example P", _run("private")),
        "id:q": _issuer("id:q", "Example Q", _run("public")),
        "id:r": _issuer("id:r", "Example R", _run("public"), _run("private", folder="f2")),
    }
    got = iq_topics.resolve_names(["id:r", "id:p", "id:q", "id:p"], issuers)
    assert [(r.key, r.name, r.label) for r in got] == [
        ("id:r", "Example R", "private"),
        ("id:p", "Example P", "private"),
        ("id:q", "Example Q", "public"),
        ("id:p", "Example P", "private"),
    ]


@pytest.mark.parametrize("bad", ["ID:P", "id:p ", " id:p", "id:x"])
def test_r38_unknown_keys_are_refused_never_matched(bad: str) -> None:
    with pytest.raises(iq_topics.NamesRefused) as caught:
        iq_topics.resolve_names(["id:q", bad, "id:z"], ISSUERS | {"id:p": ISSUERS["id:p"]})
    assert not isinstance(caught.value, ValueError)
    assert caught.value.code == "unknown_issuer"
    assert caught.value.keys == (bad, "id:z")
    assert str(caught.value) == "unknown_issuer"
