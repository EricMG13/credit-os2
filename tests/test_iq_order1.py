"""Order 1 precedence, comparison, and isolation tests (PR 2-5a, rows 5-D..5-J, 5-L)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import datetime
from itertools import chain
from pathlib import Path
from typing import Literal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from test_iq_inputs import (
    BLANK,
    DIGEST,
    EARLY,
    LATE,
    P1,
    P2,
    Q1,
    SEPT,
    A,
    B,
    P,
    input_row,
    private_mark,
    snapshot,
)

from deploy_workflow.credit_os.source import parse_source
from deploy_workflow.iq import direction, inputs
from deploy_workflow.iq.direction import ACTION_BIAS_LABEL, Differs, ModelCall, compare
from deploy_workflow.iq.inputs import IssuerMark, Mark, RunRef
from deploy_workflow.iq.store import InputRow, RunMark, Snapshot, Store, Topic

C = 3
Q_PUB = RunRef("Q2", "XQ", "Example Q", SEPT, LATE, DIGEST, "public", "public")
Q_TOPIC = Topic(2, "id:xq", 3)
MISSING = replace(P1, folder="P0")
M2 = replace(Q1, folder="M2", issuer_id="XP", name="Example P")
PROP_TOPICS = (P, Q_TOPIC)
HOLD = ModelCall(ACTION_BIAS_LABEL, "Core Hold")


def _rec(
    run: RunRef, grade: str | None = "MW", *, id: int = 1, topic: Topic = P, author: int = A
) -> InputRow:
    head = (id, topic.id, "recommendation", author, None, run.folder, run.as_of, run.digest)
    tail = (run.case_kind, "public", "published", EARLY, 1, None, None, None, grade)
    return InputRow(*head, *tail)


def test_store_snapshot_retains_grade_column(tmp_path: Path) -> None:
    tmp_path.chmod(0o700)
    Store(tmp_path)
    with closing(sqlite3.connect(tmp_path / "iq.db")) as db, db:
        db.execute("INSERT INTO topics (id, key, rev, kind) VALUES (1, 'id:xp', 1, 'issuer')")
        db.execute(
            "INSERT INTO inputs (topic_id, kind, author_id, grade, run_id, run_as_of,"
            " run_digest, run_case_kind, label, state, committed_at, rev)"
            " VALUES (1, 'recommendation', 1, 'Modest UW', 'P2', ?, ?, 'public',"
            " 'public', 'published', ?, 1)",
            (SEPT, DIGEST, EARLY),
        )
    snap = Store(tmp_path).snapshot(frozenset())
    assert len(snap.inputs) == 1 and snap.inputs[0].grade == "Modest UW"


@pytest.mark.parametrize(
    ("grade", "call", "expected_differs"),
    [
        ("Modest UW", ModelCall(ACTION_BIAS_LABEL, "Core Hold"), True),
        ("Modest UW", None, False),
        ("Modest OW", ModelCall(ACTION_BIAS_LABEL, "Starter Position"), True),
        ("MW", ModelCall(ACTION_BIAS_LABEL, "Starter Position"), False),
    ],
)
def test_5d_section_6_2_worked_examples(
    grade: str, call: ModelCall | None, expected_differs: bool
) -> None:
    snap = snapshot(_rec(P2, grade))
    calls = {"P2": call}
    expected = Mark("recommendation", A, False, 0, expected_differs)
    assert inputs.issuer_marks([P1, P2], snap, model_calls=calls)["id:xp"] == IssuerMark(
        "P2", expected, True, False
    )
    assert inputs.run_marks([P1, P2], snap, model_calls=calls) == {"P1": BLANK, "P2": expected}


_MW = ("Starter Position", "Core Hold", "Neutral")
_DIFF = ("Add / Increase", "Overweight", "Reduce / Trim", "Exit", "Avoid", "Underweight")


@pytest.mark.parametrize(
    ("bias", "expected_differs"),
    [*((b, False) for b in _MW), *((b, True) for b in _DIFF)],
)
def test_5a_all_nine_action_biases_against_mw_leader(bias: str, expected_differs: bool) -> None:
    from deploy_workflow.iq.model_call import read_call

    sections = parse_source(f"## Findings\n\n### Action bias\n\nFinal Action Bias: {bias}.\n")
    call = read_call(sections, portfolio=False)
    assert call == ModelCall(ACTION_BIAS_LABEL, bias)
    snap = snapshot(_rec(P2, "MW"))
    expected = Mark("recommendation", A, False, 0, expected_differs)
    assert inputs.issuer_marks([P1, P2], snap, model_calls={"P2": call})["id:xp"].mark == expected
    assert inputs.run_marks([P1, P2], snap, model_calls={"P2": call})["P2"] == expected


def test_5e_latest_instant_timezone_microseconds_and_id_tie() -> None:
    early = replace(
        _rec(P2, "Modest OW", id=10, author=A), committed_at="2025-10-02T12:30:00+02:00"
    )
    late = replace(_rec(P2, "Modest UW", id=1, author=B), committed_at="2025-10-02T11:00:00+00:00")
    assert inputs.issuer_marks([P1, P2], snapshot(early, late))["id:xp"].mark == Mark(
        "recommendation", B, False, 1, False
    )
    base = replace(_rec(P2, "MW", id=20, author=A), committed_at="2025-10-02T10:00:00+00:00")
    micro = replace(
        _rec(P2, "Modest OW", id=2, author=B), committed_at="2025-10-02T10:00:00.000001+00:00"
    )
    assert inputs.issuer_marks([P1, P2], snapshot(base, micro))["id:xp"].mark.author_id == B
    tie = snapshot(_rec(P2, "MW", id=3, author=A), _rec(P2, "Modest UW", id=9, author=B))
    assert inputs.issuer_marks([P1, P2], tie)["id:xp"].mark.author_id == B


def test_5e_replacement_withdrawal_disabled_and_missing_run() -> None:
    replaced = replace(_rec(P2, "Strong OW", id=9, author=A), state="replaced")
    withdrawn = replace(_rec(P2, "Strong UW", id=8, author=B), state="withdrawn")
    active = _rec(P2, "MW", id=5, author=C)
    got = inputs.issuer_marks([P1, P2], snapshot(replaced, withdrawn, active))["id:xp"].mark
    assert got == Mark("recommendation", C, False, 0, False)

    missing_snap = snapshot(_rec(MISSING, "Modest OW", id=11, author=99))
    miss_mark = Mark("recommendation", 99, True, 0, True)
    assert inputs.issuer_marks([P1, P2], missing_snap, model_calls={"P2": HOLD})["id:xp"] == (
        IssuerMark("P2", miss_mark, True, True)
    )
    assert inputs.run_marks([P1, P2], missing_snap, model_calls={"P2": HOLD}) == {
        "P1": BLANK,
        "P2": miss_mark,
    }


def test_5e_order1_beats_later_note_and_reviewed_and_counts_distinct_others() -> None:
    snap = snapshot(
        _rec(P2, "MW", id=1, author=A),
        replace(input_row(P2, id=2, author=B, kind="note"), committed_at=LATE),
        replace(input_row(P2, id=3, author=B, kind="reviewed"), committed_at=LATE),
        replace(input_row(P2, id=4, author=C, kind="reviewed"), committed_at=LATE),
    )
    calls = {"P2": ModelCall(ACTION_BIAS_LABEL, "Avoid")}
    expected = Mark("recommendation", A, False, 2, True)
    assert inputs.issuer_marks([P1, P2], snap, model_calls=calls)["id:xp"].mark == expected
    assert inputs.run_marks([P1, P2], snap, model_calls=calls)["P2"] == expected


def test_5e_no_recommendation_falls_through_to_order_2_3_4() -> None:
    calls = {"P2": HOLD}
    gone = replace(_rec(P2, "Modest UW", id=1, author=A), state="withdrawn")
    note_snap = snapshot(gone, input_row(P2, id=2, author=B, kind="note"))
    rev_snap = snapshot(gone, input_row(P2, id=3, author=B, kind="reviewed"))
    assert inputs.issuer_marks([P1, P2], note_snap, model_calls=calls)["id:xp"].mark == Mark(
        "note", B, False, 0, False
    )
    assert inputs.issuer_marks([P1, P2], rev_snap, model_calls=calls)["id:xp"].mark == Mark(
        "reviewed", B, False, 0, False
    )
    none_out = inputs.issuer_marks([P1, P2], snapshot(gone), model_calls=calls)["id:xp"]
    assert none_out == IssuerMark("P2", BLANK, False, True)


def test_5f_row_5_2_case_a() -> None:
    snap = snapshot(_rec(P2, "Modest UW"))
    calls = {"P1": None, "P2": HOLD}
    sept_mark = Mark("recommendation", A, False, 0, True)
    assert inputs.issuer_marks([P1, P2], snap, model_calls=calls)["id:xp"] == IssuerMark(
        "P2", sept_mark, True, False
    )
    assert inputs.run_marks([P1, P2], snap, model_calls=calls) == {"P1": BLANK, "P2": sept_mark}


def test_5g_row_5_2_case_b() -> None:
    snap = snapshot(_rec(P1, "Modest UW"))
    calls = {"P1": HOLD, "P2": None}
    m_p2 = Mark("recommendation", A, True, 0, False)
    m_p1 = Mark("recommendation", A, False, 0, True)
    assert inputs.issuer_marks([P1, P2], snap, model_calls=calls)["id:xp"] == IssuerMark(
        "P2", m_p2, True, True
    )
    assert inputs.run_marks([P1, P2], snap, model_calls=calls) == {"P1": m_p1, "P2": m_p2}


def test_5h_mixed_topics_never_cross_contaminate_or_raise() -> None:
    snap = snapshot(
        _rec(P2, "Modest UW", id=1, topic=P, author=A),
        _rec(Q_PUB, "Strong OW", id=2, topic=Q_TOPIC, author=B),
        topics=(P, Q_TOPIC),
    )
    calls = {"P2": HOLD, "Q2": ModelCall(ACTION_BIAS_LABEL, "Add / Increase")}
    marks = inputs.issuer_marks([P1, P2, Q_PUB], snap, model_calls=calls)
    assert marks["id:xp"].mark == Mark("recommendation", A, False, 0, True)
    q_mark = Mark("recommendation", B, False, 0, False)
    assert marks["id:xq"].mark == q_mark
    assert inputs.run_marks([P1, P2, Q_PUB], snap, model_calls=calls)["Q2"] == q_mark


@pytest.mark.parametrize("bad_grade", [None, "", "Hold", "Overweight"])
def test_5l_invalid_or_missing_grade_raises_value_error(bad_grade: str | None) -> None:
    snap = snapshot(_rec(P2, bad_grade))
    for model_calls in (None, {"P2": HOLD}):
        with pytest.raises(ValueError):
            inputs.issuer_marks([P1, P2], snap, model_calls=model_calls)
        with pytest.raises(ValueError):
            inputs.run_marks([P1, P2], snap, model_calls=model_calls)


def test_5j_label_cases() -> None:
    n1 = replace(P2, folder="N1", issuer_id="XN", name="Example N", case_kind=None)
    pub_label = inputs.label_for(None, checked=True)
    assert pub_label == "public"
    topic_n = Topic(1, "id:xn", 2)
    pub_row = replace(_rec(n1, "Modest UW", id=1, topic=topic_n, author=A), label=pub_label)
    base_snap = snapshot(pub_row, topics=(topic_n,))
    priv_labels = tuple(
        inputs.label_for(k, checked=c)
        for k, c in ((None, False), ("synthetic", True), ("unrecognised", True))
    )
    assert priv_labels == ("private", "private", "private")
    extras = tuple(
        replace(_rec(n1, "Strong OW", id=i, topic=topic_n, author=i), label=lbl)
        for i, lbl in enumerate(priv_labels, 2)
    )
    with_priv = snapshot(pub_row, *extras, topics=(topic_n,))
    calls = {"N1": HOLD}
    assert inputs.issuer_marks([n1], with_priv, model_calls=calls) == (
        inputs.issuer_marks([n1], base_snap, model_calls=calls)
    )
    assert inputs.run_marks([n1], with_priv, model_calls=calls) == (
        inputs.run_marks([n1], base_snap, model_calls=calls)
    )
    got = inputs.issuer_marks([n1], base_snap, model_calls=calls)["id:xn"].mark
    assert got == Mark("recommendation", A, False, 0, True)


def _expected_mark(
    folder: str, views: list[InputRow], reviews: list[InputRow | RunMark], call: ModelCall | None
) -> Mark:
    recs = [row for row in views if row.kind == "recommendation"]
    if recs:
        chosen = max(recs, key=lambda r: (datetime.fromisoformat(r.committed_at), r.id))
        others = {row.author_id for row in chain(views, reviews)} - {chosen.author_id}
        differs = isinstance(compare(chosen.grade or "", call), Differs)
        return Mark(
            "recommendation", chosen.author_id, chosen.run_id != folder, len(others), differs
        )
    notes = [row for row in views if row.kind in ("note", "research")]
    fb = max(
        notes or reviews,
        key=lambda r: (r.committed_at, r.id if isinstance(r, InputRow) else r.n),
        default=None,
    )
    if fb is None:
        return BLANK
    others = {row.author_id for row in chain(views, reviews)} - {fb.author_id}
    kind: Literal["note", "reviewed"] = "note" if notes else "reviewed"
    return Mark(kind, fb.author_id, fb.run_id != folder, len(others), False)


@st.composite
def _order1_cases(draw: st.DrawFn):
    runs = st.sampled_from((P1, P2, Q1, M2))
    library = draw(st.lists(runs, unique_by=lambda r: r.folder))
    stamps = tuple(f"2025-10-02T{hour:02}:00:00Z" for hour in range(9, 13))
    row_spec = st.tuples(
        runs,
        st.sampled_from(PROP_TOPICS),
        st.integers(1, 4),
        st.sampled_from(("recommendation", "research", "note", "reviewed")),
        st.sampled_from(("published", "withdrawn", "replaced")),
        st.sampled_from(("public", "private")),
        st.sampled_from(tuple(direction.GRADE_DIRECTIONS)),
        st.sampled_from(stamps),
    )
    specs = draw(st.lists(row_spec, max_size=14))
    rows = tuple(
        replace(
            _rec(run, grade if kind == "recommendation" else None, id=i, topic=topic, author=auth),
            kind=kind,
            text="note" if kind in ("note", "research") else None,
            label=label,
            state=state,
            committed_at=stamp,
        )
        for i, (run, topic, auth, kind, state, label, grade, stamp) in enumerate(specs, 1)
    )
    call_choices = [None, ModelCall("Portfolio posture", "Include")] + [
        ModelCall(ACTION_BIAS_LABEL, b) for b in (*direction.ACTION_BIAS_DIRECTIONS, "Watchlist")
    ]
    model_calls = {r.folder: draw(st.sampled_from(call_choices)) for r in (P1, P2)}
    revs = draw(st.lists(st.tuples(st.sampled_from((Q1, M2)), st.integers(1, 3)), unique=True))
    marks = tuple(private_mark(run, auth, idx) for idx, (run, auth) in enumerate(revs, 1))
    return library, snapshot(*rows, topics=PROP_TOPICS, marks=marks), model_calls


def _assert_one_run(
    run: RunRef, rows: list[InputRow], marks: tuple[RunMark, ...], got: Mark, call: ModelCall | None
) -> None:
    views = [r for r in rows if r.kind != "reviewed"]
    revs: list[InputRow | RunMark] = (
        [m for m in marks if m.run_id == run.folder and m.state == "published"]
        if run.label == "private"
        else [r for r in rows if r.kind == "reviewed" and r.run_id == run.folder]
    )
    assert got == _expected_mark(run.folder, views, revs, call)


def _assert_group_marks(
    group: inputs.Issuer,
    snap: Snapshot,
    issuer_out: dict[str, IssuerMark],
    run_out: dict[str, Mark],
    model_calls: dict[str, ModelCall | None],
) -> None:
    topic = snap.topics.get(group.key)
    pub = [
        r
        for r in snap.inputs
        if topic and r.topic_id == topic.id and r.label == "public" and r.state == "published"
    ]
    latest = group.runs[0]
    latest_revs: list[InputRow | RunMark] = []
    if latest.label == "public":
        latest_revs = [r for r in pub if r.kind == "reviewed" and r.run_id == latest.folder]
    views = [r for r in pub if r.kind != "reviewed"]
    call = model_calls.get(latest.folder)
    assert issuer_out[group.key].mark == _expected_mark(latest.folder, views, latest_revs, call)
    for index, run in enumerate(group.runs):
        scope = pub if index == 0 else [r for r in pub if r.run_id == run.folder]
        _assert_one_run(
            run, scope, snap.run_marks, run_out[run.folder], model_calls.get(run.folder)
        )


@settings(max_examples=200)
@given(_order1_cases(), st.sampled_from((P1, P2, Q1, M2)), st.sampled_from(PROP_TOPICS))
def test_5i_precedence_and_projection_properties(case, priv_run: RunRef, priv_topic: Topic) -> None:
    library, snap, model_calls = case
    issuer_out = inputs.issuer_marks(library, snap, model_calls=model_calls)
    run_out = inputs.run_marks(library, snap, model_calls=model_calls)
    for group in inputs.issuers(library).values():
        _assert_group_marks(group, snap, issuer_out, run_out, model_calls)
    extra = replace(
        _rec(priv_run, "Strong OW", id=999, topic=priv_topic, author=9), label="private"
    )
    changed = replace(snap, inputs=(*snap.inputs, extra))
    assert inputs.issuer_marks(library, changed, model_calls=model_calls) == issuer_out
    assert inputs.run_marks(library, changed, model_calls=model_calls) == run_out


def test_l3_duplicate_synthetic_id_skips_non_recommendation_rows() -> None:
    snap = snapshot(_rec(P2, "Strong OW", id=1, author=A), input_row(P2, id=1, author=B))
    got = inputs.run_marks([P1, P2], snap, model_calls={"P2": HOLD})["P2"]
    assert got == Mark("recommendation", A, False, 1, True)
