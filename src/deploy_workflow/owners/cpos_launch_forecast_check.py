"""CP-2G acceptance: a facility states what happens at its maturity (D659, D-A11), and the
module's Base and Downside rows follow the forecast its inputs block defines (D-A4, D-C5)."""

import logging
import re
from decimal import Decimal, localcontext

from deploy_workflow import method_scripts
from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners import cp2g, cpos_forecast
from deploy_workflow.owners.cpos_forecast_rows import (
    NO_FORWARD_INTEREST,
    NULL_SHOCK_ADVICE,
    ONE,
    Cases,
    Unit,
    Unread,
    _forward_interest,
    figure,
    plain,
    rate_base_problem,
    row_findings,
    shown,
    stated_unit,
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


# --- the forecast rows contract (D659, D-A4, D-A11, D-C5) -----------------------------------------

CP2G_FORECAST_ROWS_CONTRACT = "CP-2G forecast rows contract v1"
log = logging.getLogger(__name__)
_UNCHECKED_INTEREST = "The downside's interest was not checked against the stress case."
_INTEREST_ROW = re.compile(r"stressed cash interest(?:\s*(?:\(([^()]*)\)|\[([^\[\]]*)\]))?")
_SCALE_EXPONENT = {"bn": 3, "m": 0, "k": -3, "units": -6}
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


def _designated_scenario(cp2a: str) -> str:
    """The scenario id of the one T2DS.1 row whose `Designation` is `Downside`."""
    table = method_scripts.register_table(cp2a, "T2DS.1")
    if isinstance(table, str):
        raise Unread(table)
    try:
        at = method_scripts.column(table, "designation", "T2DS.1")[0]
    except method_scripts._NotChecked as error:
        raise Unread(str(error)) from error
    found = [plain(row[0]) for row in table[1] if plain(row[at]).casefold() == "downside"]
    if len(found) != 1:
        raise Unread(f"T2DS.1 designates {len(found)} scenarios `Downside`")
    return found[0]


def _is_interest_row(label: str) -> bool:
    match = _INTEREST_ROW.fullmatch(method_scripts._label(plain(label)))
    if match is None:
        return False
    suffix = match[1] or match[2]
    return suffix is None or any(stated_unit("", label))


def _cp2a_stressed_interest(cp2a: str, unit: Unit) -> tuple[Decimal, int]:
    """The T2DS.3 Downside interest and its precision, converted to the block's unit."""
    scenario = _designated_scenario(cp2a)
    table = method_scripts.register_table(cp2a, "T2DS.3")
    if isinstance(table, str):
        raise Unread(table)
    opening_id = re.compile(rf"{re.escape(scenario)}(?=$|[\s(:])", re.IGNORECASE)
    columns = [i for i, header in enumerate(table[0]) if opening_id.match(plain(header))]
    if len(columns) != 1:
        raise Unread(f"T2DS.3 has no single column headed {cpos_forecast._cut(scenario)}")
    rows = [row for row in table[1] if _is_interest_row(row[0])]
    if len(rows) != 1:
        raise Unread(f"T2DS.3 has {len(rows)} `Stressed cash interest` rows")
    at = columns[0]
    cell = rows[0][at]
    currency, scale = stated_unit(cell, rows[0][0], table[0][at])
    read = figure(cell)
    if read is None:
        raise Unread("T2DS.3's `Stressed cash interest` cell is not a figure")
    if currency and unit.currency and currency != unit.currency:
        raise Unread(f"T2DS.3's currency is {currency}; the block uses {unit.currency}")
    value, places = read
    shift = 0 if scale is None else _SCALE_EXPONENT[scale] + (3 if unit.scale == 1000 else 0)
    return value.scaleb(shift), places - shift


def stressed_interest_issue(
    task: HandoffTask, inputs: cpos_forecast.ForecastInputs, cases: Cases
) -> tuple[str, ...]:
    """Published downside interest must match CP-2A to one unit in its last stated place.

    D918 amends the logged fail-open: when CP-2A was sent but its figure cannot be checked,
    require the model to disclose that limitation. An absent handoff only logs the reason.
    """
    shock = inputs.downside_shock
    if shock is None or shock.rate_increase_base is None:
        return ()
    forward = _forward_interest(cases)
    if forward is None:
        return ()  # acceptance already returns NO_FORWARD_INTEREST
    cp2a = task.handoffs.get("CP-2A")
    if cp2a is None:
        log.warning("CP-2A's stressed cash interest not checked (T2DS.3): CP-2A is not sent")
        return ()
    unit = Unit(inputs.currency, inputs.scale or 1)
    try:
        stated, places = _cp2a_stressed_interest(cp2a.decode("utf-8"), unit)
    except Unread as error:
        log.warning("CP-2A's stressed cash interest not checked (T2DS.3): %s", error)
        return _unchecked_interest_issue(inputs.scope_limits)
    with localcontext(cp2g._EXACT):
        product = forward * unit.scale * (1 + Decimal(shock.rate_increase))
        if abs(product - stated) <= ONE.scaleb(-places):
            return ()
    return (
        (
            "Forecast inputs: applying `rate_increase` to your forecast's first-year cash "
            "interest gives "
            f"{shown(product, places)}, but CP-2A's stressed cash interest is "
            f"{shown(stated, places)}. Restate `rate_increase` over your own "
            "`rate_increase_base` so that the product is CP-2A's figure. "
            "If that needs an increase below 0 or above 1, set `downside_shock` to null and "
            f"state the downside in `downside_drivers`. {NULL_SHOCK_ADVICE}"
        ),
    )


def _unchecked_interest_issue(limits: tuple[str, ...]) -> tuple[str, ...]:
    first = limits[0] if limits else ""
    if " ".join(first.casefold().split()) == _UNCHECKED_INTEREST.casefold():
        return ()
    return (f'Forecast inputs: write "{_UNCHECKED_INTEREST}" as the first line of `scope_limits`.',)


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
            f"`downside_shock` to null. {NULL_SHOCK_ADVICE}"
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
        return (f"Forecast inputs: {problem}. {NULL_SHOCK_ADVICE}",)
    if problem is not None:
        advice = "State your first forecast year's cash interest before the shock."
        return (f"Forecast inputs: {problem}. {advice}",)
    return stressed_interest_issue(task, inputs, cases)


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
    """Acceptance under the rows contract marker: the block's schema and `rate_increase_base`,
    then every Base and Downside row of T2H.4 to T2H.6 against the forecast the block defines.
    Unreadable rows and mismatches share a repair issue. Blocked modules are exempt and
    analyst overpayment remains a documented fail-open logged at WARNING."""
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
        else _base_issues(task, text, inputs, cases)
    )
    return (*head, *_row_issues(text, inputs, cases))
