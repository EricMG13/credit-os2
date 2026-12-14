"""S6b fix-round regressions, with literal thresholds and expected values."""

import json
import logging
from decimal import Decimal

import pytest
from test_qa_s6_rows import CP2A, MARKED, T2DS3, _ak28, _ak29, _issues, _join, _task

from deploy_workflow.credit_os import store
from deploy_workflow.owners import cpos_forecast
from deploy_workflow.owners.cpos_forecast_rows import Unit, figure, row_findings
from deploy_workflow.owners.cpos_launch import _forecast_issues
from deploy_workflow.owners.cpos_launch_forecast_check import _cp2a_stressed_interest, rows_issues
from deploy_workflow.owners.cpos_launch_prompts import FORECAST_BLOCK

LIMIT = "The downside's interest was not checked against the stress case."
NO_DOWNSIDE = "the block states no downside case, but T2H.4, T2H.5 or T2H.6 holds Downside figures"


def _edit(text, edit):
    head, block = text.split("### Forecast inputs (machine-readable)", 1)
    inputs = json.loads(block.split("```")[1].removeprefix("json"))
    edit(inputs)
    return _join(head.removeprefix("## Findings\n"), inputs)


def _check(tmp_path, text, cp1, cp2a=None):
    return _forecast_issues(_task(tmp_path, MARKED, cp1, cp2a), text)


@pytest.mark.parametrize("period", ["FY2025E", "FY 2025", "2025", "**FY2025**", "_FY2025_"])
def test_periods_and_cases(tmp_path, period):
    text, cp1 = _ak29()
    text = text.replace("| FY2025 | Base |", f"| {period} | _Base case_ |")
    text = text.replace("| FY2025 | Downside |", f"| {period} | **Downside case** |")
    assert _check(tmp_path, text, cp1) == ()
    (issue,) = _check(tmp_path, text.replace("24306 / 2693.303300", "24793 / 2693.303300", 1), cp1)
    assert "FY2025 Base closing debt 24793 against 24,306" in issue


def test_exact_column_wins(tmp_path):
    text, cp1 = _ak29()
    start, end = text.split("### T2H.5", 1)
    start = start.replace("| FCF (USD m) |", "| FCF | FCF margin |")
    start = start.replace("| Synthetic |", "| 10% | Synthetic |")
    start = start.replace("---: | --- |\n|", "---: | ---: | --- |\n|", 1)
    text = start + "### T2H.5" + end
    assert _check(tmp_path, text, cp1) == ()
    (issue,) = _check(tmp_path, text.replace("1354.303300", "1400", 1), cp1)
    assert "FY2025 Base FCF 1400 against 1,354" in issue


@pytest.mark.parametrize(
    ("cell", "message", "read_half"),
    [
        ("", "not a figure", None),
        ("-", "not a figure", None),
        ("/ 99999", "not a figure", "closing cash 99999"),
        ("24793 / -", "not a figure", "closing debt 24793"),
        ("24306 / 2693 / 5", "does not hold 2 figures", None),
    ],
)
def test_unread_cell_and_read_half_share_one_issue(tmp_path, cell, message, read_half):
    text, cp1 = _ak29()
    (issue,) = _check(tmp_path, text.replace("24306 / 2693.303300", cell, 1), cp1)
    assert "T2H.5 FY2025 Base" in issue and message in issue
    if read_half:
        assert read_half in issue


def test_duplicate_rows_are_sent_back(tmp_path):
    text, cp1 = _ak29()
    row = next(line for line in text.splitlines() if "| 24306 / 2693.303300 |" in line)
    (issue,) = _check(tmp_path, text.replace(row, f"{row}\n{row}", 1), cp1)
    assert "2 FY2025 Base rows" in issue


@pytest.mark.parametrize(
    "cell", ["Not calculable", "Not meaningful", "n/a", "n/a / n/a", "n/a (no denominator)"]
)
def test_two_figures_can_be_explicitly_missing(tmp_path, cell):
    text, cp1 = _ak29()
    text = text.replace("6.014021x / 5.347619x", cell, 1)
    (issue,) = _check(tmp_path, text, cp1)
    assert "FY2025 Base gross leverage" in issue and "FY2025 Base net leverage" in issue
    assert "not a figure" not in issue and "does not hold 2 figures" not in issue


@pytest.mark.parametrize(
    ("cell", "header", "unit"),
    [
        ("$1,545.146500k", "USD m", "USD thousands"),
        ("EUR 1,545.146500", "USD m", "EUR millions"),
        ("1545.146500", "USD k", "USD thousands"),
    ],
)
def test_forecast_row_rejects_unit_mismatch(tmp_path, cell, header, unit):
    text, cp1 = _ak29()
    text = text.replace("1545.146500", cell, 1).replace("Interest (USD m)", f"Interest ({header})")
    (issue,) = _check(tmp_path, text, cp1)
    assert unit in issue and "USD millions" in issue and "T2H.5 FY2025 Base" in issue


@pytest.mark.parametrize(
    ("cell", "want"),
    [
        ("+6.014021x", None),
        ("–6.66x", "–6.66x against 6.01x"),
        ("−6.66x", "−6.66x against 6.01x"),
        ("(6.66x)", "(6.66x) against 6.01x"),
    ],
)
def test_multiple_signs(tmp_path, cell, want):
    text, cp1 = _ak29()
    issues = _check(tmp_path, text.replace("6.014021x", cell, 1), cp1)
    assert issues == () if want is None else any(want in issue for issue in issues)


@pytest.mark.parametrize(
    ("cell", "header", "label"),
    [
        ("1,554,000", "s02", "Stressed cash interest"),
        ("USD 1,554,000 thousand", "s02 (Severe)", "**Stressed cash interest**"),
        ("1,554,000", "s02 (Severe)", "**Stressed cash interest (USD thousands)**"),
        ("1,554,000", "s02 (USD thousands)", "**Stressed cash interest**"),
    ],
)
def test_stress_compares_units_and_exact_labels(tmp_path, cell, header, label, caplog):
    scale = 1000 if header == "s02" else 1
    text = _ak28()

    def set_unit_and_interest(block):
        # 30,502 debt at 5% gives exactly 1,525.1 million before the shock.
        block["base"]["debt"]["amount"] = "30502"
        block["base_drivers"]["interest_rate"]["values"][0] = "0.05"
        if scale == 1000:
            block.update(scale=1000, currency="USD")
            for operand in block["base"].values():
                operand["amount"] = str(int(operand["amount"]) * 1000)
            for case in ("base_drivers", "upside_drivers", "downside_drivers"):
                for driver in ("dividends", "debt_repayment"):
                    if block.get(case) and driver in block[case]:
                        values = block[case][driver]["values"]
                        values[:] = [None if x is None else str(int(x) * 1000) for x in values]
            block["downside_shock"]["rate_increase_base"] = "1525100"

    text = _edit(text, set_unit_and_interest)
    coverage = "" if scale == 1000 else "| Stressed cash interest coverage | 1.2x | 2.3x |\n"
    cp2a = CP2A + T2DS3.replace("| s00 | s02 |", f"| s00 | {header} |").replace(
        "| Stressed cash interest | 1,525.1 | 1,554.0 |",
        f"{coverage}| {label} | 1,525.1 | {cell} |",
    )
    inputs = cpos_forecast._stated_block(text, "CP-2G", False)[0]
    with caplog.at_level(logging.WARNING):
        issues = rows_issues(_task(tmp_path, MARKED, "", cp2a), text, inputs)
    assert not any("T2DS.3" in r.message for r in caplog.records)
    assert not any(
        word in issue
        for issue in issues
        for word in ("tressed", "scope_limits", "rate_increase_base")
    )


@pytest.mark.parametrize(
    ("base", "rate", "wrong"),
    [
        ("1545", "0.0259", True),
        ("1545.1", "0.025792", False),
    ],
)
def test_stress_uses_published_forward_interest(tmp_path, base, rate, wrong):
    text, cp1 = _ak29(base=base)
    text = _edit(text, lambda block: block["downside_shock"].update(rate_increase=rate))
    cp2a = CP2A.replace("0.2000", "0.1000") + T2DS3.replace("1,554.0", "1,585.0")
    stress = [i for i in _check(tmp_path, text, cp1, cp2a) if "tressed" in i]
    if wrong:
        (issue,) = stress
        assert "1,585.2" in issue and "1,585.0" in issue and "below 0 or above 1" in issue
    else:
        assert stress == []


def test_cp1_cannot_publish_schema_two():
    text, cp1 = _ak29()
    layer1 = _edit(
        text,
        lambda block: block.update(
            facilities=None, upside_drivers=None, downside_drivers=None, downside_shock=None
        ),
    )
    source = f"{cp1}\n{layer1}".encode()
    with pytest.raises(ValueError, match=r"CP-1.*cpos-forecast-inputs/2.*CP-2G"):
        cpos_forecast.model_files(source, source, "CP-1")


def test_unmodelled_downside_rows_are_repaired_and_withheld(tmp_path):
    text, cp1 = _ak29()
    text = _edit(text, lambda block: block.update(downside_shock=None, downside_drivers=None))
    (issue,) = _check(tmp_path, text, cp1)
    assert issue.count(NO_DOWNSIDE) == 1
    with pytest.raises(ValueError, match=NO_DOWNSIDE) as error:
        cpos_forecast.model_files(cp1.encode(), text.encode())
    assert str(error.value).count(NO_DOWNSIDE) == 1


def test_decline_is_compared_when_no_downside_is_designated(tmp_path):
    cp2a = CP2A.replace("| Downside |", "| Sensitivity |")
    assert not any("ebitda_decline" in i for i in _issues(tmp_path, _ak28(), cp2a=cp2a))
    text = _edit(_ak28(), lambda block: block["downside_shock"].update(ebitda_decline="0.3"))
    (issue,) = [i for i in _issues(tmp_path, text, cp2a=cp2a) if "ebitda_decline" in i]
    assert "0.3" in issue and "0.2000" in issue


@pytest.mark.parametrize("cp2a", [CP2A, CP2A + T2DS3.replace("1,554.0", "EUR 1,554.0")])
def test_d918_requires_first_scope_limit_for_unread_stress(tmp_path, cp2a, caplog):
    text, cp1 = _ak29()
    cp2a = cp2a.replace("0.2000", "0.1000")
    with caplog.at_level(logging.WARNING):
        (issue,) = _check(tmp_path, text, cp1, cp2a)
    assert LIMIT in issue and "first line" in issue and "scope_limits" in issue
    assert "tressed" not in issue
    assert any(r.levelno == logging.WARNING and "T2DS.3" in r.message for r in caplog.records)
    late = _edit(text, lambda block: block.update(scope_limits=["Other limit.", LIMIT]))
    assert any(LIMIT in i for i in _check(tmp_path, late, cp1, cp2a))
    first = _edit(text, lambda block: block.update(scope_limits=[LIMIT.upper().replace(" ", "  ")]))
    assert _check(tmp_path, first, cp1, cp2a) == ()


def test_d918_scope_limit_reaches_exact_and_library_grid():
    text, cp1 = _ak29()
    text = _edit(text, lambda block: block["scope_limits"].insert(0, LIMIT))
    files = cpos_forecast.model_files(cp1.encode(), text.encode())
    assert LIMIT in json.loads(files["forecast_exact.json"])["scope_limits"]
    grid, problem = store.read_cashflow(files, None)
    assert problem is None
    assert LIMIT in grid["limits"]


@pytest.mark.parametrize(
    ("before", "after", "want"),
    [
        ("2693.303300", "2695", None),
        ("2693.303300", "2697", "closing cash 2697"),
        ("24306 / 2693.303300", "24330 / 2693.303300", "closing debt 24330"),
    ],
)
def test_d917_cash_tolerance_does_not_apply_to_debt(tmp_path, before, after, want):
    text, cp1 = _ak29()
    issues = _check(tmp_path, text.replace(before, after, 1), cp1)
    assert issues == () if want is None else any(want in issue for issue in issues)


@pytest.mark.parametrize(("cell", "wrong"), [("614.8", False), ("614.9", True)])
def test_d904_fcf_tolerance(tmp_path, cell, wrong):
    text = _ak28().replace("| 614.4 |", f"| {cell} |", 1)
    issues = _issues(tmp_path, text, cp2a=CP2A + T2DS3)
    assert any(f"FY2025 Downside FCF {cell} against 614.3" in i for i in issues) is wrong


def test_d904_negative_fcf_uses_absolute_tolerance(tmp_path):
    text, cp1 = _ak29()
    text = _edit(
        text, lambda block: block["base_drivers"]["ebitda_margin"]["values"].__setitem__(0, "0.1")
    )
    text = text.replace("| 1354.303300 |", "| -1846.0 |", 1)
    inputs = cpos_forecast._stated_block(text, "CP-2G", False)[0]
    issues = rows_issues(_task(tmp_path, MARKED, cp1), text, inputs)
    assert all("FY2025 Base FCF -1846.0" not in issue for issue in issues)


def test_base_issue_uses_same_precision_and_bounds_model_text(tmp_path):
    issues = _issues(tmp_path, _ak28("1158.000"))
    assert any("1,158.000" in issue and "1,525.144" in issue for issue in issues)
    text, cp1 = _ak29()
    noise = "garbage" * 150
    (issue,) = _check(tmp_path, text.replace("1545.146500", noise, 1), cp1)
    assert "garbage" in issue and noise not in issue


@pytest.mark.parametrize(
    ("header", "unit"),
    [
        ("USD '000", "thousands"),
        ("USD ’000", "thousands"),
        ("USD '000s", "thousands"),
        ("USD 000s", "thousands"),
        ("USDk", "thousands"),
        ("USDbn", "billions"),
        ("€m", "EUR millions"),
        ("£k", "GBP thousands"),
        ("USD mio", "USD mio"),
        ("USD 10^6", "USD 10^6"),
        ("USD per year", "USD per year"),
        ("USD m / EUR m", "USD m / EUR m"),
        ("us$m / EUR m", "us$m / EUR m"),
        ("USD m / k", "USD m / k"),
        ("USDm", None),
        ("US$m", None),
        ("USD", None),
        ("USD, cash basis", None),
    ],
)
def test_forecast_header_units(tmp_path, header, unit):
    text, cp1 = _ak29()
    issues = _check(tmp_path, text.replace("Interest (USD m)", f"Interest ({header})"), cp1)
    if unit is None:
        assert issues == ()
    else:
        (issue,) = issues
        assert "rows could not be checked" in issue and unit in issue
        if unit in ("thousands", "billions") or unit.endswith("millions"):
            assert "the block uses USD millions" in issue


@pytest.mark.parametrize("header", ["USDm", "USD '000", "$000", "USD 000", "USD000", "000"])
def test_interest_unit_on_thousands_block(header):
    text, _ = _ak29()
    cases = cpos_forecast.calculated_cases(text)
    text = text.replace("Interest (USD m)", f"Interest ({header})")
    text = text.replace("1545.146500", "1545146.500", 1)
    differing, unread = row_findings(text, (2025,), cases, Unit("USD", 1000))
    interest = [reason for reason in unread if "FY2025 Base: interest:" in reason]
    if header == "USDm":
        (reason,) = interest
        assert "USD millions" in reason and "USD thousands" in reason
    else:
        assert interest == []
        assert not any("FY2025 Base interest" in reason for reason in differing)


@pytest.mark.parametrize("cell", ["USD 1,545.146500", "USDm 1,545.146500"])
def test_cell_unit_allows_the_cells_own_figure(tmp_path, cell):
    text, cp1 = _ak29()
    assert _check(tmp_path, text.replace("1545.146500", cell, 1), cp1) == ()


@pytest.mark.parametrize(
    ("header", "label", "cell", "expected"),
    [
        ("s02 (USD '000)", "Stressed cash interest", "1,554,000", (1, "1554.0")),
        ("s02 ($000)", "Stressed cash interest", "1,554,000", (1, "1554.0")),
        ("s02 (Severe)", "Stressed cash interest", "1,554.0", (1, "1554.0")),
        ("s02 (Severe, USD m)", "Stressed cash interest", "1,554.0", (1, "1554.0")),
        ("s02", "Stressed cash interest (USDm)", "1,554.0", (1000, "1554000")),
    ],
)
def test_t2ds3_units_and_scenario_names(tmp_path, header, label, cell, expected):
    cp2a = CP2A + T2DS3.replace("| s02 |", f"| {header} |").replace(
        "| Stressed cash interest | 1,525.1 | 1,554.0 |", f"| {label} | 1,525.1 | {cell} |"
    )
    scale, want = expected
    assert _cp2a_stressed_interest(cp2a, Unit("USD", scale))[0] == Decimal(want)

    def exact_ak28_basis(block):
        # 30,502 × 5% is exactly AK-28b's stated 1,525.1. The retained block's
        # unrounded basis is 1,525.144 and the new cell has a tighter tolerance.
        block["base"]["debt"]["amount"] = "30502"
        block["base_drivers"]["interest_rate"]["values"][0] = "0.05"

    if scale == 1:
        text = _edit(_ak28(), exact_ak28_basis)
        inputs = cpos_forecast._stated_block(text, "CP-2G", False)[0]
        issues = rows_issues(_task(tmp_path, MARKED, "", cp2a), text, inputs)
        assert not any(
            "scope_limits" in issue or "stressed cash interest" in issue for issue in issues
        )


@pytest.mark.parametrize("header", ["s02 (USD mio)", "s02 (USD m / EUR m)"])
def test_unread_t2ds3_unit_requires_d918_disclosure(tmp_path, caplog, header):
    cp2a = CP2A + T2DS3.replace("| s02 |", f"| {header} |")
    issues = _issues(tmp_path, _ak28(), cp2a=cp2a)
    assert any(LIMIT in issue for issue in issues)
    assert any(header in record.message for record in caplog.records)


@pytest.mark.parametrize(
    ("header", "neighbours"),
    [
        ("FCF (USD m)", ["FCF margin (%)", "FCF (% of EBITDA)"]),
        ("Interest (USD m)", ["Interest rate (%)"]),
        ("Interest (USD m)", ["Interest (% of revenue)"]),
        ("Coverage (x)", ["Coverage headroom (%)"]),
        ("Interest, USD m", ["Interest rate (%)"]),
        ("Interest [Cash basis] (USD m)", ["Interest rate (%)"]),
    ],
)
def test_unit_and_percentage_neighbours_do_not_hide_the_column(tmp_path, header, neighbours):
    text, cp1 = _ak29()
    source = "Coverage" if header.startswith("Coverage") else "Interest (USD m)"
    if header.startswith("FCF"):
        source = "FCF (USD m)"
    expected_values = {
        "Coverage": "2.615645x",
        "Interest (USD m)": "1545.146500",
        "FCF (USD m)": "1354.303300",
    }
    lines = text.splitlines()
    at = next(i for i, line in enumerate(lines) if f"| {source} |" in line)
    lines[at] = lines[at].replace(f"| {source} |", f"| {header} | {' | '.join(neighbours)} |")
    column = [cell.strip() for cell in text.splitlines()[at].split("|")].index(source)
    for i in range(at + 1, at + 11):
        cells = lines[i].split("|")
        cells[column + 1 : column + 1] = [" --- " if i == at + 1 else " 99% "] * len(neighbours)
        lines[i] = "|".join(cells)
    assert expected_values[source] in lines[at + 2]
    assert _check(tmp_path, "\n".join(lines), cp1) == ()


def test_d939_coupon_note_preserves_money_column(tmp_path):
    text, cp1 = _ak29()
    text = text.replace("Interest (USD m)", "Interest (USD m, includes 6.875% notes)")
    assert _check(tmp_path, text, cp1) == ()
    files = cpos_forecast.model_files(cp1.encode(), text.encode())
    year = json.loads(files["forecast_exact.json"])["outputs"]["REFERENCE"]["years"][0]
    assert year["interest"]["amount"] == "1545.1465"


def test_two_columns_named_interest_are_unread(tmp_path):
    text, cp1 = _ak29()
    text = text.replace("| Accessible liquidity (USD m) |", "| Interest (EUR m) |")
    (issue,) = _check(tmp_path, text, cp1)
    assert "T2H.5 has 2 `interest` columns" in issue


@pytest.mark.parametrize("heading", ["Interest (% of EBITDA) sensitivity", "Interest (%)"])
def test_fallback_cannot_select_a_percentage_column(tmp_path, heading):
    text, cp1 = _ak29()
    text = text.replace("Interest (USD m)", heading)
    (issue,) = _check(tmp_path, text, cp1)
    assert "T2H.5 has no `interest` column" in issue


@pytest.mark.parametrize(
    ("cell", "expected", "precision"),
    [("6.014021×", "6.014021", 6), ("(6.66×)", "-6.66", 2), ("6.01 ×", "6.01", 2)],
)
def test_unicode_multiple(cell, expected, precision):
    assert figure(cell, amount=False) == (Decimal(expected), precision)


def test_uncalculable_first_interest_requires_null_shock(tmp_path):
    text, cp1 = _ak29()

    def remove_base_debt(block):
        block["base"]["debt"] = {"amount": None, "reason": "Debt was not supplied"}
        block["facilities"] = None

    head, tail = text.split("### Forecast inputs", 1)
    for original, indices in (
        ("T2H.4", [8]),
        ("T2H.5", [6, 7]),
        ("T2H.6", [3, 4]),
    ):
        start = head.index(f"### {original}")
        end = head.find("\n### ", start + 1)
        end = len(head) if end == -1 else end
        lines = head[start:end].splitlines(keepends=True)
        for i, line in enumerate(lines):
            if line.startswith("| FY"):
                cells = line.split("|")
                for index in indices:
                    cells[index] = " Not calculable "
                lines[i] = "|".join(cells)
        head = head[:start] + "".join(lines) + head[end:]
    text = _edit(head + "### Forecast inputs" + tail, remove_base_debt)
    reason = "cash interest is not calculable"
    with pytest.raises(ValueError, match=reason) as error:
        cpos_forecast.model_files(cp1.encode(), text.encode())
    (issue,) = _check(tmp_path, text, cp1)
    for message in (issue, str(error.value)):
        assert reason in message and "`downside_shock` to null" in message
    assert "`downside_drivers`" not in issue
    assert "`downside_drivers`" in str(error.value)

    def replace_shock(block):
        block["downside_shock"] = None
        block["downside_drivers"] = {"ebitda_margin": block["base_drivers"]["ebitda_margin"]}

    text = _edit(text, replace_shock)
    assert _check(tmp_path, text, cp1) == ()
    assert "forecast_exact.json" in cpos_forecast.model_files(cp1.encode(), text.encode())


@pytest.mark.parametrize(
    ("before", "cell", "expected"),
    [
        ("6.014021x / 5.347619x", "Not meaningful (Debt/EBITDA)", "net leverage"),
        ("24306 / 2693.303300", "Not calculable: no debt/cash", "closing cash"),
        ("24306 / 2693.303300", "Not calculable: report due 6/30", "closing cash"),
        ("24306 / 2693.303300", "Not calculable / 99999", "closing cash 99999"),
        (
            "6.014021x / 5.347619x",
            "6.66x / Not meaningful (Net debt/EBITDA)",
            "gross leverage 6.66x",
        ),
    ],
)
def test_pair_slashes_inside_missing_figure_reasons(tmp_path, before, cell, expected):
    text, cp1 = _ak29()
    (issue,) = _check(tmp_path, text.replace(before, cell, 1), cp1)
    assert expected in issue
    assert "not a figure" not in issue and "does not hold 2 figures" not in issue
    assert "closing cash 30 against" not in issue


@pytest.mark.parametrize(
    ("debt_cash", "cash", "leverage", "net_leverage", "expected"),
    [
        ("Not calculable (no debt)/2,693.3", "2693.3", "n/a / n/a", None, []),
        ("Not calculable [no debt]/2,693.3", "2693.3", "n/a / n/a", None, []),
        ("Not calculable (no debt) / 2,693.3", "2693.3", "n/a / n/a", None, []),
        (
            "Not calculable [no debt]/n/a",
            "2693.3",
            "n/a / n/a",
            None,
            ["FY2025 Base closing cash n/a against 2,693.3"],
        ),
        (
            "Not calculable: no debt/cash split given",
            None,
            "Not meaningful (Debt/EBITDA)",
            None,
            [],
        ),
        (
            "Not calculable: no debt/cash split given",
            None,
            "Not meaningful (Debt/EBITDA)/5.35x",
            None,
            ["FY2025 Base net leverage 5.35x against Not calculable"],
        ),
        (
            "Not calculable: no debt/cash split given",
            None,
            "Not meaningful (debt missing)/5.00x",
            None,
            ["FY2025 Base net leverage 5.00x against Not calculable"],
        ),
        ("Not calculable: no debt/cash split given", None, "n/m/1.2x", "1.2", []),
    ],
)
def test_d939_compact_slash_after_bracketed_reason(
    debt_cash, cash, leverage, net_leverage, expected
):
    text = f"""### T2H.4
| Period | Case | FCF |
| --- | --- | --- |
| FY2025 | Base | 100 |

### T2H.5
| Period | Case | Interest | Closing debt / cash (USD m) |
| --- | --- | --- | --- |
| FY2025 | Base | 200 | {debt_cash} |

### T2H.6
| Period | Case | Gross / net leverage (x) | Coverage |
| --- | --- | --- | --- |
| FY2025 | Base | {leverage} | 3x |
"""
    amounts = {
        "fcf": "100",
        "interest": "200",
        "closing_debt": None,
        "closing_cash": cash,
        "total_leverage": None,
        "net_leverage": net_leverage,
        "coverage": "3",
    }
    cases = {"REFERENCE": [{metric: {"amount": amount} for metric, amount in amounts.items()}]}
    assert row_findings(text, (2025,), cases, Unit("USD", 1)) == (expected, [])


@pytest.mark.parametrize("note", ["$000", "USD 000", "USD000", "000"])
def test_d939_thousands_heading_refuses_millions_at_acceptance_and_delivery(tmp_path, note):
    text, cp1 = _ak29()
    text = text.replace("Interest (USD m)", f"Interest ({note})")
    reason = "`1545.146500` uses USD thousands; the block uses USD millions"
    (issue,) = _check(tmp_path, text, cp1)
    assert reason in issue
    with pytest.raises(ValueError) as error:
        cpos_forecast.model_files(cp1.encode(), text.encode())
    assert reason in str(error.value)


@pytest.mark.parametrize("note", ["1,000", "5,000.0", "2025"])
def test_d939_number_in_note_is_not_a_scale(tmp_path, note):
    text, cp1 = _ak29()
    text = text.replace("Interest (USD m)", f"Interest ({note})")
    assert _check(tmp_path, text, cp1) == ()


def test_d939_parenthesised_zero_cell_is_a_figure():
    assert figure("(000)") == (Decimal(0), 0)


def test_forecast_prompt_explains_when_the_shock_must_be_null():
    assert (
        "When `rate_increase_base` is not calculable, or the shock does not fit your downside, "
        "set `downside_shock` to null and state the downside in "
        "`downside_drivers`. The reader is shown the forecast this block defines, not your "
        "tables: every downside figure in a table or in prose must follow from it. "
    ) in FORECAST_BLOCK
