"""Frozen S5 answer key for the launcher and the instructions it sends."""

import hashlib
import re
from dataclasses import FrozenInstanceError

import pytest
from test_cpos_launch import all_instructions, context_file, issuer_folder
from test_cpos_launch_host import (
    asked_of,
    canned,
    host_argv,
    launch,
    offline,  # noqa: F401 - shared autouse network and provider-key guard
)
from test_method_scripts import cp4

from deploy_vii.registry import modules
from deploy_workflow import method_scripts
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners.cpos_launch import prepare
from deploy_workflow.owners.cpos_launch_methods import PHASES, pinned_scope_cuts
from deploy_workflow.owners.cpos_launch_prompts import PRESENCE_RULE, TRANSPORT_RULES

DEEP = "deep_credit_assessment"
SCREENING = "credit_screening"

STOP_NEW = (
    "Missing, Blocked or mismatched upstream: restrict only the work that depends on it, "
    "state the gap, infer nothing."
)
STOP_OLD = "Missing/Blocked/mismatch→"
STOP_VARIANTS = (
    STOP_OLD,
    (
        "A delivered handoff that is Blocked or mismatched: say the information is insufficient, "
        "give the reason, stop that step and infer nothing."
    ),
    "Delivered but Blocked/mismatch→",
)
# Pre-flight §2, wording A (16 modules), then B (3) and C (1).
STOP_MODULES = frozenset(
    (
        "CP-0",
        "CP-1A",
        "CP-1B",
        "CP-1C",
        "CP-1D",
        "CP-2",
        "CP-2A",
        "CP-2E",
        "CP-2G",
        "CP-2H",
        "CP-3",
        "CP-3C",
        "CP-3D",
        "CP-5",
        "CP-6",
        "CP-DR",
        "CP-4",
        "CP-4C",
        "CP-2D",
        "CP-1",
    )
)
REANCHOR = (
    "Upstream re-anchor: at this gate, re-read the upstream module outputs this module consumes "
    "and restate the exact datapoints and period used. If a required upstream value is absent or "
    "its period differs from this run, mark [Insufficient Information], gate the dependent step, "
    "and do not re-derive the value."
)
REANCHOR_MODULES = frozenset(
    (
        "CP-1A",
        "CP-1B",
        "CP-1C",
        "CP-2",
        "CP-2A",
        "CP-2D",
        "CP-2E",
        "CP-3",
        "CP-3C",
        "CP-4",
        "CP-5",
        "CP-6",
    )
)
BASIS = (
    "Basis rule: every ratio or threshold names its EBITDA basis (reported, issuer-defined, or "
    "the agreement's defined term), gross or net, and its date basis; a comparison with a "
    "covenant level uses the agreement's basis or states that it cannot."
)
BASIS_MODULES = frozenset(("CP-2A", "CP-2D", "CP-3C", "CP-6", "CP-2"))
H2_RULE = (
    "H2 headings: this handoff's H2 headings are exactly `## Request`, `## Sources`, "
    "`## Findings`, `## Calculations`, `## Gaps` and `## Next module`, once each and in that "
    "order; every other heading is `###` or deeper. Where the method below names other H2 "
    "sections, such as `## Analysis` or `## Audit Summary`, write that content as `###` "
    "subsections of these six."
)
OLD_H2 = (
    "## Audit Summary",
    "## Evidence Trace",
    "## Source Registry",
    "## Gaps & Conflicts",
    "## QA Validation",
    "six H2 sections",
    "`## Analysis` leads",
)
GATE_EXEMPT = "writes the gate register only, even if the register scope below cuts it"
UNRESOLVED = (
    "Write unresolved only after the phrase search and the all-words search of the same query "
    "both return nothing."
)
CP4_NOT_TESTED = (
    "A T4C.4 row that is not a tested maintenance covenant with a stated level may read "
    "`Not tested: <reason>` in Status; a tested maintenance row still owes Compliant, At threshold "
    "or Breached."
)
RESTORED = {
    "CP-2A": ("T2DS.5",),
    "CP-3": ("T3.1", "T3.4", "T3B.2", "T3B.5"),
    "CP-2G": ("T2H.1", "T2H.2", "T2H.9"),
    "CP-5": ("T5.2", "T5.4", "T5.5", "T5.6", "T5.7", "T5.8"),
}
TRANSPORT_BASE_SHA256 = "a67949848f03bd3450f711929c6bd8b076a02fc1a4d310e8a2947710742b9cab"
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
UPSTREAM_WORD = re.compile(r"\b(requires|upstream|advisory|dependencies)\b", re.IGNORECASE)
MODULE_CODE = re.compile(r"(?<![\w-])CP-[A-Z0-9]+(?![\w-])")


@pytest.fixture(scope="module")
def dumps(tmp_path_factory):
    return {
        pathway: all_instructions(tmp_path_factory.mktemp(pathway), pathway=pathway)[1]
        for pathway in (DEEP, SCREENING)
    }


def test_ak23_stop_wording_matches_transport(dumps):
    old = []
    missing = []
    for pathway, texts in dumps.items():
        for module, text in texts.items():
            old.extend((pathway, module, part) for part in STOP_VARIANTS if part in text)
            if module in STOP_MODULES and STOP_NEW not in text:
                missing.append((pathway, module))
    assert (old, missing) == ([], []), "old stop clauses and missing corrected clauses"


def test_ak24_reanchor_rule_is_visible_and_uses_no_run_id(dumps):
    problems = []
    for pathway, texts in dumps.items():
        for module, text in texts.items():
            comments = HTML_COMMENT.findall(text)
            if any("re-anchor" in comment.lower() for comment in comments):
                problems.append((pathway, module, "re-anchor comment"))
            if module in REANCHOR_MODULES and REANCHOR not in HTML_COMMENT.sub("", text):
                problems.append((pathway, module, "no visible rule"))
            if any("re-anchor" in line.lower() and "run_id" in line for line in text.splitlines()):
                problems.append((pathway, module, "re-anchor uses run_id"))
    assert problems == []


def test_ak25_basis_is_in_each_of_the_five_instruction_heads(dumps):
    heads = {
        (pathway, module): (text.partition(METHOD_MARK)[0].count(BASIS), text.count(BASIS))
        for pathway, texts in dumps.items()
        for module, text in texts.items()
    }
    assert heads == {key: (1, 1) if key[1] in BASIS_MODULES else (0, 0) for key in heads}


def test_ak26_fourteen_registers_are_restored_in_the_sent_scope(dumps):
    still_cut = {}
    for module, restored in RESTORED.items():
        pinned = pinned_scope_cuts(module, dumps[DEEP][module].encode())
        assert pinned is not None, module
        cut_ids = {item.partition(" ")[0] for item in pinned[1].split("; ") if item}
        if remaining := cut_ids.intersection(restored):
            still_cut[module] = sorted(remaining)
    assert still_cut == {}


@pytest.mark.parametrize(
    "old",
    ("S5 text absent from the CP-0 instructions", '<role priority="critical">'),
    ids=("absent", "twice"),
)
def test_ak27_prepare_refuses_an_inexact_replacement_before_writing(tmp_path, monkeypatch, old):
    from deploy_workflow.owners import cpos_launch_replacements as replacements

    entry = replacements.Replacement(frozenset({"CP-0"}), old, "S5 replacement text")
    monkeypatch.setattr(replacements, "REPLACEMENTS", (entry,))
    out = tmp_path / "out"
    with pytest.raises(ValueError, match=r"^cpos_replacement: CP-0:"):
        prepare(
            context_file(tmp_path, DEEP),
            issuer_folder(tmp_path),
            out,
            config="sol-medium",
            cap="15",
            prior="none",
        )
    assert not (out / "instructions").exists()
    assert not (out / "identity.json").exists()


@pytest.mark.parametrize("text", ("other", "old old"), ids=("absent", "twice"))
def test_ak27_apply_replacements_refuses_an_inexact_count(monkeypatch, text):
    from deploy_workflow.owners import cpos_launch_replacements as replacements

    entry = replacements.Replacement(frozenset({"CP-0"}), "old", "new")
    monkeypatch.setattr(replacements, "REPLACEMENTS", (entry,))
    with pytest.raises(ValueError, match=r"^cpos_replacement: CP-0:"):
        replacements.apply_replacements("CP-0", text)


def test_ak27_apply_replacements_changes_exact_count_for_target_only(monkeypatch):
    from deploy_workflow.owners import cpos_launch_replacements as replacements

    assert isinstance(replacements.REPLACEMENTS, tuple)
    entry = replacements.Replacement(frozenset({"CP-0"}), "old", "new", count=2)
    with pytest.raises(FrozenInstanceError):
        entry.count = 1
    monkeypatch.setattr(replacements, "REPLACEMENTS", (entry,))
    assert replacements.apply_replacements("CP-0", "old and old") == "new and new"
    assert replacements.apply_replacements("CP-1", "old and old") == "old and old"


def test_ak57_all_presence_rules_exempt_the_blocked_gate_register(dumps):
    assert PRESENCE_RULE in dumps[DEEP]["CP-3"]
    missing = [
        (pathway, module)
        for pathway, texts in dumps.items()
        for module, text in texts.items()
        if PRESENCE_RULE in text and GATE_EXEMPT not in text.partition(METHOD_MARK)[0]
    ]
    assert missing == []


def test_ak58_no_connection_notes_or_free_edgar_lane(dumps):
    forbidden = {
        "CP-2A": ("Connection notes",),
        "CP-4": ("Free acquisition lane", "attempt the free SEC EDGAR lane"),
    }
    assert [
        (module, part)
        for module, phrases in forbidden.items()
        for part in phrases
        if part in dumps[DEEP][module]
    ] == []


# Literal fragments name downstream consumers, control-plane roles or output qualifications.
# Keep the upstream clauses of mixed lines in the scan.
NON_UPSTREAM = {
    "CP-0": (
        "Feeds CP-1, CP-1A, CP-1B, CP-1C, CP-1D, CP-2, CP-2A, CP-2E (+10 more).",
        "**Navigation consumer:** CP-OS",
        (
            "CP-2D handles near-term liquidity, CP-3C handles performing-issuer refinancing as "
            "well as stress, and CP-3D handles market dislocations without a ratings-model gate."
        ),
        # CP-PARSE is CP-0's retired dispatch alias, explicitly resolved to CP-0 by the line.
        (
            "CP-0 absorbs the document parse and fidelity-verification phase that used to run as "
            "its own stage immediately before this one. CP-PARSE is no longer a separate stage: "
            "its registers are part of this module's output contract and are authored on every "
            "CP-0 run, not on request. `Run CP-PARSE` still dispatches here, and a handoff that "
            "names CP-PARSE as upstream resolves to this module's artifact."
        ),
    ),
    "CP-1A": ("**Downstream:** CP-2, CP-2C, CP-MODEL | CP-1 NOT downstream (M2 fix)",),
    "CP-1B": ("Emit one CP-MODEL row. `ready` requires:",),
    "CP-1D": (
        "**Primary downstream:** CP-2, CP-2G, CP-4A",
        "**Primary downstream:** CP-2, CP-2H, CP-3",
    ),
    "CP-DR": ("subject to CP-5 review",),
    "CP-2": ("Feeds CP-3, CP-6.",),
    "CP-2A": (
        "Feeds CP-2G.",
        # These bullets say what to send to covenant capacity and the committee.
        "**CP-4A (Covenant Capacity & Headroom):**",
        "**CP-6/CP-6A (Reviewer Mode):**",
    ),
    "CP-2G": (
        "Feeds CP-2H, CP-4C.",
        # This sentence directs delivery of the calculated cases to readers of the forecast.
        (
            "Hand calculated cases to CP-2/2B/2E/2R/3/3D without issuing a rating or investment "
            "recommendation."
        ),
    ),
    "CP-3": ("Feeds CP-6.", "Downstream: CP-6 (including CP-6A), CP-5 (including CP-5A)."),
    "CP-4": (
        "Feeds CP-4C.",
        "**Primary downstream:** CP-3A, CP-4C",
        # CP-3A is the consumer of the structural-priority map.
        (
            "NOTE: CP-4B owns the structural-priority map object; its map is referenced by CP-3A "
            "for the dollar recovery waterfall (CP-3A runs earlier in the canonical order — "
            "consumption applies on the next run or requires moving CP-4B ahead of CP-3A)."
        ),
    ),
    "CP-L10": (
        "Feeds CP-1C, CP-2H, CP-4C.",
        # These are internal sections of the same handoff and their retired dispatch aliases.
        "complete the five internal screens in order CP-L10, CP-L20, CP-L23, CP-L30, CP-L40",
        "No CP-L screen has a single incoming edge",
        *(
            f"{alias} is no longer a separate stage: its registers are part of this module's "
            "output contract and are authored on every CP-L10 run, not on request. "
            f"`Run {alias}` still dispatches here, and a handoff that names {alias} as upstream "
            "resolves to this module's artifact."
            for alias in ("CP-L20", "CP-L23", "CP-L30", "CP-L40")
        ),
    ),
}


def test_ak59_instruction_producers_follow_registry(dumps):
    registry = {entry.module_id: entry for entry in modules()}
    problems = []
    for pathway, texts in dumps.items():
        for module, text in texts.items():
            if module == "CP-5":  # Its cross-module fan-in is intentional.
                continue
            entry = registry[module]
            routed = {module, *entry.required, *entry.optional}
            allowed = routed | {phase for phase, info in PHASES.items() if info.parent in routed}
            head, marker, method = text.partition(METHOD_MARK)
            assert marker, (pathway, module)
            for number, line in enumerate(method.splitlines(), (head + marker).count("\n") + 1):
                if not UPSTREAM_WORD.search(line):
                    continue
                possible_inputs = line
                for fragment in NON_UPSTREAM.get(module, ()):
                    possible_inputs = possible_inputs.replace(fragment, "")
                for code in sorted(set(MODULE_CODE.findall(possible_inputs)) - allowed):
                    problems.append(f"{pathway}/{module}:{number} {code} | {line.strip()}")

    problems.extend(_forecast_routing_issues(dumps[DEEP]["CP-2G"]))
    if problems:
        pytest.fail("\n".join(problems))


def _forecast_routing_issues(cp2g):
    problems = []
    for line in cp2g.splitlines():
        consumers = re.search(r"\b(CP-2A|CP-2D|CP-2)\b[*_`]*\s+consumes\b", line, re.IGNORECASE)
        if consumers:
            problems.append(f"CP-2G calls {consumers[1]} a consumer: {line.strip()}")
    for line in cp2g.partition(METHOD_MARK)[0].splitlines():
        if UPSTREAM_WORD.search(line) and {"CP-2", "CP-1B"}.intersection(MODULE_CODE.findall(line)):
            problems.append(f"CP-2G head names an unrouted producer: {line.strip()}")
    sentences = re.split(r"(?<=[.!?])\s+|\n\s*\n", cp2g)
    if not any(
        "EBITDA-to-cash bridge" in sentence and "CP-2D" in MODULE_CODE.findall(sentence)
        for sentence in sentences
    ):
        problems.append("CP-2G does not name CP-2D in the EBITDA-to-cash bridge instruction")
    return problems


def test_ak60_research_and_news_require_both_searches(dumps):
    assert {
        (pathway, module): texts[module].count(UNRESOLVED)
        for pathway, texts in dumps.items()
        for module in ("CP-DR", "CP-NEWS")
    } == {(pathway, module): 1 for pathway in dumps for module in ("CP-DR", "CP-NEWS")}


def test_ak61_only_tested_maintenance_rows_owe_a_status(dumps):
    assert CP4_NOT_TESTED in dumps[DEEP]["CP-4"].partition(METHOD_MARK)[0]


def test_ak61_guard_incurrence_row_can_say_not_tested():
    text = cp4(
        {"Incurrence test": ("incurrence", "", "", "", "Not tested: no maintenance level stated")}
    )
    assert method_scripts.issues("CP-4", text) == ()


@pytest.mark.parametrize(
    "status_cell", ("", "Not tested: no maintenance level stated"), ids=("blank", "not-tested")
)
def test_ak61_blank_or_not_tested_status_on_a_tested_maintenance_row_is_sent_back(status_cell):
    text = cp4({"Maintenance leverage": ("max-ratio", "5.00x", "4.20x", "0.80x", status_cell)})
    outcomes = {outcome.figure: outcome for outcome in method_scripts.run("CP-4", text)}
    assert outcomes["Headroom: Maintenance leverage"].recomputed == pytest.approx(0.8)
    status = outcomes["Status: Maintenance leverage"]
    assert status.status in method_scripts.SENT_BACK
    assert "status" in status.reason.lower()


def _notice(code, gate):
    title = next(entry.title for entry in modules() if entry.module_id == code)
    prefix = f"Upstream notice: {title} ({code}) is Blocked. Your instructions"
    if gate:
        return f'{prefix} for this case: "{STOP_NEW}"'
    return f"{prefix} hold no gate sentence for this case."


@pytest.mark.parametrize("gate", (True, False), ids=("quote-gate", "no-gate"))
def test_ak14_notice_matches_the_consumers_gate_and_keeps_producer_order(gate):
    from deploy_workflow.owners.cpos_launch_notice import blocked_notice

    upstream = [entry for entry in modules() if entry.module_id in {"CP-0", "CP-1"}]
    blocked = [(entry.module_id, entry.title) for entry in upstream]
    instructions = f"Downside pathway\n\n{STOP_NEW}" if gate else "Downside pathway."
    cp1 = [producer for producer in blocked if producer[0] == "CP-1"]
    assert blocked_notice(instructions, cp1) == _notice("CP-1", gate)
    assert blocked_notice(instructions, blocked) == "\n".join(
        _notice(code, gate) for code, _ in blocked
    )
    assert blocked_notice(instructions, []) == ""


@pytest.mark.parametrize("blocked", (True, False), ids=("blocked", "unblocked-guard"))
def test_ak14_host_request_notifies_consumer_of_accepted_blocked_producer(
    tmp_path, capsys, blocked
):
    argv = host_argv(tmp_path, "--modules", "CP-2", "--no-library")
    out = tmp_path / "out"
    for module in ("CP-0", "CP-1", "CP-1A"):
        step = launch(argv, capsys)
        assert step.code == 3, step.err
        ask = asked_of(step, out)
        assert (ask.module, ask.attempt) == (module, 1), ask.feedback
        front_matter = "---\nmodule_id: CP-1\nmodule_status: Blocked\n---\n\n"
        reply = canned(ask)
        ask.answer.write_text(
            front_matter + reply if blocked and module == "CP-1" else reply, encoding="utf-8"
        )

    step = launch(argv, capsys)
    assert step.code == 3, step.err
    consumer = asked_of(step, out)
    assert (consumer.module, consumer.attempt) == ("CP-2", 1), consumer.feedback
    accepted = {code: path.read_text(encoding="utf-8") for code, _, path in consumer.handoffs}
    assert ("module_status: Blocked\n" in accepted["CP-1"]) is blocked
    request = step.out.partition("Answer needed: CP-2, attempt 1/3\n")[2]
    lines = [line.removeprefix("Feedback:").lstrip() for line in request.splitlines()]
    notices = [line for line in lines if line.startswith("Upstream notice:")]
    assert notices == ([_notice("CP-1", True)] if blocked else [])


def test_ak_s5_h_six_headings_are_visible_without_competing_headings(dumps):
    problems = []
    for pathway, texts in dumps.items():
        for module, text in texts.items():
            head, marker, method = text.partition(METHOD_MARK)
            assert marker, (pathway, module)
            if head.count(H2_RULE) != 1:
                problems.append((pathway, module, "H2 rule missing or repeated"))
            # H2_RULE itself names the old Audit Summary as an example of demotion to H3.
            outside_rule = head.replace(H2_RULE, "", 1) + method
            problems.extend(
                (pathway, module, phrase) for phrase in OLD_H2 if phrase in outside_rule
            )
    assert problems == []


def test_ak_s5_c1_cp1_missing_value_rule_does_not_cover_every_table(dumps):
    assert "(an input is missing), in every table" not in dumps[DEEP]["CP-1"]


def test_ak_s5_c1_guard_cp1_value_cell_bullets_keep_plain_number_or_not_supplied(dumps):
    head = dumps[DEEP]["CP-1"].partition(METHOD_MARK)[0]
    headings = (
        "Chart data: leverage",
        "Chart data: interest cover",
        "Chart data: liquidity",
        "Chart data: debt maturities",
        "Chart data: revenue and EBITDA",
        "Chart data: debt stack",
        "Chart data: EBITDA bridge",
        "Net debt data",
        "Debt principal to carrying value",
        "Post-balance-sheet adjustments",
        "Pro forma interest and cover",
    )
    for heading in headings:
        (bullet,) = [line for line in head.splitlines() if line.startswith(f"- `### {heading}`")]
        assert "plain numbers" in bullet and "or `Not supplied: <reason>`" in bullet, heading
        assert "Not calculable:" not in bullet, heading


def test_ak_s5_guard_transport_rules_are_unchanged():
    assert hashlib.sha256(TRANSPORT_RULES.encode()).hexdigest() == TRANSPORT_BASE_SHA256
