"""Acceptance tests for `deploy_workflow.iq.model_call` (PR 2-5a, rows 5-A..5-C)."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_qa_s8a_status_posture import OTHER, _delivery, _report, _writes

from deploy_workflow.credit_os.source import parse_source
from deploy_workflow.iq.direction import (
    ACTION_BIAS_LABEL,
    SIZING_LABEL,
    ModelCall,
    NoModelCall,
    compare,
)


@pytest.fixture
def read_call():
    from deploy_workflow.iq.model_call import read_call as fn

    return fn


def _md(line: str, heading: str = "Action bias") -> str:
    return f"## Findings\n\n### {heading}\n\n{line}\n"


@pytest.mark.parametrize("portfolio", [False, True])
def test_5a_all_nine_action_biases_are_read(read_call, portfolio: bool) -> None:
    ow_mw = ("Add / Increase", "Overweight", "Starter Position", "Core Hold", "Neutral")
    for value in (*ow_mw, "Reduce / Trim", "Exit", "Avoid", "Underweight"):
        sections = parse_source(_md(f"Final Action Bias: {value}."))
        assert read_call(sections, portfolio=portfolio) == ModelCall(ACTION_BIAS_LABEL, value)


@pytest.mark.parametrize("word", ["Overweight", "Neutral", "Underweight"])
def test_5a_delivery_still_withholds_the_three_older_words(
    read_call, tmp_path: Path, word: str
) -> None:
    assert read_call(parse_source(_md(f"Final Action Bias: {word}.")), portfolio=False) == (
        ModelCall(ACTION_BIAS_LABEL, word)
    )
    report = _report(_delivery(tmp_path, OTHER, _writes(OTHER, "bias", word, shape="real")))
    assert report.call_withheld == "unknown_posture"
    assert report.call_withheld_reason is not None and word in report.call_withheld_reason


@pytest.mark.parametrize("value", ["Watchlist", "Requires More Work", "Strong Buy", ""])
@pytest.mark.parametrize("portfolio", [False, True])
def test_5b_non_comparable_or_unknown_action_bias_is_none(
    read_call, value: str, portfolio: bool
) -> None:
    sections = parse_source(_md(f"Final Action Bias: {value}."))
    assert read_call(sections, portfolio=portfolio) is None


@pytest.mark.parametrize("value", ["Include", "Requires More Work"])
@pytest.mark.parametrize("portfolio", [True, False])
def test_5b_sizing_only_returns_portfolio_posture_and_never_compares(
    read_call, value: str, portfolio: bool
) -> None:
    call = read_call(
        parse_source(_md(f"Final Sizing Posture: {value}.", "Portfolio posture")),
        portfolio=portfolio,
    )
    assert call == ModelCall(SIZING_LABEL, value)
    assert compare("MW", call) == NoModelCall()


def test_5b_portfolio_flag_prefers_matching_call_when_both_exist(read_call) -> None:
    sections = parse_source(
        "## Findings\n\n### Portfolio posture\n\nFinal Sizing Posture: Avoid.\n\n"
        "### Action bias\n\nFinal Action Bias: Core Hold.\n"
    )
    assert read_call(sections, portfolio=True) == ModelCall(SIZING_LABEL, "Avoid")
    assert read_call(sections, portfolio=False) == ModelCall(ACTION_BIAS_LABEL, "Core Hold")


@pytest.mark.parametrize(
    "lines",
    [
        "Final Action Bias: Core Hold.\n\nFinal Action Bias: Avoid.",
        "Final Action Bias: Watchlist.\n\nFinal Action Bias: Core Hold.",
    ],
)
def test_5b_conflicting_action_bias_lines_return_none(read_call, lines: str) -> None:
    assert read_call(parse_source(_md(lines)), portfolio=False) is None


def test_5b_conflicting_sizing_lines_return_none(read_call) -> None:
    md = _md("Final Sizing Posture: Include.\n\nFinal Sizing Posture: Avoid.", "Portfolio posture")
    assert read_call(parse_source(md), portfolio=True) is None


@pytest.mark.parametrize(
    "sections", [[], parse_source("## Findings\n\n### Action bias\n\nNo call.\n")]
)
def test_5b_empty_or_absent_call_returns_none(read_call, sections: list[dict[str, object]]) -> None:
    assert read_call(sections, portfolio=False) is None
    assert read_call(sections, portfolio=True) is None


def test_5c_duplicate_identical_lines_succeed(read_call) -> None:
    md = _md("Final Action Bias: Core Hold.\n\nFinal Action Bias: Core Hold.")
    assert read_call(parse_source(md), portfolio=False) == ModelCall(ACTION_BIAS_LABEL, "Core Hold")


def test_5c_fenced_and_outside_findings_and_basis_ignored(read_call) -> None:
    fenced = _md("```markdown\nFinal Action Bias: Core Hold.\n```")
    outside = "## Appendix\n\n### Action bias\n\nFinal Action Bias: Core Hold.\n"
    basis_only = _md("Committee notes follow.\nBasis: Final Action Bias: Avoid.")
    for md in (fenced, outside, basis_only):
        assert read_call(parse_source(md), portfolio=False) is None
    with_basis = _md("Final Action Bias: Core Hold.\nBasis: Final Action Bias: Avoid.")
    assert read_call(parse_source(with_basis), portfolio=False) == ModelCall(
        ACTION_BIAS_LABEL, "Core Hold"
    )


def test_5c_bullet_and_emphasis_stripped(read_call) -> None:
    md = _md("- Final Action Bias: **Core Hold**.")
    assert read_call(parse_source(md), portfolio=False) == ModelCall(ACTION_BIAS_LABEL, "Core Hold")


def test_5c_sizing_outside_posture_heading_and_table_blocks_ignored(read_call) -> None:
    wrong = parse_source(_md("Final Sizing Posture: Include.", "Action bias"))
    assert read_call(wrong, portfolio=True) is None
    table = (
        "## Findings\n\n### Action bias\n\n"
        "| K | V |\n| - | - |\n| C | Final Action Bias: Core Hold. |\n"
    )
    assert read_call(parse_source(table), portfolio=False) is None


def test_m1_unicode_and_form_feed_separators_do_not_split(read_call) -> None:
    for sep in ("\u2028", "\x0c"):
        md = _md(f"Committee note.{sep}Final Action Bias: Core Hold.")
        assert read_call(parse_source(md), portfolio=False) is None


def test_m2_unclosed_fence_spanning_blank_or_h3_is_ignored(read_call) -> None:
    blank = _md("```markdown\n\nFinal Action Bias: Core Hold.")
    h3 = _md("```markdown\n\n### Action bias\n\nFinal Action Bias: Core Hold.", "Summary")
    for md in (blank, h3):
        assert read_call(parse_source(md), portfolio=False) is None


def test_m3_h4_subsections_orphan_and_heading_whitespace(read_call) -> None:
    conflict = _md("Final Action Bias: Core Hold.\n\n#### Dissent\n\nFinal Action Bias: Avoid.")
    assert read_call(parse_source(conflict), portfolio=False) is None
    orphan = "## Findings\n\n#### Orphan\n\nFinal Action Bias: Core Hold.\n"
    assert read_call(parse_source(orphan), portfolio=False) is None
    ws = "## Findings \n\n### Portfolio posture \n\nFinal Sizing Posture: Include.\n"
    assert read_call(parse_source(ws), portfolio=True) == ModelCall(SIZING_LABEL, "Include")


def test_m2_r1_fenced_headings_and_empty_h3(read_call) -> None:
    for fence, tail in (("```", "```\n"), ("  ```", "")):
        spoof = (
            f"## Summary\n\n{fence}\n## Findings\n\n### Action bias\n"
            f"{fence}\nFinal Action Bias: Core Hold.\n{tail}"
        )
        assert read_call(parse_source(spoof), portfolio=False) is None
        masked = (
            "## Findings\n\n### Action bias\n\nFinal Action Bias: Core Hold.\n\n"
            f"{fence}\n## Gaps\n{fence}\nFinal Action Bias: Avoid.\n{tail}"
        )
        assert read_call(parse_source(masked), portfolio=False) is None
    empty = read_call(parse_source(_md("Final Action Bias: Core Hold.", " ")), portfolio=False)
    assert empty == ModelCall(ACTION_BIAS_LABEL, "Core Hold")


def test_m2_r2_reopened_fence_and_single_space_headings(read_call) -> None:
    b, p, pp = "Final Action Bias:", "Final Sizing Posture:", "Portfolio posture"
    hold, inc = ModelCall(ACTION_BIAS_LABEL, "Core Hold"), ModelCall(SIZING_LABEL, "Include")
    cases = [
        (_md(f"### \n\n{p} Include.", pp), True, None),
        (_md(f"## \n\n{b} Core Hold."), False, None),
        (_md(f"# \n\n{b} Core Hold."), False, None),
        (_md(f"```\nx\n```md\n<!--\n{b} Core Hold.\n-->\n```"), False, None),
        (_md(f"``` <!--\nx\n```\n{b} Core Hold."), False, None),
        (_md(f"```\nx\n```md\n## Findings \n### {pp} \n{p} Include.\n```"), True, inc),
    ]
    for op in ("```", "  ```"):
        r = f"{op}\nx\n```md\n"
        cases.append((_md(f"{r}## Gaps\n{b} Core Hold.\n```"), False, None))
        cases.append((_md(f"{r}### Action bias\n{p} Include.\n```", pp), True, None))
        kept = f"## Summary\n\n{r}## Findings\n### Action bias\n{b} Core Hold.\n```\n"
        cases.append((kept, False, hold))
        cases.append((_md(f"{b} Core Hold.\n\n{r}## Gaps\n{b} Avoid.\n```"), False, hold))
    for md, port, exp in cases:
        assert read_call(parse_source(md), portfolio=port) == exp
