"""Tests for deterministic ``## Calculations`` arithmetic verification (Slice 3A)."""

from __future__ import annotations

import time
from datetime import date
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from deploy_vii.contracts import Run
from deploy_workflow.calc_checks import calc_issues
from deploy_workflow.handoff_delivery import MarkdownLayout, MarkdownRoute
from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos import HandoffTask

REPO_ROOT = Path(__file__).resolve().parents[1]


def _table_doc(rows: list[str], *, header: str | None = None, prefix: str = "") -> str:
    hdr = header or "| ID | Formula | Result | Unit |"
    cols = len([c for c in hdr.strip().strip("|").split("|")])
    delim = "| " + " | ".join("---" for _ in range(cols)) + " |"
    body = "\n".join(rows)
    return f"{prefix}# Handoff\n\n## Calculations\n\n{hdr}\n{delim}\n{body}\n"


@pytest.mark.parametrize(
    ("formula", "result", "unit"),
    [
        ("3,085 + 894", "3,979", "USD millions"),
        ("3,085 / (350 + 300)", "4.75", "x"),
        ("(60,981 - 52,788) / 52,788", "15.52%", "%"),
        ("2,891 / 60,981 * 100", "4.74%", "%"),
        ("4,267 - 4,358", "(91)", "USD millions"),
        ("4,267 - 4,358", "-91", "USD millions"),
        ("5 / 2", "2", "x"),
        ("5 / 2", "3", "x"),
        ("0.1 + 0.2", "0.3", "ratio"),
        ("24880 / 3813", "6.5250 (6.53x)", "x"),
        ("5789 / 24880", "0.23267684887459807073954983922829581994", "ratio"),
        ("USD 3,085 + $894", "€3,979", "millions"),
        ("5 / 10000", "5bp", "bp"),
        ("5 / 10000", "5", "bps"),
        ("3,085 + 894 = 3,979", "3,979", "USD millions"),
        ("162.5 − 162.5", "0", "USD millions"),
        ("2 × 3 ÷ 4", "1.5", "ratio"),
    ],
)
def test_mode_a_valid_cases_pass(formula: str, result: str, unit: str) -> None:
    doc = _table_doc([f"| C1 | {formula} | {result} | {unit} |"])
    assert calc_issues(doc) == ()


def test_mode_a_inputs_fallback_passes() -> None:
    doc = _table_doc(
        ["| C1 | Total debt | 98 + 486 + 24296 | 24880 |"],
        header="| ID | Calculation | Inputs | Result |",
    )
    assert calc_issues(doc) == ()


def test_mode_a_date_range_in_calculation_falls_back_to_inputs() -> None:
    doc = _table_doc(
        ["| C64 | 2026-09-27 - 2025-12-28 | 83.0 - 52.8 | 30.2 | US$m |"],
        header="| ID | Calculation | Inputs | Result | Unit |",
    )
    assert calc_issues(doc) == ()


def test_mode_a_percent_from_calculation_label_when_unit_col_absent() -> None:
    doc = _table_doc(
        ["| C43 | Adjusted operating income change, % | 115.042 / 213.871 - 1 | -46.21 |"],
        header="| ID | Calculation | Inputs | Result |",
    )
    assert calc_issues(doc) == ()


@pytest.mark.parametrize(
    ("formula", "result", "unit", "expected_fragment"),
    [
        ("3,085 + 894", "3,980", "USD millions", "3979, not 3,980"),
        ("3,085 / 350", "8.85", "x", "not 8.85"),
        ("4,267 - 4,358", "91", "USD millions", "-91, not 91"),
        ("100 / 0", "0", "x", "undefined (division by zero), not 0"),
        ("0 / 0", "5", "x", "undefined (division by zero), not 5"),
        ("(5 - 5) / (3 - 3)", "0", "x", "undefined (division by zero), not 0"),
        ("4 / 10000", "0.0%", "%", "0.0004 (0.04%), not 0.0%"),
        ("19,749,163 / 18,170,560", "+8.69%", "%", "1.0869 (108.69%), not +8.69%"),
        ("50 / 10000", "8bp", "bp", "0.005 (50bp), not 8bp"),
        ("25 / 2", "11%", "%", "= 12.5, not 11%"),
        ("5 / 2", "1bp", "bp", "= 2.5, not 1bp"),
        ("1 / 1254", "0.00", "x", "0.0008, not 0.00"),
        ("(60,981 - 52,788) / 52,788", "16.00%", "%", "not 16.00%"),
        ("($100) + $50", "($40)", "USD millions", "-50, not ($40)"),
        ("4,267 - 4,358", "(USD 90)", "USD millions", "-91, not (USD 90)"),
    ],
)
def test_mode_a_invalid_cases_fail(
    formula: str, result: str, unit: str, expected_fragment: str
) -> None:
    doc = _table_doc([f"| C1 | {formula} | {result} | {unit} |"])
    issues = calc_issues(doc)
    assert len(issues) == 1
    assert "line 7:" in issues[0]
    assert expected_fragment in issues[0]


def test_mode_a_inputs_fallback_wrong_sum_fails_once() -> None:
    doc = _table_doc(
        ["| C1 | Total debt | 98 + 486 + 24296 | 24890 |"],
        header="| ID | Calculation | Inputs | Result |",
    )
    issues = calc_issues(doc)
    assert len(issues) == 1
    assert "24880, not 24890" in issues[0]


def test_mode_a_rejects_multi_value_and_non_numeric_results() -> None:
    rows = [
        "| C1 | 100 + 200 | Movement -302 / -431 | USD millions |",
        "| C2 | 100 + 200 | 10.25x, 7.38x | x |",
        "| C3 | 100 + 200 | 24880; 19750 | USD millions |",
        "| C4 | 100 + 200 | N/A | x |",
        "| C5 | 100 + 200 | Not calculable | x |",
        "| C6 | 100 + 200 | As listed | x |",
        "| C7 | 100 + 200 | — | x |",
        "| C8 | 100 + 200 | 10,20 | x |",
    ]
    assert calc_issues(_table_doc(rows)) == ()


def test_mode_b_valid_inline_and_chained_cases_pass() -> None:
    rows = [
        (
            "| C1 | Revenue 46,982 less 40,634 = 6,348; 2,256 + 950 = 3,206; "
            "45 times 10 = 450; 450 over 2,891 = 15.57% | Mixed | ratio |"
        ),
        "| C2 | tax and WC (539 + 302) / 7940 = 841 / 7940 | 0.1059 | ratio |",
        "| C3 | (539 + 302) / 7940 = 841 / 7940 = 0.1059 | 0.1059 | ratio |",
        "| C4 | 100 + 200 = 300 = 300 | 300 | USD millions |",
        "| C5 | present = 113 − 4 | 109 | count |",
        "| C6 | Net income 316 plus 444 less 257 = 503 | 503 | USD millions |",
        "| C7 | LTM gains 11.785 + 9.716 less 13.896 = 7.605 | 7.605 | USD millions |",
        "| C8 | costs - 10.087 - 21.228 - 3.943 = -35.258 | -35.258 | USD millions |",
        "| C9 | interest cover: negative 245.4 over 93.2 = -2.63 | -2.63 | x |",
        "| C10 | (2) + (9) + (7) + (7) + (5) | -30 | USD millions |",
        "| C11 | nine months 2025 -111,998 + 27,572 + 5,632 = -78,794 | -78,794 | USD thousands |",
    ]
    assert calc_issues(_table_doc(rows)) == ()


def test_mode_b_fails_both_equations_on_row() -> None:
    doc = _table_doc(
        [
            (
                "| C1 | Revenue 46,982 less 40,634 = 6,350; 2,256 + 950 = 3,200 "
                "| 6,350; 3,200 | USD millions |"
            )
        ]
    )
    issues = calc_issues(doc)
    assert len(issues) == 2
    assert "6348, not 6350" in issues[0]
    assert "3206, not 3200" in issues[1]


def test_fences_comments_and_physical_line_numbers() -> None:
    doc = (
        "# Handoff\n"
        "\n"
        "<!--\n"
        "## Calculations\n"
        "| ID | Formula | Result |\n"
        "| --- | --- | --- |\n"
        "| C0 | 1 + 1 | 99 |\n"
        "-->\n"
        "\n"
        "## Calculations\n"
        "\n"
        "```markdown\n"
        "| ID | Formula | Result |\n"
        "| --- | --- | --- |\n"
        "| C1 | 1 + 1 | 99 |\n"
        "```\n"
        "\n"
        "| ID | Formula | Result |\n"
        "| --- | --- | --- |\n"
        "| C2 | 1 + 1 | 3 |\n"
    )
    issues = calc_issues(doc)
    assert len(issues) == 1
    assert "Calculation check, line 20: C2:" in issues[0]


@pytest.mark.parametrize(
    "fixture_rel",
    [
        "tests/fixtures/live_2026_11_15/earnings_update-CP-1-draft1.md",
        "tests/fixtures/live_2026_11_15/earnings_update-CP-1-draft3-accepted.md",
        "tests/fixtures/live_2026_11_15/relative_value-CP-1-draft1.md",
        "tests/fixtures/live_2026_11_15/distressed-CP-1-draft1.md",
        "tests/fixtures/live_2026_11_25/CP-1-replay-tdg.md",
        "tests/fixtures/live_2026_11_25/CP-2G-replay-tdg.md",
        "tests/fixtures/esg/CP-2E-h3.md",
        "tests/fixtures/esg/CP-2E-h4.md",
    ],
)
def test_real_repo_fixtures_have_zero_issues(fixture_rel: str) -> None:
    text = (REPO_ROOT / fixture_rel).read_text(encoding="utf-8")
    assert calc_issues(text) == ()


def test_overlong_numeric_result_and_rhs_do_not_overflow() -> None:
    huge = "9" * 1002
    over_256 = "9" * 257
    doc = _table_doc(
        [
            f"| C1 | 1 + 1 | {huge}% | % |",
            f"| C2 | 1 + 1 = {huge}% | x | % |",
            f"| C3 | 1 + 1 | {over_256} | x |",
        ]
    )
    assert calc_issues(doc) == ()


def test_unicode_spaces_normalized_in_mode_a_and_mode_b() -> None:
    doc = _table_doc(
        [
            "| C1 | 10\u00a0+\u00a020 | 31 | x |",
            "| C2 | 10\u00a0+\u00a020 = 31 | x | x |",
            "| C3 | 10\u202f+\u200920 | 31 | x |",
            "| C4 | 10\u00a0+\u202f20 = 30 | 30 | x |",
        ]
    )
    issues = calc_issues(doc)
    assert len(issues) == 3
    assert '"10 + 20" = 30, not 31.' in issues[0]
    assert '"10 + 20" = 30, not 31.' in issues[1]
    assert '"10 + 20" = 30, not 31.' in issues[2]


def test_format_computed_never_appends_unit_to_unscaled_ratio() -> None:
    ratio_issues = calc_issues(_table_doc(["| C1 | 19,749,163 / 18,170,560 | +8.69% | % |"]))
    assert len(ratio_issues) == 1
    assert "1.0869 (108.69%), not +8.69%." in ratio_issues[0]
    assert "1.0869%" not in ratio_issues[0]

    bps_issues = calc_issues(_table_doc(["| C1 | 50 / 10000 | 8bp | bp |"]))
    assert len(bps_issues) == 1
    assert "0.005 (50bp), not 8bp." in bps_issues[0]
    assert "0.005bp" not in bps_issues[0]


def test_ast_depth_cap_is_non_vacuous_under_length_limit() -> None:
    deep = "-(" * 25 + "1+1" + ")" * 25
    assert len(deep) <= 256
    assert calc_issues(_table_doc([f"| C1 | {deep} | 999 | x |"])) == ()

    shallow = "-(" * 5 + "1+1" + ")" * 5
    issues = calc_issues(_table_doc([f"| C1 | {shallow} | 999 | x |"]))
    assert len(issues) == 1
    assert "= -2, not 999." in issues[0]


def test_mode_b_chained_word_operator_checks_terminal_equation() -> None:
    bad_doc = _table_doc(["| C1 | 100 plus 200 = 300 plus 50 = 351 | x |"])
    issues = calc_issues(bad_doc)
    assert len(issues) == 1
    assert '"300 + 50" = 350, not 351.' in issues[0]

    good_doc = _table_doc(["| C1 | 100 plus 200 = 300 plus 50 = 350 | x |"])
    assert calc_issues(good_doc) == ()


def test_parenthesised_currency_results_in_mode_a_and_mode_b() -> None:
    assert calc_issues(_table_doc(["| C1 | ($100) + $50 | ($50) | USD millions |"])) == ()
    assert calc_issues(_table_doc(["| C2 | 4,267 - 4,358 | (USD 91) | USD millions |"])) == ()

    mode_b_issues = calc_issues(_table_doc(["| C3 | ($100) + $50 = ($40) | x |"]))
    assert len(mode_b_issues) == 1
    assert "= -50, not ($40)." in mode_b_issues[0]


def test_cpos_launch_checker_reports_calculation_issue() -> None:
    run = Run(
        run_id="r1",
        issuer_id="i1",
        issuer_name="Test Co",
        as_of=date(2026, 11, 28),
        case_kind="synthetic",
    )
    layout = MarkdownLayout(
        blocks=("b0",),
        routes=(MarkdownRoute(module_id="CP-0", heading="Summary", kind="prose", block_id="b0"),),
        scope="custom",
    )
    task = HandoffTask(run, "CP-1", b"", {}, {}, 1, ())
    draft = (
        b"# CP-1\n\n## Request\n2026-11-28\n\n## Calculations\n\n"
        b"| ID | Formula | Result |\n| --- | --- | --- |\n| C1 | 100 + 200 | 301 |\n"
    )
    issues = cpos_launch.checker(layout)(task, draft)
    assert any(
        issue.startswith("Calculation check, line ") and "300, not 301" in issue for issue in issues
    )


@pytest.mark.parametrize(
    "payload",
    [
        "__import__('os').system('echo x')",
        "2 ** 1000000",
        "open('/etc/passwd')",
        "100 % 3",
        "100 // 3",
        "(" * 30 + "1 + 1" + ")" * 30,
        " + ".join(["1"] * 90),
    ],
)
def test_security_and_dos_payloads_rejected_cleanly(payload: str) -> None:
    doc = _table_doc([f"| C1 | {payload} | 2 | count |"])
    assert calc_issues(doc) == ()


@settings(max_examples=100)
@given(
    a=st.decimals(
        min_value=-100000, max_value=100000, places=3, allow_nan=False, allow_infinity=False
    ),
    b=st.decimals(min_value=1, max_value=100000, places=3, allow_nan=False, allow_infinity=False),
    op=st.sampled_from(["+", "-", "*", "/"]),
    places=st.integers(min_value=0, max_value=6),
    rounding=st.sampled_from([ROUND_HALF_UP, ROUND_HALF_EVEN]),
)
def test_hypothesis_exact_arithmetic_passes(
    a: Decimal, b: Decimal, op: str, places: int, rounding: str
) -> None:
    if op == "+":
        exact = a + b
    elif op == "-":
        exact = a - b
    elif op == "*":
        exact = a * b
    else:
        exact = a / b
    q = Decimal(1).scaleb(-places)
    stated = exact.quantize(q, rounding=rounding)
    if exact != 0 and stated == 0:
        return
    doc = _table_doc([f"| H1 | {a} {op} {b} | {stated} | units |"])
    assert calc_issues(doc) == ()


@settings(max_examples=100)
@given(
    a=st.decimals(min_value=1, max_value=10000, places=2, allow_nan=False, allow_infinity=False),
    b=st.decimals(min_value=1, max_value=10000, places=2, allow_nan=False, allow_infinity=False),
    op=st.sampled_from(["+", "-", "*", "/"]),
    places=st.integers(min_value=0, max_value=4),
    delta_sign=st.sampled_from([-1, 1]),
)
def test_hypothesis_perturbed_result_fails(
    a: Decimal, b: Decimal, op: str, places: int, delta_sign: int
) -> None:
    if op == "+":
        exact = a + b
    elif op == "-":
        exact = a - b
    elif op == "*":
        exact = a * b
    else:
        exact = a / b
    q = Decimal(1).scaleb(-places)
    perturbed = exact.quantize(q, rounding=ROUND_HALF_UP) + Decimal(2 * delta_sign).scaleb(-places)
    doc = _table_doc([f"| H2 | {a} {op} {b} | {perturbed} | units |"])
    assert len(calc_issues(doc)) == 1


@settings(max_examples=100)
@given(text=st.text(max_size=400))
def test_hypothesis_arbitrary_text_never_raises(text: str) -> None:
    result = calc_issues(text)
    assert isinstance(result, tuple)


def test_unary_sign_before_parens_does_not_double_negate() -> None:
    assert calc_issues(_table_doc(["| C1 | -(100) + 200 | 100 | USD millions |"])) == ()
    assert calc_issues(_table_doc(["| C1 | - (100) + 200 | 100 | USD millions |"])) == ()
    assert calc_issues(_table_doc(["| C1 | - ($100) + 200 | 100 | USD millions |"])) == ()
    issues = calc_issues(_table_doc(["| C1 | -(100) + 200 | 300 | USD millions |"]))
    assert len(issues) == 1
    assert "= 100, not 300." in issues[0]
    spaced_issues = calc_issues(_table_doc(["| C1 | - (100) + 200 | 300 | USD millions |"]))
    assert len(spaced_issues) == 1
    assert "= 100, not 300." in spaced_issues[0]
    assert calc_issues(_table_doc(["| C1 | +(100) + 200 | 300 | USD millions |"])) == ()
    assert calc_issues(_table_doc(["| C1 | + (100) + 200 | 300 | USD millions |"])) == ()
    assert calc_issues(_table_doc(["| C1 | 10 * - (5) | -50 | USD millions |"])) == ()
    assert calc_issues(_table_doc(["| C1 | (100) + 200 | 100 | USD millions |"])) == ()
    assert calc_issues(_table_doc(["| C1 | ($100) + $50 | -50 | USD millions |"])) == ()
    assert calc_issues(_table_doc(["| C1 | 200 + (100) | 100 | USD millions |"])) == ()
    assert calc_issues(_table_doc(["| C1 | -(100) + 200 = 100 | x | x |"])) == ()
    assert calc_issues(_table_doc(["| C1 | - (100) + 200 = 100 | x | x |"])) == ()
    assert calc_issues(_table_doc(["| C1 | - ($100) + 200 = 100 | x | x |"])) == ()
    assert len(calc_issues(_table_doc(["| C1 | -(100) + 200 = 300 | x | x |"]))) == 1


def test_whitespace_runs_after_equals_do_not_backtrack_quadratically() -> None:
    spaces = " " * 20_000
    doc_mode_a = _table_doc([f"| C1 | 1 + 1 = {spaces}x | 2 | count |"])
    t0 = time.perf_counter()
    assert calc_issues(doc_mode_a) == ()
    assert time.perf_counter() - t0 < 0.5

    doc_mode_b = _table_doc([f"| C1 | 1 + 1 = {spaces}x | y | count |"])
    t1 = time.perf_counter()
    assert calc_issues(doc_mode_b) == ()
    assert time.perf_counter() - t1 < 0.5


def test_explicit_result_suffix_unit_overrides_unit_and_calculation_text() -> None:
    doc = _table_doc(
        ["| C1 | Debt / 100% EBITDA | 200 / 100 | 200x |"],
        header="| ID | Calculation | Inputs | Result |",
    )
    issues = calc_issues(doc)
    assert len(issues) == 1
    assert "= 2, not 200x." in issues[0]

    calc_pct_doc = _table_doc(
        ["| C1 | Margin (%) | 200 / 100 | 200x |"],
        header="| ID | Calculation | Inputs | Result |",
    )
    calc_pct_issues = calc_issues(calc_pct_doc)
    assert len(calc_pct_issues) == 1
    assert "= 2, not 200x." in calc_pct_issues[0]

    unit_pct_doc = _table_doc(["| C1 | 200 / 100 | 200x | % |"])
    unit_pct_issues = calc_issues(unit_pct_doc)
    assert len(unit_pct_issues) == 1
    assert "= 2, not 200x." in unit_pct_issues[0]

    bare_pct_doc = _table_doc(
        ["| C1 | EBITDA margin % | 200 / 1000 | 20.0 |"],
        header="| ID | Calculation | Inputs | Result |",
    )
    assert calc_issues(bare_pct_doc) == ()
