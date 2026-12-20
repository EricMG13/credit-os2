"""Synthetic regressions for IQ membership and issuer-list resolution (R-17, R-18, R-38)."""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Any, Literal, cast

import pytest
from iq_topics_helpers import (
    A1,
    A1_BY_P,
    A2_BY_P,
    B1,
    FIGI1,
    FIGI2,
    FIGI9,
    P_NAMES,
    P_PUB,
    SECTOR_A2,
    _book,
    _desk,
    _desk_of,
    _library,
    _no_identifier_is_logged,  # noqa: F401  (autouse, R-66)
    _pub,
    _row,
    _rr,
    _run_members,
    _tab,
    _wrap,
)

from deploy_workflow import rv_matching
from deploy_workflow.credit_os import store as credit_store
from deploy_workflow.iq import inputs, topic_keys
from deploy_workflow.iq.inputs import RunRef
from deploy_workflow.rv_book import (
    BICS_HEADERS,
    RvRow,
)
from deploy_workflow.signal.store import StoreError
from react_frontend import iq_topics, market


def _run(label: str | None = "public", name: str | None = None, folder: str = "f1") -> RunRef:
    return RunRef(
        folder, None, name, None, None, "d" * 8, None, cast("Literal['public', 'private']", label)
    )


def _issuer(key: str, name: str, *runs: RunRef) -> inputs.Issuer:
    return inputs.Issuer(key, name, runs or (_run(name=name),))


ISSUERS = {
    "id:p": _issuer("id:p", "Example P"),
    "id:q": _issuer("id:q", "Example Q"),
    "id:r": _issuer("id:r", "Example R"),
    "id:s": _issuer("id:s", "Example S"),
    "id:t": _issuer("id:t", "Example T"),
    "id:u1": _issuer("id:u1", "Example U"),
    "id:u2": _issuer("id:u2", "Example U"),
}


ROWS = (
    _row(2, "Example P", A1),
    _row(3, "Example Q", A1),
    _row(4, "Example Q", {"Industry": "Industry A", "Sector": "Sector A2"}),
    _row(5, "Example R", dict(zip(BICS_HEADERS, ("Bics L1", "Bics L2"), strict=True))),
    _row(6, "Example U", A1),
)


def _pub_of(issuers: dict[str, inputs.Issuer]) -> dict[str, Any]:
    """A publication in Coverage's form holding an entry and a record for every run's folder."""
    runs = [run for one in issuers.values() for run in one.runs]
    return {
        "workspace": {
            "runs": {
                f"r{n}": {"folder": run.folder, "issuer": run.name or "", "issuerKey": None}
                for n, run in enumerate(runs)
            }
        },
        "catalogue": {"real": [{"id": run.folder, "name": run.name or ""} for run in runs]},
    }


def _members(issuers: dict[str, inputs.Issuer], desk: market.Desk | None) -> iq_topics.Membership:
    return iq_topics.members(issuers, desk, _pub_of(issuers), None)


def _snap(*rows: RvRow, kept: bool = False, stale: bool = False) -> market.Snapshot:
    return market.Snapshot(None, stale, book=_book(_tab(rows, kept=kept)))


def test_r17_membership_from_matched_rows() -> None:
    got = _members(ISSUERS, _desk(_snap(*ROWS)))
    assert got.status == "ready"
    assert got.by_topic == {"industry:Industry A": ("id:p",), "sector:Sector A1": ("id:p",)}
    assert got.unclassified == ("id:q", "id:r")  # rows differ; BICS only
    assert got.catalogue.industries == ("Industry A",)
    assert got.catalogue.sectors == ("Sector A1", "Sector A2")
    assert not got.stale


def test_r17_industry_without_sector_is_industry_member_only() -> None:
    rows = (_row(2, "Example P", {"Industry": "Industry A"}),)
    got = _members({"id:p": ISSUERS["id:p"]}, _desk(_snap(*rows)))
    assert got.by_topic == {"industry:Industry A": ("id:p",)}


def test_r17_text_is_as_written_not_mapped() -> None:
    mapped = market.Snapshot(
        None,
        False,
        book=_book(_tab((_row(2, "Example P", {}),))),
        mapping={"Example Desk": ("Mapped Industry", "Mapped Sector")},
    )
    got = _members({"id:p": ISSUERS["id:p"]}, _desk(mapped))
    assert got.by_topic == {}
    assert got.unclassified == ("id:p",)


def test_r17_alias_from_a_run_name_matches() -> None:
    issuer = _issuer("id:p", "Other Name", _run(name="Example P"), _run(name="Example P"))
    got = _members({"id:p": issuer}, _desk(_snap(*ROWS[:1])))
    assert got.by_topic["sector:Sector A1"] == ("id:p",)


def test_r17_conflicting_names_are_members_of_none() -> None:
    got = _members(ISSUERS, _desk(_snap(*ROWS)))
    members_ = {key for keys in got.by_topic.values() for key in keys}
    assert not members_ & {"id:s", "id:t", "id:u1", "id:u2"}
    assert not {"id:s", "id:t", "id:u1", "id:u2"} & set(got.unclassified)


def test_stale_from_snapshot_or_kept_matched_tab() -> None:
    assert _members(ISSUERS, _desk(_snap(*ROWS, stale=True))).stale
    assert _members(ISSUERS, _desk(_snap(*ROWS, kept=True))).stale


def test_one_match_call_for_all_issuers(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    real = rv_matching.match_issuers

    def wrapped(rows, issuers, *args, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(len(issuers))
        return real(rows, issuers, *args, **kwargs)

    monkeypatch.setattr(rv_matching, "match_issuers", wrapped)
    _members(ISSUERS, _desk(_snap(*ROWS)))
    assert calls == [len(ISSUERS)]


@pytest.mark.parametrize(
    "error", [sqlite3.OperationalError("x"), OSError("x"), market.MarketStoreCorrupt("x")]
)
def test_r18_snapshot_errors_are_unavailable_and_logged_by_name(
    error: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        got = _members(ISSUERS, _desk(error))
    assert got == iq_topics.Membership({}, (), topic_keys.Catalogue((), ()), "unavailable", False)
    text = " ".join(r.getMessage() for r in caplog.records)
    assert type(error).__name__ in text
    assert not any(name in text for name in ("id:p", "Example"))


def test_r18_no_desk_and_no_book_are_unavailable() -> None:
    gone = iq_topics.Membership({}, (), topic_keys.Catalogue((), ()), "unavailable", False)
    assert _members(ISSUERS, None) == gone
    assert _members(ISSUERS, _desk(market.Snapshot(None, False))) == gone


def test_r18_empty_read_book_is_ready_with_empty_catalogue() -> None:
    got = _members(ISSUERS, _desk(_snap()))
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


def test_r38_order_does_not_hide_a_private_run() -> None:
    issuers = {
        "id:p": _issuer("id:p", "Example P", _run("private"), _run("public", folder="f2")),
        "id:q": _issuer(
            "id:q",
            "Example Q",
            _run("public"),
            _run("private", folder="f2"),
            _run("public", folder="f3"),
        ),
    }
    assert [r.label for r in iq_topics.resolve_names(["id:p", "id:q"], issuers)] == [
        "private",
        "private",
    ]


def test_r38_issuer_without_runs_fails_closed() -> None:
    issuers = {"id:p": inputs.Issuer("id:p", "Example P", ())}
    with pytest.raises(ValueError, match="^issuer_without_runs$"):
        iq_topics.resolve_names(["id:p"], issuers)


@pytest.mark.parametrize("label", [None, "Private", ""])
def test_r38_label_is_public_only_when_exactly_public(label: str | None) -> None:
    issuers = {"id:p": _issuer("id:p", "Example P", _run("public"), _run(label, folder="f2"))}
    assert iq_topics.resolve_names(["id:p"], issuers)[0].label == "private"


def test_s3c2_sectors_differ_issuer_with_agreeing_industry_rows_is_a_member() -> None:
    bics = dict(zip(BICS_HEADERS, ("Bics L1", "Bics L2"), strict=True))
    issuers = {"id:p": ISSUERS["id:p"]}
    rows = (_row(2, "Example P", A1), _row(3, "Example P", A1 | bics))
    want = {"industry:Industry A": ("id:p",), "sector:Sector A1": ("id:p",)}
    assert _members(issuers, _desk(_snap(*rows))).by_topic == want
    mapped = market.Snapshot(
        None,
        False,
        book=_book(_tab(rows)),
        mapping={"Example Desk": ("Mapped Industry", "Mapped Sector")},
    )
    assert _members(issuers, _desk(mapped)).by_topic == want


def test_s3c3_text_key_for_refuses_leaves_the_issuer_unclassified() -> None:
    rows = (
        _row(2, "Example P", {"Industry": "Industry\nA", "Sector": "Sector\tA1"}),
        _row(3, "Example Q", A1),
    )
    issuers = {"id:p": ISSUERS["id:p"], "id:q": ISSUERS["id:q"]}
    got = _members(issuers, _desk(_snap(*rows)))
    assert got.status == "ready"
    assert got.unclassified == ("id:p",)
    assert got.by_topic == {"industry:Industry A": ("id:q",), "sector:Sector A1": ("id:q",)}


def test_names_never_match_on_a_folder_name() -> None:
    issuer = _issuer(
        "id:p", "Other Name", RunRef("Example P", None, None, None, None, "d" * 8, None, "public")
    )
    named = _issuer("id:q", "Example P", _run(name=None, folder="Example P"))
    for key, one in (("id:p", issuer), ("id:q", named)):
        got = _members({key: one}, _desk(_snap(*ROWS[:1])))
        assert got.by_topic == {}
        assert got.unclassified == ()


def test_issuer_name_counts_only_when_a_run_records_a_name() -> None:
    issuer = _issuer("id:p", "Other Name", _run(name="Example P"))
    got = _members({"id:p": issuer}, _desk(_snap(*ROWS[:1])))
    assert got.by_topic["sector:Sector A1"] == ("id:p",)
    row = (_row(2, "Other Name", A1),)
    assert _members({"id:p": issuer}, _desk(_snap(*row))).by_topic == got.by_topic


def test_b14_f9_catalogue_excludes_control_character_entries() -> None:
    rows = (
        _row(2, "Example P", {"Industry": "Industry\nA", "Sector": "Sector\tA1"}),
        _row(3, "Example Q", A1),
    )
    got = _members({"id:p": ISSUERS["id:p"], "id:q": ISSUERS["id:q"]}, _desk(_snap(*rows)))
    assert got.catalogue == topic_keys.Catalogue(("Industry A",), ("Sector A1",))

    bad_only = (_row(2, "Example P", {"Industry": "Bad\x00Ind", "Sector": "Bad\rSec"}),)
    empty = _members({"id:p": ISSUERS["id:p"]}, _desk(_snap(*bad_only)))
    assert empty.catalogue == topic_keys.Catalogue((), ())


def test_b14_f10_membership_by_topic_is_immutable() -> None:
    unavailable = iq_topics.members(ISSUERS, None, None, None)
    ready = _members({"id:p": ISSUERS["id:p"]}, _desk(_snap(*ROWS[:1])))
    for mapping in (iq_topics._UNAVAILABLE.by_topic, unavailable.by_topic, ready.by_topic):
        with pytest.raises(TypeError):
            cast("dict[str, Any]", mapping)["x"] = ("id:p",)


def test_b18_f14_empty_runs_issuer_is_marked_unplaceable() -> None:
    empty = inputs.Issuer("id:empty", "Example Empty", ())
    issuers = {"id:empty": empty, "id:p": ISSUERS["id:p"]}
    publication = _pub_of({"id:p": ISSUERS["id:p"]})
    rows = (*ROWS[:1], _row(3, "Example Empty", A1))
    admitted = iq_topics._admitted_publication(publication, issuers)
    _, unplaceable = iq_topics._place(issuers, admitted, _snap(*rows), {})
    assert "id:empty" in unplaceable
    got = iq_topics.members(issuers, _desk(_snap(*rows)), publication, None)
    assert got.by_topic == {"industry:Industry A": ("id:p",), "sector:Sector A1": ("id:p",)}
    assert "id:empty" not in got.unclassified


def test_t7b_01_binding_wins_over_a_name_match_synthetic_regression() -> None:
    got = _run_members(_library(_rr("fp", "Example P", "p")), P_PUB, **{"id:p": (FIGI1, P_NAMES)})
    assert got.by_topic == A1_BY_P
    assert got.unclassified == ()


def test_t7b_02_no_binding_is_the_name_match_synthetic_regression() -> None:
    got = _run_members(_library(_rr("fp", "Example P", "p")), P_PUB)
    assert got.by_topic == A2_BY_P
    assert got.unclassified == ()


def test_t7b_03_bound_rows_under_another_name_synthetic_regression() -> None:
    issuers = _library(_rr("fp", "Example P", "p"))
    same = (_row(2, "Example R", A1 | {"FIGI": FIGI1}), _row(3, "Example R", A1))
    got = _run_members(issuers, P_PUB, same, **{"id:p": (FIGI1, P_NAMES)})
    assert got.by_topic == A1_BY_P
    assert got.unclassified == ()
    differ = (_row(2, "Example R", A1 | {"FIGI": FIGI1}), _row(3, "Example R", SECTOR_A2))
    got = _run_members(issuers, P_PUB, differ, **{"id:p": (FIGI1, P_NAMES)})
    assert got.by_topic == {}
    assert got.unclassified == ("id:p",)


def test_t7b_04_contested_row_belongs_to_neither_synthetic_regression() -> None:
    issuers = _library(_rr("fp", "Example P", "p"), _rr("fq", "Example Q", "q"))
    publication = _pub(
        ("fp", "Example P", "id:p", ["Example P", "p"]),
        ("fq", "Example Q", "id:q", ["Example Q", "q"]),
    )
    rows = (_row(2, "Example Q", A1 | {"FIGI": FIGI1}),)
    got = _run_members(issuers, publication, rows, **{"id:p": (FIGI1, P_NAMES)})
    assert got.by_topic == {}
    assert got.unclassified == ()


def test_t7b_05_binding_not_in_the_book_synthetic_regression() -> None:
    got = _run_members(_library(_rr("fp", "Example P", "p")), P_PUB, **{"id:p": (FIGI9, P_NAMES)})
    assert got.by_topic == A2_BY_P
    assert got.unclassified == ()


def test_t7b_06_binding_from_other_names_is_not_kept_synthetic_regression() -> None:
    issuers = _library(_rr("fp", "Example P", "p"))
    for names in (("example r",), None):
        got = _run_members(issuers, P_PUB, **{"id:p": (FIGI1, names)})
        assert got.by_topic == A2_BY_P
        assert got.unclassified == ()


def test_t7b_07_library_key_reaches_the_iq_issuer_by_folder_synthetic_regression() -> None:
    issuers = _library(_rr("f1"))
    assert list(issuers) == ["run:f1"]
    publication = _pub(("f1", "Example T", None, []))
    del publication["workspace"]["runs"]["run-f1"]["issuer"]  # the run records no name
    rows = (_row(2, "Example R", A1 | {"FIGI": FIGI1}),)
    got = _run_members(issuers, publication, rows, f1=(FIGI1, ("example t",)))
    assert got.by_topic == {"industry:Industry A": ("run:f1",), "sector:Sector A1": ("run:f1",)}
    assert got.unclassified == ()
    unbound = _run_members(issuers, publication, rows)
    assert unbound.by_topic == {}


def test_t7b_08_binding_tells_same_named_issuers_apart_synthetic_regression() -> None:
    issuers = _library(_rr("fu1", "Example U", "u1"), _rr("fu2", "Example U", "u2"))
    publication = _pub(
        ("fu1", "Example U", "id:u1", ["Example U", "u1"]),
        ("fu2", "Example U", "id:u2", ["Example U", "u2"]),
    )
    rows = (_row(2, "Example U", A1 | {"FIGI": FIGI1}),)
    got = _run_members(issuers, publication, rows, **{"id:u1": (FIGI1, ("example u", "u1"))})
    assert got.by_topic == {"industry:Industry A": ("id:u1",), "sector:Sector A1": ("id:u1",)}
    assert got.unclassified == ()


def test_r60_each_reused_function_is_called_once_with_the_stated_arguments(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ident = _wrap(monkeypatch, market, "issuer_identities")
    bound = _wrap(monkeypatch, market, "bound_figis")
    groups = _wrap(monkeypatch, credit_store, "issuer_groups")
    match = _wrap(monkeypatch, rv_matching, "match_issuers")
    issuers = _library(_rr("fp", "Example P", "p"), _rr("fq", "Example Q", "q"))
    handed = _pub(
        ("fp", "Example P", "id:p", ["Example P", "p"]),
        ("fq", "Example Q", "id:q", ["Example Q", "q"]),
        ("fn", "Example R", "id:p", ["Example R"]),
    )
    snap = market.Snapshot(
        None,
        False,
        book=_book(_tab(B1)),
        bound={"id:p": market.BoundFigis(frozenset({FIGI1}), P_NAMES)},
    )
    iq_topics.members(issuers, _desk(snap), handed, tmp_path)
    assert len(ident) == 1
    (args, kwargs, identities) = ident[0]
    assert args[0] is not handed
    assert args[1] is None
    assert kwargs == {"pinned": ()}
    assert len(bound) == 1
    assert bound[0][0][0] is snap
    assert bound[0][0][1] == identities
    assert len(groups) == 1
    assert groups[0][0][0] == {"fp": ("Example P", "p"), "fq": ("Example Q", "q")}
    assert len(match) == 1
    assert len(match[0][0][1]) == 2
    assert match[0][0][4] == {"id:p": frozenset({FIGI1})}


def test_r61_a_folders_key_is_the_one_issuer_identities_gives_and_is_iqs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ident = _wrap(monkeypatch, market, "issuer_identities")
    issuers = _library(
        _rr("a1", "Example P", "p"),
        _rr("a2", "Example T", "p"),
        _rr("q1", "Example Q"),
        _rr("f1"),
    )
    handed = _pub(
        ("a1", "Example P", "id:other", ["x"]),
        ("a2", "Example T", "id:other", ["x"]),
        ("q1", "Example Q", "id:other", ["x"]),
        ("f1", "Example T", "id:other", ["x"]),
    )
    iq_topics.members(issuers, _desk_of(B1), handed, None)
    admitted = ident[0][0][0]
    assert {one.key for one in ident[0][2]} == {"id:p", "name:Example Q", "f1"}
    assert iq_topics._folder_keys(admitted) == {
        "a1": "id:p",
        "a2": "id:p",
        "q1": "name:Example Q",
        "f1": "f1",
    }
    assert sorted(issuers) == ["id:p", "name:Example Q", "run:f1"]
    orphan: iq_topics.AdmittedPublication = {
        "workspace": {"runs": {}},
        "catalogue": {"real": [{"id": "z", "name": "N"}]},
    }
    assert iq_topics._folder_keys(orphan) == {}


def _stored_of(
    monkeypatch: pytest.MonkeyPatch,
    issuers: dict[str, inputs.Issuer],
    pub: dict[str, Any],
    **b: Any,
) -> dict[str, frozenset[str]]:
    match = _wrap(monkeypatch, rv_matching, "match_issuers")
    iq_topics.members(issuers, _desk_of(B1, **b), pub, None)
    return dict(match[0][0][4])


def test_r62_no_two_issuers_share_a_bound_key_and_none_holds_two(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    one = _library(_rr("fa", "Example P", "p"), _rr("fb", "Example T", "p"))
    terms = ["Example P", "Example T", "p"]
    pub = _pub(("fa", "Example P", "id:p", terms), ("fb", "Example T", "id:p", terms))
    got = _stored_of(monkeypatch, one, pub, **{"id:p": (FIGI1, ("example p", "example t", "p"))})
    assert got == {"id:p": frozenset({FIGI1})}
    three = _library(
        _rr("fu1", "Example U", "u1"), _rr("fu2", "Example U", "u2"), _rr("fu0", "Example U")
    )
    pub = _pub(
        ("fu1", "Example U", "id:u1", ["Example U", "u1"]),
        ("fu2", "Example U", "id:u2", ["Example U", "u2"]),
        ("fu0", "Example U", "name:Example U", ["Example U"]),
    )
    got = _stored_of(
        monkeypatch,
        three,
        pub,
        **{
            "id:u1": (FIGI1, ("example u", "u1")),
            "id:u2": (FIGI2, ("example u", "u2")),
            "name:Example U": (FIGI9, ("example u",)),
        },
    )
    assert got == {
        "id:u1": frozenset({FIGI1}),
        "id:u2": frozenset({FIGI2}),
        "name:Example U": frozenset({FIGI9}),
    }


def test_r63_an_issuer_that_cannot_be_placed_is_a_member_of_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    match = _wrap(monkeypatch, rv_matching, "match_issuers")
    issuers = _library(_rr("fu1", "Example U", "u1"), _rr("fu2", "Example U", "u2"))
    pub = _pub(("fu1", "Example U", "id:u1", ["Example U", "u1"]))
    rows = (_row(2, "Example U", A1),)
    got = _run_members(issuers, pub, rows)
    assert got.by_topic == {}
    assert got.unclassified == ()
    assert len(match[0][0][1]) == 2
    assert match[0][0][4] == {}
    # Rows under the unplaceable issuer's name that differ in Sector are not listed either.
    solo = _library(_rr("fp", "Example P", "p"))
    split = (_row(2, "Example P", A1), _row(3, "Example P", SECTOR_A2))
    assert _run_members(solo, P_PUB, split).unclassified == ("id:p",)
    gone = _run_members(solo, _pub(), split)
    assert (gone.by_topic, gone.unclassified) == ({}, ())
    # An issuer that shares nothing with it keeps its membership.
    both = _library(_rr("fp", "Example P", "p"), _rr("fq", "Example Q", "q"))
    rows = (_row(2, "Example P", A1), _row(3, "Example Q", SECTOR_A2))
    kept = _run_members(both, P_PUB, rows)
    assert kept.by_topic == A1_BY_P
    assert kept.unclassified == ()


def test_r63_a_folder_with_a_record_and_no_catalogue_entry_is_a_member_of_none() -> None:
    issuers = _library(_rr("fp", "Example P", "p"))
    publication = _pub(("fp", "Example P", "id:p", ["Example P", "p"]))
    publication["catalogue"]["real"] = []
    got = _run_members(issuers, publication, **{"id:p": (FIGI1, ("example r",))})
    assert got.by_topic == {}
    assert got.unclassified == ()


def test_r63_an_issuer_with_one_run_the_publication_does_not_hold_is_a_member_of_none() -> None:
    issuers = _library(_rr("fp", "Example P", "p"), _rr("fp2", "Example P", "p"))
    assert list(issuers) == ["id:p"]
    got = _run_members(issuers, P_PUB, **{"id:p": (FIGI1, P_NAMES)})
    assert got.by_topic == {}
    assert got.unclassified == ()


@pytest.mark.parametrize("error", [sqlite3.OperationalError("x"), OSError("x"), StoreError("x")])
def test_r64_identity_read_errors_are_unavailable_and_logged_by_name(
    error: Exception, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def raising(*_: Any, **__: Any) -> Any:
        raise error

    monkeypatch.setattr(market, "issuer_identities", raising)
    issuers = _library(_rr("fp", "Example P", "p"))
    with caplog.at_level(logging.DEBUG):
        got = iq_topics.members(issuers, _desk_of(B1), P_PUB, None)
    assert got == iq_topics.Membership({}, (), topic_keys.Catalogue((), ()), "unavailable", False)
    assert len(caplog.records) == 1
    assert type(error).__name__ in caplog.records[0].getMessage()


def test_r64_a_none_publication_is_unavailable_and_reads_no_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ident = _wrap(monkeypatch, market, "issuer_identities")
    issuers = _library(_rr("fp", "Example P", "p"))
    got = iq_topics.members(issuers, _desk_of(B1), None, None)
    assert got == iq_topics.Membership({}, (), topic_keys.Catalogue((), ()), "unavailable", False)
    assert ident == []


def test_r65_a_stale_snapshot_is_still_ready_and_a_kept_matched_tab_still_sets_stale() -> None:
    issuers = _library(_rr("fp", "Example P", "p"))
    for snap in (
        market.Snapshot(None, True, book=_book(_tab(B1))),
        market.Snapshot(None, False, book=_book(_tab(B1, kept=True))),
    ):
        got = iq_topics.members(issuers, _desk(snap), P_PUB, None)
        assert got.status == "ready"
        assert got.stale
        assert got.by_topic == A2_BY_P


def test_r66_no_log_record_or_message_holds_an_identifier(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def raising(*_: Any, **__: Any) -> Any:
        raise OSError("fp id:p Example P " + FIGI1)

    issuers = _library(_rr("fp", "Example P", "p"))
    with caplog.at_level(logging.DEBUG):
        _run_members(issuers, P_PUB, **{"id:p": (FIGI1, P_NAMES)})
        monkeypatch.setattr(market, "issuer_identities", raising)
        iq_topics.members(issuers, _desk_of(B1), P_PUB, None)
    text = " ".join(r.getMessage() for r in caplog.records) + " ".join(
        str(r.exc_info) for r in caplog.records
    )
    assert "OSError" in text
    assert not any(bit in text for bit in ("id:p", "Example", "BBG", "fp"))
