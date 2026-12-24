"""CP-2G acceptance: a facility states what happens at its maturity (D659, D-A11), and the
module's Base and Downside rows follow the forecast its inputs block defines (D-A4, D-C5)."""

import logging
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

from deploy_workflow import method_scripts
from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners import cp2g, cpos_forecast
from deploy_workflow.owners.cpos_forecast_rows import (
    NO_FORWARD_INTEREST,
    Cases,
    Unit,
    Unread,
    _forward_interest,
    plain,
    rate_base_problem,
    row_findings,
    share,
)

CP2G_FACILITY_TREATMENT_CONTRACT = "CP-2G facility treatment contract v1"


def treatment_issues(task: HandoffTask, inputs: cpos_forecast.ForecastInputs) -> tuple[str, ...]:
    """One issue naming every facility that states no `treatment`, only where the instructions
    carry the contract marker (no marker: nothing is asked, so an older run is not sent back).
    No treatment is assumed for a facility that states none."""
    names = [f.name for f in inputs.facilities or () if f.treatment is None]
    if not names:
        return ()
    head = task.instructions.partition(METHOD_MARK.encode())[0]
    if f"\n\n{CP2G_FACILITY_TREATMENT_CONTRACT}.".encode() not in head:
        return ()
    issue = (
        "Forecast inputs: facilities without a `treatment`: "
        f"{', '.join(names)}. State `repaid`, `refinanced` or `expires` for each, with its "
        "date in `maturity`. Leave out a facility whose maturity date CP-1 does not print: "
        "its debt stays in base debt."
    )
    return (issue,)


CP2G_TAX_WC_CONTRACT = "CP-2G separate cash tax and working capital contract v1"
TAX_WC_REASON = "Cash tax and working capital not separated: "
_SEPARATION = (
    "give both `cash_tax_pct_revenue` and `working_capital_pct_revenue` in `base_drivers`, "
    "adding up to `tax_wc_pct_revenue` in every year"
)
_SPLIT_OR_REASON = (
    f"{_SEPARATION}; if CP-1 does not support the split, omit both everywhere and start one "
    f"`scope_limits` line with `{TAX_WC_REASON}` and the reason"
)


def _case_issue(name: str, case: cpos_forecast.CaseDrivers, base_gives_both: bool) -> str | None:
    given = [
        key
        for key in ("cash_tax_pct_revenue", "working_capital_pct_revenue", "tax_wc_pct_revenue")
        if getattr(case, key) is not None
    ]
    if not base_gives_both:
        gave = [key for key in given if key != "tax_wc_pct_revenue"]
        if gave:
            return (
                f"Forecast inputs: `{name}` gives {' and '.join(f'`{k}`' for k in gave)}, but "
                "`base_drivers` gives neither `cash_tax_pct_revenue` nor "
                "`working_capital_pct_revenue`. Take it out of the case, or give both in "
                "`base_drivers`."
            )
        return None
    if len(given) in (1, 2):
        return (
            f"Forecast inputs: `{name}` gives only {' and '.join(f'`{k}`' for k in given)}. A case "
            "that changes `cash_tax_pct_revenue`, `working_capital_pct_revenue` or "
            "`tax_wc_pct_revenue` states all three, adding up in every year."
        )
    return None


def _cell(inputs: cpos_forecast.ForecastInputs, key: str) -> tuple[str, str] | None:
    """The CP-1 cell `base.<key>` names, folded as `cpos_forecast` looks a cell up, or None."""
    operand = inputs.base[key]
    if operand.amount is None or not operand.row or not operand.header:
        return None
    return cpos_forecast._plain(operand.row), cpos_forecast._plain(operand.header)


def _one_cell(inputs: cpos_forecast.ForecastInputs) -> bool:
    cell = _cell(inputs, "taxes")
    return cell is not None and cell == _cell(inputs, "wc")


def _supported(inputs: cpos_forecast.ForecastInputs) -> bool:
    """CP-1 supports the split when `base.taxes` and `base.wc` both state an amount and name two
    different cells it was read from; an amount that names no cell is not validated against CP-1,
    and one combined cell named twice is neither."""
    taxes, wc = _cell(inputs, "taxes"), _cell(inputs, "wc")
    return taxes is not None and wc is not None and taxes != wc


def _one_cell_issue(inputs: cpos_forecast.ForecastInputs) -> str | None:
    if not _one_cell(inputs):
        return None
    row, period = _cell(inputs, "taxes") or ("", "")
    return (
        f"Forecast inputs: `base.taxes` and `base.wc` name the same CP-1 cell (row `{row}`, "
        f"period `{period}`): one combined amount is neither cash taxes nor the working-capital "
        "movement. State both operands as missing, with that reason, and start one `scope_limits` "
        f"line with `{TAX_WC_REASON}` and the reason."
    )


def _stale_reason_issue(inputs: cpos_forecast.ForecastInputs) -> str | None:
    """With both drivers given, a line saying the split was not made is published beside them."""
    if not any(line.lstrip().startswith(TAX_WC_REASON) for line in inputs.scope_limits):
        return None
    return (
        f"Forecast inputs: `scope_limits` has a line starting `{TAX_WC_REASON}`, but "
        "`base_drivers` gives `cash_tax_pct_revenue` and `working_capital_pct_revenue`, so "
        "remove that line."
    )


def _split_missing(inputs: cpos_forecast.ForecastInputs) -> str | None:
    if _supported(inputs):
        return (
            "Forecast inputs: CP-1's cash taxes and working-capital movement are both stated in "
            f"`base`, so the split is supported and no reason is accepted: {_SEPARATION}."
        )
    stated = any(
        line.lstrip().startswith(TAX_WC_REASON) and line.lstrip()[len(TAX_WC_REASON) :].strip()
        for line in inputs.scope_limits
    )
    if stated:
        return None
    return f"Forecast inputs: `base_drivers` gives only `tax_wc_pct_revenue`: {_SPLIT_OR_REASON}."


def _written_issue(inputs: cpos_forecast.ForecastInputs) -> str | None:
    no_revenue = inputs.base["revenue"].amount is None
    gaps = [
        f"{entry.case} {entry.year}"
        for entry in inputs.forecast_lines or ()
        for amounts in [[entry.lines[key].amount for key in ("tax", "working_capital")]]
        if any((amount is None) != no_revenue for amount in amounts)
    ]
    if not gaps:
        return None
    if no_revenue:
        return (
            f"Forecast inputs: `forecast_lines` states an amount for `tax` or `working_capital` "
            f"for {', '.join(gaps)}, but base revenue is missing. With `cash_tax_pct_revenue` "
            "and `working_capital_pct_revenue` given, state both as null with that reason."
        )
    return (
        f"Forecast inputs: `forecast_lines` leaves `tax` or `working_capital` null for "
        f"{', '.join(gaps)}, though `base_drivers` gives `cash_tax_pct_revenue` and "
        "`working_capital_pct_revenue` and base revenue is stated. State each as its driver "
        "times the year's revenue, an outflow positive."
    )


def tax_wc_issues(inputs: cpos_forecast.ForecastInputs) -> tuple[str, ...]:
    """The separate cash tax and working capital contract (D1620), for a run whose instructions
    carry its pin (the caller decides that). A lone component is refused whatever `scope_limits`
    says; with neither, the split must be unsupported by CP-1 and say why; a case changing any of
    the three states all three; and with both given, each written year states both amounts
    unless base revenue is missing."""
    base = inputs.base_drivers
    tax, wc = base.cash_tax_pct_revenue, base.working_capital_pct_revenue
    cases = (
        ("upside_drivers", inputs.upside_drivers),
        ("downside_drivers", inputs.downside_drivers),
    )
    found: list[str | None] = [_one_cell_issue(inputs)]
    if (tax is None) != (wc is None):
        only = "cash_tax_pct_revenue" if tax is not None else "working_capital_pct_revenue"
        way = _SEPARATION if _supported(inputs) else _SPLIT_OR_REASON
        found.append(
            f"Forecast inputs: `base_drivers` gives only `{only}`. Never give only one: {way}."
        )
    elif tax is None:
        found.append(_split_missing(inputs))
        found += [_case_issue(name, case, False) for name, case in cases if case is not None]
    else:
        found.append(_stale_reason_issue(inputs))
        found += [_case_issue(name, case, True) for name, case in cases if case is not None]
        found.append(_written_issue(inputs))
    return tuple(issue for issue in found if issue)


# --- the forecast rows contract (D659, D-A4, D-A11, D-C5) -----------------------------------------

CP2G_FORECAST_ROWS_CONTRACT = "CP-2G forecast rows contract v1"
# The fixed first lines of `scope_limits` (D999): how the downside's interest stress was applied.
FIRST_LINE_SOME = (
    "The downside raises this forecast's own interest by the part of the stress case's increase "
    "that is not already scheduled."
)
FIRST_LINE_NONE = (
    "The downside adds no interest stress, because the stress case's increase is already in "
    "this forecast."
)
FIRST_LINE_UNCHECKED = "The downside's interest was not checked against the stress case."
FIRST_LINE_TOO_LOW = (
    "The stress case counts part of its interest increase as already scheduled, but this "
    "forecast's own interest rises by less than that, so the downside's interest may be too low."
)
FIRST_LINE_UNSTATED = (
    "The stress case does not say how much of its interest increase is already scheduled, so "
    "the downside's interest may be too high."
)
log = logging.getLogger(__name__)
SCHEMA_ISSUE = (
    "Forecast inputs: set `schema_version` to `cpos-forecast-inputs/2` and, when "
    "`downside_shock` is stated, add `rate_increase_base` to it: your first forecast year's "
    "cash interest before the shock, in the block's unit."
)


def rows_marked(task: HandoffTask) -> bool:
    """Whether the instructions carry the rows contract marker (no marker: the checks below are
    not asked, so an older run is judged as before). A task that carries no instructions carries
    no marker (a `HandoffTask` always has them; this is for callers that build a bare task)."""
    head = getattr(task, "instructions", b"").partition(METHOD_MARK.encode())[0]
    return f"\n\n{CP2G_FORECAST_ROWS_CONTRACT}.".encode() in head


def _designated_shocks(cp2a: str) -> tuple[Decimal, Decimal | None]:
    """k and g of the one T2DS.1 row whose `Designation` is `Downside`: its cash-interest increase
    and its `Scheduled Part g`. g is None where the column is absent or its cell is not a fraction
    from 0 to k (CP-2G then applies k whole)."""
    table = method_scripts.register_table(cp2a, "T2DS.1")
    if isinstance(table, str):
        raise Unread(table)
    try:
        at = method_scripts.column(table, "designation", "T2DS.1")[0]
    except method_scripts._NotChecked as error:
        raise Unread(str(error)) from error
    found = [row for row in table[1] if plain(row[at]).casefold() == "downside"]
    if len(found) != 1:
        raise Unread(f"T2DS.1 designates {len(found)} scenarios `Downside`")
    header = [h.casefold().replace("interest rate", "interest") for h in table[0]]
    columns = [i for i, h in enumerate(header) if "interest increase" in h]
    if len(columns) != 1 or share(plain(found[0][columns[0]])) is None:
        raise Unread("T2DS.1's Downside cash-interest increase is not a fraction")
    k = Decimal(share(plain(found[0][columns[0]])) or 0)
    try:
        cell = found[0][method_scripts.column(table, "scheduled part g", "T2DS.1")[0]]
    except (method_scripts._NotChecked, IndexError):
        return k, None
    read = share(plain(cell))
    return (k, Decimal(read)) if read is not None and Decimal(read) <= k else (k, None)


def _wanted_rate(k: Decimal, g: Decimal | None) -> Decimal:
    with localcontext(cp2g._RATIO):
        return (1 + k) / (1 + (g or 0)) - 1


def _rate_text(rate: Decimal) -> str:
    """At most six decimals, trailing zeros dropped, `0` for zero."""
    return format(rate.quantize(Decimal("0.000001"), ROUND_HALF_EVEN).normalize(), "f")


def _scheduled_rise_missing(g: Decimal, interest: str | None, forward: str | None) -> bool:
    """F (`rate_increase_base`) is below R (`base.interest`) x (1 + g) by more than 0.0001 x R.
    Where R or F is missing or R is 0 the comparison is skipped (False): the block's own checks
    refuse a missing F, and a zero R has no scheduled rise to compare with."""
    if not interest or not forward:
        return False
    with localcontext(cp2g._EXACT):
        r = Decimal(interest)
        return r != 0 and Decimal(forward) < r * (1 + g) - Decimal("0.0001") * r


def _fixed_line(
    k: Decimal, g: Decimal | None, interest: str | None = None, forward: str | None = None
) -> str | None:
    """The first line of `scope_limits` that says how the interest stress was applied: the first
    of rows 2 to 6 of the ruling's table that holds (row 1 is `interest_stress_issues`'s)."""
    if k == 0:
        return None
    if g is None:
        return FIRST_LINE_UNSTATED
    if g > 0 and _scheduled_rise_missing(g, interest, forward):
        return FIRST_LINE_TOO_LOW
    return FIRST_LINE_NONE if g == k else FIRST_LINE_SOME


def _line_issue(inputs: cpos_forecast.ForecastInputs, line: str) -> tuple[str, ...]:
    """One issue unless `line` is the block's first `scope_limits` line (case and spacing aside)."""
    first = inputs.scope_limits[0] if inputs.scope_limits else ""
    if " ".join(first.casefold().split()) == line.casefold():
        return ()
    return (f'Forecast inputs: write "{line}" as the first line of `scope_limits`.',)


def interest_stress_issues(
    task: HandoffTask, inputs: cpos_forecast.ForecastInputs, cases: Cases
) -> tuple[str, ...]:
    """`rate_increase` is (1 + k) / (1 + g) - 1 within 0.0001, and `scope_limits` opens with the
    fixed line for it (D999). Documented fail-open, logged at WARNING: nothing is checked when
    CP-2A is not sent. Where CP-2A is sent but its Downside row's k cannot be read, the rate is
    not checked either, but `scope_limits` still opens with the line that says the stress was
    not checked, whatever `rate_increase` is."""
    shock = inputs.downside_shock
    if shock is None or shock.rate_increase_base is None or _forward_interest(cases) is None:
        return ()  # acceptance already returns the base's own issue
    cp2a = task.handoffs.get("CP-2A")
    if cp2a is None:
        log.warning("CP-2A's interest stress not checked (T2DS.1): CP-2A is not sent")
        return ()
    try:
        k, g = _designated_shocks(cp2a.decode("utf-8"))
    except Unread as error:
        log.warning("CP-2A's interest stress not checked (T2DS.1): %s", error)
        return _line_issue(inputs, FIRST_LINE_UNCHECKED)
    issues = []
    wanted = _wanted_rate(k, g)
    with localcontext(cp2g._EXACT):
        off = abs((1 + Decimal(shock.rate_increase)) * (1 + (g or 0)) - (1 + k))
        wrong = off > Decimal("0.0001") * (1 + (g or 0))
    if wrong:
        issues.append(
            f"Forecast inputs: `rate_increase` should be {_rate_text(wanted)}: (1 + k) / (1 + g) "
            f"- 1 for CP-2A's Downside row, k {k} and g {'not stated' if g is None else g}."
        )
    line = _fixed_line(k, g, inputs.base["interest"].amount, shock.rate_increase_base)
    return (*issues, *(_line_issue(inputs, line) if line is not None else ()))


def twice_issues(inputs: cpos_forecast.ForecastInputs) -> tuple[str, ...]:
    """The shock lowers EBITDA by `ebitda_decline`, so a `downside_drivers.ebitda_margin` equal to
    the base margin x (1 - `ebitda_decline`) in every forecast year, within 0.0001, lowers it
    twice. Only that plain form is refused; any other lower margin is a named limit."""
    shock, drivers = inputs.downside_shock, inputs.downside_drivers
    if shock is None or drivers is None or drivers.ebitda_margin is None:
        return ()
    decline = Decimal(shock.ebitda_decline)
    if decline == 0:
        return ()
    base = inputs.base_drivers.ebitda_margin.values
    with localcontext(cp2g._EXACT):
        lowered = all(
            abs(Decimal(d) - Decimal(b) * (1 - decline)) <= Decimal("0.0001")
            for d, b in zip(drivers.ebitda_margin.values, base, strict=True)
        )
    if not lowered:
        return ()
    issue = (
        "Forecast inputs: `downside_drivers` `ebitda_margin` is already the base margin lowered "
        f"by `ebitda_decline` {shock.ebitda_decline}, and the shock lowers EBITDA by it again, "
        "so EBITDA falls twice. State the margin before the shock."
    )
    return (issue,)


def decline_issues(
    stated: cpos_forecast.Shock,
    downside: tuple[str, str] | None,
    scenarios: tuple[tuple[str, str], ...] = (),
) -> tuple[str, ...]:
    """Check CP-2A's downside decline, or any readable scenario if none is designated."""
    declines = tuple(dict.fromkeys(s for s, _ in scenarios))
    if downside is None:
        if not declines or Decimal(stated.ebitda_decline) in {Decimal(s) for s in declines}:
            return ()
        listed = "; ".join(declines[:8])
        if len(declines) > 8:
            listed += f"; and {len(declines) - 8} more"
        issue = (
            f"Forecast inputs: `ebitda_decline` {stated.ebitda_decline} is not a CP-2A scenario. "
            f"CP-2A's table T2DS.1 states these declines: {listed}. Copy one or set "
            "`downside_shock` to null."
        )
        return (issue,)
    if Decimal(stated.ebitda_decline) == Decimal(downside[0]):
        return ()
    return (
        (
            f"Forecast inputs: `downside_shock` `ebitda_decline` {stated.ebitda_decline} is not "
            f"CP-2A's Downside row's {downside[0]}. Copy it unchanged from the row of CP-2A's "
            "table T2DS.1 whose `Designation` is `Downside`."
        ),
    )


def _years(inputs: cpos_forecast.ForecastInputs) -> tuple[int, ...]:
    return tuple(span.year for span in inputs.years)


def _base_issues(
    task: HandoffTask, text: str, inputs: cpos_forecast.ForecastInputs, cases: Cases
) -> tuple[str, ...]:
    problem = rate_base_problem(
        cpos_forecast.stated_rate_base(text),
        inputs.scale or 1,
        cases,
        shock_stated=inputs.downside_shock is not None,
    )
    if problem == NO_FORWARD_INTEREST:
        return (f"Forecast inputs: {problem}.",)
    if problem is not None:
        advice = "State your first forecast year's cash interest before the shock."
        return (f"Forecast inputs: {problem}. {advice}",)
    return interest_stress_issues(task, inputs, cases)


def _row_issues(text: str, inputs: cpos_forecast.ForecastInputs, cases: Cases) -> tuple[str, ...]:
    differing, unread = row_findings(
        text, _years(inputs), cases, Unit(inputs.currency, inputs.scale or 1)
    )
    if not differing and not unread:
        return ()
    details = []
    if differing:
        details.append(
            f"rows differ from the forecast your inputs block defines: {', '.join(differing)}"
        )
    if unread:
        details.append(f"rows could not be checked: {'; '.join(unread)}")
    issue = (
        f"Forecast inputs: {'. '.join(details)}. Correct T2H.4, T2H.5, T2H.6 or the inputs block "
        "so that every Base and Downside row is readable and follows the forecast."
    )
    return (issue,)


def rows_issues(
    task: HandoffTask, text: str, inputs: cpos_forecast.ForecastInputs
) -> tuple[str, ...]:
    """Check T2H.4 to T2H.6 against the forecast calculated from the inputs block.

    Calculation uses the same schema as publication, including month-aligned fiscal years and
    reconciliation of separate cash tax and working capital drivers. Unreadable rows and
    mismatches share a repair issue. Blocked modules are exempt and analyst overpayment
    remains a documented fail-open logged at WARNING.
    """
    if method_scripts.blocked(text):
        return ()
    try:
        cases = cpos_forecast.calculated_cases(text)
    except cp2g.AnalystDebtOverpayment as error:
        log.warning("downside net leverage not checked against Python's: %s", error)
        return ()
    head = (
        (SCHEMA_ISSUE,)
        if inputs.schema_version != cpos_forecast.SCHEMA_VERSION_V2
        else (*_base_issues(task, text, inputs, cases), *twice_issues(inputs))
    )
    return (*head, *_row_issues(text, inputs, cases))
