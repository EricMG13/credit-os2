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
_NAMES = ("cash_tax_pct_revenue", "working_capital_pct_revenue")
_SPLIT = (
    "give both `cash_tax_pct_revenue` and `working_capital_pct_revenue` in `base_drivers`, "
    "adding up to `tax_wc_pct_revenue` in every year (a case that changes any of the three "
    "states all three); state `tax` and `working_capital` in every `forecast_lines` year as "
    "its driver times the year's revenue, an outflow positive, or both as null with that reason "
    f"where base revenue is missing; and keep no `scope_limits` line starting `{TAX_WC_REASON}`"
)
_NONE = (
    "omit `cash_tax_pct_revenue` and `working_capital_pct_revenue` from `base_drivers` and every "
    "case (a case may change `tax_wc_pct_revenue` instead; a case left with no driver is null and "
    "its `UPSIDE` or `DOWNSIDE_DRIVERS` entries go); state `base.taxes`, `base.wc`, and `tax` and "
    "`working_capital` in `forecast_lines`, as null with a reason wherever a combined amount is "
    f"the only basis; and start one `scope_limits` line with `{TAX_WC_REASON}` and the reason"
)
_EITHER = (
    "If CP-1 prints the two separately, name each one's own cell wherever `base` states it, "
    f"{_SPLIT}. If it does not, {_NONE}"
)
_SUPPORTED = (
    "`base.taxes` and `base.wc` both state a CP-1 amount, so the split is supported "
    f"and no reason is accepted: {_SPLIT}"
)


def _cell(inputs: cpos_forecast.ForecastInputs, key: str) -> tuple[str, str] | None:
    """The CP-1 cell `base.<key>` names, folded as `cpos_forecast` looks a cell up, or None."""
    operand = inputs.base[key]
    if operand.amount is None or not operand.row or not operand.header:
        return None
    return cpos_forecast._plain(operand.row), cpos_forecast._plain(operand.header)


def _given(drivers: cp2g.BaseDrivers | cpos_forecast.CaseDrivers | None) -> list[str]:
    """The component drivers `drivers` gives, each in backticks."""
    return [f"`{k}`" for k in _NAMES if drivers is not None and getattr(drivers, k) is not None]


def _gaps(inputs: cpos_forecast.ForecastInputs) -> list[str]:
    """The written years whose `tax` or `working_capital` is null with base revenue stated, or
    stated with it missing."""
    no_revenue = inputs.base["revenue"].amount is None
    return [
        f"{entry.case} {entry.year}"
        for entry in inputs.forecast_lines or ()
        if any((entry.lines[k].amount is None) != no_revenue for k in ("tax", "working_capital"))
    ]


def _reasons(inputs: cpos_forecast.ForecastInputs) -> list[str | None]:
    """The reason each `scope_limits` line starting `TAX_WC_REASON` gives (None: it gives none)."""
    return [
        line.lstrip()[len(TAX_WC_REASON) :].strip() or None
        for line in inputs.scope_limits
        if line.lstrip().startswith(TAX_WC_REASON)
    ]


def _none_faults(inputs: cpos_forecast.ForecastInputs) -> list[str]:
    """What is wrong with an answer that gives no base component driver: a case giving one, or no
    reason line."""
    cases = (
        ("upside_drivers", inputs.upside_drivers),
        ("downside_drivers", inputs.downside_drivers),
    )
    faults = [
        f"`{name}` gives {' and '.join(_given(case))}" for name, case in cases if _given(case)
    ]
    if not any(_reasons(inputs)):
        faults.append(f"no `scope_limits` line starts with `{TAX_WC_REASON}` and a reason")
    return faults


def _split_faults(inputs: cpos_forecast.ForecastInputs, given: list[str]) -> list[str]:
    """What is wrong with an answer that is to give the split: a driver missing, a reason line, or
    a written year whose `tax` or `working_capital` does not follow base revenue."""
    faults: list[str] = []
    if len(given) < 2:
        faults.append(f"`base_drivers` gives {'only ' + given[0] if given else 'neither'}")
    if _reasons(inputs):
        faults.append(f"a `scope_limits` line starts `{TAX_WC_REASON}`")
    if gaps := _gaps(inputs):
        missing = inputs.base["revenue"].amount is None
        state = "stated though base revenue is missing" if missing else "null"
        faults.append(
            f"`tax` or `working_capital` in `forecast_lines` is {state} for {', '.join(gaps)}"
        )
    return faults


def _route(inputs: cpos_forecast.ForecastInputs) -> tuple[list[str], str]:
    """The faults of the answer, and the correction that settles them. Whether CP-1 supports the
    split decides the correction, so each fault comes with the whole of it."""
    taxes, wc = _cell(inputs, "taxes"), _cell(inputs, "wc")
    stated = all(inputs.base[key].amount is not None for key in ("taxes", "wc"))
    given = _given(inputs.base_drivers)
    if stated and (taxes is None or wc is None):
        return ["`base.taxes` and `base.wc` state amounts without naming both cells"], _EITHER
    if taxes is not None and taxes == wc:
        fault = (
            f"`base.taxes` and `base.wc` name one CP-1 cell (row `{taxes[0]}`, period "
            f"`{taxes[1]}`), and one combined amount is neither"
        )
        return [fault], _EITHER
    if not stated and len(given) == 1:
        return [f"`base_drivers` gives only {given[0]}"], _EITHER
    if not stated and not given:
        return _none_faults(inputs), f"CP-1's split is not supported in `base`: {_NONE}"
    way = _SUPPORTED if stated else f"Separate drivers are due: {_SPLIT}"
    return _split_faults(inputs, given), way


def tax_wc_issues(inputs: cpos_forecast.ForecastInputs) -> tuple[str, ...]:
    """The separate cash tax and working capital contract (D1620), for a run whose instructions
    carry its pin (the caller decides that). One issue holds every fault and the whole correction,
    so following it once leaves nothing for a later attempt: where CP-1 supports the split, both
    drivers, the written lines and no reason line; where it does not, no component driver, null
    lines and the reason line; where support is unclear, either of the two."""
    faults, way = _route(inputs)
    if not faults:
        return ()
    return (f"Forecast inputs: separate cash tax and working capital: {'; '.join(faults)}. {way}.",)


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
