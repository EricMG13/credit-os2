"""D-ORC-001: a run prepared before the written-lines pin and resumed may still write CP-2G. A newly
written block that states no `scale` over a CP-1 in a unit other than millions is sent back, because
delivery reads its amounts as millions. A block accepted before is rechecked as it was."""

import dataclasses
import hashlib
import json
from decimal import Decimal

import pytest
from test_cpos_launch import (
    BASE,
    RULING,
    answer,
    forecast_answer,
    good_task,
    launch,
    named_forecast_block,
    prepare,
    printed,
)

from deploy_vii.registry import dependencies
from deploy_workflow.handoff_delivery import HandoffInput
from deploy_workflow.owners import cpos, cpos_forecast, cpos_launch
from deploy_workflow.owners.cpos_launch import FORECAST_FOLLOW_ON
from deploy_workflow.run_start import submissions

ASKED = "state `scale`"
PRE_PIN = b"CP-2G instructions written before the written-lines pin."


def _cp1(statement_unit: str | None, row_unit: str | None = None) -> str:
    """CP-1 printing BASE: its statement in `statement_unit`, its base rows naming `row_unit`."""
    statement = (
        ""
        if statement_unit is None
        else "### T4.4 Income statement\n\n| Line item | FY2025 | Unit | Basis | Source |\n"
        "| --- | --- | --- | --- | --- |\n"
        f"| EBITDA (Reported) | 300 | {statement_unit} | Synthetic. | annual.txt |\n\n"
    )
    unit = "" if row_unit is None else f" {row_unit} |"
    rows = "\n".join(f"| {k} | {printed(k, v)} |{unit}" for k, v in BASE.items())
    head = "| Base | FY2025 |" + ("" if row_unit is None else " Unit |")
    rule = "| --- | --- |" + ("" if row_unit is None else " --- |")
    return f"# upstream\n\n## Findings\n\n{statement}### Base operands\n\n{head}\n{rule}\n{rows}\n"


def _resumed(tmp_path, cp1: str, block: str):
    """The CP-2G task of a run whose pinned instructions predate the pin, its answer and check."""
    prepared, task, context = good_task(tmp_path, "CP-2G", "distressed_restructuring")
    raw_cp1 = cp1.encode()
    task = dataclasses.replace(task, instructions=PRE_PIN, handoffs={"CP-1": raw_cp1})
    context["handoffs"] = {"CP-1": {"sha256": hashlib.sha256(raw_cp1).hexdigest()}}
    raw = forecast_answer(context, list(prepared.plan.layout.routes), block).encode()
    return task, raw, cpos_launch.checker(prepared.layout)


def _accept(tmp_path, task, raw, check, **kept) -> bytes:
    response, _ = cpos._handoff(task, tmp_path / "run", lambda _: raw, check, 1, **kept)
    return response


THOUSANDS = {
    "statements": ("USD thousands", None),
    "named base rows": ("USD millions", "US$ thousands"),
    "no statement table": (None, "US$ thousands"),
    "billions": ("USD millions", "US$ billion"),
}


@pytest.mark.parametrize("units", THOUSANDS.values(), ids=THOUSANDS)
def test_a_new_block_without_scale_over_another_unit_is_sent_back_on_resume(tmp_path, units):
    task, raw, check = _resumed(tmp_path, _cp1(*units), named_forecast_block())
    with pytest.raises(ValueError, match="cpos_module_failed: CP-2G: Forecast inputs: ") as caught:
        _accept(tmp_path, task, raw, check)
    assert ASKED in str(caught.value) and "`currency`" in str(caught.value)


@pytest.mark.parametrize(
    "units", [("USD millions", None), ("USD millions", "US$m"), (None, None)], ids=str
)
def test_a_new_block_without_scale_over_millions_is_accepted(tmp_path, units):
    task, raw, check = _resumed(tmp_path, _cp1(*units), named_forecast_block())
    assert _accept(tmp_path, task, raw, check) == raw


def test_a_v1_forecast_on_pre_contract_instructions_is_accepted_and_published(tmp_path):
    cp1 = _cp1("USD millions")
    block = named_forecast_block(schema_version="cpos-forecast-inputs/1")
    task, raw, check = _resumed(tmp_path, cp1, block)
    accepted = _accept(tmp_path, task, raw, check)
    files = cpos_forecast.model_files(cp1.encode(), accepted)
    first = cpos_forecast.parse(accepted.decode(), cp1)
    assert first.schema_version == "cpos-forecast-inputs/1" and first.downside_shock is not None
    assert files["forecast.md"] == raw
    exact = json.loads(files["forecast_exact.json"])
    written = json.loads(block.split("```json\n", 1)[1].split("\n```", 1)[0])
    assert (
        exact["downside_shock"]
        == written["downside_shock"]
        == {
            "ebitda_decline": "0.20",
            "rate_increase": "0.10",
        }
    )
    assert b"rate_increase_base" not in accepted + files["forecast_exact.json"]

    # Revenue grows from 1000 to 1050, 1092, 1124.76 at margins of 30%, 31%, 32%.
    # FCF is EBITDA less interest (6% of opening debt) and 14% of revenue for tax/WC/capex.
    # Downside scales EBITDA by 0.8 and interest by 1.1.
    # Debt starts at 600 and falls by 50 a year. Cash starts at 100 and adds FCF less 70.
    expected = {
        "REFERENCE": {
            2026: (Decimal(36), Decimal(132), Decimal(550), Decimal(162)),
            2027: (Decimal(33), Decimal("152.64"), Decimal(500), Decimal("244.64")),
            2028: (Decimal(30), Decimal("172.4568"), Decimal(450), Decimal("347.0968")),
        },
        "DOWNSIDE": {
            2026: (Decimal("39.6"), Decimal("65.4"), Decimal(550), Decimal("95.4")),
            2027: (Decimal("36.3"), Decimal("81.636"), Decimal(500), Decimal("107.036")),
            2028: (Decimal(33), Decimal("97.47216"), Decimal(450), Decimal("134.50816")),
        },
    }
    fields = ("interest", "fcf", "closing_debt", "closing_cash")
    assert set(exact["outputs"]) == expected.keys()
    for case, want in expected.items():
        years = exact["outputs"][case]["years"]
        assert [row["year"] for row in years] == list(want)
        for row in years:
            year = row["year"]
            for field, amount in zip(fields, want[year], strict=True):
                assert Decimal(row[field]["amount"]) == amount, (case, year, field)


def test_the_repair_the_issue_asks_for_is_accepted_and_divided(tmp_path):
    cp1 = _cp1("USD thousands", "US$ thousands")
    block = named_forecast_block(scale=1000, currency="USD")
    task, raw, check = _resumed(tmp_path, cp1, block)
    assert _accept(tmp_path, task, raw, check) == raw
    assert cpos_forecast.parse(block, cp1).base["revenue"].amount == "1"


@pytest.mark.parametrize("units", THOUSANDS.values(), ids=THOUSANDS)
def test_a_block_accepted_before_is_rechecked_as_it_was(tmp_path, units):
    task, raw, check = _resumed(tmp_path, _cp1(*units), named_forecast_block())
    assert _accept(tmp_path, task, raw, lambda *_: ()) == raw  # accepted before this rule
    assert _accept(tmp_path, task, raw, check) == raw


def test_a_block_never_accepted_is_not_excused_by_its_retained_response(tmp_path):
    task, raw, check = _resumed(tmp_path, _cp1("USD thousands"), named_forecast_block())

    def rejected(*_):
        return ("rejected",)

    for first in (rejected, check):  # a retained rejected answer stays new on the next resume
        with pytest.raises(ValueError, match="cpos_"):
            _accept(tmp_path, task, raw, first)


def test_a_handoff_supplied_as_retained_without_an_earlier_acceptance_is_new(tmp_path):
    task, raw, check = _resumed(tmp_path, _cp1("USD thousands"), named_forecast_block())
    with pytest.raises(ValueError, match="cpos_retained_rejected: CP-2G: .*state `scale`"):
        _accept(
            tmp_path,
            task,
            raw,
            check,
            retained=raw,
            retained_origin={
                name: hashlib.sha256(source_bytes).hexdigest()
                for name, source_bytes in task.sources.items()
            },
        )


def _prepared_before_the_pins(prepared):
    """`prepared` with the instructions of CP-2A and CP-2G as a run prepared before the pins."""
    instructions = dict(prepared.plan.instructions)
    for module_id in ("CP-2A", "CP-2G"):
        spec = instructions[module_id]
        (prepared.manifest.parent / spec.path).write_bytes(PRE_PIN)
        instructions[module_id] = HandoffInput(
            path=spec.path, sha256=hashlib.sha256(PRE_PIN).hexdigest()
        )
    plan = prepared.plan.model_copy(update={"instructions": instructions})
    return dataclasses.replace(prepared, plan=plan)


def test_a_resume_into_a_new_folder_keeps_an_accepted_block(tmp_path):
    launch(tmp_path, "--live", "--ruling", str(RULING), pathway="distressed_restructuring")
    prepared = _prepared_before_the_pins(
        prepare(
            tmp_path / "context.json",
            tmp_path / "issuer",
            tmp_path / "preview",
            config="sol-medium",
            cap="15",
            modules=("CP-2G",),
        )
    )
    sources = cpos._pinned_inputs(prepared.manifest.parent, prepared.plan.sources)
    instructions = cpos._pinned_inputs(prepared.manifest.parent, prepared.plan.instructions)
    producers = dependencies(prepared.ordered)
    old = tmp_path / "old-run"
    accepted: dict[str, bytes] = {}
    for module_id in prepared.ordered:
        built = submissions._module_task_inputs(
            prepared, module_id, (sources, instructions), accepted, producers
        )
        assert built is not None
        task_sources, supplied, _, _ = built
        context = {
            "run": {"pathway": prepared.plan.run.pathway},
            "module_id": module_id,
            "sources": {k: hashlib.sha256(v).hexdigest() for k, v in task_sources.items()},
            "handoffs": {k: {"sha256": hashlib.sha256(v).hexdigest()} for k, v in supplied.items()},
        }
        routes = list(prepared.plan.layout.routes)
        raw = answer(context, routes).encode()
        if module_id in ("CP-1", "CP-2G"):
            text = forecast_answer(context, routes, named_forecast_block())
            if module_id == "CP-1":
                head = "| Base | FY2025 |\n| --- | --- |"
                assert head in text
                text = text.replace(head, "| Base | FY2025 | Unit |\n| --- | --- | --- |")
                for key, value in BASE.items():
                    row = f"| {key} | {printed(key, value)} |"
                    text = text.replace(row, f"{row} US$ thousands |")
            raw = text.encode()
        task = cpos.HandoffTask(
            prepared.plan.run,
            module_id,
            instructions[module_id],
            task_sources,
            supplied,
            1,
            (),
            accepted=dict(accepted),
        )
        # Each module as the earlier checker accepted it.
        accepted[module_id], _ = cpos._handoff(task, old, lambda _, r=raw: r, lambda *_: (), 1)
    found = submissions._collect_accepted_prefix(old, prepared, False)
    assert [item.module_id for item in found] == list(prepared.ordered)


def _as_before(check):
    """`check` before the scale rule and the forecast follow-on text."""
    return lambda task, raw: tuple(
        i for i in check(task, raw) if ASKED not in i and i != FORECAST_FOLLOW_ON
    )


def _never(_):
    raise AssertionError("resume called the executor")


def _two_attempts(tmp_path, first_check_is_old: bool):
    """A pre-pin CP-2G run: attempt 1 sent back, attempt 2 accepted."""
    cp1 = _cp1("USD thousands")
    task, good, check = _resumed(tmp_path, cp1, named_forecast_block())
    if first_check_is_old:  # sent back for the dropped issuer source hash alone
        first = b"".join(
            line for line in good.splitlines(keepends=True) if not line.startswith(b"- annual.txt ")
        )
        judge = _as_before(check)
    else:  # sent back for the missing scale, then repaired
        first, judge = good, check
        (tmp_path / "b").mkdir()
        _, good, _ = _resumed(tmp_path / "b", cp1, named_forecast_block(scale=1000, currency="USD"))
    answers = {1: first, 2: good}
    run = tmp_path / "run"
    response, kept = cpos._handoff(task, run, lambda t: answers[t.attempt], judge, 2)
    assert response == good != first
    if first_check_is_old:
        review = (run / kept).with_name("1.review.json")
        assert json.loads(review.read_bytes())["issues"] == [
            "List each issuer source relied on with its exact name and sha256."
        ]
        assert FORECAST_FOLLOW_ON not in cpos._judge(task, first, check, review)
    return task, good, check


@pytest.mark.parametrize("first_check_is_old", [True, False], ids=["old checker", "new rule"])
def test_a_run_accepted_on_its_second_attempt_resumes_in_its_folder(tmp_path, first_check_is_old):
    task, accepted, check = _two_attempts(tmp_path, first_check_is_old)
    assert cpos._handoff(task, tmp_path / "run", _never, check, 2)[0] == accepted


def test_a_response_retained_but_never_reviewed_gets_the_rule(tmp_path):
    task, raw, check = _resumed(tmp_path, _cp1("USD thousands"), named_forecast_block())

    def interrupted(*_):
        raise RuntimeError("stopped before the review")

    with pytest.raises(RuntimeError):
        _accept(tmp_path, task, raw, interrupted)
    with pytest.raises(ValueError, match="cpos_module_failed: CP-2G: .*state `scale`"):
        cpos._handoff(task, tmp_path / "run", _never, check, 1)
