"""The cash bridge record's edges beside the answer key (S7-T1, G-29): a response that is not UTF-8
text is skipped and logged, never swallowed or rejected; a task without the pin or not CP-1 writes
nothing."""

import logging
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from cash_bridge_helper import C, one

from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners.cpos import CASH_BRIDGE_NOTE, _retain_cash_bridge

PIN = "\n\nCash conversion contract G29 v1. Reconcile.\n\n"


class _Task(SimpleNamespace):
    """The two fields the check reads, with HandoffTask's own ``retain`` (the launch's barrier,
    here a no-op context) so the double cannot drift from the real write path."""

    retain = HandoffTask.retain
    persistence = staticmethod(nullcontext)


def task(module: str = "CP-1", instructions: str = f"# CP-1{PIN}{METHOD_MARK}body"):
    return _Task(module_id=module, instructions=instructions.encode())


def test_a_response_that_is_not_text_is_skipped_and_logged(tmp_path, caplog):
    note = tmp_path / f"1{CASH_BRIDGE_NOTE}"
    with caplog.at_level(logging.WARNING):
        _retain_cash_bridge(task(), b"\xff\xfe\x00", note)
    assert not note.exists()
    assert any("cash bridge check skipped" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize(
    "found",
    [
        pytest.param(task("CP-2"), id="another module"),
        pytest.param(
            task(instructions=f"# CP-1\n\nNo pin here.\n\n{METHOD_MARK}{PIN}"),
            id="pin in the method text only",
        ),
    ],
)
def test_nothing_is_written_without_the_pin_before_the_method_mark_in_cp1(tmp_path, found):
    note = tmp_path / f"1{CASH_BRIDGE_NOTE}"
    _retain_cash_bridge(found, one(C).encode(), note)
    assert not note.exists()


def test_a_flagged_cp1_answer_writes_the_note(tmp_path, caplog):
    note = tmp_path / f"1{CASH_BRIDGE_NOTE}"
    with caplog.at_level(logging.ERROR):
        _retain_cash_bridge(task(), one(C).encode(), note)
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR] == []
    assert note.is_file()
