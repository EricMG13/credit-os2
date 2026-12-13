"""S5 task review regressions at the instruction preparation boundary."""

import re

import pytest
from test_cpos_launch import all_instructions, context_file, issuer_folder

from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.owners import cpos_launch, cpos_launch_notice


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


def test_cp2a_opens_findings_with_its_downside_and_catalyst_views(tmp_path):
    _, instructions = all_instructions(tmp_path, "deep_credit_assessment")
    downside = instructions["CP-2A"]
    for view in ("Downside view", "Catalyst view"):
        assert f"open `## Findings` with `### {view}`" in downside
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
