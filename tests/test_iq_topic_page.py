"""Synthetic regressions for the IQ topic page and Recommendation fold."""

from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import cast

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from deploy_workflow.iq import topic_keys
from deploy_workflow.iq.topic_page import (
    Call,
    Entry,
    Folded,
    Page,
    Withdrawal,
    build,
    direction,
    fold_calls,
)

A, B, C, D, E = 1, 2, 3, 4, 5


@dataclass(frozen=True)
class _Row:
    id: int
    kind: str
    author_id: int
    committed_at: str
    text: str
    grade: str | None = None
    state: str = "published"
    label: str = "public"
    withdrawn_by: int | None = None
    withdrawn_at: str | None = None
    withdrawn_reason: str | None = None


def _at(time: str) -> str:
    return f"2026-10-01T{time}:00+00:00"


ROWS = (
    _Row(5, "recommendation", A, _at("09:00"), "text five", "MW", state="replaced"),
    _Row(7, "recommendation", A, _at("10:00"), "text seven", "Modest UW"),
    _Row(8, "recommendation", C, _at("11:00"), "text eight", "Strong OW"),
    _Row(9, "recommendation", B, _at("11:00"), "text nine", "Modest OW"),
    _Row(10, "recommendation", D, _at("12:00"), "text ten", "Strong UW", label="private"),
    _Row(12, "note", C, _at("12:30"), "text twelve"),
    _Row(13, "research", A, _at("13:00"), "text thirteen"),
    _Row(
        14,
        "note",
        B,
        _at("14:00"),
        "text fourteen",
        state="withdrawn",
        withdrawn_by=B,
        withdrawn_at="2026-10-02T09:00:00+00:00",
        withdrawn_reason="reason fourteen",
    ),
    _Row(15, "note", C, _at("15:00"), "text fifteen", label="private"),
)

PUBLIC_TIMELINE = (
    Entry(
        14,
        "note",
        B,
        _at("14:00"),
        None,
        Withdrawal(B, "2026-10-02T09:00:00+00:00", "reason fourteen"),
    ),
    Entry(13, "research", A, _at("13:00"), "text thirteen", None),
    Entry(12, "note", C, _at("12:30"), "text twelve", None),
)
PUBLIC_CALLS = (
    Call(9, B, "Modest OW", _at("11:00"), "text nine", True, None, False),
    Call(8, C, "Strong OW", _at("11:00"), "text eight", False, "agrees", False),
    Call(7, A, "Modest UW", _at("10:00"), "text seven", False, "differs", False),
)


def _page(rows: tuple[_Row, ...] = ROWS, *, viewer: int = E, written: bool = False) -> Page:
    return build("sector", rows, viewer_id=viewer, own_view_written=written)


def _withdraw_nine(rows: tuple[_Row, ...] = ROWS) -> tuple[_Row, ...]:
    return tuple(
        replace(row, state="withdrawn", withdrawn_by=B, withdrawn_at="2026-10-02T10:00:00+00:00")
        if row.id == 9
        else row
        for row in rows
    )


def test_t3_01_others_calls_folded_synthetic_regression() -> None:
    """T3-1 synthetic regression for the count-only projection."""
    assert _page() == Page("sector", (), 3, PUBLIC_TIMELINE)
    assert fold_calls(ROWS, viewer_id=E, own_view_written=False) == Folded((), 3, ())


@pytest.mark.parametrize("written", ("false", "0", 1, [0]))
def test_adv_fold_needs_true_synthetic_regression(written: object) -> None:
    """adversary Low-1, synthetic regression"""
    flag = cast(bool, written)
    assert build("sector", ROWS, viewer_id=E, own_view_written=flag) == Page(
        "sector", (), 3, PUBLIC_TIMELINE
    )
    assert fold_calls(ROWS, viewer_id=E, own_view_written=flag) == Folded((), 3, ())


def test_t3_02_notes_and_research_never_folded_synthetic_regression() -> None:
    """T3-2 synthetic regression for the public timeline in both fold states."""
    assert _page().timeline == _page(written=True).timeline == PUBLIC_TIMELINE


def test_t3_03_unfolded_cards_leader_agrees_differs_synthetic_regression() -> None:
    """T3-3 synthetic regression for tied publication times and complete call cards."""
    assert _page(written=True) == Page("sector", PUBLIC_CALLS, 0, PUBLIC_TIMELINE)


def test_fix1_cards_order_by_committed_at_before_id_synthetic_regression() -> None:
    """fix round 1, synthetic regression"""
    rows = (
        _Row(22, "recommendation", A, _at("09:00"), "earliest call", "Modest UW"),
        _Row(20, "recommendation", B, _at("11:00"), "latest call", "Modest OW"),
        _Row(21, "recommendation", C, _at("10:00"), "middle call", "Strong OW"),
    )
    assert _page(rows, written=True).calls == (
        Call(20, B, "Modest OW", _at("11:00"), "latest call", True, None, False),
        Call(21, C, "Strong OW", _at("10:00"), "middle call", False, "agrees", False),
        Call(22, A, "Modest UW", _at("09:00"), "earliest call", False, "differs", False),
    )


def test_t3_04_own_card_is_mine_synthetic_regression() -> None:
    """T3-4 synthetic regression for the viewer's own call card."""
    expected = (*PUBLIC_CALLS[:2], replace(PUBLIC_CALLS[2], mine=True))
    assert _page(viewer=A, written=True) == Page("sector", expected, 0, PUBLIC_TIMELINE)


def test_t3_05_own_recommendation_without_own_view_raises_synthetic_regression() -> None:
    """T3-5 synthetic regression for the contradiction regardless of state or label."""
    replaced_only = tuple(row for row in ROWS if row.id != 7)
    cases = ((ROWS, A), (ROWS, B), (ROWS, D), (_withdraw_nine(), B), (replaced_only, A))
    for rows, viewer in cases:
        with pytest.raises(ValueError):
            _page(rows, viewer=viewer)
        with pytest.raises(ValueError):
            fold_calls(rows, viewer_id=viewer, own_view_written=False)


def test_t3_06_replaced_is_nowhere_synthetic_regression() -> None:
    """T3-6 synthetic regression for replacement in every valid viewer projection."""
    without_replaced = tuple(row for row in ROWS if row.id != 5)
    for viewer, written in ((A, True), (B, True), (C, True), (D, True), (E, False), (E, True)):
        assert _page(viewer=viewer, written=written) == _page(
            without_replaced, viewer=viewer, written=written
        )


def test_t3_07_private_rows_change_nothing_synthetic_regression() -> None:
    """T3-7 synthetic regression for private Recommendation and Note visibility."""
    public = tuple(row for row in ROWS if row.id not in (10, 15))
    for viewer, written in ((A, True), (B, True), (C, True), (E, False), (E, True)):
        assert _page(viewer=viewer, written=written) == _page(
            public, viewer=viewer, written=written
        )
    without_fifteen = tuple(row for row in ROWS if row.id != 15)
    assert _page(viewer=D, written=True) == _page(without_fifteen, viewer=D, written=True)
    assert _page(viewer=D, written=True) == Page("sector", PUBLIC_CALLS, 0, PUBLIC_TIMELINE)
    assert _page(viewer=C, written=True).timeline == PUBLIC_TIMELINE


def test_t3_08_withdrawn_entry_has_no_text_synthetic_regression() -> None:
    """T3-8 synthetic regression for the withdrawn Note projection."""
    entry = _page().timeline[0]
    assert entry == PUBLIC_TIMELINE[0]
    assert entry.text is None
    assert not hasattr(entry, "grade")


@pytest.mark.parametrize(
    ("leader_grade", "grades", "stances"),
    (
        ("Strong UW", ("Modest UW", "MW", "Modest OW"), ("agrees", "differs", "differs")),
        ("MW", ("MW", "Strong OW"), ("agrees", "differs")),
        ("Modest OW", ("Strong OW",), ("agrees",)),
    ),
)
def test_t3_09_direction_pairs_synthetic_regression(
    leader_grade: str, grades: tuple[str, ...], stances: tuple[str, ...]
) -> None:
    """T3-9 synthetic regression for leader-relative grade directions."""
    leader = _Row(100, "recommendation", A, _at("11:00"), "leader text", leader_grade)
    others = tuple(
        _Row(99 - index, "recommendation", author, _at("10:00"), "other text", grade)
        for index, (author, grade) in enumerate(zip((B, C, D), grades, strict=False))
    )
    calls = _page((leader, *others), written=True).calls
    assert tuple(call.grade for call in calls) == (leader_grade, *grades)
    assert calls[0].leader
    assert tuple(call.stance for call in calls) == (None, *stances)


def test_t3_10_withdrawn_call_synthetic_regression() -> None:
    """T3-10 synthetic regression for leader succession and folded withdrawal history."""
    rows = _withdraw_nine()
    expected_calls = (
        Call(8, C, "Strong OW", _at("11:00"), "text eight", True, None, False),
        Call(7, A, "Modest UW", _at("10:00"), "text seven", False, "differs", True),
    )
    withdrawn = Entry(
        9, "recommendation", B, _at("11:00"), None, Withdrawal(B, "2026-10-02T10:00:00+00:00", None)
    )
    page = _page(rows, viewer=A, written=True)
    assert page == Page("sector", expected_calls, 0, (*PUBLIC_TIMELINE, withdrawn))
    assert not hasattr(page.timeline[-1], "grade")
    assert _page(rows) == Page("sector", (), 2, PUBLIC_TIMELINE)


def test_t3_11_timeline_tie_synthetic_regression() -> None:
    """T3-11 synthetic regression for the timeline's descending id tie-break."""
    row = _Row(16, "research", A, _at("12:30"), "text sixteen")
    expected = (
        *PUBLIC_TIMELINE[:2],
        Entry(16, "research", A, _at("12:30"), "text sixteen", None),
        PUBLIC_TIMELINE[2],
    )
    assert _page((*ROWS, row)).timeline == expected


def test_fix1_timeline_order_by_committed_at_before_id_synthetic_regression() -> None:
    """fix round 1, synthetic regression"""
    rows = (
        _Row(22, "note", A, _at("09:00"), "earliest note"),
        _Row(20, "note", B, _at("11:00"), "latest note"),
        _Row(21, "note", C, _at("10:00"), "middle note"),
    )
    assert _page(rows).timeline == (
        Entry(20, "note", B, _at("11:00"), "latest note", None),
        Entry(21, "note", C, _at("10:00"), "middle note", None),
        Entry(22, "note", A, _at("09:00"), "earliest note", None),
    )


def test_t3_12_notes_only_topic_synthetic_regression() -> None:
    """T3-12 synthetic regression for a topic with Notes and Research only."""
    rows = tuple(row for row in ROWS if row.id in (12, 13))
    assert _page(rows) == Page("sector", (), 0, PUBLIC_TIMELINE[1:])


class _UnreadableRows(tuple[_Row, ...]):
    def __iter__(self) -> Iterator[_Row]:
        raise AssertionError("kind must be checked before reading rows")


def test_t3_13_topic_kinds_synthetic_regression(monkeypatch: pytest.MonkeyPatch) -> None:
    """T3-13 synthetic regression for call-time market gating and kind validation."""
    for kind in ("sector", "industry"):
        assert build(kind, ROWS, viewer_id=E, own_view_written=False) == Page(
            kind, (), 3, PUBLIC_TIMELINE
        )
    unreadable = _UnreadableRows(ROWS)
    for kind in ("market", "market:IDX1"):
        with pytest.raises(topic_keys.TopicRefused, match="^market_topics_disabled$") as refused:
            build(kind, unreadable, viewer_id=E, own_view_written=False)
        assert refused.value.code == "market_topics_disabled"
    for kind in ("issuer", "id:p", "other"):
        with pytest.raises(topic_keys.TopicRefused, match="^not_a_topic_page$") as refused:
            build(kind, unreadable, viewer_id=E, own_view_written=False)
        assert refused.value.code == "not_a_topic_page"
    monkeypatch.setattr(topic_keys, "MARKET_TOPICS_ENABLED", True)
    for kind in ("market", "market:IDX1", "issuer", "id:p", "other"):
        with pytest.raises(topic_keys.TopicRefused, match="^not_a_topic_page$") as refused:
            build(kind, unreadable, viewer_id=E, own_view_written=False)
        assert refused.value.code == "not_a_topic_page"


@pytest.mark.parametrize("author", (A, E))
@pytest.mark.parametrize("label", ("public", "private"))
def test_t3_14_reviewed_row_is_an_integrity_fault_synthetic_regression(
    author: int, label: str
) -> None:
    """T3-14 synthetic regression for Reviewed integrity even before a fold contradiction."""
    row = _Row(17, "reviewed", author, _at("15:00"), "reviewed text", label=label)
    with pytest.raises(ValueError, match=r"\b17\b") as error:
        _page((*ROWS, row), viewer=A)
    assert str(error.value) == "17"
    assert row.text not in str(error.value)


def test_t3_15_folded_page_is_equal_whatever_is_folded_synthetic_regression() -> None:
    """T3-15 synthetic regression for folded equality across changed call contents."""
    retained = tuple(row for row in ROWS if row.id not in (7, 8, 9))
    variants = (
        _Row(27, "recommendation", A, _at("14:15"), "alternate A", "Strong UW"),
        _Row(28, "recommendation", B, _at("09:50"), "alternate B", "MW"),
        _Row(29, "recommendation", C, _at("10:15"), "alternate C", "Modest UW"),
    )
    shuffled = (variants[2], *reversed(retained), variants[0], variants[1])
    assert _page(shuffled) == _page() == Page("sector", (), 3, PUBLIC_TIMELINE)


@pytest.mark.parametrize("written", (False, True))
def test_r4_build_and_fold_share_calls_and_count_synthetic_regression(written: bool) -> None:
    """R-4 synthetic regression for the page and shared fold."""
    page = _page(written=written)
    folded = fold_calls(ROWS, viewer_id=E, own_view_written=written)
    assert (page.calls, page.hidden) == (folded.calls, folded.hidden)


def test_r5_direction_maps_the_five_analyst_grades_synthetic_regression() -> None:
    """R-5 synthetic regression for the complete analyst direction table."""
    grades = ("Strong OW", "Modest OW", "MW", "Modest UW", "Strong UW")
    assert tuple(map(direction, grades)) == ("OW", "OW", "MW", "UW", "UW")
    with pytest.raises(ValueError):
        direction("Overweight")


def _outcome(
    rows: tuple[_Row, ...], viewer: int, written: bool
) -> Page | tuple[type[ValueError], str]:
    try:
        return _page(rows, viewer=viewer, written=written)
    except ValueError as error:
        return type(error), str(error)


@settings(max_examples=100)
@given(
    shuffled=st.permutations(ROWS),
    extra=st.lists(
        st.tuples(
            st.sampled_from(("recommendation", "note", "research")),
            st.sampled_from(("published", "replaced", "withdrawn")),
            st.text(max_size=24),
        ),
        max_size=5,
    ),
)
def test_r6_order_and_other_authors_private_rows_preserve_outcome_synthetic_regression(
    shuffled: list[_Row], extra: list[tuple[str, str, str]]
) -> None:
    """R-6 synthetic regression for row permutations and private rows in both fold states."""
    for viewer in (A, B, C, D, E):
        private = tuple(
            _Row(
                index,
                kind,
                B if viewer == A else A,
                _at("16:00"),
                text,
                "Strong OW" if kind == "recommendation" else None,
                state=state,
                label="private",
                withdrawn_by=D if state == "withdrawn" else None,
                withdrawn_at="2026-10-02T09:00:00+00:00" if state == "withdrawn" else None,
            )
            for index, (kind, state, text) in enumerate(extra, start=100)
        )
        without_others_private = tuple(
            row for row in shuffled if row.label == "public" or row.author_id == viewer
        )
        for written in (False, True):
            expected = _outcome(ROWS, viewer, written)
            assert _outcome(tuple(shuffled), viewer, written) == expected
            assert _outcome(without_others_private, viewer, written) == expected
            assert _outcome((*private, *shuffled), viewer, written) == expected


def test_r7_exception_messages_omit_input_content_synthetic_regression() -> None:
    """R-7 synthetic regression for text, grade and withdrawal reason in exceptions."""
    row = _Row(
        17,
        "recommendation",
        A,
        _at("11:00"),
        "fixture text to protect",
        "fixture grade to protect",
        withdrawn_reason="fixture reason to protect",
    )
    cases = (("reviewed", E, False), ("recommendation", A, False), ("recommendation", E, True))
    for kind, viewer, written in cases:
        with pytest.raises(ValueError) as error:
            _page((replace(row, kind=kind),), viewer=viewer, written=written)
        for private_value in (row.text, row.grade, row.withdrawn_reason):
            assert private_value is not None
            assert private_value not in str(error.value)


@pytest.mark.parametrize("written", (False, True))
def test_r31_fold_ignores_reviewed_rows_on_issuer_topics_synthetic_regression(
    written: bool,
) -> None:
    """R-31 synthetic regression for Reviewed marks in the shared fold on issuer topics."""
    marks = (
        _Row(17, "reviewed", A, _at("15:15"), "reviewed A"),
        _Row(18, "reviewed", E, _at("16:00"), "reviewed E", label="private"),
    )
    expected = Folded(PUBLIC_CALLS, 0, ()) if written else Folded((), 3, ())
    assert fold_calls(ROWS, viewer_id=E, own_view_written=written) == expected
    assert fold_calls((*marks, *ROWS), viewer_id=E, own_view_written=written) == expected
