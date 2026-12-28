import inspect
import traceback
from dataclasses import dataclass
from typing import get_protocol_members

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from deploy_workflow.iq.leading import RecommendationRow, leading


@dataclass(frozen=True)
class Row:
    id: int
    topic_id: int
    kind: str = "recommendation"
    author_id: int = 1
    grade: str | None = "MW"
    state: str = "published"
    label: str = "public"
    committed_at: str = "2026-12-16T10:00:00+00:00"


def _followers(result):
    return [(f.row.id, f.row.author_id, f.row.grade, f.agrees) for f in result.others]


def _latest_pair():
    return (
        Row(7, 1, author_id=1, grade="Modest UW", committed_at="2026-12-16T10:00:00+00:00"),
        Row(9, 1, author_id=2, grade="MW", committed_at="2026-12-16T11:00:00+00:00"),
    )


def test_latest_wins():
    a, b = _latest_pair()
    result = leading([a, b])
    assert result.leader.id == 9
    assert _followers(result) == [(7, 1, "Modest UW", False)]


def test_tie_on_time_takes_the_higher_id():
    result = leading([Row(7, 1), Row(8, 1, author_id=2)])
    assert result.leader.id == 8
    assert _followers(result) == [(7, 1, "MW", True)]


def test_own_replacement():
    result = leading([Row(7, 1, state="replaced"), Row(12, 1, grade="Modest OW")])
    assert result.leader.id == 12
    assert _followers(result) == []


def test_withdrawal_passes_the_lead():
    a, b = _latest_pair()
    result = leading([a, Row(**{**b.__dict__, "state": "withdrawn"})])
    assert result.leader.id == 7
    assert _followers(result) == []


def test_disabled_author_still_leads():
    assert len(inspect.signature(leading).parameters) == 1
    members = get_protocol_members(RecommendationRow)
    assert members == {
        "id",
        "topic_id",
        "kind",
        "author_id",
        "grade",
        "state",
        "label",
        "committed_at",
    }
    assert all(isinstance(vars(RecommendationRow)[name], property) for name in members)
    a, b = _latest_pair()
    assert leading([a, b]).leader.id == 9


def test_older_and_missing_run_change_no_leader():
    a, b = _latest_pair()
    assert "run" not in get_protocol_members(RecommendationRow)
    assert leading([a, b]).leader.id == 9


def test_private_label_never_leads():
    a, b = _latest_pair()
    private = Row(
        11,
        1,
        author_id=3,
        grade="Strong OW",
        label="private",
        committed_at="2026-12-16T12:00:00+00:00",
    )
    result = leading([a, b, private])
    assert result.leader.id == 9
    assert _followers(result) == [(7, 1, "Modest UW", False)]
    assert leading([private]) is None


def test_only_recommendations_are_candidates():
    a, b = _latest_pair()
    note = Row(3, 1, kind="note", grade=None)
    reviewed = Row(4, 1, kind="reviewed", grade=None)
    assert leading([note, reviewed]) is None
    result = leading([a, b, note, reviewed])
    assert result.leader.id == 9
    assert _followers(result) == [(7, 1, "Modest UW", False)]


def test_no_rows_is_none():
    assert leading([]) is None


def test_follower_agrees_by_direction():
    result = leading(
        [
            Row(7, 1, grade="Modest OW"),
            Row(9, 1, grade="Strong OW", committed_at="2026-12-16T11:00:00+00:00"),
        ]
    )
    assert _followers(result) == [(7, 1, "Modest OW", True)]


def test_followers_keep_the_order():
    rows = [
        Row(5, 1, author_id=3, grade="Strong UW", committed_at="2026-12-16T09:00:00+00:00"),
        Row(7, 1, author_id=1, grade="Modest UW"),
        Row(8, 1, author_id=3, grade="MW"),
        Row(9, 1, author_id=2, grade="MW", committed_at="2026-12-16T11:00:00+00:00"),
    ]
    result = leading(rows)
    assert result.leader.id == 9
    assert _followers(result) == [
        (8, 3, "MW", True),
        (7, 1, "Modest UW", False),
        (5, 3, "Strong UW", False),
    ]


def test_order_is_by_instant_not_by_text():
    result = leading(
        [
            Row(7, 1, committed_at="2026-12-16T12:30:00+02:00"),
            Row(9, 1, committed_at="2026-12-16T11:00:00+00:00"),
        ]
    )
    assert result.leader.id == 9


def test_microseconds_order_as_instants():
    result = leading(
        [
            Row(9, 1, committed_at="2026-12-16T10:00:00+00:00"),
            Row(7, 1, committed_at="2026-12-16T10:00:00.000001+00:00"),
        ]
    )
    assert result.leader.id == 7


@pytest.mark.parametrize("stamp", ["", "not a time", "2026-12-16T10:00:00"])
def test_unreadable_time_is_a_value_error(stamp):
    with pytest.raises(ValueError):
        leading([Row(1, 1, committed_at=stamp)])


def test_bad_timestamp_traceback_names_only_the_row():
    stamp = "example-p-malformed-timestamp"
    with pytest.raises(ValueError) as error:
        leading([Row(7, 1, committed_at=stamp)])
    trace = "".join(traceback.format_exception(error.value))
    assert "Recommendation row 7 has an unreadable committed_at" in trace
    assert stamp not in trace


@pytest.mark.parametrize("grade", [None, "Hold"])
def test_candidate_with_a_bad_grade_is_a_value_error(grade):
    with pytest.raises(ValueError):
        leading([Row(1, 1, grade=grade)])
    a, b = _latest_pair()
    with pytest.raises(ValueError):
        leading([a, b, Row(10, 1, grade=grade)])


def test_candidates_of_two_topics_are_a_value_error():
    a, b = _latest_pair()
    with pytest.raises(ValueError):
        leading([Row(**{**a.__dict__, "topic_id": 2}), b])
    note = Row(3, 2, kind="note", grade=None)
    assert leading([a, b, note]).leader.id == 9


@settings(max_examples=200)
@given(
    data=st.data(),
    kinds=st.lists(
        st.sampled_from(["recommendation", "note", "research", "reviewed"]),
        min_size=0,
        max_size=8,
    ),
)
def test_input_order_is_irrelevant(data, kinds):
    grade_directions = {
        "Strong OW": "OW",
        "Modest OW": "OW",
        "MW": "MW",
        "Modest UW": "UW",
        "Strong UW": "UW",
    }
    grades = list(grade_directions)
    rows = [
        Row(
            index + 1,
            1,
            kind=kind,
            author_id=index % 3 + 1,
            grade=data.draw(st.sampled_from(grades)) if kind == "recommendation" else None,
            state=data.draw(st.sampled_from(["published", "replaced", "withdrawn"])),
            label=data.draw(st.sampled_from(["public", "private"])),
            committed_at=f"2026-12-16T{data.draw(st.integers(0, 4)):02}:00:00+00:00",
        )
        for index, kind in enumerate(kinds)
    ]
    expected = leading(rows)
    shuffled = list(data.draw(st.permutations(rows)))
    assert leading(shuffled) == expected
    candidates = [
        row
        for row in rows
        if row.kind == "recommendation" and row.state == "published" and row.label == "public"
    ]
    ordered = sorted(candidates, key=lambda row: (row.committed_at, row.id), reverse=True)
    if ordered:
        assert expected is not None
        assert expected.leader == ordered[0]
        assert [f.row for f in expected.others] == ordered[1:]
        leader_direction = grade_directions[ordered[0].grade]
        for follower in expected.others:
            assert follower.agrees == (grade_directions[follower.row.grade] == leader_direction)
    else:
        assert expected is None
