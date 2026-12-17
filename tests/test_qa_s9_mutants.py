"""S9a step 2: tests that kill the mutants of the changed CP-5 hybrid lines (D653). Offline,
synthetic. Each test names the line it pins; a mutant it cannot reach is argued in the report.
The answer key `test_qa_s9_hybrid.py` is not touched."""

from __future__ import annotations

import json
import math
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest
from test_cpos_parallel import CONFIG, workspace
from test_qa_s9_hybrid import ORDER, Hybrid

from deploy_vii import registry
from deploy_vii.contracts import MODULE_ESTIMATE_USD, ModuleEstimate, Run
from deploy_workflow import handoff_contract
from deploy_workflow.credit_os.evidence import run_hashes
from deploy_workflow.handoff_contract import HEADINGS, HandoffTask
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.model import handoff as live_handoff
from deploy_workflow.owners import (
    cpos,
    cpos_cp5_audit,
    cpos_cp5_plan,
    cpos_custom,
    cpos_launch,
    cpos_launch_prompts,
)
from deploy_workflow.owners.cpos_launch_host import LIVE_READING
from deploy_workflow.owners.cpos_launch_prompts import (
    CP5_AUDIT_TEXT,
    CP5_HYBRID_BLOCK,
    TRANSPORT_RULES,
    UPSTREAM_SCOPE_NOTE,
)

HEAD = "| # | Severity | Finding | Quoted text |\n| --- | --- | --- | --- |"
LAYER_HEAD = "| # | Module | Severity | Finding | Quoted text |\n| --- | --- | --- | --- | --- |"
LAYER_MARK = b"CP-5 layer audit contract v1"
LIMIT = "The margin view rests on group figures only, which changes the margin conclusion."
TABLE_ISSUE = (
    "Write `### Audit findings` as a table: the header `| # | Severity | Finding | Quoted text |`, "
    "then the divider line `| --- | --- | --- | --- |`, both with their outer pipes."
)


def _table(*rows: str) -> str:
    return "\n".join(["### Audit findings", "", HEAD, *rows, ""])


def _handoff(limitations: str, stated: str = "Stable.") -> str:
    return f"### Bottom line\n\n{stated}\n\n### Limitations\n\n{limitations}\n"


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


def test_audit_id_predicate_requires_a_string_with_the_audit_prefix():
    assert registry.is_audit_id("CP-5Q2A")
    assert not registry.is_audit_id(None)
    assert not registry.is_audit_id("CP-5")
    assert not registry.is_audit_id("source-CP-5Q2A")


def test_layer_registry_accounts_for_each_selected_cp5_producer_once():
    expected = (  # D-02
        (
            "CP-5QL1",
            {"CP-0", "CP-1", "CP-1A", "CP-1B", "CP-1C", "CP-1D", "CP-DR", "CP-NEWS", "CP-L10"},
        ),
        ("CP-5QL2", {"CP-2", "CP-2A", "CP-2D", "CP-2E", "CP-2G", "CP-2H"}),
        ("CP-5QL3", {"CP-3", "CP-3C", "CP-3D"}),
        ("CP-5QL4", {"CP-4", "CP-4C"}),
    )
    assert registry.CP5_AUDIT_LAYERS == expected
    assert registry.LAYER_AUDIT_IDS == frozenset(audit for audit, _ in expected)
    registered = [module for _, layer in registry.CP5_AUDIT_LAYERS for module in layer]
    catalog = tuple(module.module_id for module in registry.modules())
    assert sorted(registered) == sorted(registry.audited(catalog))
    assert registry.layer_audits(("CP-0",)) == ()
    with pytest.raises(ValueError, match="CP-UNKNOWN"):
        registry.layer_audits(("CP-UNKNOWN", "CP-5"))


def test_layer_audits_follow_the_last_selected_producer_and_skip_empty_layers():
    planned = ("CP-0", "CP-2G", "CP-L10", "CP-NEWS", "CP-2D", "CP-4C", "CP-5", "CP-6", "CP-8")
    assert registry.layer_audits(planned) == (
        ("CP-5QL1", ("CP-0", "CP-L10", "CP-NEWS")),
        ("CP-5QL2", ("CP-2G", "CP-2D")),
        ("CP-5QL4", ("CP-4C",)),
    )
    assert registry.hybrid_order(planned, mode="layer") == (
        "CP-0",
        "CP-2G",
        "CP-L10",
        "CP-NEWS",
        "CP-5QL1",
        "CP-2D",
        "CP-5QL2",
        "CP-4C",
        "CP-5QL4",
        "CP-5",
        "CP-6",
        "CP-8",
    )
    assert registry.hybrid_order(planned) == registry.hybrid_order(planned, mode="per_module")


def test_layer_dependencies_only_put_audits_on_the_cp5_fan_in():
    producers = {
        "CP-0": set(),
        "CP-1": {"CP-0"},
        "CP-2": {"CP-1"},
        "CP-4": {"CP-2"},
        "CP-5": {"CP-0", "CP-1", "CP-2", "CP-4"},
        "CP-6": {"CP-5"},
    }
    assert registry.hybrid_dependencies(producers, mode="layer") == {
        **producers,
        "CP-5QL1": {"CP-0", "CP-1"},
        "CP-5QL2": {"CP-2"},
        "CP-5QL4": {"CP-4"},
        "CP-5": {"CP-0", "CP-1", "CP-2", "CP-4", "CP-5QL1", "CP-5QL2", "CP-5QL4"},
    }
    assert registry.hybrid_dependencies(producers) == registry.hybrid_dependencies(
        producers, mode="per_module"
    )


@pytest.mark.parametrize(
    ("module", "marker", "layer", "audit"),
    [
        ("CP-5QL1", LAYER_MARK, True, True),
        ("CP-5QL1", CP5_AUDIT_TEXT.encode(), False, False),
        ("CP-5QL10", LAYER_MARK, False, False),
        ("CP-5QL10", CP5_AUDIT_TEXT.encode(), False, True),
        ("CP-1", LAYER_MARK, False, False),
    ],
)
def test_audit_markers_are_versioned_by_exact_task_id(module, marker, layer, audit):
    assert registry.audit_id("CP-L10") == "CP-5QL10"
    assert registry.is_audit_id("CP-5QL10")
    assert not registry.is_layer_audit_id("CP-5QL10")
    assert handoff_contract.is_layer_audit_task(module, marker) is layer
    assert handoff_contract.is_audit_task(module, marker) is audit
    system = live_handoff._module_system(
        marker, searching=False, looking=False, compact=False, module_id=module
    )
    assert ("Answer with `### Audit findings` only" in system) is audit


def test_live_efforts_accept_layer_and_legacy_audit_ids():
    executor = live_handoff.HandoffExecutor.__new__(live_handoff.HandoffExecutor)
    executor.config = live_handoff.CONFIGS[CONFIG]
    efforts = {"CP-5QL1": "high", "CP-5QL10": "medium"}
    assert executor._validate_efforts(efforts) == efforts


def test_layer_prompts_use_the_layer_contract_and_preserve_the_limitation_rule():
    audit = cpos_launch_prompts.CP5_LAYER_AUDIT_TEXT
    cp5 = cpos_launch_prompts.CP5_LAYER_HYBRID_BLOCK
    assert audit.startswith(LAYER_MARK.decode() + ".\n\n")
    assert all(line in audit for line in LAYER_HEAD.splitlines())
    assert audit.endswith(cpos_launch_prompts.DECLARED_LIMITATION_RULE)
    assert all(term in cp5 for term in ("CP-5QL1", "CP-5QL4", "## Sources", "across layers"))
    assert cp5.endswith(cpos_launch_prompts.DECLARED_LIMITATION_RULE)


def test_audit_prefix_in_a_source_name_does_not_hide_its_hash(tmp_path):
    workflow = {
        "sources": {"CP-5Q-source.txt": {"sha256": "a" * 64}},
        "instructions": {"CP-5Q0": {"path": "audit.md", "sha256": "b" * 64}},
    }
    assert run_hashes(tmp_path, workflow, []) == [{"name": "CP-5Q-source.txt", "sha256": "a" * 64}]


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
    seen: list[tuple[str, ...] | None] = []

    def check(task: HandoffTask, raw: bytes) -> tuple[str, ...]:
        seen.append(task.prior_issues)
        return ("still",) if task.prior_issues else ("rejudged",)

    got = cpos._judge(_task("CP-0"), response, check, _review(tmp_path, response, ["old"]))
    assert got == ("still",)
    assert seen == [("old",)]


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


def test_limitations_keep_prose_and_wrapped_items_without_absorbing_basis_lines():
    text = _handoff(
        "Intro line.\n1. first\n   wrapped here\n   \nSecond paragraph.\n"
        "bAsIs: document\nThird paragraph.\n* last"
    )
    assert cpos_cp5_audit.limitations(text) == [
        "Intro line.",
        "first wrapped here",
        "Second paragraph.",
        "Third paragraph.",
        "last",
    ]


@pytest.mark.parametrize(
    "entry",
    [
        "- None.",
        "No limitations.",
        "No material limitations.",
        "None identified.",
        "Not applicable.",
        "N/A.",
    ],
)
def test_limitations_exclude_only_standalone_no_limitation_entries(entry):
    audited = _handoff(f"{entry}\n\nNone of the forecasts disclose leverage.")
    assert cpos_cp5_audit.limitations(audited) == ["None of the forecasts disclose leverage."]


def test_flat_quotes_match_across_case_markup_and_edge_quotes():
    audited = _handoff("- The `Margin` view rests on **GROUP** figures only.")
    for quote in (
        "“rests on group figures only”",
        "'rests on group figures only'",
        "  THE MARGIN VIEW  ",
        "rests on   group\tfigures",
    ):
        issues = cpos_cp5_audit.audit_issues(audited, _table(f"| 1 | Major | A. | {quote} |"))
        assert len(issues) == 1, quote
        assert "quotes a limitation the audited module declared" in issues[0], quote


@pytest.mark.parametrize(
    "quote",
    [
        "- Group figures only",
        "1. Group figures only",
        "“Group figures only!”.",
        "“Group figures only…”",
        "“… 1. Group figures only”.",
        "... 1. Group figures only",
        "**Group figures only.**",
    ],
)
def test_fault_quote_normalizes_list_markers_and_sentence_endings(quote):
    (issue,) = cpos_cp5_audit.audit_issues(
        _handoff("Group figures only"), _table(f"| 1 | Critical | A. | {quote} |")
    )
    assert "quotes a limitation the audited module declared (Group figures only)" in issue


@pytest.mark.parametrize(
    ("limitation", "quote"),
    [
        ("Only Non-GAAP figures are disclosed.", "GAAP figures are disclosed"),
        (
            "GAAP figures need a reconciliation.",
            "The report says Non-GAAP figures need a reconciliation here.",
        ),
        ("The $10m provision is unaudited.", "The €10m provision is unaudited."),
        ("The +10% growth figure is unaudited.", "The -10% growth figure is unaudited."),
        ("The 4.5x leverage ratio is unaudited.", "The 4.5 leverage ratio is unaudited."),
        ("The 4.5x leverage ratio is unaudited.", "5x leverage ratio is unaudited"),
        ("Debt of 1,250 is unverified.", "250 is unverified"),
        ("Maturities of 2027–2029 are unaudited.", "2029 are unaudited"),
        ("The table ends at FY2025.", "The table ends at FY2025A."),
        ("We exclude pools below 5%.", "We exclude pools below 5 bps."),
        ("We exclude pools below 5 bps.", "We exclude pools below 5%."),
    ],
)
def test_fault_quote_keeps_financial_notation_distinct(limitation, quote):
    issues = cpos_cp5_audit.audit_issues(
        _handoff(limitation, quote), _table(f"| 1 | Critical | A. | {quote} |")
    )
    assert issues == ()


@pytest.mark.parametrize(
    ("limitation", "quote", "refused"),
    [
        ("The schedule excludes overseas assets.", "The schedule excludes overseas ass", True),
        ("The schedule excludes overseas assets.", "The schedule excludes overseas a", True),
        ("The schedule excludes overseas assets.", "The schedule excludes overseas as", True),
        ("The schedule excludes overseas assets.", "as", True),
        ("The table ends at FY2025A.", "The table ends at FY2025", False),
        ("Term Loan ABC2 has no maturity date.", "Term Loan ABC", False),
        ("Term Loan B2 has no maturity date.", "Term Loan B", False),
        ("Term Loan BB has no maturity date.", "Term Loan B", False),
        ("Term Loan B has no maturity date.", "Term Loan B", True),
        ("No covenant test was referred to here.", "No covenant test was referred to", True),
        ("The lender’s debt of 1,250 is unverified.", "The lender's debt of 1,250", True),
    ],
)
def test_fault_quote_checks_where_the_last_word_ends(limitation, quote, refused):
    issues = cpos_cp5_audit.audit_issues(
        _handoff(limitation, "Stable." if refused else quote),
        _table(f"| 1 | Critical | A. | {quote} |"),
    )
    expected = (
        f"Finding 1 is graded Critical but quotes a limitation the audited module declared "
        f"({limitation}): a declared limitation is never a fault; grade it Minor or drop it."
    )
    assert issues == ((expected,) if refused else ())


@pytest.mark.parametrize(
    "limitation",
    [
        "Only group figures disclosed",
        "Only group figures disclosed -",
        "Only consolidated group figures disclosed",
    ],
)
def test_a_longer_passage_outside_the_limitations_can_be_faulted(limitation):
    quote = f"{limitation} here."
    issues = cpos_cp5_audit.audit_issues(
        _handoff(limitation, quote), _table(f"| 1 | Critical | A. | {quote} |")
    )
    assert issues == ()


def test_audit_issues_without_a_table_names_the_table():
    assert cpos_cp5_audit.audit_issues("", "### Audit findings\n\nNone.\n") == (TABLE_ISSUE,)


@pytest.mark.parametrize(
    "head",
    [
        HEAD.splitlines()[0],
        HEAD.replace("| Finding ", ""),
        HEAD.replace("| Finding", "| Extra | Finding"),
        HEAD.replace("| --- | --- | --- | --- |", "| --- | --- | --- |"),
        HEAD.replace("| --- | --- | --- | --- |", "| --- | --- | --- | --- | --- |"),
        HEAD.replace("| --- | --- | --- | --- |", "| 1 | Critical | Fault. | Group figures |"),
    ],
)
def test_audit_rejects_a_malformed_header_or_separator(head):
    assert cpos_cp5_audit.audit_issues("", f"### Audit findings\n\n{head}\n") == (TABLE_ISSUE,)


def test_empty_audit_table_accepts_an_aligned_separator_and_blank_lines():
    header = HEAD.splitlines()[0]
    audit = f"### Audit findings\n\n{header}\n\n| :--- | ---: | :---: | --- |\n\n"
    assert cpos_cp5_audit.audit_issues("", audit) == ()


@pytest.mark.parametrize(
    "row",
    ["prefix | 1 | Minor | A. | q |", "| 1 | Minor | A. | q | suffix", "## Sources", "### Aside"],
)
def test_audit_reports_non_table_lines_after_the_separator(row):
    assert cpos_cp5_audit.audit_issues("", _table(row)) == (
        (
            f"Audit finding row `{row}` needs four cells: write a `|` inside a cell as `\\|`, and "
            "write nothing but rows after the header."
        ),
    )


def test_escaped_pipe_stays_in_the_quoted_cell():
    quote = r"cash \| equivalents"
    row = f"| 1 | Major | A. | {quote} |"
    assert cpos_cp5_audit._cells(row) == ["1", "Major", "A.", "cash | equivalents"]
    audited = _handoff("Reported only cash | equivalents.")
    (issue,) = cpos_cp5_audit.audit_issues(audited, _table(row))
    assert "quotes a limitation the audited module declared" in issue


def test_audit_issues_name_each_bad_row_and_go_on_to_the_next():
    long = "| 1 | Minor | " + "w" * 80 + " |"
    rows = (f"   {long}", "| 2 | Fatal | B. | q |", f"| 3 | Major | C. | {LIMIT[:30]} |")
    issues = cpos_cp5_audit.audit_issues(_handoff(f"- {LIMIT}"), _table(*rows))
    assert issues[0].startswith(f"Audit finding row `{long[:60]}` needs four cells: ")  # 60 chars
    assert issues[1] == "Finding 2: severity `Fatal` is not Critical, Major or Minor."
    assert issues[2].startswith("Finding 3 is graded Major but quotes")
    assert len(issues) == 4 and issues[3].startswith("Findings 2: the Quoted text is not in")


def test_audit_issues_read_cells_with_padding_and_any_case():
    audited = _handoff(f"- {LIMIT}")
    padded = f"|  1  |   MAJOR   |  A.  |   {LIMIT[:30]}   |"
    (issue,) = cpos_cp5_audit.audit_issues(audited, _table(padded))
    assert "quotes a limitation the audited module declared" in issue
    assert cpos_cp5_audit.audit_issues(audited, _table(f"| 1 |  minor | A. | {LIMIT[:30]} |")) == ()


def test_a_fault_with_no_quote_is_refused_and_a_long_limitation_is_cut_at_120():
    (issue,) = cpos_cp5_audit.audit_issues("", _table("| 4 | Critical | A. |  |"))
    assert issue == (
        "Finding 4 is graded Critical and must quote the text it faults: copy the passage from the "
        "handoff into Quoted text."
    )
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


def _layer_table(*rows: str) -> str:
    return "\n".join(("### Audit findings", "", LAYER_HEAD, *rows, ""))


@pytest.mark.parametrize("preamble", ["---\nvalue: true\n---", "## Findings", "Summary."])
def test_layer_table_rejects_content_before_findings(preamble):
    issues = cpos_cp5_audit.layer_audit_issues({"CP-0": "Ready."}, preamble + "\n" + _layer_table())
    assert issues


@pytest.mark.parametrize("severity", ["Critical", "Major", "Minor"])
def test_layer_audit_grades_the_limitations_of_the_named_module(severity):
    handoffs = {"CP-0": _handoff(f"- {LIMIT}"), "CP-1": _handoff("None.", LIMIT)}
    row = f"| 1 | CP-0 | {severity} | Narrow scope. | {LIMIT} |"
    issues = cpos_cp5_audit.layer_audit_issues(handoffs, _layer_table(row))
    if severity == "Minor":
        assert issues == ()
    else:
        assert any("limitation" in issue.lower() for issue in issues)
    other_row = row.replace("CP-0", "CP-1")
    assert cpos_cp5_audit.layer_audit_issues(handoffs, _layer_table(other_row)) == ()


@pytest.mark.parametrize("severity", ["Critical", "Major"])
@pytest.mark.parametrize("quote", ["covenant data. No lease", "Stable ... covenant data. No lease"])
def test_layer_audit_rejects_fault_quotes_crossing_declared_limitations(severity, quote):
    handoffs = {"CP-0": _handoff("- No covenant data.\n- No lease data.")}
    row = f"| 1 | CP-0 | {severity} | Check the scope. | {quote} |"
    (issue,) = cpos_cp5_audit.layer_audit_issues(handoffs, _layer_table(row))
    assert "declared limitation" in issue
    minor = _layer_table(row.replace(severity, "Minor"))
    assert cpos_cp5_audit.layer_audit_issues(handoffs, minor) == ()


@pytest.mark.parametrize(
    "row",
    [
        "| 1 | CP-0 | Minor | Check the leverage. | Leverage was 4.2x. |",
        "| 1 | CP-2 | Minor | Check the leverage. | Ready. |",
        "| 1 |  | Minor | Check the leverage. | Ready. |",
        "| 1 | CP-0 | Severe | Check the leverage. | Ready. |",
        "| 1 | CP-0 | Minor | | Ready. |",
        "| 1 | CP-0 | Minor | Check the leverage. | |",
        "| 1 | CP-0 | Minor | Check the leverage. | Ready. | Extra |",
    ],
)
def test_layer_audit_rejects_invalid_row_cells_and_quotes_from_another_module(row):
    handoffs = {"CP-0": "Ready.", "CP-1": "Leverage was 4.2x."}
    assert cpos_cp5_audit.layer_audit_issues(handoffs, _layer_table(row))


def test_layer_audit_accepts_escaped_pipes_and_exact_passages_with_gaps():
    handoffs = {"CP-0": "Net leverage | 4.2x\nNet debt was $300m at close."}
    row = r"| 1 | CP-0 | Major | Check these figures. | Net leverage \| 4.2x ... $300m |"
    assert cpos_cp5_audit.layer_audit_issues(handoffs, _layer_table(row)) == ()


@pytest.mark.parametrize("severity", ["Major", "Minor"])
def test_layer_audit_requires_forward_gaps_between_quote_fragments(severity):
    handoffs = {"CP-0": "Debt was $10m. Cash was $5m."}
    forward = _layer_table(f"| 1 | CP-0 | {severity} | Check the units. | Debt was ... $5m |")
    assert cpos_cp5_audit.layer_audit_issues(handoffs, forward) == ()
    for quote in ("Cash was ... $10m", "$5m ... Debt was"):
        audit = _layer_table(f"| 1 | CP-0 | {severity} | Check the units. | {quote} |")
        (issue,) = cpos_cp5_audit.layer_audit_issues(handoffs, audit)
        assert "source order" in issue


def test_live_draft_validation_uses_the_layer_contract_even_for_one_handoff(tmp_path):
    task = _task("CP-5QL1", LAYER_MARK, handoffs={"CP-0": b"Ready."})

    def analytical_check(task: HandoffTask, raw: bytes) -> tuple[str, ...]:
        raise AssertionError("audit draft reached the analytical handoff checker")

    tools = live_handoff.ModuleTools(
        task, tmp_path, analytical_check, audit_check=cpos_cp5_audit.judged
    )
    assert tools._checked_task_issues(_layer_table().encode()) == ()
    assert tools._checked_task_issues(_table().encode())
    bad_divider = f"### Audit findings\n{LAYER_HEAD.splitlines()[0]}\n{HEAD.splitlines()[1]}\n"
    assert tools._checked_task_issues(bad_divider.encode())


def test_layer_judge_decodes_each_handoff_and_requires_at_least_one():
    task = _task("CP-5QL1", LAYER_MARK, handoffs={"CP-0": b"Ready.", "CP-1": b"Leverage was 4.2x."})
    row = "| 1 | CP-1 | Major | Check the leverage. | Leverage was 4.2x. |"
    response = _layer_table(row).encode()
    assert cpos_cp5_audit.judged(task, response) == ()
    assert cpos_cp5_audit.judged(task, b"\xff") == ("The response must be UTF-8 Markdown.",)
    with pytest.raises(ValueError, match="CP-5QL1.*at least one handoff"):
        cpos_cp5_audit.judged(replace(task, handoffs={}), response)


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


def test_cp5_plan_exports_its_planning_functions():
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
    head = "CP-5 head\n"
    note = UPSTREAM_SCOPE_NOTE.format(lines="- CP-1: T1.4.") if scoped else ""
    got = cpos_cp5_plan.with_audits(
        run, _texts(head), ("CP-0", "CP-1", "CP-5"), note, mode="per_module"
    )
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
        cpos_cp5_plan.with_audits(run, {"CP-5": b"no mark"}, ("CP-0", "CP-5"), "")


@pytest.mark.parametrize(("held", "pathway", "on"), [(True, "other", True), (False, "x", False)])
def test_planned_follows_the_manifest_over_the_table(monkeypatch, held, pathway, on):
    monkeypatch.setattr(registry, "CP5_HYBRID_PATHWAYS", frozenset({"x"}))
    plan = cpos.HandoffPlan.model_construct(cp5_hybrid=held)
    assert cpos_cp5_plan.planned(pathway, plan, ("CP-0", "CP-5")) is on
    assert cpos_cp5_plan.planned("x", None, ("CP-0", "CP-5")) is True
    assert cpos_cp5_plan.planned("other", None, ("CP-0", "CP-5")) is False
    assert cpos_cp5_plan.planned("x", None, ("CP-0",)) is False  # nothing to audit without CP-5


class _Refused(Exception):
    pass


def _caps(monkeypatch, cap: Decimal) -> None:
    monkeypatch.setattr(cpos_cp5_plan, "PATHWAY_CAP_USD", {"custom": Decimal(50), "lite": cap})


def _preset(run: Run) -> Run:
    return run.model_copy(update={"pathway": "lite"})


@pytest.mark.parametrize(
    ("audited", "added", "expected"),
    [
        (
            ("CP-0", "CP-1"),
            None,
            (
                Decimal("5.06"),
                "Includes an estimated cost for auditing each of the 2 modules it reviews.",
            ),
        ),
        (
            ("CP-0",),
            None,
            (Decimal("2.26"), "Includes an estimated cost for auditing the one module it reviews."),
        ),
        (
            ("CP-0", "CP-1"),
            "Needed by Portfolio decision.",
            (
                Decimal("5.06"),
                (
                    "Needed by Portfolio decision. "
                    "Includes an estimated cost for auditing each of the 2 modules it reviews."
                ),
            ),
        ),
    ],
)
def test_a_custom_estimate_adds_audit_cost_only_to_the_cp5_row(
    run, monkeypatch, audited, added, expected
):
    _caps(monkeypatch, Decimal(50))
    ordered = (*audited, "CP-5")
    reasons = {"CP-5": added} if added is not None else {}
    done = cpos_custom.Completion(ordered, reasons, frozenset(), {}, {})
    base = cpos_custom.estimate(done, compared=False, high={"CP-1"}, hold=Decimal("1.20"))
    *other_rows, cp5 = base.rows
    assert cp5.measured
    got = cpos_cp5_plan.audited_estimate(
        base, ordered, run, ({"CP-1"}, Decimal("1.20")), _Refused, mode="per_module"
    )
    extra, expected_added = expected
    assert got is not None
    assert got.rows == (*other_rows, replace(cp5, figure=cp5.figure + extra, added=expected_added))
    total = base.total + extra
    assert got.total == total and got.hold == base.hold
    assert sum(row.figure for row in got.rows) == total
    assert got.cap == math.ceil(total + base.hold)


def test_a_preset_is_priced_like_a_custom_selection_then_only_checked(run, monkeypatch):
    ordered = ("CP-0", "CP-1", "CP-5", "CP-8")
    done = cpos_custom.Completion(("CP-0", "CP-1", "CP-5"), {}, frozenset(), {}, {})
    base = cpos_custom.estimate(done, compared=True, high={"CP-0"}, hold=Decimal("0.50"))
    audits = Decimal("2.80") + Decimal("2.26")  # CP-0 at high, CP-1 at medium; CP-8 is not audited
    exact = base.total + audits + base.hold
    preset = _preset(run)
    sent = ({"CP-0"}, Decimal("0.50"))
    _caps(monkeypatch, exact)  # a sum equal to the cap fits
    assert (
        cpos_cp5_plan.audited_estimate(None, ordered, preset, sent, _Refused, mode="per_module")
        is None
    )
    _caps(monkeypatch, exact - Decimal("0.01"))
    with pytest.raises(_Refused) as refused:
        cpos_cp5_plan.audited_estimate(None, ordered, preset, sent, _Refused, mode="per_module")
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
    cp5 = base.rows[-1]
    assert cp5.module == "CP-5"
    got = cpos_cp5_plan.audited_estimate(base, ordered, run, ({"CP-0"}, Decimal(1)), _Refused)
    assert got is not None and got.rows[-1].figure - cp5.figure == Decimal("2.81")
    got = cpos_cp5_plan.audited_estimate(base, ordered, run, (set(), Decimal(1)), _Refused)
    assert got is not None and got.rows[-1].figure - cp5.figure == Decimal("2.26")


def test_the_marker_is_the_one_the_audit_instructions_carry():
    assert cpos_cp5_audit.MARKER == "CP-5 per-module audit contract v1"
    assert CP5_AUDIT_TEXT.startswith(cpos_cp5_audit.MARKER)


def test_judge_refuses_a_review_of_another_response(tmp_path):
    review = _review(tmp_path, b"another response", ["old"])
    with pytest.raises(ValueError, match="cpos_response_changed: CP-0"):
        cpos._judge(_task("CP-0"), _body(), lambda t, r: (), review)
