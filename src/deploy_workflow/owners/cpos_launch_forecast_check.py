"""CP-2G acceptance: a facility states what happens at its maturity (D659, D-A11), and the
module's Base and Downside rows follow the forecast its inputs block defines (D-A4, D-C5)."""

import logging
from decimal import Decimal

from deploy_workflow import method_scripts
from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners import cp2g, cpos_forecast
from deploy_workflow.owners.cpos_forecast_rows import (
    ONE,
    Cases,
    Unread,
    figure,
    rate_base_problem,
    row_findings,
    shown,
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
    found = [row[0] for row in table[1] if row[at].strip().casefold() == "downside"]
    if len(found) != 1:
        raise Unread(f"T2DS.1 designates {len(found)} scenarios `Downside`")
    return found[0]


def _cp2a_stressed_interest(cp2a: str) -> tuple[Decimal, int]:
    """CP-2A's `Stressed cash interest` of the Downside scenario (T2DS.3) and its places."""
    scenario = _designated_scenario(cp2a)
    table = method_scripts.register_table(cp2a, "T2DS.3")
    if isinstance(table, str):
        raise Unread(table)
    names = [method_scripts.bare(c).strip().casefold() for c in table[0]]
    if names.count(scenario.casefold()) != 1:
        raise Unread(f"T2DS.3 has no single column headed {scenario}")
    rows = [r for r in table[1] if r[0].strip().casefold().startswith("stressed cash interest")]
    if len(rows) != 1:
        raise Unread(f"T2DS.3 has {len(rows)} `Stressed cash interest` rows")
    read = figure(rows[0][names.index(scenario.casefold())])
    if read is None:
        raise Unread("T2DS.3's `Stressed cash interest` cell is not a figure")
    return read


def stressed_interest_issue(
    task: HandoffTask, inputs: cpos_forecast.ForecastInputs
) -> tuple[str, ...]:
    """(1 + `rate_increase`) x `rate_increase_base` must be CP-2A's stressed cash interest to one
    unit in the last place CP-2A states. Documented fail-open, logged at WARNING with its reason,
    and nothing is checked: CP-2A not sent, no T2DS.3 or no single `Downside` designation, no such
    row, or a cell that is not a number (delivery does not receive CP-2A)."""
    shock = inputs.downside_shock
    if shock is None or shock.rate_increase_base is None:
        return ()
    try:
        if "CP-2A" not in task.handoffs:
            raise Unread("CP-2A is not sent")
        stated, places = _cp2a_stressed_interest(task.handoffs["CP-2A"].decode("utf-8"))
    except Unread as error:
        log.warning("CP-2A's stressed cash interest not checked (T2DS.3): %s", error)
        return ()
    product = (1 + Decimal(shock.rate_increase)) * Decimal(shock.rate_increase_base)
    if abs(product - stated) <= ONE.scaleb(-places):
        return ()
    return (
        (
            "Forecast inputs: (1 + `rate_increase`) x `rate_increase_base` is "
            f"{shown(product, places)}, but CP-2A's stressed cash interest is "
            f"{shown(stated, places)}. Restate `rate_increase` over your own "
            "`rate_increase_base` so that the product is CP-2A's figure."
        ),
    )


def decline_issues(
    stated: cpos_forecast.Shock, downside: tuple[str, str] | None
) -> tuple[str, ...]:
    """Under the rows contract only `ebitda_decline` is copied from CP-2A's Downside row (None:
    no designated row to compare); `rate_increase` is checked against its base instead."""
    if downside is None or Decimal(stated.ebitda_decline) == Decimal(downside[0]):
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
    try:
        problem = rate_base_problem(
            cpos_forecast.stated_rate_base(text),
            inputs.scale or 1,
            cases,
            shock_stated=inputs.downside_shock is not None,
        )
    except Unread as error:
        log.warning("`rate_increase_base` not checked against the forecast: %s", error)
        return ()
    if problem is not None:
        advice = "State your first forecast year's cash interest before the shock."
        return (f"Forecast inputs: {problem}. {advice}",)
    return stressed_interest_issue(task, inputs)


def _row_issues(text: str, inputs: cpos_forecast.ForecastInputs, cases: Cases) -> tuple[str, ...]:
    differing, unread = row_findings(text, _years(inputs), cases, inputs.scale or 1)
    for reason in unread:
        log.warning("forecast rows not fully checked against the inputs block: %s", reason)
    if not differing:
        return ()
    return (
        (
            "Forecast inputs: these rows of T2H.4, T2H.5 and T2H.6 differ from the forecast your "
            f"inputs block defines: {', '.join(differing)}. Correct the block or the rows so that "
            "every Base and Downside row follows the forecast the block defines."
        ),
    )


def rows_issues(
    task: HandoffTask, text: str, inputs: cpos_forecast.ForecastInputs
) -> tuple[str, ...]:
    """Acceptance under the rows contract marker: the block's schema and `rate_increase_base`,
    then every Base and Downside row of T2H.4 to T2H.6 against the forecast the block defines.
    Documented fail-open, each logged at WARNING with its reason: nothing is raised for a blocked
    module or an analyst overpayment, and a table, column or cell that cannot be read is not
    compared (CP-OS withholds the forecast at delivery, `withhold_problems`)."""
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
