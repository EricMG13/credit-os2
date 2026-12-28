"""S5 task review regressions at the instruction preparation boundary."""

import hashlib
import re
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path

import pytest
from test_cpos_launch import (
    READER_BOTTOM_LINE,
    all_instructions,
    answer,
    context_file,
    issuer_folder,
)
from test_method_scripts import cp4

from deploy_vii.registry import dependencies
from deploy_workflow import method_scripts, method_specs
from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.library_index import pathway_method
from deploy_workflow.method_scripts_cp4 import CP4_STATUS_RULE
from deploy_workflow.owners import cpos, cpos_launch, cpos_launch_notice
from deploy_workflow.owners.cpos_launch_methods import judging_scope, trim_method
from deploy_workflow.run_start import submissions


@pytest.mark.parametrize("pathway", ("deep_credit_assessment", "covenant_refinancing"))
def test_cp4_records_a_legal_source_gap_without_requesting_external_lookup(tmp_path, pathway):
    _, instructions = all_instructions(tmp_path, pathway)
    legal = instructions["CP-4"]
    assert "Record a missing governing document as a gap under the gate." in legal
    for instruction in (
        "attempt the EDGAR lane",
        "acquisition before declaring **Blocked**",
        "pull and vault the exhibit, then read the clause",
        "Query the public endpoint",
        "lists exhibits; fetch the",
        "send a descriptive `User-Agent`",
        "this lane is wired, not just described",
    ):
        assert instruction not in legal


def test_cp2a_puts_its_downside_and_catalyst_views_after_reader_passages(tmp_path):
    _, instructions = all_instructions(tmp_path, "deep_credit_assessment")
    downside = instructions["CP-2A"]
    for view in ("Downside view", "Catalyst view"):
        assert f"in `## Findings`, after the reader passages, write `### {view}`" in downside
    assert "open `## Analysis` with" not in downside


def test_stop_rule_starts_the_next_sentence_with_a_capital(tmp_path):
    _, instructions = all_instructions(tmp_path, "deep_credit_assessment")
    for module in ("CP-2D", "CP-4", "CP-4C"):
        assert ". An upstream the route does not include" in instructions[module]


def test_partial_heading_rule_does_not_enable_blocked_notices(tmp_path):
    prepared, _ = all_instructions(tmp_path, "deep_credit_assessment")
    task = HandoffTask(
        prepared.plan.run,
        "CP-2",
        b"H2 headings: this handoff's H2 headings are exactly six.",
        {},
        {"CP-1": b"---\nmodule_status: Blocked\n---\n"},
        1,
        (),
    )
    assert cpos_launch_notice.request_notices(task) == ()


@pytest.mark.parametrize("copies", (0, 2), ids=("missing", "doubled-paragraph"))
def test_prepare_checks_replacement_counts_before_trimming(tmp_path, monkeypatch, copies):
    read_archive = cpos_launch._method_file

    def altered_archive(name):
        text = read_archive(name)
        if not name.endswith("/REF_CP-2B_STEPS.md"):
            return text
        paragraph = next(
            part
            for part in re.split(r"\n[ \t]*\n", text)
            if "<!-- Upstream re-anchor (common_rules #10):" in part
        )
        return text.replace(paragraph, "\n\n".join([paragraph] * copies), 1)

    monkeypatch.setattr(cpos_launch, "_method_file", altered_archive)
    out = tmp_path / "out"
    with pytest.raises(ValueError, match=r"^cpos_replacement: CP-2A:"):
        cpos_launch.prepare(
            context_file(tmp_path, "deep_credit_assessment"),
            issuer_folder(tmp_path),
            out,
            config="sol-medium",
            cap="15",
            prior="none",
        )
    assert not out.exists() or not any(out.iterdir())


def _with_coverage(text: str) -> str:
    """CP-2's answer with the proof's `### Coverage data`, its levels set as the check wants."""
    proof = Path(__file__).resolve().parents[1] / "proof/handoffs/CP-2.md"
    coverage = proof.read_text().split("### Coverage data", 1)[1].split("\n## ", 1)[0]
    for field, level in (
        ("Regulatory exposure", 2),
        ("Leverage", 4),
        ("Maturity profile", 4),
        ("Interest cover", 4),
    ):
        coverage = coverage.replace(f"{field} | 2025-04-30 | {level}", f"{field} | 2025-04-30 | 3")
    coverage = coverage.replace(
        "Financial policy | 2025-04-30 | 3",
        "Financial policy | 2025-04-30 | Not supplied: no written score",
    )
    return text.replace("## Calculations", f"### Coverage data{coverage}\n## Calculations")


def test_resume_reuses_accepted_consumer_of_blocked_producer(tmp_path):
    prepared, _ = all_instructions(tmp_path, "deep_credit_assessment", modules=("CP-2",))
    sources = cpos._pinned_inputs(prepared.manifest.parent, prepared.plan.sources)
    instructions = cpos._pinned_inputs(prepared.manifest.parent, prepared.plan.instructions)
    producers = dependencies(prepared.ordered)
    old_run = tmp_path / "old-run"
    accepted = {}
    check = cpos_launch.checker(prepared.layout)
    for module in prepared.ordered:
        supplied = {name: raw for name, raw in accepted.items() if name in producers[module]}
        task_sources = submissions._module_task_sources(prepared, module, sources, supplied, None)
        context = {
            "run": {"pathway": "deep_credit_assessment"},
            "module_id": module,
            "sources": {
                name: hashlib.sha256(raw).hexdigest() for name, raw in task_sources.items()
            },
            "handoffs": {
                name: {"sha256": hashlib.sha256(raw).hexdigest()} for name, raw in supplied.items()
            },
        }
        text = answer(context, list(prepared.plan.layout.routes))
        if module == "CP-1":
            text = "---\nmodule_id: CP-1\nmodule_status: Blocked\n---\n\n" + text
        if module == "CP-2":
            text = text.replace(
                "so no conclusion carries weight.\n",
                "so no conclusion carries weight.\n"
                "  Financial foundation is Blocked, so its figures are not used.\n",
            )
            text = _with_coverage(text)
        task = HandoffTask(
            prepared.plan.run,
            module,
            instructions[module],
            task_sources,
            supplied,
            1,
            (),
            accepted=dict(accepted),
        )
        response = text.encode()
        accepted[module], _ = cpos._handoff(task, old_run, lambda _, raw=response: raw, check, 1)
    reused = submissions._collect_reusable_accepted(old_run, prepared, False)
    assert [entry.module_id for entry in reused] == ["CP-0", "CP-1", "CP-1A", "CP-2"]
    assert (
        b"Upstream notice: Canonical data foundation (CP-1) is Blocked."
        in (reused[-1].folder / "1.request.json").read_bytes()
    )

    # Change the pinned CP-2 instructions while keeping the accepted producer bytes identical.
    pin = prepared.plan.instructions["CP-2"]
    changed = instructions["CP-2"] + b"\nUpdated scope.\n"
    (prepared.manifest.parent / pin.path).write_bytes(changed)
    plan = prepared.plan.model_copy(
        update={
            "instructions": {
                **prepared.plan.instructions,
                "CP-2": pin.model_copy(update={"sha256": hashlib.sha256(changed).hexdigest()}),
            }
        }
    )
    reused = submissions._collect_reusable_accepted(old_run, replace(prepared, plan=plan), False)
    assert [entry.module_id for entry in reused] == ["CP-0", "CP-1", "CP-1A"]


SHARED_LIMITATION = (
    "- Lead: The evidence is one synthetic filing\n  Only one filing was supplied.\n"
)


def _earlier_run(tmp_path, carrying: tuple[str, ...], modules=("CP-2",)):
    """An earlier ``deep_credit_assessment`` run in which each module of ``carrying`` repeats
    ``SHARED_LIMITATION`` in its `### Limitations`; returns (prepared, folder). Each module is
    retained under the check-free rule of the proof (``lambda *_: ()``): the re-check under test
    is the one ``_collect_reusable_accepted`` makes."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    prepared, _ = all_instructions(tmp_path, "deep_credit_assessment", modules=modules)
    sources = cpos._pinned_inputs(prepared.manifest.parent, prepared.plan.sources)
    instructions = cpos._pinned_inputs(prepared.manifest.parent, prepared.plan.instructions)
    producers = dependencies(prepared.ordered)
    old_run = tmp_path / "old-run"
    accepted: dict[str, bytes] = {}
    for module in prepared.ordered:
        supplied = {name: raw for name, raw in accepted.items() if name in producers[module]}
        task_sources = submissions._module_task_sources(prepared, module, sources, supplied, None)
        context = {
            "run": {"pathway": "deep_credit_assessment"},
            "module_id": module,
            "sources": {n: hashlib.sha256(raw).hexdigest() for n, raw in task_sources.items()},
            "handoffs": {
                n: {"sha256": hashlib.sha256(raw).hexdigest()} for n, raw in supplied.items()
            },
        }
        text = answer(context, list(prepared.plan.layout.routes))
        if module == "CP-2":
            text = _with_coverage(text)
        if module in carrying:
            if "### Limitations\n" in text:
                head, _, rest = text.partition("### Limitations\n")
                tail = rest.partition("\n###")[2]
                text = f"{head}### Limitations\n\n{SHARED_LIMITATION}\n###{tail}"
            else:  # a data module writes no limitation of its own
                text = text.replace(
                    READER_BOTTOM_LINE,
                    f"{READER_BOTTOM_LINE}\n\n### Limitations\n\n{SHARED_LIMITATION}",
                    1,
                )
        task = HandoffTask(
            prepared.plan.run,
            module,
            instructions[module],
            task_sources,
            supplied,
            1,
            (),
            accepted=dict(accepted),
        )
        raw = text.encode()
        accepted[module], _ = cpos._handoff(task, old_run, lambda _, r=raw: r, lambda *_: (), 1)
        assert (SHARED_LIMITATION.encode() in accepted[module]) == (module in carrying), module
    return prepared, old_run


def _reused(tmp_path, carrying, modules=("CP-2",)) -> list[str]:
    prepared, old_run = _earlier_run(tmp_path, carrying, modules)
    return [e.module_id for e in submissions._collect_reusable_accepted(old_run, prepared, False)]


def test_a_reuse_recheck_reads_the_upstream_chain(tmp_path, monkeypatch):
    """R3 holds where the run start service re-checks an earlier run for reuse. CP-1A reads
    nothing but CP-0, so a limitation it repeats from CP-1 does not stop its reuse, nor the reuse
    of CP-2 after it. CP-2 reads CP-1, so one it repeats from CP-1 stops reuse at CP-1A.

    A module reached only through another is read too: in a plan of CP-1B, CP-1D and CP-4, CP-4
    reads CP-1B only through CP-1D. The keys the re-check passes are captured and written out as
    literals (no earlier run here can carry a limitation through CP-4, whose own answer needs
    tables this fixture does not write, so a repeated limitation cannot show it)."""
    assert _reused(tmp_path / "a", ("CP-1", "CP-1A")) == ["CP-0", "CP-1", "CP-1A", "CP-2"]
    assert _reused(tmp_path / "b", ("CP-1", "CP-2")) == ["CP-0", "CP-1", "CP-1A"]
    assert _reused(tmp_path / "b_solo", ("CP-2",)) == ["CP-0", "CP-1", "CP-1A", "CP-2"]

    handed: dict[str, tuple[str, ...]] = {}
    checked = cpos._checked_handoff

    def recording(task, raw, check):
        handed[task.module_id] = tuple(task.accepted)
        return checked(task, raw, check)

    chain_plan = ("CP-1B", "CP-1D", "CP-4")
    prepared, old_run = _earlier_run(tmp_path / "c", (), modules=chain_plan)
    producers = dependencies(prepared.ordered)
    assert "CP-1B" not in producers["CP-4"]  # reached through CP-1D only
    with monkeypatch.context() as m:
        m.setattr(cpos, "_checked_handoff", recording)
        submissions._collect_reusable_accepted(old_run, prepared, False)
    assert handed == {
        "CP-0": (),
        "CP-1": ("CP-0",),
        "CP-1B": ("CP-0", "CP-1"),
        "CP-1D": ("CP-0", "CP-1", "CP-1B"),
        "CP-4": ("CP-0", "CP-1", "CP-1B", "CP-1D"),
    }


@pytest.mark.parametrize("status", ("", "Not tested: no maintenance level stated", "Pass"))
def test_cp4_sends_back_noncanonical_status_for_tested_maintenance(status):
    text = cp4({"Maintenance leverage": ("max-ratio", "5.00x", "4.20x", "0.80x", status)})
    (issue,) = method_scripts.issues("CP-4", text)
    assert "Status: Maintenance leverage" in issue
    assert "Compliant" in issue


def test_cp4_allows_an_incurrence_row_to_disclose_it_was_not_tested():
    text = cp4(
        {
            "Incurrence leverage": (
                "max-ratio",
                "5.00x",
                "4.20x",
                "0.80x",
                "Not tested: no maintenance level stated",
            )
        }
    )
    assert method_scripts.issues("CP-4", text) == ()


def test_cp4_applies_the_status_requirement_only_when_pinned_for_a_run(tmp_path):
    prepared, instructions = all_instructions(tmp_path, "deep_credit_assessment")
    text = cp4({"Net leverage": ("max-ratio", "5.00x", "4.20x", "0.80x", "")})
    task = HandoffTask(prepared.plan.run, "CP-4", instructions["CP-4"].encode(), {}, {}, 1, ())
    assert any("Status: Net leverage" in issue for issue in cpos_launch._method_issues(task, text))
    old = replace(task, instructions=b"CP-4 instructions prepared before S5.\n")
    assert all(
        "Status: Net leverage" not in issue for issue in cpos_launch._method_issues(old, text)
    )


def test_prepared_inputs_follow_routed_producers(tmp_path):
    _, instructions = all_instructions(tmp_path, "deep_credit_assessment")
    expected = {
        "CP-1A": (
            "CP-0 registry; business and ownership facts established in this module.</input>",
            (
                "Identify missing required inputs: ownership documents, sponsor materials, "
                "governance disclosures, financial policy evidence."
            ),
        ),
        "CP-4C": (
            "Use CP-4 for legal priority and security/guarantee reach.",
            "Ordinary recovery assumptions from CP-3 are outside this route. State this limitation",
        ),
    }
    for module, lines in expected.items():
        for line in lines:
            assert line in instructions[module]


def test_research_search_rule_is_separate_from_invocation_card(tmp_path):
    _, instructions = all_instructions(tmp_path, "deep_credit_assessment")
    research = instructions["CP-DR"]
    assert (
        "Reuse inherited context; show only unresolved material deltas. "
        "Each stage: ≤3 fields, one question." in research
    )
    assert research.index("Source and Search Policy") < research.index(
        "Write unresolved only after the phrase search and the all-words search"
    )
    assert (
        "Use the six canonical H2 headings exactly once and in order: Audit Summary" not in research
    )


def test_sent_reader_canon_uses_the_findings_heading(tmp_path):
    _, instructions = all_instructions(tmp_path, "deep_credit_assessment")
    method = instructions["CP-2"].partition(cpos_launch.METHOD_MARK)[2]
    assert "The front of `## Findings` therefore uses decision-useful summary tables" in method
    assert "The reader-facing portion of `## Findings` follows this sequence:" in method
    assert (
        "`### Analytical appendix — complete canonical registers` inside\n`## Findings`." in method
    )


def test_prepared_screening_boundaries_use_the_current_route(tmp_path):
    _, instructions = all_instructions(tmp_path, "deep_credit_assessment")
    for module in ("CP-1C", "CP-2A", "CP-2H", "CP-5", "CP-6"):
        assert "LITE_CREDIT_22" not in instructions[module]
    assert "A screening handoff never completes this module." in instructions["CP-5"]
    assert "Only full analytical handoffs can satisfy this decision stage" in instructions["CP-6"]


@pytest.mark.parametrize(
    ("pathway", "modules"),
    (
        ("deep_credit_assessment", None),
        ("relative_value", None),
        ("custom", ("CP-3D",)),
    ),
)
def test_cp3d_instructions_only_compare_market_risk_with_routed_inputs(tmp_path, pathway, modules):
    _, instructions = all_instructions(tmp_path, pathway, modules=modules)
    market = instructions["CP-3D"]
    assert "Compare the market-implied map with CP-2H trigger headroom when supplied." in market
    for unrouted in ("CP-2 fundamental risk", "CP-2G cases", "CP-2/2H/2R"):
        assert unrouted not in market

    register = market.split("**T3E.7**:", 1)[1].split("**T3E.8**:", 1)[0]
    assert "CP-2H trigger headroom when supplied" in register
    assert not re.search(r"\bCP-2(?:G|R)?\b", register)


@pytest.mark.parametrize("scope", (None, CP4_STATUS_RULE.encode()), ids=("standalone", "s5-pinned"))
@pytest.mark.parametrize(
    ("row", "expected"),
    (
        (
            (
                "Fixed Charge Coverage Ratio",
                "min-ratio",
                "2.00x",
                "2.50x",
                "0.50x",
                "Not tested: incurrence covenant",
            ),
            "not checked",
        ),
        (
            (
                "Debt / EBITDA",
                "max-ratio",
                "5.00x",
                "4.20x",
                "0.80x",
                "Not tested: incurrence only",
            ),
            "not checked",
        ),
        (
            (
                "Springing RCF Leverage",
                "max-ratio",
                "5.00x",
                "4.20x",
                "0.80x",
                "Not tested: RCF undrawn",
            ),
            "not checked",
        ),
        (("Springing RCF Leverage", "max-ratio", "5.00x", "4.20x", "0.80x", ""), "missing"),
        (
            (
                "Debt / EBITDA",
                "max-ratio",
                "5.00x",
                "5.60x",
                "-0.60x",
                "Not tested: hypothetical stress",
            ),
            "not checked",
        ),
        (
            (
                "Maintenance leverage",
                "max-ratio",
                "5.00x",
                "4.20x",
                "0.80x",
                "Not tested: no maintenance level stated",
            ),
            "missing",
        ),
    ),
    ids=("incurrence-coverage", "incurrence-only", "undrawn", "blank", "stress", "maintenance"),
)
def test_cp4_checks_status_for_tested_maintenance_rows(scope, row, expected):
    test, *cells = row
    text = cp4({test: cells})
    with nullcontext() if scope is None else judging_scope(scope):
        outcomes = method_scripts.run("CP-4", text)
        issues = method_scripts.issues("CP-4", text)
    (status_check,) = (outcome for outcome in outcomes if outcome.figure == f"Status: {test}")
    assert status_check.status == expected
    assert len(issues) == (1 if expected == "missing" else 0)


@pytest.mark.parametrize(
    ("test", "test_type", "reason"),
    (
        ("Maintenance leverage", "max-ratio", "waived until March, tested in June"),
        ("Maintenance leverage", "max-ratio", "waived through Q2, tested in Q3"),
        ("Maintenance leverage", "max-ratio", "undrawn at Q1, drawn at Q2"),
        ("Maintenance leverage", "max-ratio", "waived for Q1, isn't waived in Q2"),
        ("Maintenance leverage", "max-ratio", "waived for Q1. Breached in Q2."),
        ("Maintenance leverage", "max-ratio", "maintenance covenant, not incurrence"),
        (
            "Maintenance leverage",
            "max-ratio",
            "incurrence waiver expired and maintenance test applied",
        ),
        (
            "Maintenance leverage (not incurrence)",
            "max-ratio",
            "springing covenant has been activated",
        ),
        ("Incurrence leverage", "max-ratio", "springing covenant has been activated"),
        ("Incurrence leverage", "max-ratio", "no maintenance level stated"),
        ("Maintenance leverage", "max-ratio (incurrence)", "maintenance test applied"),
    ),
)
def test_cp4_sends_back_reasons_outside_the_closed_list(test, test_type, reason):
    text = cp4({test: (test_type, "5.00x", "5.60x", "-0.60x", f"Not tested: {reason}")})
    with judging_scope(CP4_STATUS_RULE.encode()):
        (issue,) = method_scripts.issues("CP-4", text)
    assert f"Status: {test}" in issue


@pytest.mark.parametrize("qualifier", ("not incurrence", "no incurrence"))
def test_cp4_negated_incurrence_does_not_get_the_standalone_exception(qualifier):
    test = f"Maintenance leverage ({qualifier})"
    cells = ("max-ratio", "5.00x", "5.60x", "-0.60x", "Not tested: no maintenance level stated")
    (issue,) = method_scripts.issues("CP-4", cp4({test: cells}))
    assert f"Status: {test}" in issue


@pytest.mark.parametrize(
    ("test", "test_type", "reason"),
    (
        ("Maintenance leverage", "max-ratio", "waived by lenders for Q3"),
        ("Maintenance leverage", "max-ratio", "waived by lenders through Q3 2025"),
        ("Maintenance leverage", "max-ratio", "covenant holiday through Q4"),
        ("Maintenance leverage", "max-ratio", "RCF undrawn at FY2025"),
        ("Maintenance leverage", "max-ratio", "waived until March 2026"),
        ("Maintenance leverage", "max-ratio", "incurrence covenant"),
        ("Maintenance leverage", "max-ratio", "incurrence only"),
        ("Maintenance leverage", "max-ratio", "not a maintenance covenant"),
        ("Maintenance leverage", "max-ratio", "suspended by the required lenders until 2026-03-15"),
        ("Maintenance leverage", "max-ratio", "waived by the agent"),
        ("Maintenance leverage", "max-ratio", "waived for Q3 FY25"),
        ("Maintenance leverage", "max-ratio", "waived for Q3 FY2025"),
        ("Maintenance leverage", "max-ratio", "waived for FY25"),
        ("Maintenance leverage", "max-ratio", "waived for 2026"),
        ("Maintenance leverage", "max-ratio", "waived until March"),
        ("Incurrence leverage", "max-ratio", "hypothetical stress"),
        ("Maintenance leverage", "max-ratio (incurrence)", "this is a non-maintenance test"),
    ),
)
def test_cp4_accepts_listed_reasons_and_allowed_endings(test, test_type, reason):
    text = cp4({test: (test_type, "5.00x", "5.60x", "-0.60x", f"Not tested: {reason}")})
    with judging_scope(CP4_STATUS_RULE.encode()):
        assert method_scripts.issues("CP-4", text) == ()


def test_cp4_accepts_every_phrase_in_status_repair_guidance():
    text = cp4({"Maintenance leverage": ("max-ratio", "5.00x", "5.60x", "-0.60x", "")})
    with judging_scope(CP4_STATUS_RULE.encode()):
        (issue,) = method_scripts.issues("CP-4", text)
        examples = issue.split("Use `Not tested: <reason>` for ", 1)[1].split(".", 1)[0]
        reasons = re.split(r",\s*|\s+or\s+", examples)
        for reason in reasons:
            text = cp4(
                {
                    "Maintenance leverage": (
                        "max-ratio",
                        "5.00x",
                        "5.60x",
                        "-0.60x",
                        f"Not tested: {reason}",
                    )
                }
            )
            assert method_scripts.issues("CP-4", text) == (), reason
        assert "covenant has not been triggered" in reasons


def test_cp4_preserves_pre_s5_pinned_blank_maintenance_status():
    text = cp4({"Maintenance leverage": ("max-ratio", "5.00x", "4.20x", "0.80x", "")})
    with judging_scope(b"pre-S5"):
        assert method_scripts.issues("CP-4", text) == ()


@pytest.mark.parametrize("scope", (None, CP4_STATUS_RULE.encode()), ids=("standalone", "s5-pinned"))
@pytest.mark.parametrize("test", ("Stressed EBITDA Leverage", "Springing Leverage"))
def test_cp4_sends_back_a_breach_when_only_the_test_name_mentions_a_state(scope, test):
    cells = ("max-ratio", "5.00x", "5.60x", "-0.60x", "Not tested: no maintenance level stated")
    with nullcontext() if scope is None else judging_scope(scope):
        issues = method_scripts.issues("CP-4", cp4({test: cells}))
    assert len(issues) == 1
    assert f"Status: {test}" in issues[0]


def test_cp4_allows_a_springing_covenant_to_state_why_it_was_not_tested():
    cells = ("max-ratio", "5.00x", "4.20x", "0.80x", "Not tested: RCF undrawn")
    with judging_scope(CP4_STATUS_RULE.encode()):
        assert method_scripts.issues("CP-4", cp4({"Springing Leverage": cells})) == ()


def test_cp4_blank_status_repair_names_the_non_maintenance_option():
    text = cp4({"Springing Leverage": ("max-ratio", "5.00x", "4.20x", "0.80x", "")})
    with judging_scope(CP4_STATUS_RULE.encode()):
        (issue,) = method_scripts.issues("CP-4", text)
    assert "Not tested: <reason>" in issue


def _without_archived_opening(module, pathway=None):
    return method_specs.method_sections(module, pathway)[1:]


def test_method_text_refuses_a_missing_archived_opening_by_default():
    with pytest.raises(ValueError, match=r"CP-4.*covenant_refinancing"):
        method_specs.method_text(
            "CP-4", "covenant_refinancing", _sections_fn=_without_archived_opening
        )


def test_method_text_allows_an_explicitly_reduced_section_list():
    sections = _without_archived_opening("CP-4", "covenant_refinancing")
    assert sections
    expected = trim_method(
        "\n\n".join(f"{method_specs.method_heading(name, text)}\n{text}" for name, text in sections)
    )
    assert (
        method_specs.method_text(
            "CP-4",
            "covenant_refinancing",
            reduced=True,
            _sections_fn=_without_archived_opening,
        )
        == expected
    )


def test_library_can_compare_a_reduced_pathway_method(monkeypatch):
    sections = _without_archived_opening("CP-L10", "credit_screening")
    monkeypatch.setattr(method_specs, "method_sections", lambda *args: sections)
    block, headings = pathway_method("CP-L10", "credit_screening")
    assert [name for name, _ in headings] == [name for name, _ in sections]
    assert block.startswith(headings[0][1] + "\n")


@pytest.mark.parametrize(
    ("reason", "send_back"),
    (
        ("covenant was not waived", True),
        ("springing covenant was triggered", True),
        ("covenant was never formally waived", True),
        ("covenant wasn't waived", True),
        ("springing covenant is applicable", True),
        ("RCF undrawn", False),
        ("springing covenant not triggered", False),
        ("waived by lenders for Q3", False),
        ("covenant holiday through Q4", False),
        ("springing covenant is non-applicable", False),
    ),
)
def test_cp4_requires_status_when_the_not_tested_reason_says_the_test_applies(reason, send_back):
    text = cp4(
        {"Maintenance leverage": ("max-ratio", "5.00x", "5.60x", "-0.60x", f"Not tested: {reason}")}
    )
    with judging_scope(CP4_STATUS_RULE.encode()):
        issues = method_scripts.issues("CP-4", text)
    if send_back:
        (issue,) = issues
        assert "Status: Maintenance leverage" in issue
        assert "must state Compliant, At threshold or Breached" in issue
    else:
        assert issues == ()


@pytest.mark.parametrize(
    ("reason", "expected"),
    (
        ("springing covenant has been activated", "missing"),
        ("springing covenant was triggered", "missing"),
        ("covenant was not waived", "missing"),
        ("waived by lenders but reinstated in Q2", "missing"),
        ("undrawn until March, now drawn", "missing"),
        ("springing covenant was not waived", "missing"),
        ("covenant holiday was not granted", "missing"),
        ("no maintenance level stated", "missing"),
        ("RCF undrawn", "not checked"),
        ("springing covenant not triggered", "not checked"),
        ("springing covenant never triggered", "not checked"),
        ("springing covenant was never triggered", "not checked"),
        ("springing covenant wasn't triggered", "not checked"),
        ("springing covenant has not been triggered", "not checked"),
        ("waived by lenders for Q3", "not checked"),
        ("covenant holiday through Q4", "not checked"),
        ("hypothetical stress", "not checked"),
    ),
)
def test_cp4_matches_the_whole_not_tested_reason(reason, expected):
    text = cp4(
        {"Maintenance leverage": ("max-ratio", "5.00x", "5.60x", "-0.60x", f"Not tested: {reason}")}
    )
    with judging_scope(CP4_STATUS_RULE.encode()):
        outcomes = method_scripts.run("CP-4", text)
        issues = method_scripts.issues("CP-4", text)
    (status_check,) = (o for o in outcomes if o.figure == "Status: Maintenance leverage")
    assert status_check.status == expected
    assert len(issues) == (1 if expected == "missing" else 0)
