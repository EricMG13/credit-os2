"""S8a answer key, part 1: module status from the handoff (AK-34), every CP-6 posture value
(AK-35) and the withheld call band with its reason (AK-36, AK-41).

Governing text: `docs/rulings/2026-12-12-qa-root-cause.md` (D-A8 a, b, c; D-C1) and the spec's
"Delivery (S8)". The expected values are typed here by hand from the CP-6 method's Step 8 lists
(`REF_CP-6A_STEPS.md`, `REF_CP-6_STEPS.md`); they are not read from the code under test. Every
fixture is hand-written synthetic text.

Two handoff shapes are built from the launcher test's synthetic CP-6 answer:

- real: the shape a CP-6 handoff is asked for and checked in (`### Portfolio posture`, a `Lead:`
  line, the formulation paragraph, a Basis line), and `### Action Bias Determination` likewise;
- bare: the posture paragraph alone under the heading the delivery reads (`### Final Sizing
  Posture`), with no `Lead:` line.

Coordinator interface rulings under test (reversible): S8-R1 (only `Blocked` changes the status),
S8-R2 (the committee vocabulary takes the fourteen values), S8-R3 (`CallWithheld` gains
`no_posture` and `unknown_posture`; `ReportView.call_withheld_reason`), S8-R3b (two posture lines
or no citation still raise).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest
from test_cpos_launch import answer, good_task

from deploy_vii import cp6_committee
from deploy_vii.contracts import Fact, Module, ModuleView
from deploy_vii.report_view import ReportView, call_state, pathways
from deploy_vii.report_view import _call as call_band
from deploy_workflow.handoff_delivery import DeliveryRequest, HandoffInput
from deploy_workflow.markdown_delivery import markdown_files

# The method's Step 8 lists, typed by hand (REF_CP-6A_08 and REF_CP-6_08).
SIZING = (
    "Include",
    "Avoid",
    "Resize-Reduce",
    "Resize-Increase",
    "Maintain-Hold",
    "Requires More Work",
)
BIAS = (
    "Avoid",
    "Watchlist",
    "Starter Position",
    "Core Hold",
    "Add / Increase",
    "Reduce / Trim",
    "Exit",
    "Requires More Work",
)
FOURTEEN = [("sizing", v) for v in SIZING] + [("bias", v) for v in BIAS]
FOURTEEN_IDS = [f"{kind}-{value}" for kind, value in FOURTEEN]

PORTFOLIO = "portfolio_decision"
OTHER = "credit_snapshot"
BLOCKED_FRONT = "---\nmodule_id: CP-6\nmodule_status: Blocked\n---\n"
BASIS = "Basis: annual.txt, page 2"
LEAD = "Lead: The sizing posture requires more work\n"
SIZING_LINE = "Final Sizing Posture: Requires More Work."
SIZING_PARAGRAPH = re.compile(r"Final Sizing Posture: Requires More Work\..*?established\.\n")
SECTION = re.compile(r"### Portfolio posture\n\n.*?\n\n(?=### )", re.DOTALL)


def _delivery(
    tmp_path: Path,
    pathway: str,
    edit: Callable[[str], str] = lambda raw: raw,
    front: str = "",
) -> dict[str, bytes]:
    """A literal delivery of one synthetic CP-6 handoff, end to end through `markdown_files`."""
    prepared, _, context = good_task(tmp_path, "CP-6", pathway)
    raw = front + edit(answer(context, list(prepared.plan.layout.routes)))
    routes = tuple(r for r in prepared.layout.routes if r.module_id == "CP-6")
    layout = prepared.layout.model_copy(
        update={"blocks": tuple(dict.fromkeys(r.block_id for r in routes)), "routes": routes}
        | {"front": ()}
    )
    (tmp_path / "cp-6.md").write_text(raw)
    handoff = HandoffInput(path="cp-6.md", sha256=hashlib.sha256(raw.encode()).hexdigest())
    request = DeliveryRequest(run=prepared.plan.run, handoffs={"CP-6": handoff}, layout=layout)
    return markdown_files(request, tmp_path)


def _report(files: dict[str, bytes]) -> ReportView:
    return ReportView.model_validate_json(files["report-view.json"])


def _statuses(files: dict[str, bytes]) -> dict[str, str]:
    return {m["module_id"]: m["status"] for m in json.loads(files["view.json"])["modules"]}


def _writes(pathway: str, kind: str, value: str, *, shape: str) -> Callable[[str], str]:
    """An edit that writes the posture or bias `value` in the given handoff shape."""
    if kind == "sizing":
        formulation = f"Final Sizing Posture: {value}."
        heading = "### Portfolio posture" if shape == "real" else "### Final Sizing Posture"

        def sizing(raw: str) -> str:
            raw = raw.replace(SIZING_LINE, formulation)
            raw = raw.replace("### Portfolio posture", heading)
            return raw if shape == "real" else raw.replace(LEAD, "")

        return sizing
    section = (
        "### Action Bias Determination\n\n"
        + (LEAD.replace("sizing posture", "action bias") if shape == "real" else "")
        + f"Final Action Bias: {value}. The decision is driven by the absence of mandate data, "
        "because no limit is supplied, which implies the size is not established.\n"
        + f"{BASIS}\n\n"
    )
    return lambda raw: raw.replace("### Portfolio posture", section + "### Portfolio posture")


def _bare_sizing(raw: str) -> str:
    return _writes(PORTFOLIO, "sizing", "Requires More Work", shape="bare")(raw)


# ---------------------------------------------------------------- AK-34


@pytest.mark.parametrize("pathway", [PORTFOLIO, OTHER])
@pytest.mark.parametrize("written", ["Blocked", "blocked", '"Blocked"', "Blocked - gate failed"])
def test_ak34_blocked_module_status(tmp_path: Path, pathway: str, written: str) -> None:
    """Cause: `_literal_view` gives every handoff status `candidate`; the front matter is unread."""
    front = f"---\nmodule_id: CP-6\nmodule_status: {written}\n---\n"
    files = _delivery(tmp_path, pathway, lambda raw: SECTION.sub("", raw), front)
    assert _statuses(files) == {"CP-6": "blocked"}


def test_ak34_blocked_cp6_withholds_the_call_as_blocked_with_a_reason(tmp_path: Path) -> None:
    """Acceptance example 6: the band is withheld as blocked, never "Assessment pending"."""
    files = _delivery(tmp_path, PORTFOLIO, lambda raw: SECTION.sub("", raw), BLOCKED_FRONT)
    report = _report(files)
    assert report.call_withheld == "blocked"
    assert report.call_withheld_reason
    assert report.call_withheld_reason.endswith(".")
    assert not any("pending" in item.value_text.lower() for item in report.call)


@pytest.mark.parametrize("status", ["Complete", "Restricted", "Accepted"])
def test_ak34_any_other_status_keeps_todays_status(tmp_path: Path, status: str) -> None:
    """S8-R1 guard: only `Blocked` changes the status. Passes on the base."""
    front = f"---\nmodule_id: CP-6\nmodule_status: {status}\n---\n"
    assert _statuses(_delivery(tmp_path, PORTFOLIO, front=front)) == {"CP-6": "candidate"}


# ---------------------------------------------------------------- AK-35


def test_ak35_requires_more_work_with_a_citation_in_the_real_handoff_shape(tmp_path: Path) -> None:
    """The reproducer: the handoff the launcher asks for shows the posture, not "pending".
    Cause: `_portfolio_call` looks for the heading `Final Sizing Posture` and a fact that starts
    with the prefix; the real handoff has `### Portfolio posture` and a `Lead:` line first."""
    files = _delivery(tmp_path, PORTFOLIO)
    assert SIZING_LINE in files["CP-6.md"].decode()
    report = _report(files)
    assert [(i.kind, i.label, i.value_text) for i in report.call] == [
        ("fact", "Portfolio posture", "Requires More Work")
    ]
    assert report.call[0].ref_id is not None
    assert report.call_withheld is None


@pytest.mark.parametrize(("kind", "value"), FOURTEEN, ids=FOURTEEN_IDS)
def test_ak35_each_method_value_shows_as_written_in_the_real_shape(
    tmp_path: Path, kind: str, value: str
) -> None:
    pathway = PORTFOLIO if kind == "sizing" else OTHER
    files = _delivery(tmp_path, pathway, _writes(pathway, kind, value, shape="real"))
    report = _report(files)
    assert report.call_withheld is None
    label = "Portfolio posture" if kind == "sizing" else "Action bias"
    assert [(i.kind, i.label, i.value_text) for i in report.call] == [("fact", label, value)]
    assert report.call[0].ref_id is not None


@pytest.mark.parametrize(("kind", "value"), FOURTEEN, ids=FOURTEEN_IDS)
def test_ak35_each_method_value_shows_as_written_in_the_bare_shape(
    tmp_path: Path, kind: str, value: str
) -> None:
    """The posture paragraph alone under the heading the delivery reads. The six sizing values
    and the action-bias values may already pass on the base (the regex lists them); the test is
    a guard that the fix keeps this shape working."""
    pathway = PORTFOLIO if kind == "sizing" else OTHER
    files = _delivery(tmp_path, pathway, _writes(pathway, kind, value, shape="bare"))
    report = _report(files)
    assert report.call_withheld is None
    label = "Portfolio posture" if kind == "sizing" else "Action bias"
    assert [(i.kind, i.label, i.value_text) for i in report.call] == [("fact", label, value)]


# S8-R2: the committee's call vocabulary (`cp6_committee.ActionBias`, four values, line 153).

CONFIDENCE = "Medium"


def _settled_facts(bias: str) -> tuple[Fact, Fact]:
    def fact(fact_id: str, field: str, text: str) -> Fact:
        return Fact(
            fact_id=fact_id,
            label=field,
            table_id="T6-FINAL",
            row_id="final_bias",
            field=field,
            text=text,
        )

    return (
        fact(cp6_committee.ACTION_BIAS_FACT, "action_bias", bias),
        fact(cp6_committee.CONFIDENCE_FACT, "confidence", CONFIDENCE),
    )


@pytest.mark.parametrize(("kind", "value"), FOURTEEN, ids=FOURTEEN_IDS)
def test_ak35_committee_vocabulary_takes_each_method_value(kind: str, value: str) -> None:
    head = Module(
        run_id="run-1",
        issuer_id="issuer-1",
        as_of=date(2025, 3, 31),
        module_id="CP-6",
        status="accepted",
        facts=_settled_facts(value),
    )
    assert cp6_committee.settled_call(head).action_bias == value


@pytest.mark.parametrize(("kind", "value"), FOURTEEN, ids=FOURTEEN_IDS)
def test_ak35_call_band_of_a_settled_head_takes_each_method_value(kind: str, value: str) -> None:
    view = ModuleView(
        module_id="CP-6",
        title="Committee",
        aliases=(),
        status="accepted",
        artifact_sha256="0" * 64,
        facts=_settled_facts(value),
    )
    pathway = next(p for p in pathways() if p.id == PORTFOLIO)
    items, withheld = call_band({"CP-6": view}, pathway)
    assert withheld is None
    assert (items[0].label, items[0].value_text) == ("Action bias", value)


@pytest.mark.parametrize(
    "value", ["Overweight", "Neutral", "Underweight", "Insufficient Information"]
)
def test_ak35_the_committees_four_existing_values_stay_valid(value: str) -> None:
    """Guard: passes on the base and must keep passing."""
    head = Module(
        run_id="run-1",
        issuer_id="issuer-1",
        as_of=date(2025, 3, 31),
        module_id="CP-6",
        status="accepted",
        facts=_settled_facts(value),
    )
    assert cp6_committee.settled_call(head).action_bias == value


# ---------------------------------------------------------------- AK-36


@pytest.mark.parametrize(
    ("pathway", "line"), [(PORTFOLIO, "Final Sizing Posture:"), (OTHER, "Final Action Bias:")]
)
def test_ak36_no_posture_line_withholds_the_band_with_a_reason(
    tmp_path: Path, pathway: str, line: str
) -> None:
    """Cause: `_portfolio_call` returns None and the band stays "Assessment pending" with a null
    reason."""
    files = _delivery(tmp_path, pathway, lambda raw: SECTION.sub("", raw))
    assert "Final Sizing Posture:" not in files["CP-6.md"].decode()
    report = _report(files)
    assert report.call_withheld == "no_posture"
    reason = report.call_withheld_reason
    assert reason
    assert reason.endswith(".")
    assert line in reason
    assert not any("pending" in item.value_text.lower() for item in report.call)
    assert all(item.kind == "na" for item in report.call)


def test_ak36_call_state_carries_the_reason_words(tmp_path: Path) -> None:
    report = _report(_delivery(tmp_path, PORTFOLIO, lambda raw: SECTION.sub("", raw)))
    state, words = call_state(report)
    assert state not in {"populated", "no-judgement"}
    assert words is not None
    assert report.call_withheld_reason in words


def test_ak36_a_populated_band_has_no_reason(tmp_path: Path) -> None:
    report = _report(_delivery(tmp_path, PORTFOLIO, _bare_sizing))
    assert report.call_withheld is None
    assert report.call_withheld_reason is None


# ---------------------------------------------------------------- AK-41


@pytest.mark.parametrize("shape", ["bare", "real"])
def test_ak41_an_unknown_posture_withholds_the_call_and_names_it(
    tmp_path: Path, shape: str
) -> None:
    """Cause: `_portfolio_call` raises `markdown_posture` for a value outside the method's lists
    (bare shape); in the real shape it sees no posture at all and the band reads "pending"."""
    files = _delivery(tmp_path, PORTFOLIO, _writes(PORTFOLIO, "sizing", "Strong Buy", shape=shape))
    report = _report(files)
    assert report.call_withheld == "unknown_posture"
    reason = report.call_withheld_reason
    assert reason
    assert "Strong Buy" in reason
    assert not any("pending" in item.value_text.lower() for item in report.call)
    assert "pending" not in reason.lower()


def test_ak41_an_unknown_action_bias_withholds_the_call_and_names_it(tmp_path: Path) -> None:
    files = _delivery(tmp_path, OTHER, _writes(OTHER, "bias", "Strong Buy", shape="bare"))
    report = _report(files)
    assert report.call_withheld == "unknown_posture"
    assert report.call_withheld_reason
    assert "Strong Buy" in report.call_withheld_reason


def test_ak41_s8_r3b_two_posture_lines_still_fail_closed(tmp_path: Path) -> None:
    """Guard (S8-R3b): passes on the base; the fix must not soften it. The "no citation" branch
    is not reachable from a handoff: a prose fact always cites its own line."""
    with pytest.raises(ValueError, match="markdown_posture"):
        _delivery(
            tmp_path,
            PORTFOLIO,
            lambda raw: _bare_sizing(raw).replace(
                SIZING_LINE, f"{SIZING_LINE} Again.\n\n{SIZING_LINE}", 1
            ),
        )
