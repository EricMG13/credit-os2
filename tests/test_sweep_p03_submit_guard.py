"""P03-R-004: the CP-2A/2D/L10 one-step submit guard keeps its texts and order, and exists once."""

from types import SimpleNamespace
from typing import Any

import pytest

from deploy_vii.contracts import Input
from deploy_vii.execution import Attempt, StepSubmission, StepValidation, text_sha256
from deploy_workflow.owners import cp2a, cp2d, cpl10

PAYLOAD = "not a json object"
OTHER = "another payload"
OUTPUT = "retained output"
ABSENT = "Ticket is absent, finished or belongs to another module"
DIFFERENT = "Ticket already retains a different response; resume or interrupt"


class FakeStore:
    """Just the Execution calls the guard and settlement make, recorded."""

    def __init__(self, attempts: tuple[Attempt, ...], after: Attempt | None = None) -> None:
        self.attempts = attempts
        self.after = after
        self.calls: list[tuple[str, Any]] = []

    def read(self) -> SimpleNamespace:
        return SimpleNamespace(attempts=self.attempts)

    def submit_step(self, *args: Any) -> Attempt:
        self.calls.append(("submit_step", args[:5]))
        assert self.after is not None
        return self.after

    def pack(self) -> str:
        return "pack"

    def finish(self, ticket_id: str, output: str, validate: Any, *, qualification: Any) -> Attempt:
        self.calls.append(("finish", (ticket_id, output, validate, qualification)))
        assert self.after is not None
        return self.after


def _step(payload: str, status: str = "pending", output: str | None = None) -> StepSubmission:
    return StepSubmission(
        step_id="s",
        inputs=(),
        payload_sha256=text_sha256(payload),
        status=status,  # type: ignore[arg-type]
        output_sha256=None if output is None else text_sha256(output),
        issues=("an issue",) if status == "invalid" else (),
    )


def _attempt(
    module_id: str, steps: tuple[StepSubmission, ...] = (), status: str = "pending"
) -> Attempt:
    return Attempt(
        ticket_id="t1",
        module_id=module_id,
        inputs=(Input(input_id="up", sha256="aa" * 32),),
        number=0,
        status=status,  # type: ignore[arg-type]
        steps=steps,
    )


MODULES = {
    "cp2a": (cp2a, cp2a.MODULE_ID, cp2a.STEP_ID, "CP-2A has no tool-loop rules (rule mode none)"),
    "cp2d": (cp2d, cp2d.MODULE_ID, cp2d.STEP_ID, "CP-2D has no tool-loop rules"),
    "cpl10": (cpl10, cpl10.MODULE_ID, cpl10.STEP_ID, "CP-L10 has no tool-loop rules"),
}


@pytest.fixture(params=sorted(MODULES))
def owner(request: pytest.FixtureRequest) -> tuple[Any, str, str, str]:
    return MODULES[request.param]


def _submit(owner: tuple[Any, str, str, str], store: FakeStore, payload: str = PAYLOAD) -> Any:
    module, _, step_id, _ = owner
    return module.submit(store, "t1", step_id, payload, None)


def test_pending_different_payload_is_refused(owner) -> None:
    store = FakeStore((_attempt(owner[1], (_step(OTHER),)),))
    with pytest.raises(ValueError, match=DIFFERENT) as raised:
        _submit(owner, store)
    assert str(raised.value) == DIFFERENT
    assert store.calls == []


@pytest.mark.parametrize("case", ["absent", "finished", "foreign"])
def test_absent_finished_or_foreign_ticket_is_refused(owner, case: str) -> None:
    attempts = {
        "absent": (),
        "finished": (_attempt(owner[1], status="finished"),),
        "foreign": (_attempt("CP-ZZ"),),
    }[case]
    with pytest.raises(ValueError) as raised:
        _submit(owner, FakeStore(attempts))
    assert str(raised.value) == ABSENT


def test_rules_and_wrong_step_are_refused(owner) -> None:
    module, _, step_id, rules_text = owner
    store = FakeStore(())
    with pytest.raises(ValueError) as raised:
        module.submit(store, "t1", step_id, PAYLOAD, lambda text: ())
    assert str(raised.value) == rules_text
    with pytest.raises(ValueError) as raised:
        module.submit(store, "t1", "wrong", PAYLOAD, None)
    assert str(raised.value).startswith(f"{owner[1]} has one step, {step_id}")


def test_guard_order_between_step_and_rules(owner) -> None:
    """CP-2A tests the rules first; CP-2D and CP-L10 test the step first."""
    module, module_id, step_id, rules_text = owner
    with pytest.raises(ValueError) as raised:
        module.submit(FakeStore(()), "t1", "wrong", PAYLOAD, lambda text: ())
    expected = rules_text if module is cp2a else f"{module_id} has one step, {step_id}"
    assert str(raised.value) == expected


def test_invalid_step_settles_without_finish(owner) -> None:
    finished = _attempt(owner[1], (_step(PAYLOAD, "invalid"),), status="finished")
    pending = _attempt(owner[1], (_step(PAYLOAD),))
    store = FakeStore((_attempt(owner[1]),), after=finished)
    result = _submit(owner, store)
    assert [name for name, _ in store.calls] == ["submit_step"]
    assert store.calls[0][1][:2] == ("t1", owner[1])
    assert store.calls[0][1][3] == owner[2]
    journal = result.journal if hasattr(result, "journal") else result
    assert journal == finished
    assert pending.status == "pending"


def test_retained_output_that_differs_is_refused(owner, monkeypatch) -> None:
    module, module_id = owner[0], owner[1]
    monkeypatch.setattr(
        module, "_validate_step", lambda store, pack, attempt: StepValidation(output=OUTPUT)
    )
    store = FakeStore((_attempt(module_id, (_step(PAYLOAD, "valid", "something else"),)),))
    with pytest.raises(ValueError) as raised:
        _submit(owner, store)
    assert str(raised.value) == f"Retained {module_id} output differs from trusted validation"
    assert store.calls == []


def test_missing_output_without_issues_is_a_value_error(owner, monkeypatch) -> None:
    module, module_id = owner[0], owner[1]
    monkeypatch.setattr(module, "_validate_step", lambda store, pack, attempt: StepValidation())
    pending = _attempt(module_id, (_step(PAYLOAD),))
    store = FakeStore((pending,), after=pending)
    with pytest.raises(ValueError) as raised:
        _submit(owner, store)
    if module is cpl10:  # the other two fail in the candidate builder, as they always did
        assert str(raised.value) == f"Retained {module_id} output differs from trusted validation"
    assert [name for name, _ in store.calls] == ["submit_step"]


def test_valid_step_settles_with_candidate_and_qualification(owner, monkeypatch) -> None:
    module, module_id = owner[0], owner[1]
    monkeypatch.setattr(
        module, "_validate_step", lambda store, pack, attempt: StepValidation(output=OUTPUT)
    )
    candidate = SimpleNamespace(model_dump_json=lambda: "candidate-json")
    monkeypatch.setattr(module, "_candidate", lambda output, attempt: candidate)
    finished = _attempt(module_id, (_step(PAYLOAD, "valid", OUTPUT),), status="finished")
    store = FakeStore((_attempt(module_id, (_step(PAYLOAD, "valid", OUTPUT),)),), after=finished)
    result = _submit(owner, store)
    assert [name for name, _ in store.calls] == ["finish"]
    ticket, output, validate, qualification = store.calls[0][1]
    assert (ticket, output, qualification) == ("t1", "candidate-json", module.QUALIFICATION)
    assert validate(candidate) == ()
    assert validate("other") == (f"{module_id} candidate differs",)
    journal = result.journal if hasattr(result, "journal") else result
    assert journal == finished


def test_guard_text_exists_once_across_the_three_owners() -> None:
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "src" / "deploy_workflow" / "owners"
    total = sum(
        (root / f"{name}.py").read_text().count("Ticket already retains a different response")
        for name in ("cp2a", "cp2d", "cpl10")
    )
    assert total == 1
