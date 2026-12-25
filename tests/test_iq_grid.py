"""Frozen cases and state invariants for the IQ document grid."""

import dataclasses
from dataclasses import fields
from types import ModuleType
from typing import Any

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

SESSION = "example-l-session"
FACILITY = "Example L facility.pdf"
AMENDMENT = "Example L amendment.pdf"
ORIGINAL_SHA = "a" * 64
REPLACEMENT_SHA = "b" * 64
QUESTION = "When does the facility mature?"
REVISED = "What is the amended maturity date?"
READING = ("The facility matures in June.", "Maturity: June.", "page 1")
REVISED_READING = ("The amended maturity is July.", "Maturity: July.", "page 2")
TRIAL_KEYS = ((1, 1), (1, 2), (2, 1), (2, 2), (3, 1), (3, 2))


def _model(grid: ModuleType, rows: int = 1, questions: tuple[str, ...] = (QUESTION,)) -> Any:
    model = grid.new(SESSION, "public")
    for row in range(1, rows + 1):
        name = FACILITY if row == 1 else f"Example L file {row}.pdf"
        sha256 = ORIGINAL_SHA if row == 1 else str(row) * 64
        model = grid.add_file(model, grid.File(name, sha256, "public"))
    for question in questions:
        model = grid.add_question(model, question)
    return model


def test_g1_two_files_three_questions_six_empty_cells_in_the_trial() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    first = grid.File(FACILITY, ORIGINAL_SHA, "public")
    second = grid.File(AMENDMENT, REPLACEMENT_SHA, "public")
    model = grid.new(SESSION, "public")
    model = grid.add_file(grid.add_file(model, first), second)
    questions = (QUESTION, "What is the margin?", "What is the commitment?")
    for question in questions:
        model = grid.add_question(model, question)

    assert model.session_id == SESSION
    assert model.phase == "trial"
    assert [(row.n, row.rev, row.file) for row in model.rows] == [(1, 1, first), (2, 1, second)]
    assert [(col.n, col.question) for col in model.columns] == list(enumerate(questions, 1))
    assert all(grid.cell(model, row, col).state == "empty" for row in (1, 2) for col in (1, 2, 3))


def test_g2_private_file_needs_confirmation_and_changes_nothing() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    public = grid.File(FACILITY, ORIGINAL_SHA, "public")
    private = grid.File(AMENDMENT, REPLACEMENT_SHA, "private")
    model = grid.add_question(grid.add_file(grid.new(SESSION, "public"), public), QUESTION)
    with pytest.raises(grid.ConfirmationNeeded):
        grid.add_file(model, private)
    with pytest.raises(grid.ConfirmationNeeded):
        grid.replace_file(model, 1, private)

    assert model.label == "public"
    assert model.rows == (grid.Row(1, 1, public),)
    assert grid.cell(model, 1, 1).state == "empty"


def test_g2_confirmed_private_file_makes_the_grid_private_before_any_queue() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    private = grid.File(FACILITY, ORIGINAL_SHA, "private")
    start = grid.add_question(grid.new(SESSION, "public"), QUESTION)
    model = grid.add_file(start, private, confirmed=True)
    assert model.label == "private"
    assert grid.cell(model, 1, 1).state == "empty"
    assert (start.label, start.rows) == ("public", ())
    assert grid.queue(model, None, covered=1).label == "private"


def test_g3_a_private_grid_stays_private_when_its_file_is_replaced_by_a_public_one() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    private = grid.File(FACILITY, ORIGINAL_SHA, "private")
    public = grid.File(AMENDMENT, REPLACEMENT_SHA, "public")
    before = grid.add_file(grid.new(SESSION, "private"), private)
    after = grid.replace_file(before, 1, public)

    assert after.label == "private"
    assert after.rows == (grid.Row(1, 2, public, (private,)),)
    assert before.rows == (grid.Row(1, 1, private),)


def test_g4_editing_question_two_stales_column_two_only() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    before = _model(grid, questions=("What is the commitment?", QUESTION))
    before = grid.queue(before, None, covered=2)
    before = grid.answer(before, 1, 1, attempt=1, reading=grid.Reading(*READING))
    before = grid.answer(before, 1, 2, attempt=1, reading=grid.Reading(*READING))
    after = grid.edit_question(before, 2, before.columns[1].rev, REVISED)

    assert after.columns[0] == before.columns[0]
    assert after.columns[1] == grid.Column(2, before.columns[1].rev + 1, REVISED, (QUESTION,))
    assert grid.cell(after, 1, 1) == grid.cell(before, 1, 1)
    stale = grid.cell(after, 1, 2)
    assert stale.state == "stale" and stale.result is not None
    assert stale.result.answer == grid.Answer(*READING)
    assert grid.cell(before, 1, 2).state == "answered"


@pytest.mark.parametrize("replacement_sha", (REPLACEMENT_SHA, ORIGINAL_SHA))
def test_g5_a_replaced_file_stales_its_row(replacement_sha: str) -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = grid.queue(_model(grid, 2), None, covered=2)
    original = model.rows[0].file
    model = grid.answer(model, 1, 1, attempt=1, reading=grid.Reading(*READING))
    model = grid.answer(model, 2, 1, attempt=1, reading=grid.Reading(*REVISED_READING))
    replacement = grid.File(FACILITY, replacement_sha, "public")
    after = grid.replace_file(model, 1, replacement)

    assert after.rows[0] == grid.Row(1, 2, replacement, (original,))
    assert after.rows[1] == model.rows[1]
    assert grid.cell(after, 2, 1) == grid.cell(model, 2, 1)
    stale = grid.cell(after, 1, 1)
    assert stale.state == "stale" and stale.result is not None
    assert stale.result.answer == grid.Answer(*READING)
    assert stale.result.attempt.file_sha256 == ORIGINAL_SHA


def test_g6_an_answered_cell_holds_sha256_quote_and_locator_and_is_not_checked() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    queued = grid.queue(_model(grid), None, covered=1)
    assert {field.name for field in fields(grid.Reading)} == {"text", "quote", "locator"}
    for reading in (grid.Reading("Answer", " ", "page 1"), grid.Reading("Answer", "Quote", "")):
        with pytest.raises(ValueError):
            grid.answer(queued, 1, 1, attempt=1, reading=reading)

    assert grid.cell(queued, 1, 1).state == "queued"
    after = grid.answer(queued, 1, 1, attempt=1, reading=grid.Reading(*READING))
    cell = grid.cell(after, 1, 1)
    assert cell.state == "answered" and cell.result is not None
    assert cell.result.attempt.file_sha256 == ORIGINAL_SHA
    assert cell.result.answer == grid.Answer(*READING, checked=False)


def test_g7_six_requested_two_queued_four_refused_with_budget() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = _model(grid, 2, (QUESTION, "What is the margin?", "What is the commitment?"))

    keys = [(2, 3), (1, 3), (2, 2), (1, 2), (2, 1), (1, 1)]
    after = grid.queue(model, keys, covered=2)
    for key in ((1, 1), (1, 2)):
        queued = grid.cell(after, *key)
        assert queued.state == "queued" and queued.attempt is not None
        assert queued.attempt.n == 1
    for key in ((1, 3), (2, 1), (2, 2), (2, 3)):
        refused = grid.cell(after, *key)
        assert refused.state == "refused" and refused.result is not None
        assert (refused.result.refusal, refused.result.attempt.n) == ("budget", 1)


def test_g8_trial_of_three_then_a_column_edit_then_the_rest() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = _model(grid, 5, ("What is the commitment?", QUESTION))
    remaining_keys = ((4, 1), (4, 2), (5, 1), (5, 2))

    model = grid.queue(model, None, covered=10)
    assert [grid.cell(model, *key).state for key in TRIAL_KEYS] == ["queued"] * 6
    assert [grid.cell(model, *key).state for key in remaining_keys] == ["empty"] * 4
    with pytest.raises(grid.TrialNotContinued):
        grid.queue(model, [(4, 1)], covered=1)
    with pytest.raises(grid.TrialNotRun):
        grid.continue_trial(model)
    assert model.phase == "trial"
    assert grid.cell(model, 4, 1).state == "empty"

    for row, column in TRIAL_KEYS:
        model = grid.answer(model, row, column, attempt=1, reading=grid.Reading(*READING))
    assert [grid.cell(model, *key).state for key in TRIAL_KEYS] == ["answered"] * 6

    model = grid.edit_question(model, 2, model.columns[1].rev, REVISED)
    assert [grid.cell(model, row, 2).state for row in (1, 2, 3)] == ["stale"] * 3
    assert [grid.cell(model, row, 1).state for row in (1, 2, 3)] == ["answered"] * 3
    model = grid.continue_trial(model)
    assert model.phase == "open"

    model = grid.queue(model, None, covered=10)
    retry_keys = ((1, 2), (2, 2), (3, 2))
    assert [grid.cell(model, *key).state for key in retry_keys + remaining_keys] == ["queued"] * 7
    assert [grid.cell(model, row, 1).state for row in (1, 2, 3)] == ["answered"] * 3
    for row, column in retry_keys:
        model = grid.answer(model, row, column, attempt=2, reading=grid.Reading(*REVISED_READING))
    for row, column in remaining_keys:
        model = grid.answer(model, row, column, attempt=1, reading=grid.Reading(*READING))

    for key in TRIAL_KEYS + remaining_keys:
        cell = grid.cell(model, *key)
        assert cell.state == "answered"
        assert cell.result is not None and cell.result.answer is not None
        expected = REVISED_READING if key in retry_keys else READING
        assert (cell.result.answer.quote, cell.result.answer.locator) == expected[1:]
    for key in retry_keys:
        (previous,) = grid.cell(model, *key).earlier
        assert previous.attempt.n == 1
        assert previous.answer == grid.Answer(*READING)


def test_g8_a_column_added_in_the_trial_must_be_tried_on_all_three_rows_before_continuing() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = _model(grid, 3)
    model = grid.queue(model, None, covered=3)
    for row in (1, 2, 3):
        model = grid.answer(model, row, 1, attempt=1, reading=grid.Reading(*READING))

    model = grid.add_question(model, REVISED)
    for row in (1, 2, 3):
        with pytest.raises(grid.TrialNotRun):
            grid.continue_trial(model)
        model = grid.queue(model, [(row, 2)], covered=1)
        model = grid.answer(model, row, 2, attempt=1, reading=grid.Reading(*REVISED_READING))
    assert grid.continue_trial(model).phase == "open"


def test_g8_a_file_added_in_the_trial_beyond_row_three_waits() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = _model(grid, 3)
    model = grid.queue(model, None, covered=3)
    model = grid.add_file(model, grid.File(AMENDMENT, REPLACEMENT_SHA, "public"))
    model = grid.queue(model, None, covered=4)
    assert grid.cell(model, 4, 1).state == "empty"
    for row in (1, 2, 3):
        model = grid.answer(model, row, 1, attempt=1, reading=grid.Reading(*READING))
    opened = grid.continue_trial(model)
    assert grid.cell(grid.queue(opened, None, covered=1), 4, 1).state == "queued"


def test_g9_an_answer_after_an_edit_lands_stale() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = grid.queue(_model(grid), None, covered=1)
    captured = grid.cell(model, 1, 1).attempt
    assert captured is not None and captured.n == 1
    edited = grid.edit_question(model, 1, model.columns[0].rev, REVISED)
    assert grid.cell(edited, 1, 1) == grid.cell(model, 1, 1)

    after = grid.answer(edited, 1, 1, attempt=1, reading=grid.Reading(*READING))
    stale = grid.cell(after, 1, 1)
    assert stale.state == "stale"
    assert stale.result == grid.Result(captured, "stale", answer=grid.Answer(*READING))
    assert grid.cell(edited, 1, 1).state == "queued"


def test_g9_an_answer_for_an_attempt_never_issued_raises() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = grid.queue(_model(grid), None, covered=1)
    model = grid.edit_question(model, 1, model.columns[0].rev, REVISED)
    model = grid.answer(model, 1, 1, attempt=1, reading=grid.Reading(*READING))
    before = grid.cell(model, 1, 1)
    with pytest.raises(ValueError):
        grid.answer(model, 1, 1, attempt=2, reading=grid.Reading(*READING))
    assert grid.cell(model, 1, 1) == before


def test_g9_a_late_result_of_an_earlier_attempt_is_kept_and_changes_nothing() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = grid.queue(_model(grid), None, covered=1)
    model = grid.edit_question(model, 1, model.columns[0].rev, REVISED)
    model = grid.answer(model, 1, 1, attempt=1, reading=grid.Reading(*READING))
    assert grid.cell(model, 1, 1).state == "stale"
    model = grid.queue(model, None, covered=1)
    second = grid.cell(model, 1, 1).attempt
    assert second is not None and second.n == 2
    model = grid.fail(model, 1, 1, attempt=2)
    assert grid.cell(model, 1, 1).state == "failed"
    model = grid.queue(model, None, covered=1)
    retry = grid.cell(model, 1, 1)
    assert retry.attempt is not None and retry.attempt.n == 3
    assert retry.state == "queued"

    model = grid.answer(model, 1, 1, attempt=2, reading=grid.Reading(*READING))
    model = grid.fail(model, 1, 1, attempt=2)
    after = grid.cell(model, 1, 1)
    late_answer = grid.Result(second, "answered", answer=grid.Answer(*READING), late=True)
    assert after.earlier == (*retry.earlier, late_answer, grid.Result(second, "failed", late=True))
    assert (after.state, after.attempt, after.result) == (retry.state, retry.attempt, retry.result)

    final = grid.answer(model, 1, 1, attempt=3, reading=grid.Reading(*REVISED_READING))
    assert grid.cell(final, 1, 1).state == "answered"


def test_g9_an_answer_after_an_identical_byte_replacement_lands_stale() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = grid.queue(_model(grid), None, covered=1)
    model = grid.replace_file(model, 1, model.rows[0].file)
    assert model.rows[0].rev == 2
    assert grid.cell(model, 1, 1).state == "queued"
    model = grid.answer(model, 1, 1, attempt=1, reading=grid.Reading(*READING))
    stale = grid.cell(model, 1, 1)
    assert stale.state == "stale" and stale.result is not None
    assert (stale.result.attempt.row_rev, stale.result.attempt.file_sha256) == (1, ORIGINAL_SHA)
    assert stale.result.answer == grid.Answer(*READING)


@pytest.mark.parametrize("change", ("edit", "replace"))
def test_g9_a_failure_after_an_edit_is_failed(change: str) -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = grid.queue(_model(grid), None, covered=1)
    if change == "edit":
        model = grid.edit_question(model, 1, model.columns[0].rev, REVISED)
    else:
        model = grid.replace_file(model, 1, grid.File(AMENDMENT, REPLACEMENT_SHA, "public"))
    queued = grid.cell(model, 1, 1)
    assert queued.state == "queued" and queued.attempt is not None

    failed = grid.cell(grid.fail(model, 1, 1, attempt=1), 1, 1)
    refused = grid.cell(grid.refuse(model, 1, 1, attempt=1, code="size"), 1, 1)
    assert (failed.state, failed.result) == ("failed", grid.Result(queued.attempt, "failed"))
    assert refused.state == "refused"
    assert refused.result == grid.Result(queued.attempt, "refused", refusal="size")


def test_g10_a_partial_trial_cannot_continue() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = _model(grid, 5)
    model = grid.queue(model, [(1, 1)], covered=1)
    model = grid.answer(model, 1, 1, attempt=1, reading=grid.Reading(*READING))
    with pytest.raises(grid.TrialNotRun):
        grid.continue_trial(model)
    assert model.phase == "trial"


def test_g10_a_grid_of_two_files_queues_both_and_cannot_continue() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = grid.queue(_model(grid, 2), None, covered=2)
    assert [grid.cell(model, row, 1).state for row in (1, 2)] == ["queued", "queued"]
    for row in (1, 2):
        model = grid.answer(model, row, 1, attempt=1, reading=grid.Reading(*READING))

    with pytest.raises(grid.TrialNotRun):
        grid.continue_trial(model)
    assert model.phase == "trial"


def test_g10_a_failed_cell_counts_as_tried() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = _model(grid, 5)
    model = grid.queue(model, None, covered=3)
    model = grid.fail(model, 1, 1, attempt=1)
    for row in (2, 3):
        model = grid.answer(model, row, 1, attempt=1, reading=grid.Reading(*READING))
    assert grid.continue_trial(model).phase == "open"


def test_g10_a_budget_refused_cell_is_not_tried() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = _model(grid, 5)
    model = grid.queue(model, None, covered=2)
    for row in (1, 2):
        model = grid.answer(model, row, 1, attempt=1, reading=grid.Reading(*READING))

    refused = grid.cell(model, 3, 1)
    assert refused.state == "refused"
    assert refused.result is not None and refused.result.refusal == "budget"
    with pytest.raises(grid.TrialNotRun):
        grid.continue_trial(model)
    assert model.phase == "trial"


def test_a_late_answer_for_a_replaced_file_is_stale() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = grid.queue(_model(grid), None, covered=1)
    model = grid.replace_file(model, 1, grid.File(AMENDMENT, REPLACEMENT_SHA, "public"))
    model = grid.answer(model, 1, 1, attempt=1, reading=grid.Reading(*READING))

    stale = grid.cell(model, 1, 1)
    assert stale.state == "stale" and stale.result is not None
    assert stale.result.outcome == "stale"
    assert stale.result.attempt.file_sha256 == ORIGINAL_SHA
    assert stale.result.answer == grid.Answer(*READING)
    assert model.rows[0].file.sha256 == REPLACEMENT_SHA


def test_a_requeued_cell_keeps_its_old_result() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = grid.queue(_model(grid), None, covered=1)
    model = grid.edit_question(model, 1, model.columns[0].rev, REVISED)
    model = grid.replace_file(model, 1, grid.File(AMENDMENT, REPLACEMENT_SHA, "public"))
    model = grid.answer(model, 1, 1, attempt=1, reading=grid.Reading(*READING))
    old_result = grid.cell(model, 1, 1).result
    assert old_result is not None

    after = grid.cell(grid.queue(model, None, covered=1), 1, 1)
    assert after.state == "queued"
    assert after.attempt == grid.Attempt(2, 2, REPLACEMENT_SHA, model.columns[0].rev)
    assert after.earlier == (old_result,)
    assert after.result is None
    assert grid.cell(model, 1, 1).result == old_result


def test_edit_with_an_old_rev_is_refused_with_column_and_rev_only() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = grid.add_question(grid.new(SESSION, "public"), QUESTION)
    original_rev = model.columns[0].rev
    model = grid.edit_question(model, 1, original_rev, REVISED)

    with pytest.raises(grid.RevisionConflict) as caught:
        grid.edit_question(model, 1, original_rev, "What is the next date?")
    assert (caught.value.column, caught.value.rev) == (1, original_rev + 1)
    assert set(vars(caught.value)) <= {"column", "rev"}
    assert QUESTION not in str(caught.value)
    assert REVISED not in str(caught.value)
    assert model.columns[0].question == REVISED


def test_queue_leaves_queued_and_answered_cells_alone() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = _model(grid, questions=(QUESTION, "What is the margin?", "What is the commitment?"))
    model = grid.queue(model, [(1, 1), (1, 2)], covered=2)
    model = grid.answer(model, 1, 1, attempt=1, reading=grid.Reading(*READING))

    after = grid.queue(model, None, covered=1)
    assert grid.cell(after, 1, 1) == grid.cell(model, 1, 1)
    assert grid.cell(after, 1, 2) == grid.cell(model, 1, 2)
    third = grid.cell(after, 1, 3)
    assert third.state == "queued"
    assert third.attempt is not None and third.attempt.n == 1


def test_late_answer_against_superseded_revs_is_not_recorded_answered() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = grid.new("example-l-session", "public")
    model = grid.add_file(model, grid.File("Example L facility.pdf", "a" * 64, "public"))
    model = grid.add_question(model, "When does the facility mature?")
    model = grid.queue(model, None, covered=1)
    first = grid.cell(model, 1, 1).attempt
    assert first is not None and first.n == 1
    model = grid.edit_question(model, 1, model.columns[0].rev, "What is the amended maturity?")
    model = grid.fail(model, 1, 1, attempt=1)
    model = grid.queue(model, None, covered=1)
    current = grid.cell(model, 1, 1)
    assert current.state == "queued" and current.attempt is not None and current.attempt.n == 2

    reading = grid.Reading("It matures in June.", "Maturity: June.", "page 1")
    after = grid.cell(grid.answer(model, 1, 1, attempt=1, reading=reading), 1, 1)

    assert (after.state, after.attempt, after.result) == (
        current.state,
        current.attempt,
        current.result,
    )
    late = after.earlier[-1]
    assert late.late is True and late.attempt == first
    assert late.attempt.column_rev != model.columns[0].rev
    assert late.outcome == "stale"


@pytest.mark.parametrize("row", [0, -1])
def test_trial_refuses_keys_below_row_one(row: int) -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = grid.new("example", "public")
    model = grid.add_file(model, grid.File("Example L.pdf", "a" * 64, "public"))
    model = grid.add_question(model, "When does the facility mature?")
    with pytest.raises(grid.TrialNotContinued):
        grid.queue(model, [(row, 1)], covered=1)


def test_a_constructed_public_grid_with_a_private_row_queues_nothing() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    private = grid.File("Example L private.pdf", "c" * 64, "private")
    column = grid.Column(1, 1, QUESTION)
    with pytest.raises(ValueError):
        model = grid.Grid(SESSION, "public", rows=(grid.Row(1, 1, private),), columns=(column,))
        grid.queue(model, None, covered=1)


def test_a_lowered_label_on_a_grid_holding_a_private_file_queues_nothing() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    private = grid.File("Example L private.pdf", "c" * 64, "private")
    model = grid.add_file(grid.new(SESSION, "public"), private, confirmed=True)
    model = grid.add_question(model, QUESTION)
    assert model.label == "private"
    with pytest.raises(ValueError):
        lowered = dataclasses.replace(model, label="public")
        grid.queue(lowered, None, covered=1)


def test_a_public_grid_whose_replaced_file_was_private_queues_nothing() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    private = grid.File("Example L private.pdf", "c" * 64, "private")
    public = grid.File("Example L facility.pdf", ORIGINAL_SHA, "public")
    column = grid.Column(1, 1, QUESTION)
    with pytest.raises(ValueError):
        model = grid.Grid(
            SESSION, "public", rows=(grid.Row(1, 2, public, (private,)),), columns=(column,)
        )
        grid.queue(model, None, covered=1)


@pytest.mark.parametrize("mark", ["Private", "PRIVATE", "private ", "", None])
def test_an_odd_mark_on_add_needs_confirmation_on_a_public_grid(mark: Any) -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = grid.add_question(grid.new(SESSION, "public"), QUESTION)
    odd = grid.File("Example L file.pdf", "d" * 64, mark)
    with pytest.raises(ValueError):
        grid.add_file(model, odd)


@pytest.mark.parametrize("mark", ["Private", "PRIVATE", "private ", "", None])
def test_an_odd_mark_on_replace_needs_confirmation_on_a_public_grid(mark: Any) -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    public = grid.File("Example L facility.pdf", "a" * 64, "public")
    seeded = grid.add_question(grid.add_file(grid.new(SESSION, "public"), public), QUESTION)
    odd = grid.File("Example L file.pdf", "d" * 64, mark)
    with pytest.raises(ValueError):
        grid.replace_file(seeded, 1, odd)


@pytest.mark.parametrize("first", ("answer", "fail", "stale"))
@pytest.mark.parametrize("second", ("answer", "fail", "refuse"))
def test_duplicate_outcome_on_current_attempt_changes_no_state(first: str, second: str) -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    reading = grid.Reading("It matures in June.", "Maturity: June.", "page 1")
    model = grid.new("example-l-session", "public")
    model = grid.add_file(model, grid.File("Example L facility.pdf", "a" * 64, "public"))
    model = grid.add_question(model, "When does the facility mature?")
    model = grid.queue(model, None, covered=1)
    if first == "fail":
        model = grid.fail(model, 1, 1, attempt=1)
    else:
        model = grid.answer(model, 1, 1, attempt=1, reading=reading)
    if first == "stale":
        model = grid.edit_question(model, 1, model.columns[0].rev, "What is the amended maturity?")
    before = grid.cell(model, 1, 1)
    assert before.state in ("answered", "failed", "stale")

    if second == "answer":
        model = grid.answer(model, 1, 1, attempt=1, reading=reading)
    elif second == "fail":
        model = grid.fail(model, 1, 1, attempt=1)
    else:
        model = grid.refuse(model, 1, 1, attempt=1, code="size")
    after = grid.cell(model, 1, 1)

    assert (after.state, after.attempt, after.result) == (
        before.state,
        before.attempt,
        before.result,
    )
    assert after.earlier[:-1] == before.earlier
    assert after.earlier[-1].late is True and after.earlier[-1].attempt == before.attempt


def _trial_is_ready(grid: Any, model: Any) -> bool:
    return (
        model.phase == "trial"
        and len(model.rows) >= 3
        and all(
            grid.cell(model, trial_row, trial_column.n).state in ("answered", "stale", "failed")
            for trial_row in (1, 2, 3)
            for trial_column in model.columns
        )
    )


def _apply_edit_step(grid: Any, model: Any, action: str, target: tuple[int, int, bool]) -> Any:
    row, column, flag = target
    if action == "replace":
        sha256 = ORIGINAL_SHA if flag else REPLACEMENT_SHA
        return grid.replace_file(model, row, grid.File(AMENDMENT, sha256, "public"))
    if action == "edit":
        return grid.edit_question(model, column, model.columns[column - 1].rev, REVISED)
    if action == "queue":
        return grid.queue(model, [(row, column)], covered=int(flag))
    if action == "add_file":
        file = grid.File(AMENDMENT, REPLACEMENT_SHA, "private" if flag else "public")
        return grid.add_file(model, file, confirmed=flag)
    if action == "add_question":
        return grid.add_question(model, REVISED)
    return grid.raise_label(model)


def _apply_attempt_step(grid: Any, model: Any, action: str, target: tuple[int, int, int]) -> Any:
    row, column, issued = target
    if action == "answer":
        reading = grid.Reading(*READING)
        return grid.answer(model, row, column, attempt=issued, reading=reading)
    if action == "refuse":
        return grid.refuse(model, row, column, attempt=issued, code="label")
    return grid.fail(model, row, column, attempt=issued)


def _apply_step(grid: Any, model: Any, step: tuple[str, int, int, bool]) -> Any:
    action, row_seed, column_seed, flag = step
    row_count = len(model.rows)
    if action == "queue" and model.phase == "trial":
        row_count = min(row_count, 3)
    row = (row_seed - 1) % row_count + 1
    column = (column_seed - 1) % len(model.columns) + 1
    attempt = grid.cell(model, row, column).attempt
    if action in ("replace", "edit", "queue", "add_file", "add_question", "raise_label"):
        return _apply_edit_step(grid, model, action, (row, column, flag))
    if action == "continue_trial":
        if not _trial_is_ready(grid, model):
            return model
        model = grid.continue_trial(model)
        assert model.phase == "open"
        return model
    if attempt is None:
        return model
    return _apply_attempt_step(grid, model, action, (row, column, attempt.n if flag else 1))


def _assert_answered_cells_match(grid: Any, model: Any) -> None:
    for current_row in model.rows:
        for current_column in model.columns:
            cell = grid.cell(model, current_row.n, current_column.n)
            if cell.state == "answered":
                assert cell.attempt is not None
                assert cell.attempt.row_rev == current_row.rev
                assert cell.attempt.file_sha256 == current_row.file.sha256
                assert cell.attempt.column_rev == current_column.rev


@given(
    steps=st.lists(
        st.tuples(
            st.sampled_from(
                (
                    "queue",
                    "answer",
                    "refuse",
                    "fail",
                    "replace",
                    "edit",
                    "add_file",
                    "add_question",
                    "raise_label",
                    "continue_trial",
                )
            ),
            st.integers(1, 40),
            st.integers(1, 40),
            st.booleans(),
        ),
        min_size=1,
        max_size=40,
    )
)
@example(
    steps=[
        ("add_file", 1, 1, False),
        *[
            (action, row, column, True)
            for row, column in TRIAL_KEYS
            for action in ("queue", "answer")
        ],
        ("continue_trial", 1, 1, True),
        ("add_file", 1, 1, True),
        ("add_question", 1, 1, True),
    ]
)
@settings(max_examples=200)
def test_an_answered_cell_always_matches_its_row_and_column(
    steps: list[tuple[str, int, int, bool]],
) -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = _model(grid, 2, (QUESTION, REVISED))
    for step in steps:
        model = _apply_step(grid, model, step)
        _assert_answered_cells_match(grid, model)


@given(
    initially_private=st.booleans(),
    steps=st.lists(
        st.tuples(st.sampled_from(("add", "replace", "raise")), st.booleans()), max_size=30
    ),
)
@settings(max_examples=200)
def test_label_only_rises(initially_private: bool, steps: list[tuple[str, bool]]) -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = grid.new(SESSION, "private" if initially_private else "public")
    model = grid.add_file(model, grid.File(FACILITY, ORIGINAL_SHA, "public"))
    expected_private = initially_private
    for action, private_file in steps:
        file = grid.File(AMENDMENT, REPLACEMENT_SHA, "private" if private_file else "public")
        if action == "raise":
            model = grid.raise_label(model)
        elif action == "add":
            model = grid.add_file(model, file, confirmed=True)
        else:
            model = grid.replace_file(model, 1, file, confirmed=True)
        expected_private |= action == "raise" or private_file
        assert model.label == ("private" if expected_private else "public")


@given(
    steps=st.lists(
        st.tuples(st.sampled_from(("queue", "answer", "fail", "refuse", "edit")), st.booleans()),
        min_size=1,
        max_size=40,
    )
)
@settings(max_examples=200)
def test_no_result_is_ever_dropped(steps: list[tuple[str, bool]]) -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = grid.queue(_model(grid), None, covered=1)
    expected = 0
    for action, flag in steps:
        before = grid.cell(model, 1, 1)
        assert before.attempt is not None
        issued = before.attempt.n if flag else 1
        if action == "queue":
            model = grid.queue(model, None, covered=int(flag))
            expected += not flag and before.state not in ("queued", "answered")
        elif action == "edit":
            question = REVISED if flag else QUESTION
            model = grid.edit_question(model, 1, model.columns[0].rev, question)
        elif action == "answer":
            model = grid.answer(model, 1, 1, attempt=issued, reading=grid.Reading(*READING))
        elif action == "fail":
            model = grid.fail(model, 1, 1, attempt=issued)
        else:
            model = grid.refuse(model, 1, 1, attempt=issued, code="size")
        expected += action in ("answer", "fail", "refuse")

        after = grid.cell(model, 1, 1)
        assert len(after.earlier) + (after.result is not None) == expected


def test_wrong_transitions_raise() -> None:
    import deploy_workflow.iq.grid

    grid = deploy_workflow.iq.grid
    model = grid.add_file(grid.new(SESSION, "public"), grid.File(FACILITY, ORIGINAL_SHA, "public"))
    with pytest.raises(ValueError):
        grid.add_question(model, " ")
    model = grid.add_question(model, QUESTION)
    with pytest.raises(ValueError):
        grid.edit_question(model, 1, model.columns[0].rev, "")
    with pytest.raises(ValueError):
        grid.queue(model, None, covered=-1)
    with pytest.raises(ValueError):
        grid.fail(model, 1, 1, attempt=1)
    with pytest.raises(ValueError):
        grid.refuse(model, 1, 1, attempt=1, code="size")
    with pytest.raises(LookupError):
        grid.cell(model, 2, 1)
    with pytest.raises(LookupError):
        grid.cell(model, 1, 2)

    model = grid.queue(_model(grid, 3), None, covered=3)
    for row in (1, 2, 3):
        model = grid.fail(model, row, 1, attempt=1)
    opened = grid.continue_trial(model)
    with pytest.raises(ValueError):
        grid.continue_trial(opened)
