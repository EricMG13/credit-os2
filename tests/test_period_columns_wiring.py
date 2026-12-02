"""S7-T7's own tests (G-28): the pin gates T4.4's fiscal-year pairing, and the launcher reads it."""

from test_cpos_launch import all_instructions
from test_period_columns_cp1b_cp2g import fy_and_quarters, t44

from deploy_workflow import method_scripts as ms
from deploy_workflow.method_scripts_cp1b import PERIOD_COLUMNS_PIN, period_columns_pinned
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
    assert period_columns_pinned(pinned)
    assert not period_columns_pinned(b"head\n\nPython checks.\n\n" + METHOD_MARK.encode())
    after = f"head\n\n{METHOD_MARK}\n\n{PERIOD_COLUMNS_PIN}.".encode()
    assert not period_columns_pinned(after)


def test_the_prepared_cp1b_instructions_carry_the_pin(tmp_path):
    _, texts = all_instructions(tmp_path, "earnings_update")
    assert period_columns_pinned(texts["CP-1B"].encode())


# ----------------------------------------------------------------- S7-T7 review fix round 1


def t44_record(record) -> list[tuple[str, str]]:
    return [
        (c["figure"], c["status"])
        for c in record["checks"]
        if c["register"] == "T4.4" and c["figure"].startswith("% Change")
    ]


def test_the_retained_record_of_a_pinned_answer_agrees_with_the_fy_pair():
    raw = fy_and_quarters("10.0%").encode()  # FY2024 / FY2023 - 1
    pinned = ms.record("CP-1B", raw, {}, "earnings_update", fy_pairs=True)
    assert t44_record(pinned) == [("% Change: Revenue", "agreed")]
    unpinned = ms.record("CP-1B", raw, {}, "earnings_update")  # today's record: the quarter pair
    assert t44_record(unpinned) == [("% Change: Revenue", "disagreed")]


def test_the_scoped_record_takes_the_pin_too():
    from deploy_workflow import method_scripts_completeness as completeness

    raw = fy_and_quarters("10.0%").encode()
    selection = {"CP-1B": ("T4",)}
    pinned = completeness.scoped_record("CP-1B", raw, {}, selection, fy_pairs=True)
    plain = completeness.scoped_record("CP-1B", raw, {}, selection)
    if completeness.method_check_enabled("CP-1B", selection):
        assert t44_record(pinned) == [("% Change: Revenue", "agreed")]
        assert t44_record(plain) == [("% Change: Revenue", "disagreed")]


def test_the_retention_passes_the_pin_of_the_tasks_instructions(tmp_path):
    from types import SimpleNamespace

    from deploy_workflow.owners import cpos

    raw = fy_and_quarters("10.0%").encode()
    run = SimpleNamespace(phase_selection={}, pathway="earnings_update")
    for instructions, status in (
        (f"head\n\n{PERIOD_COLUMNS_PIN}. x\n\n{METHOD_MARK}m".encode(), "agreed"),
        (f"head\n\n{METHOD_MARK}m".encode(), "disagreed"),
    ):
        task = SimpleNamespace(module_id="CP-1B", run=run, handoffs={}, instructions=instructions)
        path = tmp_path / f"{status}.json"
        cpos._retain_method_checks(path, task, raw)
        import json

        (kept,) = [json.loads(p.read_text()) for p in tmp_path.glob(f"{status}*")]
        assert t44_record(kept) == [("% Change: Revenue", status)]


def t44_statuses(text: str) -> list[str]:
    return [o.status for o in ms.run("CP-1B", text, fy_pairs=True) if o.register == "T4.4"]


def test_bare_year_and_calendar_year_headers_are_the_fy_pair_under_the_pin():
    for first, second in (("2023", "2024"), ("CY2023", "CY2024")):
        columns = [first, second, "Q1 2024", "Q1 2025"]
        values = ["1000", "1100", "250", "300"]
        assert t44_statuses(t44(columns, values, "10.0%")) == ["agreed"], first
        assert t44_statuses(t44(columns, values, "20.0%")) == ["disagreed"], first
