"""D999 (B2 of `S6-D995-OPTION-B.md`): CP-2G's `rate_increase` is the part of CP-2A's Downside
cash-interest increase k that is not already scheduled, g: (1 + k) / (1 + g) - 1, within 0.0001.
Every expected figure is worked by hand from the AK-28 fixture (F = first-year cash interest
before the shock = 24,880 x 0.0613 = 1,525.144) and shown in the test's docstring; none is read
back from production code. A refusal's message is asserted on its literal fixed line and the
figure it gives (the words "`rate_increase` should be <rate>", with the rate to six decimals at
most, trailing zeros dropped and `0` for zero), and on key words for the rest."""

import json
import logging
from pathlib import Path
from typing import Any

import pytest
from test_qa_s6_rows import (
    BRACKETED,
    HEADING,
    L1,
    L2,
    L3,
    L4,
    MARKED,
    UNMARKED,
    _ak28,
    _ak28_cp1,
    _cp2a,
    _join,
    _replace_once,
    _split,
    _task,
)

from deploy_workflow.owners import cpos_launch_prompts as prompts
from deploy_workflow.owners.cpos_launch import _forecast_issues

DOWNSIDE_6 = {
    "| FY2025 | Downside | 8,734.0 | 3,355.3 | 38.42% | 876.4 | 262.0 | 614.4 | Synthetic |": (
        "| FY2025 | Downside | 8,734.0 | 3,355.3 | 38.42% | 813.7 | 262.0 | 551.7 | Synthetic |"
    ),
    "| FY2026 | Downside | 9,345.4 | 3,590.1 | 38.42% | 1,046.4 | 280.4 | 766.0 | Synthetic |": (
        "| FY2026 | Downside | 9,345.4 | 3,590.1 | 38.42% | 989.8 | 280.4 | 709.5 | Synthetic |"
    ),
    "| FY2027 | Downside | 9,906.1 | 3,805.5 | 38.42% | 1,202.4 | 297.2 | 905.2 | Synthetic |": (
        "| FY2027 | Downside | 9,906.1 | 3,805.5 | 38.42% | 1,151.8 | 297.2 | 854.7 | Synthetic |"
    ),
    "| FY2025 | Downside | 24,880 / 6,261 | 0 | 93 | 1,554.0 | 24,787 / 2,434.4 | 2,961.4 |": (
        "| FY2025 | Downside | 24,880 / 6,261 | 0 | 93 | 1,616.7 | 24,787 / 2,371.7 | 2,898.7 |"
    ),
    "| FY2026 | Downside | 24,787 / 2,434.4 | 0 | 92 | 1,554.0 | 24,695 / 3,108.4 | 3,635.4 |": (
        "| FY2026 | Downside | 24,787 / 2,371.7 | 0 | 92 | 1,610.6 | 24,695 / 2,989.1 | 3,516.1 |"
    ),
    "| FY2027 | Downside | 24,695 / 3,108.4 | 0 | 92 | 1,554.0 | 24,603 / 3,921.6 | 4,448.6 |": (
        "| FY2027 | Downside | 24,695 / 2,989.1 | 0 | 92 | 1,604.6 | 24,603 / 3,751.8 | 4,278.8 |"
    ),
    "| FY2025 | Downside | 7.39x / 6.66x | 2.16x | 2.48% |": (
        "| FY2025 | Downside | 7.39x / 6.68x | 2.08x | 2.23% |"
    ),
    "| FY2026 | Downside | 6.88x / 6.01x | 2.31x | 3.10% |": (
        "| FY2026 | Downside | 6.88x / 6.05x | 2.23x | 2.87% |"
    ),
    "| FY2027 | Downside | 6.47x / 5.43x | 2.45x | 3.68% |": (
        "| FY2027 | Downside | 6.47x / 5.48x | 2.37x | 3.47% |"
    ),
}


def _downside_at_6_percent(text: str) -> str:
    """The retained Downside rows with the interest at k = 0.06, g = 0 (rate 0.06), by hand.

    EBITDA is revenue x 0.4802 x 0.8 (3,355.3, 3,590.1, 3,805.5). Interest is opening debt x
    0.0613 x 1.06: 24,880 -> 1,616.7; 24,787 -> 1,610.6; 24,695 -> 1,604.6. CFO is EBITDA less
    interest less revenue x 0.1059; FCF less revenue x 0.03:
    FY2025 CFO 813.7, FCF 551.7; FY2026 989.8, 709.5; FY2027 1,151.8, 854.7.
    Cash starts at 6,261 and adds FCF less repayments (93, 92, 92) and dividends (4,348, 0, 0):
    2,371.7; 2,989.1; 3,751.8. Liquidity adds the printed 527: 2,898.7; 3,516.1; 4,278.8.
    Coverage is EBITDA / interest: 2.08x, 2.23x, 2.37x. FCF / closing debt: 2.23%, 2.87%, 3.47%.
    Net leverage is (closing debt - closing cash) / EBITDA: 6.68x, 6.05x, 5.48x."""
    for old, new in DOWNSIDE_6.items():
        text = _replace_once(text, old, new)
    return text


def _run(
    tmp_path: Path, *, k: str, g: str | None, rate: str, limit: str | None, **more: Any
) -> tuple[str, ...]:
    """AK-28 with CP-2A's Downside row (`decline`, k, g), the block's `rate_increase` and
    first `scope_limits` line as named, through `_forecast_issues`. `more` may name `base`
    (default "1525.1"), `decline` ("0.2000"), `instructions` (the rows marker), `cp1`, `text`
    (the whole block, instead of AK-28's) and `edit` (a change to the parsed inputs block)."""
    text = more.get("text") or _ak28(more.get("base", "1525.1"), rate, limit=limit)
    if more.get("edit") is not None:
        text = _edited(text, more["edit"])
    handoff = more.get("cp2a") or _cp2a(more.get("decline", "0.2000"), k, g)
    source = more.get("cp1") or _ak28_cp1()
    task = _task(tmp_path, more.get("instructions", MARKED), source, handoff)
    return _forecast_issues(task, text)


def _edited(text: str, edit: Any) -> str:
    head, fenced = text.split(HEADING, 1)
    block = json.loads(fenced.split("```")[1].removeprefix("json"))
    edit(block)
    return _join(head.removeprefix("## Findings\n"), block)


def _rate(issues: tuple[str, ...]) -> list[str]:
    return [i for i in issues if "`rate_increase`" in i]


def _line(issues: tuple[str, ...]) -> list[str]:
    return [i for i in issues if "scope_limits" in i]


def _refused_rate(issues: tuple[str, ...], should_be: str) -> None:
    (issue,) = _rate(issues)
    assert f"`rate_increase` should be {should_be}" in issue


def _first_year_interest(issues: tuple[str, ...], want: str) -> None:
    """The retained FY2025 Downside interest cell is 1,554.0; Python's figure is `want`."""
    assert any(f"FY2025 Downside interest 1,554.0 against {want}" in i for i in issues)


def test_r2_rate_equal_to_k_when_part_of_k_is_scheduled_is_refused(tmp_path: Path) -> None:
    """k 0.3420, g 0.3170, rate 0.3420, L1. 1.3420 / 1.3170 - 1 = 0.018983 (0.0189827...)."""
    issues = _run(tmp_path, k="0.3420", g="0.3170", rate="0.3420", limit=L1)
    _refused_rate(issues, "0.018983")
    assert not _line(issues)


def test_r3_k_with_nothing_scheduled_applies_whole_and_the_rows_follow(tmp_path: Path) -> None:
    """k 0.06, g 0, rate 0.06, L1: 1,525.144 x 1.06 = 1,616.65 -> 1,616.7. With the Downside
    cells of `_downside_at_6_percent` the answer has no issue at all."""
    text = _downside_at_6_percent(_ak28("1525.1", "0.06", limit=L1))
    assert _run(tmp_path, k="0.06", g="0", rate="0.06", limit=L1, text=text) == ()


def test_r3b_the_old_rules_rate_is_refused_when_nothing_is_scheduled(tmp_path: Path) -> None:
    """k 0.06, g 0, rate 0.0181 (the old rule's shape): the rule gives (1.06 / 1) - 1 = 0.06."""
    issues = _run(tmp_path, k="0.06", g="0", rate="0.0181", limit=L1)
    _refused_rate(issues, "0.06")


def test_r4_all_of_k_scheduled_adds_no_stress_and_the_decline_is_still_checked(
    tmp_path: Path,
) -> None:
    """k 0.3161, g 0.3161, rate 0, L2: 1.3161 / 1.3161 - 1 = 0, so the first interest is
    1,525.144 -> 1,525.1. A decline the CP-2A row does not state (0.3) is still refused."""
    issues = _run(tmp_path, k="0.3161", g="0.3161", rate="0", limit=L2)
    assert not _rate(issues) and not _line(issues)
    _first_year_interest(issues, "1,525.1")
    text = _replace_once(
        _ak28("1525.1", "0", limit=L2), '"ebitda_decline": "0.2000"', '"ebitda_decline": "0.3"'
    )
    wrong = _run(tmp_path, k="0.3161", g="0.3161", rate="0", limit=L2, text=text)
    assert any("ebitda_decline" in i and "0.3" in i and "0.2000" in i for i in wrong)


def test_r5_rate_equal_to_k_when_all_of_k_is_scheduled_is_refused(tmp_path: Path) -> None:
    """k 0.3161, g 0.3161, rate 0.3161, L2: the rule gives 0."""
    issues = _run(tmp_path, k="0.3161", g="0.3161", rate="0.3161", limit=L2)
    _refused_rate(issues, "0")


@pytest.mark.parametrize(
    "case",  # k, g, the right rate, a wrong rate, the figure the refusal gives, first interest
    [
        ("0.05", "0", "0.05", "0.0096", "0.05", "1,601.4"),
        ("0.20", "0", "0.20", "0.0909", "0.2", "1,830.2"),
        ("0.32", "0.10", "0.20", "0.32", "0.2", "1,830.2"),
        ("0.32", "0.10", "0.20", "0", "0.2", "1,830.2"),
    ],
    ids=["r6-5pc", "r7-20pc", "r8-mixed-wrong-k", "r8-mixed-wrong-zero"],
)
def test_r6_to_r8_the_rule_over_a_drop_a_step_up_and_a_mix(
    tmp_path: Path, case: tuple[str, ...]
) -> None:
    """R6: 0.05 / 0, 1,525.144 x 1.05 = 1,601.4 (rate 0.0096 refused, should be 0.05).
    R7: 0.20 / 0, 1,525.144 x 1.20 = 1,830.17 -> 1,830.2 (0.0909 refused, should be 0.2).
    R8: 1.32 / 1.10 = 1.20 exactly, so rate 0.20 and 1,830.2 (0.32 and 0 refused, should be 0.2)."""
    k, g, right, wrong, should_be, interest = case
    good = _run(tmp_path, k=k, g=g, rate=right, limit=L1)
    assert not _rate(good) and not _line(good)
    _first_year_interest(good, interest)
    _refused_rate(_run(tmp_path, k=k, g=g, rate=wrong, limit=L1), should_be)


@pytest.mark.parametrize(
    ("rate", "accepted"),
    [("0.1999", True), ("0.2001", True), ("0.1998", False), ("0.2002", False)],
)
def test_r9_the_rate_is_compared_within_0001(tmp_path: Path, rate: str, accepted: bool) -> None:
    """k 0.32, g 0.10: 1.32 / 1.10 - 1 = 0.2; 0.1999 and 0.2001 are 0.0001 away (accepted),
    0.1998 and 0.2002 are 0.0002 away (refused, should be 0.2)."""
    issues = _run(tmp_path, k="0.32", g="0.10", rate=rate, limit=L1)
    if accepted:
        assert not _rate(issues)
    else:
        _refused_rate(issues, "0.2")


def test_r10_no_interest_stress_asked_needs_no_line(tmp_path: Path) -> None:
    """k 0, g 0, rate 0, scope_limits left as the fixture has it (no L1, L2 or L3): the first
    interest is 1,525.144 -> 1,525.1 and nothing is refused for the rate or the line."""
    issues = _run(tmp_path, k="0", g="0", rate="0", limit=None)
    assert not _rate(issues) and not _line(issues)
    _first_year_interest(issues, "1,525.1")


def test_r11_a_cp2a_without_g_gives_k_whole_with_l3(tmp_path: Path) -> None:
    """No g column, k 0.06, rate 0.06, L3: accepted. The Downside rows are those of R3."""
    text = _downside_at_6_percent(_ak28("1525.1", "0.06", limit=L3))
    assert _run(tmp_path, k="0.06", g=None, rate="0.06", limit=L3, text=text) == ()


@pytest.mark.parametrize("limit", [None, L1], ids=["fixture-line", "l1"])
def test_r12_a_cp2a_without_g_asks_for_l3(tmp_path: Path, limit: str | None) -> None:
    """As R11 without L3 (the fixture's own first line) or with L1: the refusal quotes L3."""
    issues = _run(tmp_path, k="0.06", g=None, rate="0.06", limit=limit)
    assert any(L3 in i and "scope_limits" in i for i in issues)
    assert not _rate(issues)


def test_r13_a_cp2a_without_g_gives_k_whole(tmp_path: Path) -> None:
    """No g column, k 0.06, rate 0, L3: the rate is k, 0.06."""
    _refused_rate(_run(tmp_path, k="0.06", g=None, rate="0", limit=L3), "0.06")


@pytest.mark.parametrize(
    "case",  # k, g, the rate, the line the block has, the line the refusal asks for
    [
        ("0.3420", "0.3170", "0.01895", L2, L1),
        ("0.3161", "0.3161", "0", L1, L2),
    ],
    ids=["r1-with-l2", "r4-with-l1"],
)
def test_r14_the_wrong_fixed_line_is_refused_and_the_right_one_asked_for(
    tmp_path: Path, case: tuple[str, ...]
) -> None:
    """R1 with L2, and R4 with L1: the rate is right, the line is not."""
    k, g, rate, have, want = case
    issues = _run(tmp_path, k=k, g=g, rate=rate, limit=have)
    assert not _rate(issues)
    (issue,) = _line(issues)
    assert want in issue and have not in issue


def _cp1_in_thousands() -> str:
    """CP-1 printing AK-28's ten base cells times 1,000 under their own row labels, FY2024."""
    _, inputs = _split("ak28_cp2g.md")
    rows = []
    for key, cell in inputs["base"].items():
        printed = f"{int(cell['amount']) * 1000:,}"
        rows.append(
            f"| {cell['row']} | {f'({printed})' if key in BRACKETED else printed} | USD thousands |"
        )
    return "\n".join(["| Line item | FY2024 | Unit |", "| --- | --- | --- |", *rows, ""])


def _in_thousands(block: dict[str, Any]) -> None:
    block.update(scale=1000, currency="USD")
    for operand in block["base"].values():
        operand["amount"] = str(int(operand["amount"]) * 1000)
    for case in ("base_drivers", "upside_drivers"):
        for driver in ("dividends", "debt_repayment"):
            if driver in (block[case] or {}):
                values = block[case][driver]["values"]
                values[:] = [None if v is None else str(int(v) * 1000) for v in values]
    block["downside_shock"]["rate_increase_base"] = "1525144"


def test_r16_the_rule_holds_in_a_block_in_thousands(tmp_path: Path) -> None:
    """R3 in thousands: F = 24,880,000 x 0.0613 = 1,525,144, k 0.06, g 0, rate 0.06, L1, so no
    refusal for the rate, the line or the base; rate 0.0181 is refused (should be 0.06)."""
    text = _ak28("1525.1", "0.06", limit=L1)
    thousands = {"text": text, "edit": _in_thousands, "cp1": _cp1_in_thousands()}
    issues = _run(tmp_path, k="0.06", g="0", rate="0.06", limit=L1, **thousands)
    assert not [i for i in issues if "rate_increase" in i or "scope_limits" in i]
    assert not [i for i in issues if "CP-1" in i]
    wrong = _ak28("1525.1", "0.0181", limit=L1)
    thousands = {"text": wrong, "edit": _in_thousands, "cp1": _cp1_in_thousands()}
    _refused_rate(_run(tmp_path, k="0.06", g="0", rate="0.0181", limit=L1, **thousands), "0.06")


def _margin_driver(values: list[str]) -> Any:
    def edit(block: dict[str, Any]) -> None:
        block["downside_drivers"] = {
            "ebitda_margin": {
                "values": values,
                "category": "Analyst Interpretation",
                "rationale": "Synthetic case assumption.",
                "limitation": "Synthetic case assumption.",
            }
        }

    return edit


def _twice(issues: tuple[str, ...]) -> list[str]:
    return [i for i in issues if "twice" in i]


def test_r17_a_downside_margin_already_lowered_by_the_decline_is_refused(tmp_path: Path) -> None:
    """Base margin 0.4802 x (1 - 0.2) = 0.38416; `downside_drivers.ebitda_margin` 0.3842 in
    each of the three years is within 0.0001 of it while `ebitda_decline` 0.2 is stated, so
    EBITDA is lowered twice. The refusal names `downside_drivers` and `ebitda_margin`."""
    edit = _margin_driver(["0.3842"] * 3)
    issues = _run(tmp_path, k="0.06", g="0", rate="0.06", limit=L1, edit=edit)
    (issue,) = _twice(issues)
    assert "downside_drivers" in issue and "ebitda_margin" in issue


def test_r17b_a_margin_equal_to_base_with_no_decline_counts_nothing_twice(tmp_path: Path) -> None:
    """`ebitda_decline` 0 and the downside margin equal to the base 0.4802: 0.4802 x (1 - 0) is
    0.4802, so nothing is lowered twice."""
    text = _replace_once(
        _ak28("1525.1", "0.06", limit=L1), '"ebitda_decline": "0.2000"', '"ebitda_decline": "0"'
    )
    edit = _margin_driver(["0.4802"] * 3)
    issues = _run(
        tmp_path, k="0.06", g="0", rate="0.06", limit=L1, decline="0", text=text, edit=edit
    )
    assert not _twice(issues)


def test_r17c_a_margin_lowered_in_only_one_year_is_not_refused_for_it(tmp_path: Path) -> None:
    """Named limit: 0.3842 in FY2025 only, 0.4802 after, decline 0.2. The rule asks every year."""
    edit = _margin_driver(["0.3842", "0.4802", "0.4802"])
    issues = _run(tmp_path, k="0.06", g="0", rate="0.06", limit=L1, edit=edit)
    assert not _twice(issues)


def test_r18_any_other_lower_margin_is_a_named_limit(tmp_path: Path) -> None:
    """Named limit: 0.4500 is not 0.38416 within 0.0001, so it is not refused for it."""
    edit = _margin_driver(["0.4500"] * 3)
    issues = _run(tmp_path, k="0.06", g="0", rate="0.06", limit=L1, edit=edit)
    assert not _twice(issues)


def test_r19_instructions_without_the_rows_marker_keep_their_verdicts(tmp_path: Path) -> None:
    """The older instructions ask for none of this: rate 0.3420 copies CP-2A's k, and no line,
    rate rule or `rate_increase` should-be figure is asked for."""
    issues = _run(
        tmp_path, k="0.3420", g="0.3170", rate="0.3420", limit=None, instructions=UNMARKED
    )
    assert not [i for i in issues if "scope_limits" in i or "`rate_increase` should be" in i]
    assert not [i for i in issues if "rate_increase_base" in i]


def test_r20_cp2a_not_sent_is_logged_and_not_refused(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """CP-2A is not sent, so there is no k or g: nothing is refused for the rate or the line."""
    task = _task(tmp_path, MARKED, _ak28_cp1(), None)
    with caplog.at_level(logging.WARNING):
        issues = _forecast_issues(task, _ak28("1525.1", "0.06"))
    assert not _rate(issues) and not _line(issues)
    assert any(r.levelno == logging.WARNING and "CP-2A" in r.getMessage() for r in caplog.records)


_T2DS1_HEAD = "## Findings\n\n<!-- table-id: T2DS.1 -->\n"
UNREADABLE = {
    "a-no-designation-column": (
        _T2DS1_HEAD + "| Scenario ID | Name | EBITDA decline s | Cash-interest increase k | "
        "Scheduled Part g |\n"
        "|---|---|---|---|---|\n| s00 | Control | 0 | 0 | 0 |\n"
        "| s02 | Severe | 0.2000 | 0.06 | 0 |\n"
    ),
    "b-two-downside-rows": _cp2a("0.2000", "0.06", "0")
    + "| s03 | Tail | Downside | 0.3000 | 0.08 | 0 |\n",
    "c-k-reads-n/a": _cp2a("0.2000", "n/a", "0"),
    "d-two-downside-rows-each-with-g": _cp2a("0.2000", "0.06", "0.05")
    + "| s03 | Tail | Downside | 0.3000 | 0.08 | 0.02 |\n",
}
# The unread-row line (Neon review): where CP-2A is sent but its Downside row cannot be read, the
# first `scope_limits` line is this one, and no longer L3 (which is for a readable row with no g).
UNCHECKED = "The downside's interest was not checked against the stress case."


@pytest.mark.parametrize("name", sorted(UNREADABLE))
def test_r21_a_downside_row_that_cannot_be_read_still_discloses_the_unchecked_stress(
    tmp_path: Path, name: str
) -> None:
    """CP-2A is sent but its Downside row cannot be read (a: no `Designation` column; b: two
    `Downside` rows; c: k reads `n/a`; d: two `Downside` rows, each with a stated g), so the
    stress cannot be checked. With `rate_increase` 0.06 and no first line the answer is sent back
    asking for UNCHECKED; with UNCHECKED there is no rate and no line issue; L3 in its place is
    refused (UNCHECKED asked for). D1043: the same holds with `rate_increase` 0, whatever it is."""
    cp2a = UNREADABLE[name]
    bare = _run(tmp_path, k="0.06", g="0", rate="0.06", limit=None, cp2a=cp2a)
    assert any(UNCHECKED in i and "scope_limits" in i for i in bare)
    told = _run(tmp_path, k="0.06", g="0", rate="0.06", limit=UNCHECKED, cp2a=cp2a)
    assert not _rate(told) and not _line(told)
    wrong = _run(tmp_path, k="0.06", g="0", rate="0.06", limit=L3, cp2a=cp2a)
    (issue,) = _line(wrong)
    assert UNCHECKED in issue and L3 not in issue


@pytest.mark.parametrize("name", sorted(UNREADABLE))
def test_r21b_rate_increase_zero_with_an_unreadable_row_asks_for_the_unchecked_line(
    tmp_path: Path, name: str
) -> None:
    """D1043, row 1 of the table: with `rate_increase` 0 and a Downside row that cannot be read
    the stress was still not checked. No first line: UNCHECKED is asked for. Each other fixed line
    in its place (L1, L2, L3, L4) is refused and UNCHECKED asked for. UNCHECKED: accepted."""
    cp2a = UNREADABLE[name]
    _asks_only(_run(tmp_path, k="0.06", g="0", rate="0", limit=None, cp2a=cp2a), UNCHECKED)
    for other in (L1, L2, L3, L4):
        issues = _run(tmp_path, k="0.06", g="0", rate="0", limit=other, cp2a=cp2a)
        _asks_only(issues, UNCHECKED)
    _accepts(_run(tmp_path, k="0.06", g="0", rate="0", limit=UNCHECKED, cp2a=cp2a))


# --- Which first line applies (S6-D995-OPTION-B.md, "which first line applies") -----------------
# R is the block's `base.interest` (AK-28: 1,158), F its `rate_increase_base` (1525.1; Python's
# own figure is 1,525.144), k is 0.3420 unless a test says otherwise. Row 4 asks for L4 where g is
# above 0 and F is below R x (1 + g) by more than 0.0001 x R (0.1158 on R 1,158). Every figure
# below is worked by hand; the rate is (1 + k) / (1 + g) - 1 to six decimals.


def _interest_is(amount: str) -> dict[str, Any]:
    """`_run` keywords making the block's `base.interest` and CP-1's cell both `amount`."""
    printed = f"({int(amount):,})"
    return {
        "edit": lambda block: block["base"]["interest"].update(amount=amount),
        "cp1": _ak28_cp1().replace("(1,158)", printed),
    }


def _lines(issues: tuple[str, ...]) -> list[str]:
    return [i for i in issues if "as the first line of `scope_limits`" in i]


def _asks_only(issues: tuple[str, ...], want: str) -> None:
    """Exactly one line issue, it quotes `want` and none of the other fixed lines."""
    (issue,) = _lines(issues)
    assert want in issue
    assert not [other for other in (L1, L2, L3, L4, UNCHECKED) if other != want and other in issue]


def _accepts(issues: tuple[str, ...]) -> None:
    assert not _rate(issues) and not _lines(issues)


def _three(
    tmp_path: Path, lines: tuple[str, ...], *, k: str, g: str, rate: str, **more: Any
) -> None:
    """`lines` is the line wanted, then the others. With no first line the wanted one is asked
    for; written, nothing is refused for the rate or the line; each other line in its place is
    refused and the wanted one asked for again."""
    want, others = lines[0], lines[1:]
    _asks_only(_run(tmp_path, k=k, g=g, rate=rate, limit=None, **more), want)
    _accepts(_run(tmp_path, k=k, g=g, rate=rate, limit=want, **more))
    for other in others:
        _asks_only(_run(tmp_path, k=k, g=g, rate=rate, limit=other, **more), want)


@pytest.mark.parametrize(
    ("g", "rate"),
    [("0.3200", "0.016667"), ("0.3172", "0.018828")],
    ids=["well-below", "just-beyond-the-tolerance"],
)
def test_o1_f_below_r_x_1_plus_g_asks_row_4_and_refuses_rows_5_and_6(
    tmp_path: Path, g: str, rate: str
) -> None:
    """R 1,158, F 1525.1, k 0.3420. g 0.3200: R x 1.3200 = 1,528.56, F is 3.46 below it, the
    tolerance is 0.0001 x 1,158 = 0.1158; rate 1.3420 / 1.3200 - 1 = 0.016667. g 0.3172:
    R x 1.3172 = 1,525.3176, F is 0.2176 below (Python's 1,525.144: 0.1736), more than 0.1158;
    rate 1.3420 / 1.3172 - 1 = 0.018828. Row 4's line is asked for, accepted when written, and
    the lines of row 6 (g below k) and row 5 are refused in its place."""
    _three(tmp_path, (L4, L1, L2, L3), k="0.3420", g=g, rate=rate)


@pytest.mark.parametrize(
    "case",  # g, R, F, rate
    [
        ("0.3170", "1158", "1525.1", "0.018983"),
        ("0.3171", "1158", "1525.1", "0.018905"),
        ("0.2710", "1200", "1525.2", "0.055862"),
    ],
    ids=["just-above", "just-inside-the-tolerance", "at"],
)
def test_o2_f_at_just_above_or_just_inside_below_r_x_1_plus_g_is_row_6(
    tmp_path: Path, case: tuple[str, ...]
) -> None:
    """k 0.3420. Above: g 0.3170, R 1,158: R x 1.3170 = 1,525.086, F 1525.1 is 0.014 above it
    (rate 0.018983). Inside: g 0.3171: R x 1.3171 = 1,525.2018, F is 0.1018 below it, within the
    tolerance 0.1158 (Python's 1,525.144 is 0.0578 below; rate 1.3420 / 1.3171 - 1 = 0.018905).
    At: R 1,200, g 0.2710: R x 1.2710 = 1,525.2 exactly, F 1525.2 (Python's 1,525.144 is 0.056
    below, tolerance 0.12; rate 1.3420 / 1.2710 - 1 = 0.055862). Row 6's line is accepted and
    row 4's is refused in its place."""
    g, r, base, rate = case
    more = {"base": base, **_interest_is(r)}
    _accepts(_run(tmp_path, k="0.3420", g=g, rate=rate, limit=L1, **more))
    _asks_only(_run(tmp_path, k="0.3420", g=g, rate=rate, limit=L4, **more), L1)


def test_o3_g_equal_to_k_with_f_too_low_is_row_4_not_row_5(tmp_path: Path) -> None:
    """k = g = 0.3420, rate 0. R 1,158 x 1.3420 = 1,554.036, F 1525.1 is 28.9 below it, so
    "already in this forecast" (row 5) would be false: row 4's line is asked for and row 5's
    (L2) is refused in its place."""
    _three(tmp_path, (L4, L2, L1), k="0.3420", g="0.3420", rate="0")


def test_o4_debt_repaid_early_lowers_f_but_the_scheduled_change_is_in_the_forecast(
    tmp_path: Path,
) -> None:
    """R 1,200, g 0.3170: R x 1.3170 = 1,580.4. CP-2G's forecast carries the scheduled change and
    also repays debt early, so its F is 1525.2, 55.2 below 1,580.4 (tolerance 0.12). Its interest
    is right, yet row 4 is still asked for, which is why the line says "may be too low"."""
    _three(
        tmp_path, (L4, L1), k="0.3420", g="0.3170", rate="0.018983", base="1525.2",
        **_interest_is("1200"),
    )  # fmt: skip


def test_o5_known_limit_new_debt_hides_a_scheduled_change_left_out(tmp_path: Path) -> None:
    """KNOWN LIMIT, not a wanted behaviour. R 1,000, g 0.3000, rate 1.3420 / 1.3000 - 1 =
    0.032308. CP-2G left the scheduled change out, but new debt lifts F to 1525.1, above
    R x 1.3000 = 1,300, so row 4 does not fire and row 6's line is accepted. The reader is not
    told the downside's interest may be too low."""
    more = _interest_is("1000")
    _accepts(_run(tmp_path, k="0.3420", g="0.3000", rate="0.032308", limit=L1, **more))
    _asks_only(_run(tmp_path, k="0.3420", g="0.3000", rate="0.032308", limit=L4, **more), L1)


def test_o6_r_zero_or_missing_skips_row_4_and_rows_5_and_6_decide(tmp_path: Path) -> None:
    """R 0: R x (1 + g) = 0, no F is below it. R missing (amount null, no row, period or
    column, a reason; CP-1 prints Not stated): the same. With g 0.3170 (below k 0.3420) row 6
    decides, with g = k = 0.3420 (rate 0) row 5. Both blocks reach the line check (the other
    issue they raise is the retained rows differing from the changed forecast, not a line)."""
    cp1 = _ak28_cp1()
    zero = {
        "edit": lambda block: block["base"]["interest"].update(amount="0"),
        "cp1": cp1.replace("(1,158)", "(0)"),
    }
    missing = {
        "edit": lambda block: block["base"].update(
            interest={"amount": None, "reason": "Not stated", "row": None, "period": None}
        ),
        "cp1": cp1.replace("(1,158)", "Not stated"),
    }
    for more in (zero, missing):
        _accepts(_run(tmp_path, k="0.3420", g="0.3170", rate="0.018983", limit=L1, **more))
        _asks_only(_run(tmp_path, k="0.3420", g="0.3170", rate="0.018983", limit=L4, **more), L1)
        _accepts(_run(tmp_path, k="0.3420", g="0.3420", rate="0", limit=L2, **more))
        _asks_only(_run(tmp_path, k="0.3420", g="0.3420", rate="0", limit=L4, **more), L2)


def test_o7_f_zero_is_refused_before_any_line_is_asked(tmp_path: Path) -> None:
    """ACTUAL BEHAVIOUR, asserted as found: a stated `rate_increase_base` 0 differs from this
    forecast's own first-year interest (1,525.1), so the base check refuses it and the rate and
    line checks do not run (no `scope_limits` issue, whichever first line the block has). This
    only shows a stated 0 against a forecast whose interest is about 1,525; for a forecast whose
    own interest is 0 see `test_o7b`."""
    for limit in (None, L1, L4):
        issues = _run(tmp_path, k="0.3420", g="0.3170", rate="0.018983", limit=limit, base="0")
        assert any("`rate_increase_base`" in i and "differs" in i for i in issues)
        assert not _rate(issues) and not _lines(issues)


def _interest_rate_zero(block: dict[str, Any]) -> None:
    block["base_drivers"]["interest_rate"]["values"] = ["0", "0", "0"]


def test_o7b_a_forecast_whose_own_first_year_interest_is_zero(tmp_path: Path) -> None:
    """The base `interest_rate` driver 0 and `rate_increase_base` "0", R 1,158 above 0, g 0.3170
    above 0, k 0.3420. ACTUAL BEHAVIOUR: F = 0 is accepted as the base (it equals the forecast's
    own 0), and F 0 is below R x 1.3170 by more than 0.0001 x R, so row 4's line L4 is asked for;
    L1 in its place is refused; L4 is accepted. The rows differ from the real forecast's rows
    (interest 0), which is another issue and is not asserted here."""
    more = {"base": "0", "edit": _interest_rate_zero}
    run = {"k": "0.3420", "g": "0.3170", "rate": "0.018983", **more}
    _asks_only(_run(tmp_path, limit=None, **run), L4)
    _asks_only(_run(tmp_path, limit=L1, **run), L4)
    told = _run(tmp_path, limit=L4, **run)
    assert not _rate(told) and not _lines(told)
    assert not any("`rate_increase_base`" in i and "differs" in i for i in told)


@pytest.mark.parametrize("name", ["a-no-designation-column", "b-two-downside-rows"])
def test_o8_unreadable_row_with_f_too_low_gives_row_1(tmp_path: Path, name: str) -> None:
    """R 2,000 and F 1525.1 (R x 1.05 = 2,100 would put F 575 below): the row cannot be read, so
    row 1's line (UNCHECKED) is what is asked for and accepted, and row 4's is refused."""
    more = {"cp2a": UNREADABLE[name], **_interest_is("2000")}
    _accepts(_run(tmp_path, k="0.06", g="0.05", rate="0.06", limit=UNCHECKED, **more))
    _asks_only(_run(tmp_path, k="0.06", g="0.05", rate="0.06", limit=L4, **more), UNCHECKED)


def test_o9_k_of_zero_gives_no_line_even_with_f_below_r(tmp_path: Path) -> None:
    """k 0, g 0, rate 0, R 2,000 above F 1525.1: row 2, so no line is asked for, bare or with
    any of the fixed lines (row 4 needs g above 0 and g cannot exceed k)."""
    for limit in (None, L1, L4):
        issues = _run(tmp_path, k="0", g="0", rate="0", limit=limit, **_interest_is("2000"))
        assert not _rate(issues) and not _lines(issues)


@pytest.mark.parametrize("g", [None, "n/a", "0.40"], ids=["no-column", "not-a-fraction", "above-k"])
def test_o10_g_not_usable_with_f_too_low_gives_row_3(tmp_path: Path, g: str | None) -> None:
    """k 0.3420 applies whole (rate 0.3420); R 2,000 is above F 1525.1. g is absent, `n/a` or
    0.40 (above k): not usable, so row 3's line (L3) is asked for, and row 4's is refused."""
    more = _interest_is("2000")
    _accepts(_run(tmp_path, k="0.3420", g=g, rate="0.3420", limit=L3, **more))
    _asks_only(_run(tmp_path, k="0.3420", g=g, rate="0.3420", limit=L4, **more), L3)


@pytest.mark.parametrize(
    ("g", "want", "rate"),
    [("0.3200", L4, "0.016667"), ("0.3172", L4, "0.018828"), ("0.3171", L1, "0.018905")],
    ids=["well-below", "just-beyond", "just-inside"],
)
def test_o11_the_order_holds_in_a_block_in_thousands(
    tmp_path: Path, g: str, want: str, rate: str
) -> None:
    """The block in thousands: R 1,158,000, F 1,525,144, tolerance 0.0001 x 1,158,000 = 115.8.
    g 0.3200: R x 1.3200 = 1,528,560, F 3,416 below, row 4. g 0.3172: 1,525,317.6, F 173.6 below,
    more than 115.8, row 4. g 0.3171: 1,525,201.8, F 57.8 below, within 115.8, row 6."""
    more = {"edit": _in_thousands, "cp1": _cp1_in_thousands()}
    _accepts(_run(tmp_path, k="0.3420", g=g, rate=rate, limit=want, **more))
    wrong = L1 if want == L4 else L4
    _asks_only(_run(tmp_path, k="0.3420", g=g, rate=rate, limit=wrong, **more), want)


def test_o12_cp2g_instruction_names_row_4_word_for_word_with_its_condition() -> None:
    """The forecast block says, in one place, when row 4's line is written (g above 0 and
    `rate_increase_base` below `base.interest` x (1 + g) by more than 0.0001 x `base.interest`)
    and quotes the line word for word, as it does for the other fixed lines."""
    block = " ".join(prompts.FORECAST_BLOCK.split())
    assert f'"{L4}"' in block
    condition = (
        "where g is above 0 and `rate_increase_base` is below `base.interest` x (1 + g) by more "
        "than 0.0001 x `base.interest`"
    )
    assert condition in block


def test_o13_cp2g_instruction_names_the_unchecked_line_with_its_condition() -> None:
    """D1043: the forecast block quotes the not-checked line word for word, where CP-2A's
    Downside row cannot be read, whatever `rate_increase` is; and the line for g keeps its own
    sentence, saying only "where g is not stated or not readable" for a row that can be read."""
    block = " ".join(prompts.FORECAST_BLOCK.split())
    where = "where CP-2A's Downside row cannot be read, whatever `rate_increase` is"
    assert f'"{UNCHECKED}" {where}' in block
    assert f'"{L3}" where g is not stated or not readable' in block
    assert "where g is not stated or not readable, `rate_increase` is k" in block
