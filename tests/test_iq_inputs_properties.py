"""Properties from the slice 0 answer key."""

from dataclasses import replace

from hypothesis import given, settings
from hypothesis import strategies as st
from test_iq_inputs import P0, P1, P2, P3, Q1, X2, input_row, private_mark, snapshot

from deploy_workflow.iq import inputs
from deploy_workflow.iq.store import Topic

M2 = replace(Q1, folder="M2", issuer_id="XP", name="Example P")
TOPICS = (
    Topic(1, "id:xp", 2),
    Topic(2, "id:xq", 3),
    Topic(3, "name:Example N", 4),
    Topic(4, "id:x2", 1),
)
KINDS = st.sampled_from(("research", "recommendation", "note", "reviewed"))
STATES = st.sampled_from(("published", "withdrawn", "replaced"))
GRADES = st.sampled_from(("Strong OW", "Modest OW", "MW", "Modest UW", "Strong UW"))


@st.composite
def cases(draw):
    runs = st.sampled_from((P0, P1, P2, P3, Q1, M2, X2))
    library = draw(st.lists(runs, unique_by=lambda run: run.folder))
    descriptions = draw(
        st.lists(
            st.tuples(runs, st.sampled_from(TOPICS), st.integers(1, 4), KINDS, STATES),
            max_size=12,
        )
    )
    rows = tuple(
        input_row(
            run,
            id=n,
            topic=topic,
            author=author,
            kind=kind,
            state=state,
            grade=draw(GRADES) if kind == "recommendation" else None,
        )
        for n, (run, topic, author, kind, state) in enumerate(descriptions, 1)
    )
    reviewers = st.tuples(st.sampled_from((Q1, M2)), st.integers(1, 4))
    marks = tuple(
        private_mark(run, author, n)
        for n, (run, author) in enumerate(draw(st.lists(reviewers, unique=True, max_size=5)), 1)
    )
    return library, snapshot(*rows, topics=TOPICS, marks=marks)


# One argument per Hypothesis strategy.
@settings(max_examples=150)
@given(
    cases(),
    st.sampled_from((P1, Q1, M2)),
    st.sampled_from(TOPICS),
    st.integers(1, 5),
    KINDS,
    STATES,
)
def test_private_changes_leave_other_projections_equal(  # noqa: PLR0913
    case, run, topic, author, kind, state
):
    library, snap = case
    public_groups = inputs.issuers(library)
    public_issuers = inputs.issuer_marks(library, snap)
    public_admin = inputs.unmatched(library, snap)
    public_lines = inputs.run_marks(library, snap)
    row = input_row(
        run, id=100, topic=topic, author=author, kind=kind, state=state, label="private"
    )
    mark = private_mark(run, author=author + 5, n=99)
    withdrawn_mark = replace(mark, state="withdrawn")
    variants = [
        (replace(snap, inputs=(*snap.inputs, row)), None),
        (replace(snap, inputs=(*snap.inputs, replace(row, state="withdrawn"))), None),
        (replace(snap, run_marks=(*snap.run_marks, mark)), run.folder),
        (replace(snap, run_marks=(*snap.run_marks, withdrawn_mark)), None),
    ]
    if snap.run_marks:
        first, *remaining = snap.run_marks
        withdrawn = replace(first, state="withdrawn")
        variants.append((replace(snap, run_marks=tuple(remaining)), first.run_id))
        variants.append((replace(snap, run_marks=(withdrawn, *remaining)), first.run_id))
    for changed, affected_folder in variants:
        assert inputs.issuers(library) == public_groups
        assert inputs.issuer_marks(library, changed) == public_issuers
        assert inputs.unmatched(library, changed) == public_admin
        lines = inputs.run_marks(library, changed)
        assert lines.keys() == public_lines.keys()
        assert all(
            lines[folder] == value
            for folder, value in public_lines.items()
            if folder != affected_folder
        )


@settings(max_examples=150)
@given(cases())
def test_groups_use_only_ids_in_the_library_and_partition_the_runs(case):
    library, _ = case
    groups = inputs.issuers(library)
    admitted_ids = {run.issuer_id.casefold() for run in library if run.issuer_id}
    assert {key[3:] for key in groups if key.startswith("id:")} <= admitted_ids
    assert all(group.key == key and group.runs for key, group in groups.items())
    assert sorted(run.folder for group in groups.values() for run in group.runs) == sorted(
        run.folder for run in library
    )


@settings(max_examples=150)
@given(cases())
def test_inputs_count_only_on_the_issuer_whose_key_their_topic_holds(case):
    library, snap = case
    for key, group in inputs.issuers(library).items():
        topic = inputs.topic_for(key, snap)
        if topic is not None:
            assert topic.key == key
        other_topic_ids = {row.id for row in snap.topics.values() if row.key != key}
        without_others = replace(
            snap, inputs=tuple(row for row in snap.inputs if row.topic_id not in other_topic_ids)
        )
        assert (
            inputs.issuer_marks(library, snap)[key]
            == inputs.issuer_marks(library, without_others)[key]
        )
        original, filtered = (inputs.run_marks(library, value) for value in (snap, without_others))
        assert all(original[run.folder] == filtered[run.folder] for run in group.runs)


@settings(max_examples=150)
@given(cases())
def test_a_counted_note_takes_precedence_over_reviewed(case):
    library, snap = case
    issuer_marks = inputs.issuer_marks(library, snap)
    lines = inputs.run_marks(library, snap)
    for key, group in inputs.issuers(library).items():
        topic = snap.topics.get(key)
        counted_rows = [
            row
            for row in snap.inputs
            if topic is not None
            and row.topic_id == topic.id
            and row.label == "public"
            and row.state == "published"
        ]
        rec_runs = {row.run_id for row in counted_rows if row.kind == "recommendation"}
        note_runs = {row.run_id for row in counted_rows if row.kind in ("note", "research")}
        assert (issuer_marks[key].mark.kind == "recommendation") == bool(rec_runs)
        assert (issuer_marks[key].mark.kind == "note") == (bool(note_runs) and not rec_runs)
        for index, run in enumerate(group.runs):
            has_rec = run.folder in rec_runs if index else bool(rec_runs)
            has_note = run.folder in note_runs if index else bool(note_runs)
            assert (lines[run.folder].kind == "recommendation") == has_rec
            assert (lines[run.folder].kind == "note") == (has_note and not has_rec)


@settings(max_examples=150)
@given(cases(), st.data())
def test_projections_ignore_input_and_library_order(case, data):
    library, snap = case
    shuffled = data.draw(st.permutations(library))
    changed = replace(
        snap,
        inputs=tuple(data.draw(st.permutations(snap.inputs))),
        run_marks=tuple(data.draw(st.permutations(snap.run_marks))),
    )
    assert inputs.issuers(library) == inputs.issuers(shuffled)
    assert inputs.latest_runs(library) == inputs.latest_runs(shuffled)
    for project in (inputs.issuer_marks, inputs.run_marks, inputs.unmatched):
        assert project(library, snap) == project(shuffled, changed)


@settings(max_examples=150)
@given(cases())
def test_withdrawing_all_inputs_leaves_no_marks_or_views(case):
    library, snap = case
    withdrawn = replace(
        snap,
        inputs=tuple(replace(row, state="withdrawn") for row in snap.inputs),
        run_marks=tuple(replace(mark, state="withdrawn") for mark in snap.run_marks),
    )
    issuer_marks = inputs.issuer_marks(library, withdrawn)
    assert all(mark.mark.kind is None and not mark.has for mark in issuer_marks.values())
    assert all(mark.kind is None for mark in inputs.run_marks(library, withdrawn).values())


@settings(max_examples=150)
@given(st.lists(st.integers(0, 23), min_size=2, max_size=8, unique=True), st.data())
def test_renaming_folders_preserves_latest_when_instants_decide(hours, data):
    names = data.draw(st.permutations([f"P{n}" for n in range(len(hours))]))
    library = [
        replace(P2, folder=f"P{n}", published_at=f"2025-10-02T{hour:02}:00:00Z")
        for n, hour in enumerate(hours)
    ]
    renamed = [replace(run, folder=name) for run, name in zip(library, names, strict=True)]
    latest = hours.index(max(hours))
    assert inputs.latest_runs(library) == {"id:xp": f"P{latest}"}
    assert inputs.latest_runs(renamed) == {"id:xp": names[latest]}
