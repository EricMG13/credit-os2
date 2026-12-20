"""Hand-written cases for IQ's issuer groups and analyst marks."""

from dataclasses import fields, replace
from pathlib import Path

import pytest

from deploy_workflow.iq import inputs
from deploy_workflow.iq.inputs import Issuer, IssuerMark, IssuerTopic, Mark, RunRef, Unmatched
from deploy_workflow.iq.store import InputRow, RunMark, Snapshot, Topic

A, B = 1, 2
JUNE, SEPT = "2025-06-30", "2025-09-30"
EARLY, LATE = "2025-10-02T09:00:00Z", "2025-10-02T15:00:00Z"
DIGEST = "a" * 64
P1 = RunRef("P1", "XP", "Example P", JUNE, "2025-07-02T09:00:00Z", DIGEST, "public", "public")
P2 = replace(P1, folder="P2", as_of=SEPT, published_at=EARLY)
P3 = replace(P2, folder="P3", published_at=LATE)
P0 = replace(P1, folder="P0", issuer_id=None)
X1 = replace(P2, folder="P1", issuer_id="X1")
X2 = replace(P2, folder="R1", issuer_id="X2")
Q1 = replace(
    P2, folder="Q1", issuer_id="XQ", name="Example Q", case_kind="private", label="private"
)
P = Topic(1, "id:xp", 2)
NAMED = Topic(2, "name:Example P", 4)
BLANK = Mark(None, None, False, 0)
REVIEW_A = Mark("reviewed", A, False, 0)


def input_row(  # noqa: PLR0913 - row factory mirrors InputRow fields
    run: RunRef,
    *,
    id: int = 1,
    topic: Topic = P,
    author: int = A,
    kind: str = "note",
    state: str = "published",
    label: str = "public",
    grade: str | None = None,
) -> InputRow:
    return InputRow(
        id=id,
        topic_id=topic.id,
        kind=kind,
        author_id=author,
        text="Spoke to management" if kind == "note" else None,
        run_id=run.folder,
        run_as_of=run.as_of,
        run_digest=run.digest,
        run_case_kind=run.case_kind,
        label=label,
        state=state,
        committed_at=EARLY,
        rev=1,
        withdrawn_by=None,
        withdrawn_at=None,
        withdrawn_reason=None,
        grade=grade,
    )


def private_mark(run: RunRef, author: int = A, n: int = 1) -> RunMark:
    return RunMark(
        run_id=run.folder,
        n=n,
        author_id=author,
        run_as_of=run.as_of,
        run_digest=run.digest,
        run_case_kind=run.case_kind,
        state="published",
        committed_at=EARLY,
        rev=1,
        withdrawn_by=None,
        withdrawn_at=None,
        withdrawn_reason=None,
    )


def snapshot(
    *rows: InputRow, topics: tuple[Topic, ...] = (P,), marks: tuple[RunMark, ...] = ()
) -> Snapshot:
    return Snapshot({topic.key: topic for topic in topics}, rows, marks)


def test_s0_1_nothing_written():
    snap = snapshot(topics=())
    assert inputs.issuer_marks([P1, P2], snap) == {"id:xp": IssuerMark("P2", BLANK, False, True)}
    assert inputs.run_marks([P1, P2], snap) == {"P1": BLANK, "P2": BLANK}


def test_s0_2_reviewed_on_latest():
    snap = snapshot(input_row(P2, kind="reviewed"))
    expected = {"id:xp": IssuerMark("P2", REVIEW_A, False, False)}
    assert inputs.issuer_marks([P1, P2], snap) == expected
    assert inputs.run_marks([P1, P2], snap) == {"P1": BLANK, "P2": REVIEW_A}


def test_s0_4_note_on_older_run():
    snap = snapshot(input_row(P1, author=B), input_row(P2, id=2, kind="reviewed"))
    note = Mark("note", B, True, 1)
    assert inputs.issuer_marks([P1, P2], snap)["id:xp"] == IssuerMark("P2", note, True, False)
    assert inputs.run_marks([P1, P2], snap) == {"P1": Mark("note", B, False, 0), "P2": note}


def test_s0_8_private_reviewed_reaches_no_issuer_fact():
    library = [P1, P2, Q1]
    snap = snapshot(marks=(private_mark(Q1),))
    assert inputs.issuer_marks(library, snapshot()) == inputs.issuer_marks(library, snap)
    assert inputs.unmatched(library, snapshot()) == inputs.unmatched(library, snap)
    assert inputs.issuer_marks(library, snap)["id:xq"] == IssuerMark("Q1", BLANK, False, True)
    assert inputs.run_marks(library, snap) == {"P1": BLANK, "P2": BLANK, "Q1": REVIEW_A}


def test_s0_9_withdrawn_note_leaves():
    snap = snapshot(input_row(P1, state="withdrawn"))
    assert inputs.run_marks([P1, P2], snap)["P1"] == BLANK
    assert inputs.issuer_marks([P1, P2], snap)["id:xp"].has is False


def test_s0_13_key_change_binds_nothing():
    topic = replace(NAMED, id=1)
    snap = snapshot(input_row(P0, topic=topic), topics=(topic,))
    library = [P0, X1]
    assert inputs.issuers(library) == {"id:x1": Issuer("id:x1", "Example P", (X1, P0))}
    assert inputs.topic_for("id:x1", snap) is None
    assert inputs.unmatched(library, snap) == Unmatched((1,), {"id:x1": None})
    assert inputs.run_marks(library, snap) == {"P0": BLANK, "P1": BLANK}


def test_s0_31_the_key_follows_the_rows_handed_in():
    latest = replace(P0, as_of=SEPT)
    for older, key in [(X1, "id:x1"), (X2, "id:x2")]:
        library = [latest, replace(older, as_of=JUNE)]
        assert inputs.issuer_of("P0", library).key == key
        assert inputs.latest_runs(library) == {key: "P0"}
        assert inputs.unmatched(library, snapshot(topics=())).issuers == {key: None}
    with pytest.raises(KeyError):
        inputs.issuer_of("Q1", [latest, X1])


def test_s0_15_an_id_that_disappears_and_returns():
    topic = Topic(1, "id:x1", 2)
    snap = snapshot(input_row(X1, topic=topic), topics=(topic,))
    assert inputs.topic_for("id:x2", snap) is None
    assert inputs.unmatched([X2], snap) == Unmatched((1,), {"id:x2": None})
    assert inputs.topic_for("id:x1", snap) is topic
    assert inputs.unmatched([P0, X1], snap).topics == ()


def test_name_never_joins_a_topic_to_an_id():
    snap = snapshot(input_row(P0, topic=NAMED), topics=(NAMED,))
    assert inputs.issuer_of("R1", [X2]).key == "id:x2"
    assert inputs.topic_for("id:x2", snap) is None
    assert inputs.unmatched([X2], snap) == Unmatched((2,), {"id:x2": None})


def test_s0_25_retained_run_binds_nothing():
    snap = snapshot(input_row(P0, topic=NAMED), topics=(NAMED,))
    assert inputs.issuers([P0, X2]) == {"id:x2": Issuer("id:x2", "Example P", (X2, P0))}
    assert inputs.topic_for("id:x2", snap) is None
    assert inputs.unmatched([P0, X2], snap).topics == (2,)
    assert inputs.run_marks([P0, X2], snap)["P0"] == BLANK


def test_name_only_issuer_keeps_its_topic():
    snap = snapshot(input_row(P0, topic=NAMED), topics=(NAMED,))
    assert inputs.issuer_of("P0", [P0]).key == "name:Example P"
    assert inputs.topic_for("name:Example P", snap) is NAMED
    assert inputs.unmatched([P0], snap).topics == ()


def three_names():
    named = [
        replace(P0, folder="A1"),
        replace(P0, folder="B1", name="Example P Holdings"),
        replace(P0, folder="C1", name="Curated P"),
    ]
    identified = [
        replace(run, folder=f"D{n}", issuer_id="X1", as_of=SEPT, published_at=EARLY)
        for n, run in enumerate(named, 1)
    ]
    return named, identified


def test_issuers_come_from_the_rows_handed_in():
    named, identified = three_names()
    keys = {"name:Example P", "name:Example P Holdings", "name:Curated P"}
    assert set(inputs.issuers(named)) == keys
    combined = Issuer("id:x1", "Curated P", (*identified, *named))
    assert inputs.issuers(named + identified) == {"id:x1": combined}


def test_issuer_key_column_is_never_read():
    assert "issuer_key" not in {field.name for field in fields(RunRef)}
    source = Path(inputs.__file__).read_text(encoding="utf-8")
    assert '"issuer_key"' not in source and "'issuer_key'" not in source
    assert ".issuer_key" not in source


def test_a_name_carried_by_two_ids_leaves_the_run_without_an_id_alone():
    assert inputs.issuer_of("P0", [P0, X1, X2]).key == "name:Example P"
    assert inputs.issuer_of("P0", [P0, X1]).key == "id:x1"


def test_name_falls_back_to_issuer_name():
    # Task 4's library reader passes issuer_name as RunRef.name when recorded_name is null.
    ref = replace(P0, name="Example Q")
    assert inputs.issuer_of("P0", [ref]) == Issuer("name:Example Q", "Example Q", (ref,))


def test_row_with_no_name_is_its_own_issuer():
    for name in (None, ""):
        row = replace(P0, name=name)
        assert inputs.issuers([row]) == {"run:P0": Issuer("run:P0", "P0", (row,))}


def test_every_issuer_has_one_key_and_at_most_one_topic():
    named, identified = three_names()
    x1, x2, q = Topic(3, "id:x1", 2), Topic(4, "id:x2", 2), Topic(5, "id:xq", 2)
    snap = snapshot(topics=(P, NAMED, x1, x2, q))
    for library, expected in [
        ([P1, P2, Q1], {"id:xp": P, "id:xq": q}),
        ([P0, X1], {"id:x1": x1}),
        ([P0, X2], {"id:x2": x2}),
        (named + identified, {"id:x1": x1}),
    ]:
        groups = inputs.issuers(library)
        assert {key: inputs.topic_for(group.key, snap) for key, group in groups.items()} == expected
        assert sorted(run.folder for group in groups.values() for run in group.runs) == sorted(
            run.folder for run in library
        )


def test_s0_16_same_day_latest_is_the_later_published():
    snap = snapshot(input_row(P2, kind="reviewed"))
    assert inputs.latest_runs([P2, P3]) == {"id:xp": "P3"}
    assert inputs.issuer_marks([P2, P3], snap)["id:xp"] == IssuerMark("P3", BLANK, False, True)


def test_s0_16_times_swapped():
    library = [replace(P2, published_at=LATE), replace(P3, published_at=EARLY)]
    snap = snapshot(input_row(P2, kind="reviewed"))
    assert inputs.latest_runs(library) == {"id:xp": "P2"}
    assert inputs.issuer_marks(library, snap)["id:xp"] == IssuerMark("P2", REVIEW_A, False, False)


def test_same_day_missing_time_sorts_after_a_readable_one():
    for missing in (None, "not a time", "2025-10-02T16:00:00"):
        p3 = replace(P3, published_at=missing)
        assert inputs.latest_runs([P2, p3]) == {"id:xp": "P2"}
        assert inputs.latest_runs([replace(P2, folder="P3"), replace(p3, folder="P2")]) == {
            "id:xp": "P3",
        }


def _assert_same_day_folder_tie(first: RunRef, second: RunRef):
    library = [second, first]
    assert inputs.issuer_of("P2", library).runs[0] is first
    snap = snapshot(input_row(first, kind="reviewed"))
    assert inputs.issuer_marks(library, snap)["id:xp"] == IssuerMark("P2", REVIEW_A, False, False)
    renamed_first = replace(first, folder="P3")
    renamed_second = replace(second, folder="P2")
    library = [renamed_first, renamed_second]
    assert inputs.issuer_of("P2", library).runs[0] is renamed_second
    snap = snapshot(input_row(renamed_first, kind="reviewed"))
    assert inputs.issuer_marks(library, snap)["id:xp"] == IssuerMark("P2", BLANK, False, True)


def test_s0_22_equal_times_take_folder_ascending():
    _assert_same_day_folder_tie(P2, replace(P3, published_at="2025-10-02T10:00:00+01:00"))


def test_s0_22_two_missing_times_take_folder_ascending():
    _assert_same_day_folder_tie(
        replace(P2, published_at=None), replace(P3, published_at="not a time")
    )


def test_reviewed_does_not_carry():
    snap = snapshot(input_row(P1, kind="reviewed"))
    assert inputs.run_marks([P1, P2], snap) == {"P1": REVIEW_A, "P2": BLANK}
    assert inputs.issuer_marks([P1, P2], snap)["id:xp"].needs is True


def test_unmatched_lists_every_issuer_with_its_topic():
    snap = snapshot(input_row(P0, topic=NAMED), input_row(P2), topics=(NAMED, P))
    assert inputs.unmatched([P2, Q1], snap) == Unmatched(
        (2,), {"id:xp": IssuerTopic(1, 2, 1), "id:xq": None}
    )


def test_issuer_topic_counts_published_inputs_only():
    private_latest = replace(Q1, issuer_id="XP", name="Example P")
    rows = (
        input_row(P1),
        input_row(P1, id=2),
        input_row(P1, id=3, state="withdrawn"),
        input_row(P1, id=4, kind="reviewed"),
    )
    marks = tuple(private_mark(private_latest, author=n, n=n) for n in (1, 2, 3))
    assert inputs.unmatched([P1, private_latest], snapshot(*rows, marks=marks)).issuers == {
        "id:xp": IssuerTopic(1, 2, 3),
    }
    assert inputs.unmatched([P1], snapshot(rows[2])).issuers == {"id:xp": IssuerTopic(1, 2, 0)}


def test_private_only_issuer_topic_is_hidden_from_unmatched():
    q_topic = Topic(3, "id:xq", 1)
    rows = (
        input_row(P1, state="withdrawn", topic=P),
        input_row(Q1, id=2, label="private", topic=q_topic),
    )
    snap = snapshot(*rows, topics=(P, q_topic))
    assert inputs.unmatched([P1, Q1], snap) == Unmatched(
        (), {"id:xp": IssuerTopic(1, 2, 0), "id:xq": None}
    )


def test_topic_with_no_current_issuer_is_listed():
    assert inputs.unmatched([Q1], snapshot(input_row(P1))) == Unmatched((1,), {"id:xq": None})


def test_topic_holding_only_withdrawn_inputs_is_listed():
    assert inputs.unmatched([], snapshot(input_row(P1, state="withdrawn"))) == Unmatched((1,), {})


def test_empty_topic_is_not_listed():
    target = Topic(3, "id:x1", 2)
    snap = snapshot(input_row(X1, topic=target), topics=(NAMED, target))
    assert inputs.unmatched([X1], snap) == Unmatched((), {"id:x1": IssuerTopic(3, 2, 1)})


def test_label_for():
    for checked in (True, False):
        assert inputs.label_for("public", checked=checked) == "public"
        for case_kind in ("private", "", "synthetic", "Public", "unrecognised"):
            assert inputs.label_for(case_kind, checked=checked) == "private"
    assert inputs.label_for(None, checked=True) == "public"
    assert inputs.label_for(None, checked=False) == "private"


def test_a_private_mark_on_a_run_now_public_is_read_by_nothing():
    n1 = replace(Q1, folder="N1", issuer_id="XN", name="Example N", case_kind=None)
    snap = snapshot(topics=(), marks=(private_mark(n1),))
    assert inputs.run_marks([n1], snap) == {"N1": REVIEW_A}
    public = replace(n1, label="public")
    assert inputs.run_marks([public], snap) == {"N1": BLANK}
    assert inputs.issuer_marks([public], snap) == {"id:xn": IssuerMark("N1", BLANK, False, True)}
    assert inputs.unmatched([public], snap) == Unmatched((), {"id:xn": None})


def test_s0_7_missing_case_kind_is_public():
    n1 = replace(P2, folder="N1", issuer_id="XN", name="Example N", case_kind=None)
    u1 = replace(Q1, folder="U1", issuer_id="XU", name="Example U", case_kind="synthetic")
    topic = Topic(1, "id:xn", 2)
    snap = snapshot(input_row(n1, topic=topic), topics=(topic,), marks=(private_mark(u1),))
    assert inputs.issuer_marks([n1, u1], snap) == {
        "id:xn": IssuerMark("N1", Mark("note", A, False, 0), True, False),
        "id:xu": IssuerMark("U1", BLANK, False, True),
    }
    assert inputs.run_marks([n1, u1], snap)["U1"] == REVIEW_A


def test_reviewed_input_on_a_latest_run_now_private_is_not_counted():
    n1 = replace(P2, folder="N1", issuer_id="XN", name="Example N", case_kind=None)
    topic = Topic(1, "id:xn", 2)
    snap = snapshot(input_row(n1, topic=topic, kind="reviewed"), topics=(topic,))
    private = replace(n1, label="private")
    assert inputs.issuer_marks([private], snap) == {"id:xn": IssuerMark("N1", BLANK, False, True)}
    assert inputs.run_marks([private], snap) == {"N1": BLANK}


def test_s0_28_mixed_history():
    m1 = replace(P1, folder="M1", issuer_id="XM", name="Example M")
    m2 = replace(Q1, folder="M2", issuer_id="XM", name="Example M")
    topic = Topic(1, "id:xm", 2)
    library = [m1, m2]
    mark = private_mark(m2, B)
    before = snapshot(topics=(), marks=(mark,))
    assert inputs.issuer_marks(library, before) == {"id:xm": IssuerMark("M2", BLANK, False, True)}
    assert inputs.run_marks(library, before) == {"M1": BLANK, "M2": Mark("reviewed", B, False, 0)}
    row = input_row(m1, topic=topic)
    after = snapshot(row, topics=(topic,), marks=(mark,))
    without_click = snapshot(row, topics=(topic,))
    expected = {"id:xm": IssuerMark("M2", Mark("note", A, True, 0), True, False)}
    assert inputs.issuer_marks(library, after) == inputs.issuer_marks(library, without_click)
    assert inputs.issuer_marks(library, after) == expected
    m1_note = Mark("note", A, False, 0)
    assert inputs.run_marks(library, after) == {"M1": m1_note, "M2": Mark("note", A, True, 1)}
    expected_lines = {"M1": m1_note, "M2": Mark("note", A, True, 0)}
    assert inputs.run_marks(library, without_click) == expected_lines


def test_needs_on_a_public_latest_run_is_unchanged():
    snap = snapshot(input_row(P1))
    assert inputs.issuer_marks([P1, P2], snap)["id:xp"] == IssuerMark(
        "P2", Mark("note", A, True, 0), True, True
    )
    reviewed = snapshot(*snap.inputs, input_row(P2, id=2, kind="reviewed"))
    assert inputs.issuer_marks([P1, P2], reviewed)["id:xp"].needs is False


def test_initials_and_figures():
    assert inputs.initials("Analyst A") == "AA"
    assert inputs.initials("Solo") == "S"
    assert inputs.has_figures("Leverage is 6.2x") is True
    assert inputs.has_figures("Spoke to management") is False


def test_a_naive_publication_time_counts_as_missing():
    library = [replace(P3, published_at="2025-10-02T10:00:00"), replace(P2, published_at=None)]
    assert inputs.issuer_of("P2", library).runs[0].folder == "P2"


def test_an_undated_run_is_never_the_latest():
    assert inputs.latest_runs([P1, replace(P2, as_of=None)]) == {"id:xp": "P1"}


def test_other_note_authors_count_as_others():
    snap = snapshot(input_row(P2, author=A), input_row(P2, id=2, author=B))
    assert inputs.run_marks([P1, P2], snap)["P2"] == Mark("note", B, False, 1)


def test_an_older_reviewed_mark_is_not_a_view_on_the_latest_run():
    snap = snapshot(input_row(P1, author=B, kind="reviewed"), input_row(P2, id=2))
    assert inputs.run_marks([P1, P2], snap)["P2"] == Mark("note", A, False, 0)


def test_initials_of_blank_two_and_three_word_names():
    assert inputs.initials("") == ""
    assert inputs.initials("   ") == ""
    assert inputs.initials("Ann Bea") == "AB"
    assert inputs.initials("Ann Bea Cox") == "AC"
