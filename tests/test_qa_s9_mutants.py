"""S9a step 2: tests that kill the mutants of the changed CP-5 hybrid lines (D653). Offline,
synthetic. Each test names the line it pins; a mutant it cannot reach is argued in the report.
The answer key `test_qa_s9_hybrid.py` is not touched."""

from __future__ import annotations

import json
import math
from decimal import Decimal
from pathlib import Path

import pytest
from test_cpos_parallel import CONFIG, workspace
from test_qa_s9_hybrid import ORDER, Hybrid

from deploy_vii import registry
from deploy_vii.contracts import MODULE_ESTIMATE_USD, ModuleEstimate, Run
from deploy_workflow.handoff_contract import HEADINGS, HandoffTask
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners import cpos, cpos_cp5_audit, cpos_cp5_plan, cpos_custom, cpos_launch
from deploy_workflow.owners.cpos_launch_host import LIVE_READING
from deploy_workflow.owners.cpos_launch_prompts import (
    CP5_AUDIT_TEXT,
    CP5_HYBRID_BLOCK,
    TRANSPORT_RULES,
    UPSTREAM_SCOPE_NOTE,
)

HEAD = "| # | Severity | Finding | Quoted text |\n| --- | --- | --- | --- |"
LIMIT = "The margin view rests on group figures only, which changes the margin conclusion."


def _table(*rows: str) -> str:
    return "\n".join(["### Audit findings", "", HEAD, *rows, ""])


def _handoff(limitations: str) -> str:
    return f"### Bottom line\n\nStable.\n\n### Limitations\n\n{limitations}\n"


def _task(module: str, instructions: bytes = b"x", **more) -> HandoffTask:
    run = more.pop("run", None)
    return HandoffTask(
        run,
        module,
        instructions,
        {},
        more.pop("handoffs", {}),
        1,
        (),
        **more,  # type: ignore[arg-type]
    )


# ---------------------------------------------------------------- registry (new functions)


def test_audited_is_an_empty_tuple_without_cp5_and_the_fan_in_with_it():
    assert registry.audited(("CP-0", "CP-1")) == ()
    assert registry.audited(("CP-0", "CP-5", "CP-6", "CP-8")) == ("CP-0",)
    assert registry.audit_id("CP-1A") == "CP-5Q1A"
    assert registry.CP5_HYBRID_PATHWAYS == frozenset()


def test_hybrid_dependencies_gives_each_audit_its_module_and_cp5_every_audit():
    got = registry.hybrid_dependencies({"CP-0": set(), "CP-1": {"CP-0"}, "CP-5": {"CP-0", "CP-1"}})
    assert got == {
        "CP-0": set(),
        "CP-1": {"CP-0"},
        "CP-5": {"CP-0", "CP-1", "CP-5Q0", "CP-5Q1"},
        "CP-5Q0": {"CP-0"},
        "CP-5Q1": {"CP-1"},
    }


# ---------------------------------------------------------------- cpos.py


def test_the_manifest_flag_defaults_off_and_is_omitted_when_off():
    assert cpos.HandoffPlan.model_fields["cp5_hybrid"].default is False
    assert cpos.HandoffPlan.model_fields["cp5_hybrid"].exclude_if(False)  # type: ignore[misc]
    assert not cpos.HandoffPlan.model_fields["cp5_hybrid"].exclude_if(True)  # type: ignore[misc]


def _body() -> bytes:
    return "\n\n".join(f"## {h}\n\ntext" for h in HEADINGS).encode()


def _review(tmp_path: Path, response: bytes, issues: list[str]) -> Path:
    path = tmp_path / "review.json"
    path.write_text(json.dumps({"response_sha256": cpos._sha(response), "issues": issues}))
    return path


def test_judge_rechecks_as_never_judged_only_after_a_sent_back_review_comes_clean(tmp_path):
    """A response sent back and clean on its recheck is checked as never judged (lines 437-439);
    a review that had no issues is not rechecked."""
    response = _body()
    seen: list[tuple[str, ...] | None] = []

    def check(task: HandoffTask, raw: bytes) -> tuple[str, ...]:
        seen.append(task.prior_issues)
        return ("never judged",) if task.prior_issues is None else ()

    got = cpos._judge(_task("CP-0"), response, check, _review(tmp_path, response, ["old"]))
    assert got == ("never judged",)
    assert seen == [("old",), None]

    seen.clear()
    got = cpos._judge(_task("CP-0"), response, check, _review(tmp_path, response, []))
    assert got == ()  # judged before with no issue: its clean recheck stands
    assert seen == [()]


def test_judge_returns_the_feedback_of_a_recheck_that_still_finds_issues(tmp_path):
    response = _body()
    got = cpos._judge(
        _task("CP-0"), response, lambda t, r: ("still",), _review(tmp_path, response, ["old"])
    )
    assert got == ("still",)


def test_judge_sends_an_audit_to_the_audit_check_alone(tmp_path):
    handoff = _handoff(f"- {LIMIT}").encode()
    task = _task("CP-5Q0", CP5_AUDIT_TEXT.encode(), handoffs={"CP-0": handoff})

    def never(task: HandoffTask, raw: bytes) -> tuple[str, ...]:
        raise AssertionError("an audit is not checked as a six-heading handoff")

    clean = _table("| 1 | Minor | A. | q |").encode()
    assert cpos._judge(task, clean, never, tmp_path / "none.json") == ()
    review = _review(tmp_path, clean, ["old"])
    assert cpos._judge(task, clean, never, review) == ()  # recheck, then the never-judged one
    bad = _table(f"| 1 | Critical | A. | {LIMIT[:30]} |").encode()
    assert cpos._judge(task, bad, never, tmp_path / "none.json")
    review = _review(tmp_path, bad, ["old"])
    assert "limitation" in cpos._judge(task, bad, never, review)[0].lower()


def test_hybrid_modules_run_one_at_a_time_whatever_the_width(tmp_path, monkeypatch):
    hybrid = Hybrid(tmp_path, monkeypatch)
    out = hybrid.root / "wide"
    cpos.run_handoffs(
        hybrid.manifest, out, execute=hybrid.answer, check=hybrid.check, events=out, width=4
    )
    assert tuple(hybrid.calls) == ORDER  # CP-0 and CP-1 are independent: width 4 would overlap


# ---------------------------------------------------------------- cpos_cp5_audit


def test_is_audit_reads_the_marker_in_the_instructions():
    assert cpos_cp5_audit.is_audit(_task("CP-5Q0", f"x {cpos_cp5_audit.MARKER} y".encode()))
    assert not cpos_cp5_audit.is_audit(_task("CP-0", b"no marker"))
    assert not cpos_cp5_audit.is_audit(_task("CP-0", b"\xff\xfe"))  # not UTF-8: no marker


def test_limitations_end_at_the_next_h2_or_h3_and_only_in_the_limitations_section():
    text = (
        "### Limitations\n\n- one\n- two\n\n## Sources\n\n- not a limitation\n"
        "### Limitations\n- again\n"
    )
    assert cpos_cp5_audit.limitations(text) == ["one", "two"]
    text = "### limitations\n- one\n### Other\n- not one\n- nor this\n"
    assert cpos_cp5_audit.limitations(text) == ["one"]  # heading match ignores case
    assert cpos_cp5_audit.limitations("### Bottom line\n- x\n") == []


def test_limitations_join_a_wrapped_item_and_tolerate_text_before_the_first_item():
    text = "### Limitations\n\nIntro line.\n1. first\n   wrapped here\n   \n* second\n"
    got = cpos_cp5_audit.limitations(text)
    assert got == ["first wrapped here", "second"]  # no trailing blank, one space between lines


def test_flat_quotes_match_across_case_markup_and_edge_quotes():
    audited = _handoff("- The `Margin` view rests on **GROUP** figures only.")
    for quote in (
        "“rests on group figures only”",
        "'rests on group figures only'",
        "  THE MARGIN VIEW  ",
        "rests on   group\nfigures",
    ):
        issues = cpos_cp5_audit.audit_issues(audited, _table(f"| 1 | Major | A. | {quote} |"))
        assert len(issues) == 1, quote


def test_audit_issues_without_a_table_names_the_table():
    (issue,) = cpos_cp5_audit.audit_issues("", "### Audit findings\n\nNone.\n")
    assert issue == (
        "Write `### Audit findings` as the table `| # | Severity | Finding | Quoted text |`."
    )


def test_audit_issues_name_each_bad_row_and_go_on_to_the_next():
    long = "| 1 | Minor | " + "w" * 80 + " |"
    rows = (f"   {long}", "| 2 | Fatal | B. | q |", f"| 3 | Major | C. | {LIMIT[:30]} |")
    issues = cpos_cp5_audit.audit_issues(_handoff(f"- {LIMIT}"), _table(*rows))
    assert issues[0] == f"Audit finding row `{long[:60]}` needs four cells."  # trimmed, 60 chars
    assert issues[1] == "Finding 2: severity `Fatal` is not Critical, Major or Minor."
    assert len(issues) == 3 and issues[2].startswith("Finding 3 is graded Major but quotes")


def test_audit_issues_read_cells_with_padding_and_any_case():
    audited = _handoff(f"- {LIMIT}")
    padded = f"|  1  |   MAJOR   |  A.  |   {LIMIT[:30]}   |"
    assert len(cpos_cp5_audit.audit_issues(audited, _table(padded))) == 1
    assert cpos_cp5_audit.audit_issues(audited, _table(f"| 1 |  minor | A. | {LIMIT[:30]} |")) == ()


def test_a_fault_with_no_quote_is_refused_and_a_long_limitation_is_cut_at_120():
    (issue,) = cpos_cp5_audit.audit_issues("", _table("| 4 | Critical | A. |  |"))
    assert issue == "Finding 4 is graded Critical and must quote the text it faults."
    long = "L" * 119 + "AB" + "tail words"
    (issue,) = cpos_cp5_audit.audit_issues(
        _handoff(f"- {long}"), _table("| 5 | Major | A. | LLL |")
    )
    assert issue == (
        f"Finding 5 is graded Major but quotes a limitation the audited module declared "
        f"({'L' * 119}A): a declared limitation is never a fault; grade it Minor or drop it."
    )


def test_judged_refuses_a_response_that_is_not_utf8_and_a_task_not_sent_one_handoff():
    one = {"CP-0": _handoff(f"- {LIMIT}").encode()}
    assert cpos_cp5_audit.judged(_task("CP-5Q0", handoffs=one), b"\xff") == (
        "The response must be UTF-8 Markdown.",
    )
    good = _table("| 1 | Minor | A. | q |").encode()
    assert cpos_cp5_audit.judged(_task("CP-5Q0", handoffs=one), good) == ()
    for handoffs in ({}, {**one, "CP-1": b"x"}):
        with pytest.raises(ValueError, match="cpos_audit: CP-5Q0 must be sent exactly one handoff"):
            cpos_cp5_audit.judged(_task("CP-5Q0", handoffs=handoffs), good)


# ---------------------------------------------------------------- cpos_cp5_plan


@pytest.fixture
def run(tmp_path) -> Run:
    context, drop = workspace(tmp_path)
    data = json.loads(context.read_text())
    data["run"]["pathway"] = "custom"
    context.write_text(json.dumps(data))
    prepared = cpos_launch.prepare(
        context,
        drop,
        tmp_path / "prepared",
        config=CONFIG,
        cap=None,
        prior="none",
        modules=["CP-1A", "CP-5"],
    )
    return prepared.plan.run


def test_the_scope_note_is_the_first_line_of_the_upstream_note():
    assert cpos_cp5_plan.SCOPE_NOTE == UPSTREAM_SCOPE_NOTE.splitlines()[0]
    assert cpos_cp5_plan.SCOPE_NOTE.startswith("Register scope of the handoffs you audit")
    assert set(cpos_cp5_plan.__all__) == {"audited_estimate", "planned", "with_audits"}
    assert all(hasattr(cpos_cp5_plan, n) for n in cpos_cp5_plan.__all__)


def _texts(head: str) -> dict[str, bytes]:
    return {
        "CP-0": b"zero",
        "CP-1": b"one",
        "CP-5": f"{head}{METHOD_MARK}METHOD TEXT".encode(),
    }


@pytest.mark.parametrize("scoped", [True, False])
def test_with_audits_layout(run, scoped):
    tail = "\nrest of the head\n"
    head = f"CP-5 head\n{cpos_cp5_plan.SCOPE_NOTE}{tail}" if scoped else "CP-5 head\n"
    note = f"{cpos_cp5_plan.SCOPE_NOTE}{tail}" if scoped else ""
    got = cpos_cp5_plan.with_audits(run, _texts(head), ("CP-0", "CP-1", "CP-5"))
    assert list(got) == ["CP-0", "CP-1", "CP-5", "CP-5Q0", "CP-5Q1"]
    assert got["CP-0"] == b"zero"
    assert got["CP-5"] == f"{head}{CP5_HYBRID_BLOCK}{METHOD_MARK}METHOD TEXT".encode()
    for module in ("CP-0", "CP-1"):
        assert (
            got[registry.audit_id(module)]
            == (
                f"# {registry.audit_id(module)}: audit of {module} for {run.issuer_name} "
                f"({run.issuer_id}), as of {run.as_of}\n\n{CP5_AUDIT_TEXT}{LIVE_READING}"
                f"{TRANSPORT_RULES}{note}{METHOD_MARK}METHOD TEXT"
            ).encode()
        )
    assert CP5_HYBRID_BLOCK not in got["CP-5Q0"].decode()


def test_with_audits_refuses_a_cp5_without_a_method(run):
    with pytest.raises(ValueError, match="cp5_hybrid: CP-5's instructions have no method"):
        cpos_cp5_plan.with_audits(run, {"CP-5": b"no mark"}, ("CP-0", "CP-5"))


@pytest.mark.parametrize(("held", "pathway", "on"), [(True, "x", True), (False, "x", False)])
def test_planned_follows_the_manifest_over_the_table(monkeypatch, held, pathway, on):
    monkeypatch.setattr(registry, "CP5_HYBRID_PATHWAYS", frozenset({"x"}))
    plan = cpos.HandoffPlan.model_construct(cp5_hybrid=held)
    assert cpos_cp5_plan.planned("other", plan, ("CP-0", "CP-5")) is on
    assert cpos_cp5_plan.planned("x", None, ("CP-0", "CP-5")) is True
    assert cpos_cp5_plan.planned("other", None, ("CP-0", "CP-5")) is False
    assert cpos_cp5_plan.planned("x", None, ("CP-0",)) is False  # nothing to audit without CP-5


class _Refused(Exception):
    pass


def _caps(monkeypatch, cap: Decimal) -> None:
    monkeypatch.setattr(cpos_cp5_plan, "PATHWAY_CAP_USD", {"custom": Decimal(50), "lite": cap})


def _preset(run: Run) -> Run:
    return run.model_copy(update={"pathway": "lite"})


def test_a_custom_estimate_gains_one_priced_row_per_audit(run, monkeypatch):
    _caps(monkeypatch, Decimal(50))
    ordered = ("CP-0", "CP-1", "CP-5")
    done = cpos_custom.Completion(ordered, {}, frozenset(), {}, {})
    base = cpos_custom.estimate(done, compared=False, high={"CP-1"}, hold=Decimal("1.20"))
    got = cpos_cp5_plan.audited_estimate(base, ordered, run, ({"CP-1"}, Decimal("1.20")), _Refused)
    assert got is not None and got.rows[: len(base.rows)] == base.rows
    zero, one = got.rows[len(base.rows) :]
    assert zero == cpos_custom.EstimateRow(
        "CP-5Q0", "CP-5 audit of CP-0", Decimal("2.26"), True, False, "CP-5 audit of CP-0.", False
    )
    assert one == cpos_custom.EstimateRow(
        "CP-5Q1", "CP-5 audit of CP-1", Decimal("2.80"), True, True, "CP-5 audit of CP-1.", False
    )
    total = base.total + Decimal("2.26") + Decimal("2.80")
    assert got.total == total and got.hold == base.hold
    assert got.cap == min(50, math.ceil(total + base.hold))  # whole dollars, rounded up


def test_a_preset_is_priced_like_a_custom_selection_then_only_checked(run, monkeypatch):
    ordered = ("CP-0", "CP-1", "CP-5", "CP-8")
    done = cpos_custom.Completion(("CP-0", "CP-1", "CP-5"), {}, frozenset(), {}, {})
    base = cpos_custom.estimate(done, compared=True, high={"CP-0"}, hold=Decimal("0.50"))
    audits = Decimal("2.80") + Decimal("2.26")  # CP-0 at high, CP-1 at medium; CP-8 is not audited
    exact = base.total + audits + base.hold
    preset = _preset(run)
    sent = ({"CP-0"}, Decimal("0.50"))
    _caps(monkeypatch, exact)  # a sum equal to the cap fits
    assert cpos_cp5_plan.audited_estimate(None, ordered, preset, sent, _Refused) is None
    _caps(monkeypatch, exact - Decimal("0.01"))
    with pytest.raises(_Refused) as refused:
        cpos_cp5_plan.audited_estimate(None, ordered, preset, sent, _Refused)
    assert str(refused.value) == (
        f"CP-5 hybrid: the modules and 2 audits are estimated at USD {base.total + audits} and "
        f"one call holds USD {base.hold}, USD {exact} in all, over the "
        f"USD {exact - Decimal('0.01')} cap of lite"
    )


def test_a_module_with_no_estimate_row_is_refused_not_defaulted(run, monkeypatch):
    _caps(monkeypatch, Decimal(50))
    with pytest.raises(_Refused, match="CP-5 hybrid: CP-L10 has no cost estimate"):
        cpos_cp5_plan.audited_estimate(None, ("CP-L10", "CP-5"), _preset(run), (set(), 1), _Refused)


def test_the_audit_figure_is_rounded_half_up_to_the_cent(run, monkeypatch):
    _caps(monkeypatch, Decimal(50))
    odd = ModuleEstimate(Decimal("2.255"), Decimal("2.805"), measured=True)
    monkeypatch.setattr(cpos_cp5_plan, "MODULE_ESTIMATE_USD", {**MODULE_ESTIMATE_USD, "CP-5": odd})
    ordered = ("CP-0", "CP-5")
    done = cpos_custom.Completion(ordered, {}, frozenset(), {}, {})
    base = cpos_custom.estimate(done, compared=False, high={"CP-0"}, hold=Decimal(1))
    got = cpos_cp5_plan.audited_estimate(base, ordered, run, ({"CP-0"}, Decimal(1)), _Refused)
    assert got is not None and got.rows[-1].figure == Decimal("2.81")
    got = cpos_cp5_plan.audited_estimate(base, ordered, run, (set(), Decimal(1)), _Refused)
    assert got is not None and got.rows[-1].figure == Decimal("2.26")


def test_the_marker_is_the_one_the_audit_instructions_carry():
    assert cpos_cp5_audit.MARKER == "CP-5 per-module audit contract v1"
    assert CP5_AUDIT_TEXT.startswith(cpos_cp5_audit.MARKER)


def test_judge_refuses_a_review_of_another_response(tmp_path):
    review = _review(tmp_path, b"another response", ["old"])
    with pytest.raises(ValueError, match="cpos_response_changed: CP-0"):
        cpos._judge(_task("CP-0"), _body(), lambda t, r: (), review)
