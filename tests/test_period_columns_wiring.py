"""S7-T7's own tests (G-28): the pin gates T4.4's fiscal-year pairing, and the launcher reads it."""

from test_cpos_launch import all_instructions
from test_period_columns_cp1b_cp2g import fy_and_quarters

from deploy_workflow import method_scripts as ms
from deploy_workflow.method_scripts_cp1b import PERIOD_COLUMNS_PIN
from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos_launch import METHOD_MARK


def t44_issues(text: str, **keyword: bool) -> tuple[str, ...]:
    return tuple(i for i in ms.issues("CP-1B", text, **keyword) if "T4.4" in i)


def test_an_answer_written_under_old_instructions_is_still_accepted():
    # Retained and resumed answers carry no pin: the quarter pair's 20.0% (300 / 250 - 1) agrees.
    assert t44_issues(fy_and_quarters("20.0%")) == ()


def test_the_same_answer_under_the_pin_is_refused():
    (issue,) = t44_issues(fy_and_quarters("20.0%"), fy_pairs=True)
    assert "recomputes 10 %" in issue


def test_the_launcher_reads_the_pin_before_the_method_mark_only():
    pinned = f"head\n\n{PERIOD_COLUMNS_PIN}. Say it.\n\n{METHOD_MARK}method".encode()
    assert cpos_launch._period_columns_pinned(pinned)
    assert not cpos_launch._period_columns_pinned(
        b"head\n\nPython checks.\n\n" + METHOD_MARK.encode()
    )
    after = f"head\n\n{METHOD_MARK}\n\n{PERIOD_COLUMNS_PIN}.".encode()
    assert not cpos_launch._period_columns_pinned(after)


def test_the_prepared_cp1b_instructions_carry_the_pin(tmp_path):
    _, texts = all_instructions(tmp_path, "earnings_update")
    assert cpos_launch._period_columns_pinned(texts["CP-1B"].encode())
