"""The tables CP-OS asks of a module beside its report routes (the chart strip, owner, event
and map tables) and the checks that read them (``chart_issues``). Moved from
``cpos_launch``; the launcher re-exports every name.
"""

import re
from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Context, Decimal, localcontext
from typing import Any, cast

from deploy_workflow import confidence, method_scripts, method_scripts_cp2e
from deploy_workflow import cp2_scorecard as scorecard
from deploy_workflow import handoff_schemas as _schemas
from deploy_workflow.changes import same_period
from deploy_workflow.credit_os.handoff_fields import reader_problems
from deploy_workflow.credit_os.source import parse_source, source_table_cells, table_row
from deploy_workflow.credit_os_catalogue import (
    carries_date,
    chart_row,
    is_reported,
    period_order,
)
from deploy_workflow.handoff_delivery import MarkdownRoute
from deploy_workflow.markdown_delivery import STRIP_FIGURES
from deploy_workflow.method_scripts import _plain, blocked, heading_table, register_table
from deploy_workflow.owners import cpos_cp1_check as cp1_check
from deploy_workflow.owners import cpos_forecast, cpos_security_tables
from deploy_workflow.owners.cpos_cp1_statements import _findings
from deploy_workflow.owners.cpos_launch_methods import _SCORE, METHODS, pathway_method
from deploy_workflow.prose_checks import ISO_4217, _strip_comments
from deploy_workflow.research.weblookup import _unwrap_line

# Fixed so any run's charts can be read without issuer-specific row selectors.
MONEY = cp1_check.MONEY  # CP-1's money tables' unit, resolved per handoff by `money_unit`.
# Sent with the money tables of CP-2D, CP-3C and CP-4C only: CP-1's own check block defines the
# term for CP-1 (docs/rulings/2026-11-16-reporting-currency-from-sources.md).
MONEY_UNIT_RULE = (
    "The money unit is the unit of Financial foundation's statements: `US$m` when they are in "
    "USD, else their currency code and `m` (`GBPm`, `EURm`, `CHFm`), in millions. "
    "A debt instrument in another currency enters at Financial foundation's T4.18 `Reporting "
    "Currency Amount`; an amount it does not state in its statements' currency is `Not supplied: "
    "<reason>`, and a total that needs it is not calculable with that reason, never partial. "
    "Never convert at a rate of your own."
)
CHART_TABLES: dict[str, tuple[str, tuple[str, ...], str]] = {
    "S.1": ("Chart data: leverage", ("Total debt / EBITDA", "Net debt / EBITDA"), "x"),
    "S.2": ("Chart data: interest cover", ("EBITDA / cash interest",), "x"),
    "S.3": ("Chart data: liquidity", ("Cash", "Undrawn committed facilities"), MONEY),
    "S.4": ("Chart data: debt maturities", ("Debt maturing",), MONEY),
}
CHART_BLOCKS = frozenset(STRIP_FIGURES) - {"yield-against-maturity"}
NOT_SUPPLIED = "Not supplied:"
PLAIN_NUMBER = _schemas.PLAIN_NUMBER


COVERAGE_PIN = "Coverage data contract R06 v1"
COVERAGE_R07_PIN = "Coverage data contract R07 v1"
SPLIT_CELLS_PIN = "Split cell contract R07 v1"
RATE_GRID_PIN = "Rate shock chart contract R07 v1"
RATE_GRID_RULE = (
    f"{RATE_GRID_PIN}. If you include Interest rate shock, its 100 bp after-hedge cash cost "
    "must copy the magnitude of the written T2F.5 +100 bps cash-interest impact with its "
    "currency and scale. An unsupported after-hedge amount is a reasoned gap. Keep any "
    "issuer-reported sensitivity distinct. Keep each canonical register's exact `Source Trace` "
    "column header from the method (never rename it to `Source`).\n\n"
)
MARKET_YIELD_PIN = "Market yield chart contract R07 v1"
MARKET_YIELD_HEADING = _schemas.MARKET_YIELD_HEADING
MARKET_YIELD_RULE = (
    f"{MARKET_YIELD_PIN}. For a numeric Yield use % and start Basis and limitation with "
    "`Yield basis: YTM.`, `Yield basis: YTW.`, or `Yield basis: YTC.`. Use one basis "
    "across plotted yields. Use the T3E.1 security_id as Instrument. Begin its timestamp "
    "with the observed ISO date. Copy that date to Quote date, within the evidence cutoff. "
    "Copy the exact T3E.2 yield, e.g. YTM 6.20%. Separate different yield measures "
    "with semicolons. "
    "When the source supplies no dated observation or only an assigned test date, write "
    "a gap for Yield and keep the source-reported figure in the analytical register.\n\n"
)
UNCONFIRMED_QUOTE_MODULES = frozenset({"CP-2H", "CP-3D", "CP-6"})
UNCONFIRMED_QUOTE_RULE = (
    "Unconfirmed quote contract R08 v1. A market quote is confirmed for an issuer instrument "
    "only when the terms it states (a unique identifier, or enough of issuing entity, type or "
    "seniority, currency, size, margin or coupon, and maturity) identify exactly one of the "
    "issuer's own instruments in the supplied filings or debt documents, and those documents "
    "explain any substantive difference. A shorthand name or trivial clerical slip does not "
    "reject it. A name alone, bare terms such as maturity, or terms that fit more than one "
    "instrument do not confirm it. Judge each quote on its own. Where Security selection is "
    "supplied and confirms or rejects the quote, its finding decides. Treat an "
    "unconfirmed quote as not supplied for the issuer: it supports no figure, rating, "
    "comparison, label or conclusion about the issuer in any sentence, table, chart or "
    "calculation, and calling it indicative does not change that. Write `Not supplied: "
    "<reason>` in each required cell it leaves empty, and do not block the module for those "
    "gaps alone. Keep it out of the method's registers, Chart data and Coverage data. List "
    "unconfirmed quotes once, in an appendix table after the last register, under a heading "
    "`Unconfirmed quotes` of the same level as the registers' headings, with the source's own "
    "names, their written figures and why each is unconfirmed. Confirmed quotes stay, and so do "
    "the peers', indices' and benchmarks' own quotes, audited fair values, contractual terms, "
    "and ratings an agency or a filing states, however they reach you (a rating printed only "
    "with an unconfirmed quote in another source does not count).\n\n"
)
COVERAGE_HEADING = "Coverage data"
COVERAGE_COLUMNS = ("Field", "Period", "Value", "Unit", "Basis")
REFINANCING_PATH_HEADING = "Refinancing paths"
REFINANCING_PATH_COLUMNS = ("Path", "Feasibility", "Likelihood")
PATH_LEVELS = ("Low", "Medium", "High", "Not assessed")
NO_ASSESSED_PATH = "No path assessed"
LEGAL_BASKETS_HEADING = "Covenant baskets"
LEGAL_BASKETS_COLUMNS = ("Basket", "Type", "Floor", "Share of EBITDA", "Ratio test")
NO_ASSESSED_BASKET = "No basket assessed"
LEGAL_TEST = "tightest test"
LEGAL_LEVEL = "tightest test level"
LEGAL_HEADROOM = "tightest test headroom"
LEGAL_CAPACITY_FIELDS = ("restricted-payment basket capacity", "debt basket capacity")
LEGAL_BLOCKER = re.compile(r"blocker \((\S(?:.*\S)?)\)")
NO_ASSESSED_BLOCKER = "blocker (Not assessed)"
RECOVERY_BY_CLASS = _schemas.RECOVERY_BY_CLASS
RECOVERY_FIELD = "recovery"
FULCRUM_FIELD = "fulcrum class"
RECOVERY_NO_SCOPE = "Not assessed"
DISTRESS_NOT_MET = re.compile(
    r"^(?:not met|not applicable|not triggered|does not qualify)\b", re.IGNORECASE
)
CASH_BRIDGE_PIN = "Cash conversion contract G29 v1"
CAPITAL_STRUCTURE_PIN = "Capital structure contract O9 v1"
PERIOD_TABLE_HEADER = f"| {' | '.join(cp1_check.PERIOD_HEADER)} |"
PERIOD_TABLE_REQUIRED = (
    f"write one Period table in `## Findings` headed exactly `{PERIOD_TABLE_HEADER}`"
)
PERIOD_TABLE_DATES = "write the End dates in the Period table as `YYYY-MM-DD`"
CAPITAL_BASES = ("book value", "market value")
DEBT_STACK_HEADING = _schemas.DEBT_STACK_HEADING
SHARE_OF_EV_PREFIX = "share of EV"
SHARE_FIELD = re.compile(rf"{SHARE_OF_EV_PREFIX} \((.+)\)")
CAPITAL_FIXED_FIELDS = {
    "enterprise value": MONEY,
    "enterprise value basis": "text",
    "enterprise value date": "date",
    "equity value": MONEY,
    "equity value basis": "text",
}
# CP-1's capital-structure field names; each share of EV row is `share of EV (<Facility>)`.
CAPITAL_STRUCTURE_FIELDS = {**CAPITAL_FIXED_FIELDS, SHARE_OF_EV_PREFIX: "%"}
BRIDGE_TOLERANCE = Decimal("0.5")  # proposed; owner to confirm (S7 brief T1)
COVERAGE_PERIOD_KINDS = ("FY", "LTM", "Q", "H", "9M", "YTD", "PYTD", "PF")
COVERAGE_FIELDS: dict[str, dict[str, str]] = {
    "CP-1": {
        "revenue": MONEY,
        "EBITDA reported": MONEY,
        "EBITDA adjusted": MONEY,
        "EBITDA margin": "%",
        "capex": MONEY,
        "FCF": MONEY,
        "working capital": MONEY,
        "total debt": MONEY,
        "net debt": MONEY,
        "gross leverage": "x",
        "net leverage": "x",
        "secured leverage": "x",
        "interest cover": "x",
        "cash": MONEY,
        "undrawn committed facilities": MONEY,
        "fiscal year end": "date",
        "period kind": "text",
        "period end date": "date",
    },
    "CP-1A": {
        "sponsor": "text",
        "ownership type": "text",
        "segment count": "count",
        "largest segment's share of revenue": "%",
    },
    "CP-1B": {"revenue growth YoY": "%", "EBITDA growth YoY": "%", "margin change": "bps"},
    "CP-1D": {
        "add-backs as a share of EBITDA": "%",
        "quality-adjusted EBITDA": MONEY,
        "quality-adjusted leverage": "x",
    },
}
R07_COVERAGE_FIELDS = {
    "CP-2": dict.fromkeys(scorecard.FACTORS, "level"),
    "CP-2A": {"stressed net leverage": "x", "interest cover": "x", "FCF / debt": "fraction or %"},
    "CP-2D": {"runway in months": "months", "FCF / debt": "%", "cash conversion": "%"},
    "CP-2G": {
        "net leverage (Base)": "x",
        "interest cover (Base)": "x",
        "net leverage (Downside)": "x",
        "interest cover (Downside)": "x",
    },
    "CP-2H": {
        "rating": "text",
        "outlook": "text",
        "rating date": "date",
        "notches to next trigger": "notches",
    },
    "CP-3": {
        **{
            col.lower() if col != "DM" else col: unit
            for col, unit in cpos_security_tables.UNITS.items()
        },
        "rating": "text",
    },
    "CP-3C": {
        "maturities in the next 24 months": MONEY,
        "maturities over liquidity": "x",
        "LME likelihood": "text",
    },
    "CP-4": {
        LEGAL_TEST: "text",
        LEGAL_LEVEL: "x",
        LEGAL_HEADROOM: "x",
        **dict.fromkeys(LEGAL_CAPACITY_FIELDS, MONEY),
        "MFN": "text",
    },
    "CP-4C": {RECOVERY_FIELD: "%", FULCRUM_FIELD: "text"},
}


def coverage_pin(module: str) -> str:
    return COVERAGE_R07_PIN if module in R07_COVERAGE_FIELDS else COVERAGE_PIN


def _coverage_fields(module: str, *, cash_bridge: bool = True) -> dict[str, str] | None:
    """The fields a module owes. CP-1's `working capital` belongs to the G-29 contract only: a
    task whose instructions carry the older R06 v1 pin alone is held to the older field set."""
    fields = COVERAGE_FIELDS.get(module) or R07_COVERAGE_FIELDS.get(module)
    if module == "CP-1" and fields is not None and not cash_bridge:
        return {k: v for k, v in fields.items() if k != "working capital"}
    return fields


LEGAL_COVERAGE_PERIOD_RULE = (
    "Use one Period for the current assessment. Name the tightest applicable test "
    "with the exact Test label in Chart data: covenant headroom. Copy its Threshold, "
    "Headroom (no `+`; a negative keeps `-`) and Reporting unit. Use x for gap units with no "
    "named test. Copy the stated currently available restricted-payment and debt capacity. "
    "For each known amount, record the Coverage Field as its exact Basket / Test label "
    "on a T4C.5 summary row, with Remaining Capacity as amount and reporting unit "
    "(e.g. 0 US$m). Give the method's overlap and usage basis. A floor, possible "
    "ratio route or estimated ceiling is not available room. "
    "Keep the MFN qualifier and status as written. Give explicit gaps for missing "
    "evidence or out-of-scope work. If the source gate blocks analysis, all values "
    "are gaps with the gate reason. "
)

LEGAL_NO_CAPACITY_PERIOD_RULE = (
    "Use one Period for the current assessment. Covenant testing and capacity are outside "
    "this analysis scope. Give the tightest test, its level and headroom (Unit x) and both "
    "basket capacity fields as gaps that give this reason. State MFN and each named blocker "
    "only from this scope's evidence, else give gaps. "
)


def _capacity_in_scope(phases: Sequence[str]) -> bool:
    """CP-4's covenant tests, chart and T4C.5 baskets belong to Covenant capacity (CP-4A)."""
    return not phases or "CP-4A" in phases


_DEFAULT_COVERAGE_PERIOD_RULE = (
    "Use the stated period of your finding or the current period with an explicit gap. "
)
_COVERAGE_PERIOD_RULES: dict[str, str] = {
    "CP-1": (
        "Use the exact Period labels and End dates of your Period table. "
        f"Use period kind from {', '.join(COVERAGE_PERIOD_KINDS)}. "
        "Head statement columns only in the `FY2024`, `Q1 2025`, `H1 2025` or `9M 2025` "
        "forms, with a quarter column where the sources hold quarterly figures; do not head "
        "a statement column with an LTM period. Write each period you state, an LTM period "
        "included, in the Period table and in Coverage data (every field, gaps allowed) with "
        "its period kind (`FY`, `Q` or `LTM`) and its period end date. A period kind the "
        "sources do not hold is not written and no column is padded. "
    ),
    "CP-1A": (
        "Use one Period for the current assessment across all four CP-1A fields; when segment "
        "share is annual only, note the segment fiscal period in the Basis column. "
    ),
    "CP-1D": (
        "Use one Period for the current assessment across all three CP-1D fields; "
        "when leverage uses a balance-sheet date and add-backs use a flow period, "
        "note both in the Basis column. "
    ),
    "CP-2": (
        "Use one assessment period for the scorecard in T2.13. Copy each written level "
        "as an integer from 1 to 5, with its basis. For Not scored, give the missing "
        "evidence as a gap reason. "
    ),
    "CP-2G": (
        "Use the first two fiscal years in the inputs block as `FYyyyyE`. If the block "
        "gives no dated horizon, use `Not supplied` as the period with an explicit gap "
        "for each field. (Base) is case REFERENCE of the forecast calculated from your "
        "inputs block. (Downside) is its case DOWNSIDE when the block states "
        "downside_shock (that shock over downside_drivers, or over base drivers when "
        "there are none), else its case DOWNSIDE_DRIVERS; with neither, give a gap. Net "
        "leverage is (closing debt - closing cash) / EBITDA and interest cover is EBITDA / "
        "cash interest. Each stated value is checked against that calculation: write it "
        "rounded half up to two decimal places (any further places must also match), with "
        "its sign and its basis. Give a gap where the calculation has no value, including "
        "net leverage when closing cash is negative. "
    ),
    "CP-2D": (
        "Use the period of your liquidity assessment. For a runway that is not reached "
        "within the assessed horizon, give that horizon in the gap reason. State the "
        "numerator and denominator basis for each ratio and keep the written sign. "
    ),
    "CP-3C": (
        "Use the start date of the 24-month window as your Period. Keep a reported and "
        "a distinct pro-forma window on different Period labels. State the exact "
        "maturities and matching liquidity basis for the multiple. Give the module's "
        "LME likelihood in its written words. State a gap if no complete window is assessed. "
    ),
}


def _coverage_period_rule(module: str) -> str:
    return _COVERAGE_PERIOD_RULES.get(module, _DEFAULT_COVERAGE_PERIOD_RULE)


CASH_BRIDGE_RULE = (
    f"{CASH_BRIDGE_PIN}. In `### T4.5 Cash flow statement` write each of these on its own row, "
    "with exactly these Line item names, for every period column: `Cash Interest Paid` and "
    "`Cash Taxes Paid` as positive amounts paid; `Change in Working Capital`, "
    "`Other Operating Items` and `Capital Expenditures` signed as cash flows (an outflow "
    "as `-40`, not `(40)`); `Net Cash from Operating Activities`; and `Free Cash Flow` (after "
    "capex). Write `Not supplied: <reason>` for an unstated step. Never "
    "compute a step or residual to balance the bridge. Write the Coverage data "
    "`working capital` field as the period's change in working capital as written.\n\n"
)


CAPITAL_STRUCTURE_RULE = (
    f"{CAPITAL_STRUCTURE_PIN}. In the same Coverage data table write these fields once, under the "
    "one Period whose End date is the latest in your Period table, not in the other periods: "
    "enterprise value: the stated money unit in millions; enterprise value basis: text; "
    "enterprise value date: date; equity value: the stated money unit in millions; equity "
    "value basis: text; and, for each "
    f"Facility of `### {DEBT_STACK_HEADING}` as written there, share of EV (<Facility>): %. State "
    "enterprise value and equity value only as a source states them, and write `Not supplied: "
    "<reason>` here when none does; the debt stack still gets no enterprise value row unless a "
    "source states it. The enterprise value date is the pricing or measurement date of "
    "that value. A basis is `book value` or `market value`. A share of EV is stated by a source "
    "or worked out from a stated enterprise value and that facility's stated amount, with both "
    "named in Basis. A share you work out has a Basis starting `Worked out from` that names the "
    "stated enterprise value and the facility's stated amount as written. Write `Not supplied: "
    "<reason>` where a source does not state it; a stated "
    "value states its basis.\n\n"
)


def coverage_instructions(module: str, phases: Sequence[str] = ()) -> str:
    fields = _coverage_fields(module)
    if fields is None:
        return ""
    period_rule = _coverage_period_rule(module)
    money_rule = (
        "Use the stated money unit in millions (e.g. US$m or EURm), "
        "or write the money unit in Unit only for a gap when the currency is not established. "
    )
    count = "Each period has each field once"
    if module == "CP-2A":
        count = (
            "Each period has each field once per T2DS.1 case. Append its exact name in "
            "parentheses to each Field. Use (Not assessed) with gaps only when T2DS.1 gives no "
            "cases. Use net leverage and cover as written. Preserve FCF / debt's unit and sign. "
            "Required fields"
        )
    if module == "CP-2H":
        count = (
            "Use one Period for this assessment. Give each current agency and rated scope "
            "its own set of fields, each suffixed with (Agency / Scope) as named in the "
            "T2R.1 or T2R.2 rating register. Keep issuer and instrument ratings separate. "
            "Use (Not assessed) with gaps when there is no current named scope. A rating "
            "date is the effective action date. If the evidence explicitly states the "
            "distance to the next rating trigger, record it in the register's `Notches to "
            "next trigger` column and copy it. Give a gap when it is unavailable. Neither "
            "financial metric headroom nor agency divergence supplies this distance. "
            "Required fields"
        )
    if module == "CP-4":
        period_rule = (
            LEGAL_COVERAGE_PERIOD_RULE
            if _capacity_in_scope(phases)
            else LEGAL_NO_CAPACITY_PERIOD_RULE
        )
        fields = {**fields, **dict.fromkeys((LEGAL_LEVEL, LEGAL_HEADROOM), "test unit")}
        count = (
            "For each named blocker write one blocker (Name) row, Unit yes/no, "
            "with Yes when present, No when ruled out, or an evidence gap. If none are named, "
            "write one blocker (Not assessed) row with the reason as a gap. Other fields"
        )
    if module == "CP-4C":
        count = (
            "Use one Period for the assessment. Write one recovery field suffixed with "
            "(Scenario / Class) for each named pair in Chart data: recovery by class. "
            "Copy its Recovery % exactly. Write one fulcrum class field suffixed with "
            "(Scenario/EV range) as named in T4E.6 and copy the whole written class or range. "
            "Keep a documented no-fulcrum result as written. Use (Not assessed) for either "
            "field with a gap when its source has no named scope. No distress gate means "
            "reasoned gaps for both fields. Required fields"
        )
    if module == "CP-3":
        money_rule = ""
        count = (
            "Copy each Instrument data row's Period, values and Size Unit verbatim (for example "
            "`EUR million` or `USD million`, never `EURm` or `US$m`), or `money unit` for an "
            "unknown size with unknown currency. Suffix each Field with (Instrument) and use "
            "rating (Instrument / Agency) for each agency column. Copy each Instrument data row's "
            "Basis verbatim into every Coverage row for that instrument (do not shorten or "
            "specialize Basis per field). Keep written gaps and precise digits. Required fields"
        )
    units = "; ".join(f"{field}: {unit}" for field, unit in fields.items())
    paragraph = (
        f"{coverage_pin(module)}. In Findings write one `### {COVERAGE_HEADING}` table headed "
        f"`| {' | '.join(COVERAGE_COLUMNS)} |`. {count}: {units}. Field holds only the name "
        "before the colon, plus a suffix in parentheses only where these instructions ask for one. "
        f"{period_rule}"
        "Use a plain decimal for numeric fields, a nonnegative integer for count, text for text "
        f"and YYYY-MM-DD for date. {money_rule}"
        "Write Not supplied: <reason> for an unstated value. Basis is the source column: "
        "keep exact quantities, qualifications and their source.\n\n"
    )
    return paragraph + (CASH_BRIDGE_RULE + CAPITAL_STRUCTURE_RULE if module == "CP-1" else "")


def split_cell_instructions(module: str, phases: Sequence[str] = ()) -> str:
    if module == "CP-3":
        return f"{SPLIT_CELLS_PIN}. {cpos_security_tables.INSTRUCTIONS}\n\n"
    if module == "CP-4" and not _capacity_in_scope(phases):
        return (
            f"{SPLIT_CELLS_PIN}. Covenant capacity is outside this analysis scope. In Findings "
            f"write one `### {LEGAL_BASKETS_HEADING}` table headed "
            f"`| {' | '.join(LEGAL_BASKETS_COLUMNS)} |` with one row named {NO_ASSESSED_BASKET} "
            "and `Not supplied: <reason>` in every other cell.\n\n"
        )
    if module == "CP-4":
        return (
            f"{SPLIT_CELLS_PIN}. In Findings write one `### {LEGAL_BASKETS_HEADING}` "
            f"table headed `| {' | '.join(LEGAL_BASKETS_COLUMNS)} |`. Use one named basket "
            "per row, identified as in T4C.5. Keep the floor solely as a nonnegative amount "
            "followed by its ISO currency code and stated scale (e.g. 250 USD million). "
            "Share of EBITDA is the written percentage (e.g. 10%); the ratio cell holds its "
            "written test, with comparator and qualifications. Give Not supplied: <reason> "
            "in any unstated or inapplicable cell. Keep formula, conditions, available room, "
            "usage and sources in T4C.5. If no basket is assessable, write one row named "
            f"{NO_ASSESSED_BASKET} and give reasons as gaps in its other cells.\n\n"
        )
    if module != "CP-3C":
        return ""
    return (
        f"{SPLIT_CELLS_PIN}. In Findings write one `### {REFINANCING_PATH_HEADING}` table "
        f"headed `| {' | '.join(REFINANCING_PATH_COLUMNS)} |`. This table also serves the "
        "Refinancing paths report selector when requested. Write one named path per row "
        "using the same names as your path assessment. Feasibility and Likelihood each use "
        f"one of {', '.join(PATH_LEVELS)}. Keep direction, evidence and qualifications in "
        "T3D.6. If the evidence supports only a direction or a level is unassessed, write "
        f"`Not assessed` for that level. If there are no applicable paths, write one row "
        f"`| {NO_ASSESSED_PATH} | Not assessed | Not assessed |` and give the reason in "
        "Limitations. Keep the T3D.6 register with its method evidence. Keep each canonical "
        "register's exact `Source Trace` column header from the method (never rename it to "
        "`Source`).\n\n"
    )


def _chart_route(block_id: str, figure: str) -> MarkdownRoute:
    heading, columns, unit = CHART_TABLES[figure]
    return MarkdownRoute(
        module_id="CP-1",
        heading=heading,
        kind="chart",
        block_id=block_id,
        figure_id=cast(Any, figure),
        value_columns=columns,
        orientation="period-rows",
        # The route's class; CP-1's money unit is resolved per handoff (`_owner_table`).
        chart_unit=cast(Any, "US$m" if unit == MONEY else unit),
    )


@dataclass(frozen=True)
class OwnerTable:
    """A `### Chart data: ...` table an owning module is asked for beside the report's own charts.

    Only the library draws it, so it is not a delivery route. `steps` makes it a bridge: rows are
    steps, the first the opening amount and the last the closing, the rows between signed changes.
    Add a bridge or a period table for any module here and the instructions and the loop's
    validation follow."""

    heading: str
    value_columns: tuple[str, ...]
    chart_unit: str
    steps: bool = False
    rules: str = ""  # The catalogue guard for the view, sent to the module with the table.
    # A row table (debt stack, headroom, limits) states its own header up to the Reporting unit:
    # `numbers` are plain numbers or a stated gap (`in_unit`, default all, are in the Reporting
    # unit); `choices` fix a column's words; `may_gap` text columns may be a stated gap; `ranked`
    # is a column of whole numbers that must not fall down the rows.
    columns: tuple[str, ...] = ()
    numbers: tuple[str, ...] = ()
    in_unit: tuple[str, ...] = ()
    choices: tuple[tuple[str, tuple[str, ...]], ...] = ()
    may_gap: tuple[str, ...] = ()
    ranked: str = ""
    noun: str = "period"
    dates: tuple[str, ...] = ()  # YYYY-MM-DD calendar dates (or a stated gap).
    ordered: tuple[str, ...] = ()  # Stated numbers that must not fall left to right.
    counts: tuple[str, ...] = ()  # Whole numbers of zero or more (or a stated gap).
    not_before: tuple[str, ...] = ()  # (later, earlier) date columns: the first may not precede.
    one_unit: bool = False  # Every row states the same Reporting unit (one scale for the figure).
    series: str = ""  # A column whose distinct words are the figure's series, at most MAX_SERIES.
    unique: tuple[str, ...] = ()  # Columns whose values together name a row once.
    optional: bool = False  # The module writes the table only if the handoff supplies its case.
    events: bool = False  # A dated-event table: no unit or basis columns; dates by precision.
    edges: bool = False  # A node/edge map table: no unit or basis columns; an edge type's words.
    none_text: str = (
        ""  # The words of the first cell that states none: the one row `_states_none` takes.
    )
    scored: bool = False  # The confidence inputs table: its rows are `confidence`'s, not columns.
    money_table: bool = False  # `chart_unit` is the handoff's resolved money unit (`MONEY` was it).
    id_column: str = ""  # A bridge's id column, after the value columns (CP-1's `Add-Back ID`).
    none_when: str = "no such event is stated"  # The case the none row states, as the request says.
    none_case: str = "event"  # What the none row states there is none of (`_near_none_issues`).

    @property
    def bare(self) -> bool:
        """A table with no Reporting unit or Basis and limitation columns."""
        return self.events or self.edges


NET_DEBT_HEADING = "Net debt data"  # not a `Chart data:` heading: the library does not draw it
NET_DEBT = OwnerTable(
    NET_DEBT_HEADING,
    ("Gross debt", "Cash", "Net debt"),
    MONEY,
    rules=(
        "Gross debt is total debt at balance-sheet carrying value (current plus long-term, net of"
        " issuance costs and discounts), not principal, and the Basis and limitation cell says "
        "what gross debt includes (for example securitization and finance leases the issuer "
        "carries within its debt lines) and states the principal total beside it. Cash is the "
        "same figure as the Cash column of the `Chart data: liquidity` "
        "table for that period. Net debt is gross debt less cash, worked with `calculate` and "
        "listed in `## Calculations`. Write one row per period you state, at least the latest "
        "balance-sheet date. `Period` is `FY2024 / 2024-09-30` for a fiscal year end (fiscal "
        "year, space, slash, space, the year-end date) and the date alone (`2025-06-30`) for an "
        "interim balance sheet: one form for every row of the table, each period once, and no "
        "other word in the cell (say `pro forma` or `reported` in the Basis and limitation cell)."
        " A row whose three figures are all stated is refused if net debt differs from gross debt"
        " less cash by any amount, and a row is refused if its cash differs from the liquidity "
        "table's for the same period."
    ),
)


def _decimal(cell: str) -> Decimal | None:
    return Decimal(cell.replace(",", "")) if PLAIN_NUMBER.fullmatch(cell) else None


def _unorderable_period(lines: list[str], rows: list[list[str]]) -> str | None:
    """The Period cell that keeps the pack from reading the net debt table's latest reported row,
    or None when it can. The pack's own reader (`chart_row`) decides; only its ValueError is
    caught. The cell named is the first the ordering rule cannot place (`period_order` is None),
    else the first with the key of an earlier row (`FY2024` twice, or `FY2024` and `FY 2024`),
    else, when no row is a reported period (each is pro forma or a forecast), the first row,
    else the first actual row that carries its date where the first actual row does not, or the
    reverse (`FY2024` then `2025-06-30`: which is later depends on the year end). LTM, pro forma
    and forecast rows order beside either form and are not refused; a row of the wrong width is
    `chart_issues`'s, not this check's."""
    try:
        chart_row(lines, NET_DEBT_HEADING, prefix="")
    except ValueError:
        pass
    else:
        return None
    seen: dict[tuple[int, ...], str] = {}
    for row in (r for r in rows[2:] if len(r) == len(rows[0])):
        key = period_order(row[0])
        if key is None or key in seen:
            return row[0]
        seen[key] = row[0]
    if seen and not any(is_reported(key) for key in seen):
        return next(iter(seen.values()))
    dated = [(cell, form) for cell in seen.values() if (form := carries_date(cell)) is not None]
    return next((cell for cell, form in dated if form != dated[0][1]), None)


def _net_debt_issues(text: str) -> tuple[str, ...]:
    """Each stated row of the net debt table holds net debt = gross debt - cash exactly, and its
    cash is the liquidity table's for the same period; its Period cells are ones the pack can
    order. A figure that is not stated is not checked; the table's own shape is `chart_issues`'s."""
    heading, liquidity = f"### {NET_DEBT_HEADING}", "### Chart data: liquidity"
    lines = text.splitlines()
    rows = _stated_rows(text, heading) if heading in lines else []
    if not rows or rows[0] != _chart_header(NET_DEBT):
        return ()
    liquid = _stated_rows(text, liquidity) if liquidity in lines else []
    cash_header = liquid[0][1:2] == ["Cash"] if liquid else False
    cash_of = [(row[0], row[1]) for row in liquid[2:] if len(row) == 5 and cash_header]
    issues = []
    unordered = _unorderable_period(lines, rows)
    if unordered is not None:
        issues.append(
            f"`{heading}` Period `{unordered}` keeps the latest reported row from being read. A "
            "Period is refused when no period can be read from it, when it states a period an "
            "earlier row states, when no row is a reported period (each is pro forma or a "
            "forecast), or when some reported rows carry their date and others do not (which is "
            "later then depends on the year end). Write `FY2024 / 2024-09-30` for a fiscal year "
            "end or the date alone (`2025-06-30`) for an interim balance sheet, each period once."
        )
    for row in rows[2:]:
        if len(row) != len(rows[0]):
            continue
        period, gross, cash, net = (row[0], *(_decimal(c) for c in row[1:4]))
        if gross is not None and cash is not None and net is not None and net != gross - cash:
            issues.append(
                f"`{heading}` {period}: net debt {row[3]} is not gross debt {row[1]} less cash "
                f"{row[2]}; correct the row, nothing is filled in for you."
            )
        for other, shown in cash_of:
            stated = _decimal(shown)
            if (
                cash is not None
                and stated is not None
                and same_period(period, other)
                and cash != stated
            ):
                issues.append(
                    f"`{heading}` {period}: cash {row[2]} is not the Cash {shown} stated "
                    f"for {other} in `{liquidity}`; correct whichever is wrong, and let this row's "
                    "Period carry the balance-sheet date so it matches one liquidity row."
                )
    return tuple(issues)


DEBT_RECON = OwnerTable(
    cp1_check.RECON_HEADING,
    cp1_check.RECON_COLUMNS,
    MONEY,
    rules=(
        "One row, for the balance-sheet date the maturity ladder is drawn at; `Period` is a Period "
        "cell of `Net debt data`. Contractual principal is the sum of the `Debt maturing` rows of "
        "`Chart data: debt maturities`. Reconciling items is one signed net figure: issuance "
        "costs, discounts and premiums, and any debt the ladder leaves out, each named in Basis "
        "and limitation and summed in `## Calculations`; a negative has a minus sign and a "
        "positive no plus sign (`561`, not `+561`). Carrying value is the Gross debt of "
        "`Net debt data` for the same period. Principal plus reconciling items must equal "
        "carrying value exactly. When "
        "the principal is a stated number, every `Debt maturing` cell must be one too."
    ),
)


POST_BS_NONE = "None found in the sources read"
POST_BS = OwnerTable(
    "Post-balance-sheet adjustments",
    (),
    "",
    columns=("Event", "Date", "Amount", "Pro forma net debt", "Pro forma net leverage"),
    numbers=("Amount", "Pro forma net debt", "Pro forma net leverage"),
    in_unit=("Amount", "Pro forma net debt"),
    dates=("Date",),
    noun="event",
    none_text=POST_BS_NONE,
    rules=(
        "One row per event after the balance-sheet date that changes net debt, such as an issue, "
        "repayment, acquisition, disposal or dividend that the sources state. Date is the event "
        "date: YYYY-MM-DD only when the source states the day; when it gives only a month, "
        "quarter or year, write `Not supplied: the source states <what it gives> only` and never "
        "invent a day. Amount is the event's effect on net debt, a plain number without a sign "
        "when net debt rises and with a minus sign when it falls; Pro forma net debt is "
        "year-end net debt after the event, both in the Reporting unit; Pro forma net leverage is "
        "the same net debt over the same EBITDA as the year-end net leverage, as times without "
        "an `x`. "
        "Work each figure with `calculate`; a figure you cannot state is `Not supplied: "
        "<reason>`; Basis and limitation names the event's source and what is not yet reflected. "
        "Do not add a pro forma row to any chart or net debt table."
    ),
)


PRO_FORMA = OwnerTable(
    "Pro forma interest and cover",
    (),
    MONEY,
    columns=(
        "As of",
        "Pro forma interest",
        "Interest measure",
        "EBITDA",
        "Pro forma interest cover",
    ),
    numbers=("Pro forma interest", "EBITDA", "Pro forma interest cover"),
    in_unit=("Pro forma interest", "EBITDA"),
    dates=("As of",),
    choices=(("Interest measure", ("cash interest", "interest expense")),),
    noun="EBITDA basis",
    none_text="Not stated",
    none_when="no source states a pro forma interest",
    none_case="pro forma interest",
    rules=(
        "Pro forma interest is the annual interest a source states after the balance-sheet "
        "date's events, never worked out; Interest measure is exactly `cash interest` or "
        "`interest expense`, as stated, never mixed. EBITDA is that of T4.9's "
        "`EBITDA / cash interest` row for the latest period; where T4.9 states `Adjusted EBITDA "
        "/ cash interest`, a second row uses its EBITDA. Basis and limitation opens with "
        "`Reported EBITDA` or `Adjusted EBITDA` and names the interest's source. The cover is "
        "EBITDA over Pro forma interest, worked with `calculate` from those two only, to two "
        "decimals, as times, no `x`, listed in `## Calculations`. As of is the date the "
        "source states it at, YYYY-MM-DD or `Not supplied: the source states <what it gives> "
        "only`. A figure no source states, and the cover beside it, is `Not supplied: "
        "<reason>`; never estimate one. Add no pro forma row to a chart table."
    ),
)


PRO_FORMA_LABELS = ("Reported EBITDA", "Adjusted EBITDA")
COVER_FORM = re.compile(r"-?\d+\.\d{2}")


PRO_FORMA_REGISTER = {
    "Reported EBITDA": "EBITDA / cash interest",
    "Adjusted EBITDA": "Adjusted EBITDA / cash interest",
}


def _cover_format_repair(
    lead: str, top: Decimal | None, bottom: Decimal | None, ebitda: str, interest: str
) -> str:
    form = f"{lead} must be a plain number with exactly two decimal places."
    if top is None or bottom is None:
        return f"{form} Verify EBITDA and interest before calculating cover."
    if bottom == 0:
        return f"{lead}: write `Not supplied: interest is zero`."
    with localcontext() as context:
        exact = top / bottom
        if exact.adjusted() + 4 > context.prec:
            return f"{form} Divide the stated EBITDA by the stated interest."
        expected = exact.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{form} Write {expected}, calculated from EBITDA {ebitda} and interest {interest}."


def _cover_issue(row: str, interest: str, ebitda: str, cover: str) -> str | None:
    """One stated row's cover against its figures: a gap beside a missing figure, a plain number to
    two decimals, EBITDA over interest (half-up or half-even), and a gap only where interest is
    zero or a figure is itself a gap."""
    top, bottom = cp1_check._stated(ebitda), cp1_check._stated(interest)
    lead = f'{row}: Pro forma interest cover "{cover}"'
    if _stated_gap(interest) or _stated_gap(ebitda):
        gap = "sits beside a figure no source states; write it as `Not supplied: <reason>`."
        return None if _stated_gap(cover) else f"{lead} {gap}"
    if not _stated_gap(cover) and not COVER_FORM.fullmatch(cover):
        return _cover_format_repair(lead, top, bottom, ebitda, interest)
    if top is None or bottom is None:
        return None
    if _stated_gap(cover):
        work = "is stated as a gap although both figures are stated; work it with `calculate`."
        return None if bottom == 0 else f"{lead} {work}"
    if bottom == 0:
        return f"{lead} is not worked over a zero interest; write `Not supplied: <reason>`."
    cent = Decimal("0.01")
    exact = top / bottom
    up = exact.quantize(cent, rounding=ROUND_HALF_UP)
    even = exact.quantize(cent, rounding=ROUND_HALF_EVEN)
    wrong = f"{lead} is not EBITDA {ebitda} over interest {interest}; the expected cover is {up}."
    return None if Decimal(cover) in (up, even) else wrong


def _pro_forma_issues(text: str) -> tuple[str, ...]:
    """CP-1's `Pro forma interest and cover` rows beyond the shared shape check (run only when that
    passed): each cover is tied to its figures (`_cover_issues`); each row's EBITDA equals T4.9's
    numerator of its label's row for the latest period; each row's Basis and limitation opens with
    its EBITDA label, at most the two labels, each once, `Reported EBITDA` first; one Interest
    measure. The none row (`Not stated`) states no figure and is exempt. A label T4.9 has no
    readable row for is left untied here: the CP-1 check already reports a missing or malformed
    register."""
    heading = f"### {PRO_FORMA.heading}"
    if heading not in text.splitlines():
        return ()
    rows = _stated_rows(text, heading)
    body, _ = _first_table(heading, rows[2:])
    stated = [r for r in body if len(r) == len(rows[0]) and r[0] != PRO_FORMA.none_text]
    issues, labels = [], []
    for at, (as_of, interest, measure, ebitda, cover, _unit, basis) in enumerate(stated, 1):
        row = f"`{heading}` {as_of} (row {at})"
        if issue := _cover_issue(row, interest, ebitda, cover):
            issues.append(issue)
        label = next((x for x in PRO_FORMA_LABELS if basis.startswith(x)), None)
        if label is None:
            issues.append(
                f"{row}: Basis and limitation must open with `Reported EBITDA` or "
                f"`Adjusted EBITDA`, the EBITDA the row uses."
            )
        else:
            issues.extend(_register_tie(text, row, label, ebitda))
        labels.append(label)
    table = f"`{heading}`"
    named = [x for x in labels if x]
    if len(stated) > 2:
        issues.append(f"{table}: at most two rows, one on Reported and one on Adjusted EBITDA.")
    if len(set(named)) < len(named):
        issues.append(f"{table}: each EBITDA basis is stated once; one row names it once.")
    if stated and labels[0] != PRO_FORMA_LABELS[0]:
        issues.append(f"{table}: the first row is the Reported EBITDA row, any Adjusted after it.")
    if len({r[2] for r in stated}) > 1:
        issues.append(f"{table}: one Interest measure across the rows, never mixed.")
    return tuple(issues)


def _register_tie(text: str, row: str, label: str, ebitda: str) -> list[str]:
    """The row's EBITDA against the Numerator Value of T4.9's row of its label for the latest
    Period; nothing where either is not a plain number or T4.9 has no readable row."""
    stated = cp1_check._stated(ebitda)
    found = cp1_check.register_numerator(text, PRO_FORMA_REGISTER[label])
    if stated is None or found is None or stated == found[1]:
        return []
    period, numerator = found
    metric = PRO_FORMA_REGISTER[label]
    return [
        (
            f"{row}: EBITDA {ebitda} is not the Numerator Value {numerator:,} of `{metric}` for "
            f"{period} in T4.9; a {label} row uses that EBITDA."
        )
    ]


_OWNER_TABLE_PHASES = {
    "Chart data: covenant headroom": "CP-4A",
    "Map: legal entities": "CP-4B",
    "Map: intercreditor": "CP-4D",
}


def _owner_tables(
    module: str,
    routes: Sequence[MarkdownRoute],
    pathway: str | None = None,
    phases: tuple[str, ...] = (),
) -> tuple[OwnerTable, ...]:
    """The tables a module is asked for beside its report routes. A module sent the Confidence
    Score rules only in ``pathway``'s own method (CP-L10 in credit screening) is asked for the
    Confidence inputs table there and nowhere else. CP-1 is on every pathway asked
    for all four chart tables CP-8's pack reads (owner, 2026-11-12, "Yes, all pathways"): those
    its report's chart blocks do not already route are asked as owner tables, with no new
    report section. It is also asked for the net debt table (owner, 2026-11-12, "Yes, add it")."""
    tables = OWNER_TABLES.get(module, ())
    if phases:
        tables = tuple(
            table
            for table in tables
            if table.heading not in _OWNER_TABLE_PHASES
            or _OWNER_TABLE_PHASES[table.heading] in phases
        )
    own = pathway_method(module, pathway)
    if own is not None and _SCORE in own and CONFIDENCE not in tables:
        tables = (*tables, CONFIDENCE)
    if module != "CP-1":
        return tables
    routed = {r.heading for r in routes}
    chart = tuple(
        OwnerTable(h, cols, unit) for h, cols, unit in CHART_TABLES.values() if h not in routed
    )
    return (*chart, NET_DEBT, DEBT_RECON, POST_BS, PRO_FORMA, *tables)


DIRECTIONS = _schemas.DIRECTIONS


# The catalogue's launcher-asked figures (docs/visualisations/catalogue.csv) that are not report
# strip figures: S.5 (CP-1-V05), the liquidity bridge (CP-2D-V01) and the refinancing need
# (CP-3C-V01).
OWNER_TABLES: dict[str, tuple[OwnerTable, ...]] = {
    "CP-1": (
        OwnerTable(
            _schemas.REVENUE_EBITDA_HEADING,
            ("Revenue", "Adjusted EBITDA"),
            MONEY,
            rules=(
                "The Adjusted EBITDA column is the EBITDA measure the method specifies; name its "
                "identity (reported, issuer-adjusted or house-adjusted) in Basis and "
                "limitation, and do not mix identities across rows. Every row is a comparable "
                "period of the same duration; one table must not mix durations (annual with "
                "quarterly or half-year); a period of another duration is "
                "`Not supplied: <reason>`."
            ),
        ),
        OwnerTable(
            DEBT_STACK_HEADING,
            (),
            MONEY,
            rules=(
                "Rows run in legal rank order, most senior first. Ranking is the legal rank as "
                "a plain whole number (1 is most senior; equal ranks share a number); a "
                "facility whose legal rank no source states is left out and named under Gaps. "
                "Secured is Yes or No. Cumulative leverage is the stated cumulative debt "
                "through that facility over the common EBITDA denominator, as times without an "
                "`x`; state it only for a positive common EBITDA denominator, else "
                "`Not supplied: <reason>`. Name each facility's guarantor or obligor scope in "
                "Basis and limitation. Reporting unit is the Amount's unit only (the money unit): "
                "write leverage in times and any other note in Basis and limitation. An enterprise "
                "value is not a sourced fact merely because "
                "it is a chart marker: add no enterprise value row unless a source states it."
            ),
            columns=_schemas.DEBT_STACK_COLUMNS,
            numbers=("Amount", "Cumulative leverage"),
            in_unit=("Amount",),
            choices=(("Secured", _schemas.SECURED_CHOICES),),
            ranked="Ranking",
            noun="facility",
        ),
        OwnerTable(
            _schemas.BRIDGE_HEADING,
            ("Amount",),
            MONEY,
            steps=True,
            id_column="Add-Back ID",
            rules=(
                "The first row is the reported measure and the last row is the specified "
                "adjusted measure the method names; name both in Basis and limitation. The "
                "rows between are the signed adjustments the method states, each as stated: do "
                "not manufacture intermediate adjustments from the endpoints. If the method "
                "states only the endpoints, or its adjustments do not reconcile them, write "
                "`Not supplied: <reason>` in every Amount. Add-Back ID numbers the add-backs "
                "`AB-1`, `AB-2`, ... in bridge order, each once, in this column only; a negative "
                "adjustment is an add-back with a minus sign; the first and last rows hold "
                "`Not applicable`."
            ),
        ),
    ),
    "CP-2H": (
        OwnerTable(
            "Chart data: rating triggers",
            (),
            "",
            rules=(
                "Agency names the agency and Trigger the trigger as the agency states it; "
                "Threshold and Current are the same metric on the same basis, in the Reporting "
                "unit; Direction says which side passes (the trigger is not reached), in exactly "
                f"one of these words: {', '.join(DIRECTIONS)}. No rating "
                "probability is stated or implied. Where only a synthetic-source frame exists, "
                "write `Not supplied: <reason>` in Threshold and Current and state the "
                "synthetic-source limitation in Basis and limitation; name the agency basis of "
                "an agency-adjusted metric."
            ),
            columns=_schemas.TRIGGER_COLUMNS,
            numbers=("Threshold", "Current"),
            choices=(("Direction", DIRECTIONS),),
            noun="trigger",
        ),
    ),
    "CP-4": (
        OwnerTable(
            "Chart data: covenant headroom",
            (),
            "",
            rules=(
                "One row per covenant test the handoff settles. Preserve the quantity and the "
                "strictness of each test: Direction says which side passes, as the covenant "
                f"defines it, in exactly one of these words: {', '.join(DIRECTIONS)}; anything "
                "more about the test goes in Basis and limitation. "
                "Threshold and Current are the same quantity in the Reporting unit. "
                "Headroom is the stated headroom with its unit, as the method states it, never "
                "worked out here. The chart is not a legal compliance opinion."
            ),
            columns=_schemas.COVENANT_COLUMNS,
            numbers=("Threshold", "Current"),
            choices=(("Direction", DIRECTIONS),),
            may_gap=("Headroom",),
            noun="test",
        ),
    ),
    "CP-6": (
        OwnerTable(
            "Chart data: portfolio limits",
            (),
            "",
            rules=(
                "Rows come from the selected portfolio evaluation: Current exposure, Proposed "
                "exposure and Limit value are its stated figures in one Reporting unit; name the "
                "NAV denominator in Basis and limitation. Proposed exposure is `Not supplied: "
                "<reason>` when no proposal is evaluated. This module owns the interpretation; "
                "delivery only renders it. Do not state invented holdings or a new analytical "
                "owner's result."
            ),
            columns=_schemas.LIMIT_COLUMNS,
            numbers=("Current exposure", "Proposed exposure", "Limit value"),
            noun="limit",
        ),
    ),
    "CP-2D": (
        OwnerTable(
            _schemas.LIQUIDITY_BRIDGE_HEADING,
            ("Amount",),
            MONEY,
            steps=True,
            rules=(
                f"{MONEY_UNIT_RULE} "
                "Only accessible liquidity is bridged: restricted or trapped cash and uncertain "
                "facility access are not accessible liquidity, so exclude them or state each as "
                "its own step. Use the method's signed values and timing; name the basis in "
                "Basis and limitation."
            ),
        ),
    ),
    "CP-3C": (
        OwnerTable(
            _schemas.REFINANCING_NEED_HEADING,
            ("Debt maturing", "Committed resources"),
            MONEY,
            rules=(
                f"{MONEY_UNIT_RULE} "
                "Committed resources exclude a refinancing that is only a suggested path; a "
                "resource shared by more than one need is counted once, never a double-counting. "
                "Name the maturity and funding basis in Basis and limitation."
            ),
        ),
    ),
}


PAIR_COLUMNS = _schemas.PAIR_COLUMNS
PAIR_GAPS = ("Prior period", "Current period")
PEER_COLUMNS = _schemas.PEER_COLUMNS
PEER_NUMBERS = PEER_COLUMNS[1:]
PEER_BOUNDS = PEER_COLUMNS[2:5]
YIELD_COLUMNS = _schemas.YIELD_COLUMNS


def _peer_range(heading: str, rules: str) -> OwnerTable:
    return OwnerTable(
        heading,
        (),
        "",
        rules=rules,
        columns=PEER_COLUMNS,
        numbers=PEER_NUMBERS,
        in_unit=PEER_NUMBERS[:-1],
        ordered=PEER_BOUNDS,
        counts=("Peer count",),
        noun="metric",
    )


PEER_RULES = (
    "Issuer, Peer low, Peer median and Peer high are the stated values of the method's settled "
    "observations; Peer count is the number of included peers behind the range, a plain "
    "number. Name the excluded peers, each with its reason, in Basis and limitation. A value "
    "that is not settled is `Not supplied: <reason>`, never zero. No other dispersion statistic "
    "is stated. "
)
# The catalogue's other launcher-asked figures: CP-1B (EU.1, EU.2), CP-1C (RV.3a, RV.3b), CP-3D
# (RV.1, a report strip figure that delivery does not ask for as a chart).
OWNER_TABLES |= {
    "CP-1B": (
        OwnerTable(
            _schemas.PRIOR_RESULTS_HEADING,
            (),
            "",
            rules=(
                "Pair only compatible quantities: Prior and Current are the same measure on a "
                "comparable perimeter and duration, otherwise `Not supplied: <reason>`. Every "
                "row states one Reporting unit; margin belongs on a separate percent panel, not "
                "in this table. Name the EBITDA identity (reported, issuer-adjusted or "
                "house-adjusted) in Basis and limitation. Prior period and Current period are "
                "the periods as the source labels them."
            ),
            columns=PAIR_COLUMNS,
            numbers=PAIR_COLUMNS[2::2],
            may_gap=PAIR_GAPS,
            one_unit=True,
            noun="measure",
        ),
        OwnerTable(
            _schemas.MARGIN_KPI_HEADING,
            (),
            "",
            rules=(
                "A margin (the method's T1B.1 margin) and any sourced segment or KPI pair the "
                "handoff actually supplies; do not invent a KPI series. Prior and Current are "
                "the stated values, in the Reporting unit the row states. Percent change and "
                "percentage-point change remain distinct: no change is stated, and it is "
                "not worked out here. One row is one pair, a comparison and not a trend."
            ),
            columns=PAIR_COLUMNS,
            numbers=PAIR_COLUMNS[2::2],
            may_gap=PAIR_GAPS,
            noun="measure",
        ),
    ),
    "CP-1C": (
        _peer_range(
            "Chart data: peer range \u2014 percent metrics",
            PEER_RULES + "Percent metrics only (EBITDA margin, FFO / debt); multiples stay out "
            "of the percent table.",
        ),
        _peer_range(
            "Chart data: peer range \u2014 multiples",
            PEER_RULES + "Multiples only (total leverage, coverage); name the issuer and peer "
            "definitions in Basis and limitation, and do not calendarise or FX-convert peers. "
            "Percentages stay out of this table.",
        ),
    ),
    "CP-3D": (
        OwnerTable(
            MARKET_YIELD_HEADING,
            (),
            "",
            rules=(
                "One row per instrument with a quote. Yield is on the one yield measure named in "
                "Basis and limitation; YTM, discount margin and spread are never mixed in one "
                "table, so a row on another measure is `Not supplied: <reason>` in Yield. "
                "Spread is stated as the source gives it, with its unit. Maturity date and "
                "Quote date are YYYY-MM-DD dates; Source class names the quote's source class."
            ),
            columns=YIELD_COLUMNS,
            numbers=("Yield",),
            may_gap=("Spread",),
            dates=("Maturity date", "Quote date"),
            not_before=("Maturity date", "Quote date"),
            noun="instrument",
        ),
    ),
}

# CP-4C (DR.2 to DR.5). A value allocation is a step table the bridge check reads unchanged: the
# first row is the enterprise value (the opening), the costs and each class's distribution are the
# negative changes, and the last row is the value not distributed (the closing), so the opening
# plus the changes reconcile to it exactly. Available value is the running position after the
# costs and is stated in the text, not as a row the check would add twice.
MAX_SERIES = 3
ALLOCATION_RULES = (
    f" {MONEY_UNIT_RULE} Scenario identity is the label of its source valuation row; name it in "
    "Basis and limitation of the first row. The first row is the enterprise value as stated. The "
    "next rows are the costs and deductions, each a negative change. Then each class's "
    "distribution is a negative change, in the order the method states them: assume no legal pool "
    "order. The last "
    "row is the value not distributed after the last distribution (0 when all is allocated), so "
    "that the first row plus the changes reconcile to it. Available value is the running position "
    "after the costs: state it in Basis and limitation of the last cost row, not as a row. Do "
    "not invent an absent downside or stress case."
)


def _allocation(scenario: int) -> OwnerTable:
    ask = " Ask for this scenario only if the handoff supplies it." if scenario > 1 else ""
    rest = ALLOCATION_RULES if scenario == 1 else " The rules of scenario 1 apply."
    return OwnerTable(
        f"{_schemas.ALLOCATION_HEADING} \u2014 scenario {scenario}",
        ("Amount",),
        MONEY,
        steps=True,
        rules=f"Scenario {scenario} of the handoff's valuation rows.{ask}{rest}",
        optional=scenario > 1,
    )


OWNER_TABLES["CP-4C"] = (
    OwnerTable(
        RECOVERY_BY_CLASS,
        (),
        "",
        rules=(
            "One row per class and scenario the handoff supplies; do not invent an absent "
            "downside or stress case. Claim and Recovery are the stated amounts in the Reporting "
            "unit, one unit for every row. Recovery % is the recovery percentage as the owner "
            "states it, a plain number without a percent sign, never worked out here from "
            "Recovery and Claim. Cap a recovery only as the method caps it; keep the entity and "
            "collateral pools and the legal limitations in Basis and limitation. This is the "
            "single enterprise value slice, not a complete multi-entity waterfall. At most 3 "
            "distinct scenarios, as the value allocation has three."
        ),
        columns=_schemas.RECOVERY_COLUMNS,
        numbers=("Claim", "Recovery", "Recovery %"),
        in_unit=("Claim", "Recovery"),
        one_unit=True,
        series="Scenario",
        unique=("Class", "Scenario"),
        noun="class and scenario",
    ),
    *(_allocation(n) for n in (1, 2, 3)),
)


# Package 5: one dated-event table asked of each lane's owning module (the Calendar tab draws a lane
# per module that supplies one). Lane name and catalogue guard; the header and checks are shared.
EVENT_COLUMNS = _schemas.EVENT_COLUMNS
EVENT_RULES = (
    "One row per dated event the handoff states. Event date is written at the precision the "
    "source gives and Date precision names it: `day` YYYY-MM-DD, `month` YYYY-MM, `quarter` "
    "YYYY-Qn, `year` YYYY. Never write a day the source does not state, and infer no day from a "
    "coarser date. Published is the date of the publication the row is taken from (YYYY-MM-DD), "
    "the one cited in Source: a row from a 10-K dated 2024-11-07 carries 2024-11-07 even when the "
    "event is a 2033 maturity, and it equals the event date when the document is published that "
    "day (an 8-K, an earnings release). Write `Not supplied: <reason>` only when that document "
    "states no date; never `\u2014` or `Not stated`. Status starts with `Historical`, "
    "`Scheduled` or `Scenario`, then ` \u2014 ` and the source's own words, e.g. `Scenario \u2014 "
    "modelled downgrade trigger`. Record each event once, in the lane of the module that owns "
    "it; another module refers to it in Credit relevance, it does not repeat the row. Source "
    "names the document and locator; Credit relevance says why the event matters. An event "
    "with no stated date has no row. A user-entered reminder's Status is `User reminder`. "
)
EVENT_LANES: dict[str, tuple[str, str]] = {
    "CP-0": (
        "Sources",
        (
            "Publication date, reporting period and import timestamp are different dates; the "
            "Event date is the date the event states, never the import timestamp. Unknown dates "
            "stay unplaced."
        ),
    ),
    "CP-1A": (
        "Issuer history",
        (
            "Separate announced, completed, cancelled and subsequent events in Status; never "
            "fold a later payment into an earlier financial period."
        ),
    ),
    "CP-1B": (
        "Earnings and guidance",
        (
            "Reporting-period end is not the release date. No guessed next earnings date: a future "
            "date only if the source explicitly schedules it."
        ),
    ),
    "CP-DR": (
        "Research catalysts",
        (
            "Retained supplied evidence only, with the impacted consumer in Credit relevance; "
            "date-free themes stay a watchlist, not a row."
        ),
    ),
    "CP-NEWS": (
        "Issuer news catalysts",
        (
            "Dated credit catalysts from the approved News Pack and retained public web/SEC "
            "sources only; date-free themes stay in the timeline or narrative, not as a "
            "calendar row."
        ),
    ),
    "CP-2D": (
        "Financing",
        (
            "Maturities, dated obligations and funding-gap windows. Maturity is not a refinancing "
            "commitment. Do not double-count a facility CP-1 and CP-3C both state."
        ),
    ),
    "CP-2E": (
        "Hedges",
        (
            "Hedge expiries and dated terms the handoff actually retains. Notional is not "
            "effectiveness or fair value. No row without a stated date."
        ),
    ),
    "CP-2H": (
        "Ratings",
        (
            "Separate an observed rating action, a scheduled review and a modelled trigger in "
            "Status. A historical action only if the handoff states it."
        ),
    ),
    "CP-3": (
        "Instruments",
        (
            "Sourced maturity, call/put, coupon/reset and offer deadlines, with the security "
            "identity in Event. Do not create coupon schedules or option-exercise assumptions. "
            "Unknown dates stay unplaced."
        ),
    ),
    "CP-3C": (
        "Refinancing",
        (
            "Source-dated maturities, call windows and explicit deadlines. Show analyst milestones "
            "separately from contractual deadlines, in Status; preserve contingent triggers."
        ),
    ),
    "CP-4": (
        "Legal",
        (
            "A fixed deadline only when the source or legal module establishes the triggering date "
            "and calculation; otherwise state the relative condition under Gaps, with no dated row."
        ),
    ),
    "CP-6": (
        "Decision and watch",
        (
            "Explicit decision and assigned review dates with sources. Undated conditions stay a "
            "watchlist. A user-entered reminder is labelled `User reminder` in Status, separate "
            "from a sourced issuer event."
        ),
    ),
}
for _module, (_lane, _guard) in EVENT_LANES.items():
    OWNER_TABLES[_module] = (
        *OWNER_TABLES.get(_module, ()),
        OwnerTable(
            f"{_schemas.EVENT_PREFIX}{_lane}",
            (),
            "",
            rules=EVENT_RULES + _guard,
            columns=EVENT_COLUMNS,
            choices=(("Date precision", ("day", "month", "quarter", "year")),),
            events=True,
        ),
    )


DASHES = _schemas.DASHES
EDGE_COLUMNS = _schemas.EDGE_COLUMNS
EDGE_RULES = (
    "One row per edge the handoff states, From and To each one named node: the same name for the "
    "same node in every row. Edge type is exactly one of the words listed; Relationship and "
    "Evidence are stated in your own words from the source, never blank. No weights, "
    "probabilities, coordinates or likelihoods; no edge the handoff does not state. "
)
FACTS = _schemas.FACTS
MAP_EDGES = _schemas.MAP_EDGES
NARROW = (
    "The current narrow registers alone do not establish a complete graph: draw an edge only "
    "from the broader handoff, with the applicable document and jurisdiction in Evidence. "
)
# Heading, owner, edge types, the catalogue guard (docs/visualisations/catalogue.csv).
MAPS: tuple[tuple[str, str, tuple[str, ...], str], ...] = (
    (
        f"{_schemas.MAP_PREFIX}ownership and control",
        "CP-1A",
        MAP_EDGES["ownership and control"],
        (
            "Undisclosed percentages stay unknown. Ownership, legal control and guarantees use "
            "different labelled edges. No inferred sponsor willingness."
        ),
    ),
    (
        f"{_schemas.MAP_PREFIX}operating model to credit",
        "CP-1A",
        MAP_EDGES["operating model to credit"],
        (
            "Evidence to mechanism to credit implication; every edge stated in the handoff. No "
            "weighted cash-flow arrows without amounts."
        ),
    ),
    (
        f"{_schemas.MAP_PREFIX}credit-risk transmission",
        "CP-2",
        MAP_EDGES["credit-risk transmission"],
        (
            "Driver to mechanism to creditor outcome. Only stated causal links, in qualitative "
            "categories. Do not invent likelihood or impact coordinates."
        ),
    ),
    (
        f"{_schemas.MAP_PREFIX}stress scenario",
        "CP-2A",
        MAP_EDGES["stress scenario"],
        (
            "Branches describe computed conditions, not probabilities. No forecast date from a "
            "static stress."
        ),
    ),
    (
        f"{_schemas.MAP_PREFIX}legal entities",
        "CP-4",
        MAP_EDGES["legal entities"],
        NARROW + "Require explicit edges, applicable document and jurisdiction.",
    ),
    (
        f"{_schemas.MAP_PREFIX}intercreditor",
        "CP-4",
        MAP_EDGES["intercreditor"],
        NARROW + "Economic ranking and enforcement control are different edges; no numerical "
        "recovery without CP-4C inputs.",
    ),
    (
        f"{_schemas.MAP_PREFIX}support and contradiction",
        "CP-5",
        MAP_EDGES["support and contradiction"],
        (
            "Labelled edges for support, contradiction and unresolved between claim, source and "
            "derived-fact identities. No automatic causal or confidence weight based on edge count."
        ),
    ),
)
CONFIDENCE = OwnerTable(confidence.HEADING, (), "", scored=True)
for _module, _paths in METHODS.items():
    if _SCORE in _paths:  # The method carries the score the module may not state: it states inputs.
        OWNER_TABLES[_module] = (*OWNER_TABLES.get(_module, ()), CONFIDENCE)
for _heading, _module, _types, _guard in MAPS:
    OWNER_TABLES[_module] = (
        *OWNER_TABLES.get(_module, ()),
        OwnerTable(
            _heading,
            (),
            "",
            rules=f"{EDGE_RULES}Edge type words: {', '.join(_types)}. {_guard}",
            columns=EDGE_COLUMNS,
            choices=(("Edge type", _types),),
            edges=True,
        ),
    )


def _owner_table(table: MarkdownRoute | OwnerTable) -> OwnerTable:
    if isinstance(table, OwnerTable):
        return table
    unit = MONEY if table.module_id == "CP-1" and table.chart_unit == "US$m" else table.chart_unit
    return OwnerTable(table.heading, table.value_columns, str(unit))


CHART_LAST_COLUMNS = _schemas.CHART_LAST_COLUMNS


def _chart_header(table: MarkdownRoute | OwnerTable) -> list[str]:
    spec = _owner_table(table)
    first = "Step" if spec.steps else "Period"
    leading = list(spec.columns) or [first, *spec.value_columns]
    if spec.id_column:
        leading.append(spec.id_column)
    if spec.bare:
        return leading
    return [*leading, *CHART_LAST_COLUMNS]


def _stated_rows(text: str, heading: str) -> list[list[str]]:
    lines = text.splitlines()
    rows = []
    for line in lines[lines.index(heading) + 1 :]:
        if line.startswith("#"):
            break
        if line.startswith("|"):
            rows.append(source_table_cells(line))
    return rows


def _decimals(number: str) -> int:
    return len(number.partition(".")[2])


def _bridge_issues(heading: str, rows: list[list[str]]) -> list[str]:
    """A step table is a check on what the module stated, never a derivation: nothing is filled.

    Every amount is a plain signed number, or every one is `Not supplied: <reason>` (a bridge the
    module cannot state). Opening plus the stated changes must equal the closing; each amount has
    at most the table's own number of decimals, so the sum is exact and any difference is real."""
    amounts = [row[1] for row in rows]
    unsupplied = [
        a.startswith(NOT_SUPPLIED) and a.removeprefix(NOT_SUPPLIED).strip() for a in amounts
    ]
    if not rows:
        return [f"`{heading}` needs an opening and a closing row."]
    if all(unsupplied):
        return []
    if len(rows) < 2:
        return [f"`{heading}` needs an opening and a closing row."]
    if not all(PLAIN_NUMBER.fullmatch(a) for a in amounts):
        return [
            (
                f"`{heading}`: every Amount must be a plain signed number (a gap is "
                "`Not supplied: <reason>` in every Amount, so no partial bridge is drawn)."
            )
        ]
    values = [Decimal(a.replace(",", "")) for a in amounts]
    opening, *changes, closing = values
    if opening + sum(changes, Decimal(0)) != closing:
        total = opening + sum(changes, Decimal(0))
        return [
            (
                f"`{heading}`: the opening {amounts[0]} plus the stated changes {total:,} does not "
                f"equal the closing {amounts[-1]}; state the missing step or correct the amount. "
                "Nothing is filled in for you."
            )
        ]
    return []


BRIDGE_TABLE = "T4.5 Cash flow statement"
_BRIDGE_ROWS = {
    "interest": "Cash Interest Paid",
    "taxes": "Cash Taxes Paid",
    "wc": "Change in Working Capital",
    "other": "Other Operating Items",
    "ocf": "Net Cash from Operating Activities",
    "capex": "Capital Expenditures",
    "fcf": "Free Cash Flow",
}
_BRIDGE_NOT_PERIODS = frozenset({"line item", "unit", "basis", "source"})
_BRIDGE_ACCOUNTING = re.compile(r"\(((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\)")


@dataclass(frozen=True)
class BridgeFlag:
    """A written cash-flow total that is not the sum of the steps written above it."""

    period: str
    total: str
    computed: Decimal
    written: Decimal  # in the Coverage money unit
    written_cell: str  # the cell as written, in the row's own unit
    unit: str  # the row's Unit cell
    money_unit: str  # the Coverage money unit `computed` and `written` are in

    @property
    def text(self) -> str:
        basis = (
            "Net Cash from Operating Activities and Capital Expenditures as written"
            if self.total == _BRIDGE_ROWS["fcf"]
            else "Adjusted EBITDA and the written steps"
        )
        converted = f" ({self.written:f} {self.money_unit})" if "thousands" in self.unit else ""
        return (
            f"{self.period}: {self.total} is written as {self.written_cell} {self.unit}"
            f"{converted} but {basis} give {self.computed:f} {self.money_unit}."
        )


def _bridge_number(cell: str) -> Decimal | None:
    """A written figure: plain signed, grouped, or accounting `(40)`; anything else is not one."""
    if len(cell) > cp1_check.MAX_CELL:
        return None
    if found := _BRIDGE_ACCOUNTING.fullmatch(cell):
        number = _decimal(found[1])
        return None if number is None else -number
    return _decimal(cell)


def _bridge_cells(text: str) -> tuple[list[str], dict[str, list[list[str]]]] | None:
    table = heading_table(text, BRIDGE_TABLE)
    if isinstance(table, str):
        return None
    header, rows = table
    names = set(_BRIDGE_ROWS.values())
    return header, {n: [r for r in rows if r[0] == n] for n in names}


def _bridge_adjusted(text: str) -> dict[str, list[tuple[str, str]]]:
    """Each Period's `EBITDA adjusted` (Value, Unit) in the Coverage data (a repeat is two)."""
    table = heading_table(text, COVERAGE_HEADING)
    if isinstance(table, str) or [c.casefold() for c in table[0][:4]] != [
        "field",
        "period",
        "value",
        "unit",
    ]:
        return {}
    found: dict[str, list[tuple[str, str]]] = {}
    for row in table[1]:
        if row[0] == "EBITDA adjusted" and len(row) > 3:
            found.setdefault(row[1], []).append((row[2], row[3]))
    return found


_BRIDGE_ROW_UNIT = re.compile(r"([A-Z]{3}) (millions|thousands)", re.ASCII)
MONEY_UNIT = _schemas.MONEY_UNIT
_BRIDGE_MONEY_UNIT = MONEY_UNIT


def _bridge_scale(row_units: list[str], money_unit: str) -> int | None:
    """How many of the statement rows' units make one of the Coverage money unit: 1 where every
    row is in millions, 1,000 where every row is in thousands, of the money unit's currency.
    None (the period is not checked) for a mixed, other or unreadable unit or another currency."""
    if _BRIDGE_MONEY_UNIT.fullmatch(money_unit) is None:
        return None
    currency = "USD" if money_unit == "US$m" else money_unit[:3]
    found = [_BRIDGE_ROW_UNIT.fullmatch(unit) for unit in row_units]
    if any(f is None or f[1] != currency for f in found):
        return None
    scales = {1000 if cast(re.Match[str], f)[2] == "thousands" else 1 for f in found}
    return scales.pop() if len(scales) == 1 else None


def _bridge_period(
    header: list[str],
    rows: dict[str, list[list[str]]],
    adjusted: dict[str, list[tuple[str, str]]],
    label: str,
) -> tuple[BridgeFlag, ...]:
    """The flags of one period column, none unless all eight figures are numbers in a readable
    unit of the Coverage money unit's currency."""
    column = header.index(label)
    cells = [rows[name] for name in _BRIDGE_ROWS.values()]
    stated = adjusted.get(label, [])
    if any(len(found) != 1 for found in cells) or len(stated) != 1:
        return ()
    if any(len(found[0]) != len(header) for found in cells):
        return ()
    per = _bridge_scale([found[0][-3] for found in cells], stated[0][1])
    figures = [_bridge_number(found[0][column]) for found in cells]
    start = _bridge_number(stated[0][0])
    if per is None or start is None or any(figure is None for figure in figures):
        return ()

    def shown(at: int) -> tuple[str, str, str]:
        return cells[at][0][column], cells[at][0][-3], stated[0][1]

    # Wide enough that no cell the check reads (MAX_CELL characters) is rounded by the sums.
    with localcontext(Context(prec=100)):
        scaled = [cast(Decimal, f).scaleb(-3).normalize() if per == 1000 else f for f in figures]
        interest, taxes, wc, other, ocf, capex, fcf = (cast(Decimal, f) for f in scaled)
        ocf_sum = start - interest - taxes + wc + other
        flags = []
        if abs(ocf_sum - ocf) > BRIDGE_TOLERANCE:
            flags.append(BridgeFlag(label, _BRIDGE_ROWS["ocf"], ocf_sum, ocf, *shown(4)))
        if abs(ocf + capex - fcf) > BRIDGE_TOLERANCE:
            flags.append(BridgeFlag(label, _BRIDGE_ROWS["fcf"], ocf + capex, fcf, *shown(6)))
    return tuple(flags)


def cash_bridge_flags(text: str) -> tuple[BridgeFlag, ...]:
    """Where a CP-1 period states every step of the cash conversion bridge as a number, the
    totals that do not follow from the steps. A check on what the module wrote, never a
    derivation: a period with a gap, a missing or repeated row, an unreadable cell or no Adjusted
    EBITDA is not checked, and nothing is filled in. Total: it returns, never raises."""
    read = _bridge_cells(text)
    if read is None:
        return ()
    header, rows = read
    adjusted = _bridge_adjusted(text)
    flags: list[BridgeFlag] = []
    for label in dict.fromkeys(header[1:]):
        if label.casefold() in _BRIDGE_NOT_PERIODS or header.count(label) != 1:
            continue
        flags.extend(_bridge_period(header, rows, adjusted, label))
    return tuple(flags)


ADD_BACK_ID = re.compile(r"AB-([1-9][0-9]*)")
NOT_APPLICABLE = "Not applicable"


def _add_back_id_issues(
    heading: str, column: str, rows: list[list[str]], ids: list[str]
) -> list[str]:
    """The ids of a bridge: the first and last rows `Not applicable`; each row between holds the
    next `AB-<n>` (from `AB-1`, in row order, each once). Only a bridge stated as a gap in every
    Amount may leave a middle row `Not applicable`. Every refused row is listed."""
    every_gap = bool(rows) and all(_stated_gap(row[1]) for row in rows)
    issues = []
    following = 1
    for at, (row, cell) in enumerate(zip(rows, ids, strict=True)):
        where = f"`{heading}` {row[0]}: {column} `{cell}`"
        if at in (0, len(rows) - 1):
            if cell != NOT_APPLICABLE:
                issues.append(f"{where} must be `{NOT_APPLICABLE}` on the first and last rows.")
        elif ADD_BACK_ID.fullmatch(cell):
            if cell != f"AB-{following}":
                issues.append(
                    f"{where} must be `AB-{following}`: ids run `AB-1`, `AB-2`, ... in row "
                    "order, each once."
                )
            else:
                following += 1
        elif not (every_gap and cell == NOT_APPLICABLE):
            issues.append(
                f"{where} must be `AB-{following}` (a whole number from `AB-1`, no leading zero)"
                f"{'' if every_gap else f'; `{NOT_APPLICABLE}` is for the first and last rows'}."
            )
    return issues


def _step_issues(
    spec: OwnerTable, heading: str, rows: list[list[str]], *, reconcile: bool
) -> list[str]:
    """A step table's own checks: the arithmetic (once every cell is otherwise sound) and, where
    the table has an id column, the ids (always, so one review lists them all)."""
    issues = _bridge_issues(heading, rows) if reconcile else []
    if spec.id_column:
        issues += _add_back_id_issues(heading, spec.id_column, rows, [row[-3] for row in rows])
    return issues


def _stated_gap(cell: str) -> bool:
    return cell.startswith(NOT_SUPPLIED) and bool(cell.removeprefix(NOT_SUPPLIED).strip())


CURRENCY_CODES = ISO_4217  # the repo's one list of real codes; LTM, PIK, RCF, TTM are not in it


_AMOUNT_WORD = r"(?:m|mn|bn|k|thousands?|millions?|billions?|amounts?)"
_SYMBOL_CODE = {"$": "USD", "\u20ac": "EUR", "\u00a3": "GBP", "\u00a5": "JPY"}


def _own_currency(chart_unit: str) -> tuple[set[str], list[str]]:
    """The currency codes and symbols the chart unit itself names (`GBPm`: GBP; `US$m`: USD)."""
    codes = {c for c in CURRENCY_CODES if re.search(rf"\b{c}", chart_unit)}
    codes |= {c for s, c in _SYMBOL_CODE.items() if s in chart_unit}
    return codes, [s for s, c in _SYMBOL_CODE.items() if c in codes]


def _names_currency(text: str, codes: Collection[str], symbols: str) -> bool:
    """Whether `text` names one of `codes` (or a symbol of `symbols`) in a currency position only:
    next to an amount word or unit (`GBPm`, `EUR millions`, `m EUR`), or standing alone (`(ILS)`,
    `and EUR`). A capitalised word that is also a code (`ALL figures`, `TOP line`) does not."""
    code = "(?:" + "|".join(sorted(codes)) + ")"
    alone = rf"(?:^|[(/;,&]|\band\b|\bor\b)\s*{code}\s*(?=$|[)/;,&])"
    beside = rf"\b{code}\s*{_AMOUNT_WORD}\b|\b{_AMOUNT_WORD}\s+{code}\b"
    return bool(
        re.search(f"{alone}|{beside}|[{symbols}]" if symbols else f"{alone}|{beside}", text)
    )


def _other_currency(rest: str, chart_unit: str) -> bool:
    """Whether `rest` (a unit cell without the chart unit) names a currency other than the chart
    unit's own: a code or symbol of another currency (`_names_currency`)."""
    own, own_symbols = _own_currency(chart_unit)
    symbols = "".join(s for s in _SYMBOL_CODE if s not in own_symbols)
    return _names_currency(rest, CURRENCY_CODES - own, symbols)


_MILLIONS = r"(?i:m|mn|millions?)"


def _millions_of(unit: str, codes: Collection[str]) -> bool:
    """Whether the whole cell is a millions spelling of one of `codes`: `GBP m`, `GBPmn`,
    `\u00a3m`, `GBP millions`, `millions GBP`."""
    symbols = [re.escape(s) for s, c in _SYMBOL_CODE.items() if c in codes]
    symbols += [r"US\$"] * ("USD" in codes)
    token = "(?:" + "|".join([*sorted(codes), *symbols]) + ")"
    return bool(re.fullmatch(rf"{token}\s*{_MILLIONS}|{_MILLIONS}\s+{token}", unit.strip()))


_PREFIXED = re.compile(rf"[A-Za-z]\s*[{''.join(_SYMBOL_CODE)}]")
_PREFIXED_RUN = re.compile(rf"[A-Za-z]+\s*[{''.join(_SYMBOL_CODE)}]")


def _unidentified_symbols(unit: str) -> tuple[bool, str]:
    """Whether `unit` has a currency symbol with a letter right before it, spaced or not (`C$`,
    `C $`, `A$`, `CN\u00a5`): the symbol alone does not say which currency it is. `US$` is the
    launcher's own spelling of USD, so it is not one. Also returns `unit` with those prefixed
    symbols removed."""
    text = unit.replace("US$", "USD")
    return bool(_PREFIXED.search(text)), _PREFIXED_RUN.sub("", text)


def _money_advice(money: str, unit: str) -> str:
    """What to do about a cell that is not a CP-1 money table's unit. Only a millions spelling of
    the statement currency is told to use the money unit: the same currency at another scale is
    restated first, so no figure is read 1,000 times too large; another currency keeps the gap.
    A letter-prefixed symbol is not identified as the statement currency, so it is told to use the
    money unit only if the figure is that currency in millions, else to write the gap."""
    own, _ = _own_currency(money)
    gap = f"write `Not supplied: reported in {unit}`"
    if _millions_of(unit, own):
        return f"use `{money}`."
    prefixed, rest = _unidentified_symbols(unit)
    if prefixed and not _other_currency(rest, money):
        return f"use `{money}` if the figure is in the statement currency in millions, else {gap}."
    if _millions_of(unit, CURRENCY_CODES):
        return f"use `{money}` if the figure is in the statement currency, else {gap}."
    if _names_currency(unit, own, "".join(_own_currency(money)[1])) and not _other_currency(
        unit, money
    ):
        return f"restate the figure in millions of the statement currency and write `{money}`."
    return f"{gap}."


def _unit_advice(spec: OwnerTable, unit: str) -> str:
    """What to do about a unit cell that is not the chart unit. A cell that holds the chart unit
    and adds other words is a unit cell holding more than the unit: its amounts are sound, so the
    advice is to cut the cell, never to replace the amounts with gaps. When the rest names another
    currency (`_other_currency`) the amounts may really be in it, so the gap advice stays. A ratio
    table written in a money unit is told to write `x`."""
    own = re.compile(rf"{re.escape(spec.chart_unit)}(?!\w)")
    if (
        spec.chart_unit
        and own.search(unit)
        and not _other_currency(own.sub("", unit), spec.chart_unit)
    ):
        return (
            f"the Reporting unit must be exactly `{spec.chart_unit}` (the Amount's unit only); "
            "move the rest to Basis and limitation."
        )
    if spec.chart_unit == "x" and MONEY_UNIT.fullmatch(unit):
        return "write `x`, the unit of a ratio."
    if spec.money_table:
        return _money_advice(spec.chart_unit, unit)
    return f"write `Not supplied: reported in {unit}`."


NO_MONEY = (
    "the statement tables do not state one currency, so no money unit is known; state every "
    "statement's Unit in the issuer's one currency, or write `Not supplied: <reason>`."
)


def _number_issue(spec: OwnerTable, name: str, cell: str, unit: str) -> str | None:
    if _stated_gap(cell):
        return None
    if not PLAIN_NUMBER.fullmatch(cell):
        return f"{name} `{cell}` must be a plain number or `Not supplied: <reason>`."
    if spec.chart_unit == MONEY and name in (spec.in_unit or spec.numbers):
        return f"{name} {cell} is stated, but {NO_MONEY}"
    if spec.chart_unit and name in (spec.in_unit or spec.numbers) and unit != spec.chart_unit:
        return (
            f"{name} in {unit} cannot be charted as {spec.chart_unit}; {_unit_advice(spec, unit)}"
        )
    return None


def _iso_date(cell: str) -> bool:
    try:
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", cell)) and bool(date.fromisoformat(cell))
    except ValueError:
        return False


def _order_issue(spec: OwnerTable, header: list[str], row: list[str]) -> str | None:
    """The stated numbers of `ordered` columns must not fall left to right (a gap is skipped)."""
    stated = [
        row[header.index(n)] for n in spec.ordered if PLAIN_NUMBER.fullmatch(row[header.index(n)])
    ]
    values = [Decimal(cell.replace(",", "")) for cell in stated]
    if values == sorted(values):
        return None
    return f"{' <= '.join(spec.ordered)} must hold in that order; stated {', '.join(stated)}."


def _dates_issue(spec: OwnerTable, header: list[str], row: list[str]) -> str | None:
    """A stated maturity before its own quote date is a matured instrument, sent back."""
    later, earlier = (row[header.index(name)] for name in spec.not_before)
    if _iso_date(later) and _iso_date(earlier) and later < earlier:
        return f"{spec.not_before[0]} {later} is before {spec.not_before[1]} {earlier}."
    return None


EVENT_SHAPES = _schemas.EVENT_SHAPES
EVENT_STATUS = _schemas.EVENT_STATUS
EVENT_KINDS = "Historical, Scheduled or Scenario"
PUBLISHED_FORMS = (
    "the YYYY-MM-DD date of the publication the row is taken from (cited in Source), or "
    "`Not supplied: <reason>` only when that document states no date; `\u2014` and `Not stated` "
    "are not accepted"
)
EVENT_FORMS = {"day": "YYYY-MM-DD", "month": "YYYY-MM", "quarter": "YYYY-Qn", "year": "YYYY"}


def _event_issues(spec: OwnerTable, header: list[str], row: list[str]) -> list[str]:
    """An event date must be in the form its precision names, never a coarser or finer one."""
    if not spec.events:
        return []
    cells = dict(zip(header, row, strict=True))
    precision, stated, published = cells["Date precision"], cells["Event date"], cells["Published"]
    issues = []
    if precision in EVENT_FORMS and not _stated_gap(stated):
        shape = EVENT_SHAPES.get(precision)
        legal = (
            _iso_date(stated)
            if precision == "day"
            else bool(shape is not None and shape.fullmatch(stated))
        )
        if not legal:
            issues.append(
                f"Event date `{stated}` must be {EVENT_FORMS[precision]} at precision {precision}."
            )
    if not _stated_gap(published) and not _iso_date(published):
        issues.append(f"Published `{published}` must be {PUBLISHED_FORMS}.")
    if not _stated_gap(cells["Status"]) and not EVENT_STATUS.match(cells["Status"]):
        issues.append(
            f"Status `{cells['Status']}` must start with {EVENT_KINDS} and ` \u2014 `, "
            "or be `User reminder`."
        )
    return issues


def _cell_issue(spec: OwnerTable, name: str, cell: str, unit: str) -> str | None:
    """What is wrong with one cell of a row table, or None. Nothing is repaired or worked out."""
    allowed = dict(spec.choices).get(name)
    if name in ("Basis and limitation", "Reporting unit"):
        issue = None if cell else f"{name} is blank."
    elif spec.events and name == "Published":
        issue = None  # `_event_issues` owns the whole rule, so a bad cell is refused once.
    elif spec.edges and name == "Evidence" and cell in DASHES:
        issue = f"{name} `{cell}` is not evidence: write where the source names its source."
    elif name in spec.counts:
        legal = _stated_gap(cell) or re.fullmatch(r"\d+", cell)
        issue = None if legal else f"{name} `{cell}` must be a whole number of 0 or more."
    elif name in spec.numbers:
        issue = _number_issue(spec, name, cell, unit)
    elif name in spec.dates:
        issue = (
            None
            if _stated_gap(cell) or _iso_date(cell)
            else f"{name} `{cell}` must be YYYY-MM-DD; when the source states no day, write "
            "`Not supplied: the source states <what it gives> only`."
        )
    elif allowed is not None:
        issue = None if cell in allowed else f"{name} `{cell}` must be one of {', '.join(allowed)}."
    elif name == spec.ranked:
        legal = re.fullmatch(r"[1-9]\d*", cell)
        issue = None if legal else f"{name} `{cell}` must be a plain positive whole number."
    elif not cell or (_stated_gap(cell) and name not in spec.may_gap):
        issue = f"{name} is blank or not stated."
    else:
        issue = None
    return issue


def _states_none(spec: OwnerTable, header: list[str], rows: list[list[str]]) -> bool:
    """The one escape for every owner table: each row's cells before the Reporting unit (every cell
    of a bare table) are stated gaps, so the module states none; the unit and basis stay stated."""
    tail = 0 if spec.bare else 2
    if spec.none_text and len(rows) == 1 and rows[0][:1] == [spec.none_text]:
        return (
            len(rows[0]) == len(header)
            and all((c in DASHES or _stated_gap(c)) for c in rows[0][1 : len(header) - tail])
            and all(rows[0][len(header) - tail :])
        )
    return bool(rows) and all(
        len(row) == len(header)
        and all(_stated_gap(c) for c in row[: len(row) - tail])
        and all(row[len(row) - tail :])
        for row in rows
    )


def _near_none_issues(spec: OwnerTable, heading: str, first: str) -> list[str]:
    """A first cell that is the none text with other case or punctuation is not the none row: it
    would pass as a row with gaps, so the module is told the exact text."""
    if not spec.none_text or first == spec.none_text:
        return []
    if first.casefold().strip(" .") != spec.none_text.casefold():
        return []
    column = spec.columns[0]
    article = "an" if spec.none_case[0] in "aeiou" else "a"
    advice = (
        f"`{spec.none_text}` and the other cells as asked; any other {column} names "
        f"{article} {spec.none_case}."
    )
    stated = f"to state that there is no {spec.none_case}, write the {column} exactly {advice}"
    return [f"`{heading}`: {stated}"]


SEPARATOR_CELL = re.compile(r":?-{3,}:?")
SECOND_TABLE = "a second table under this heading: give it its own ### heading"


def _first_table(heading: str, rows: list[list[str]]) -> tuple[list[list[str]], list[str]]:
    """The rows of the table the heading owns. A separator row among the rows opens a second table
    (its header is the row before it): the rows from that header on are not this table's, and the
    one issue says so instead of reporting its header and separator as malformed rows."""
    for at, row in enumerate(rows):
        if at and all(SEPARATOR_CELL.fullmatch(cell) for cell in row):
            return rows[: at - 1], [f"`{heading}`: {SECOND_TABLE}."]
    return rows, []


def _row_table_issues(
    spec: OwnerTable, heading: str, header: list[str], rows: list[list[str]]
) -> list[str]:
    """A row table's rows against its fixed header, cell by cell, in the order stated."""
    rows, issues = _first_table(heading, rows)
    ranks = []
    if _states_none(spec, header, rows):
        return issues  # The module states none: valid, and nothing is drawn.
    for row in rows:
        if len(row) != len(header):
            issues.append(f"`{heading}` row needs {len(header)} cells: {' | '.join(row)}")
            continue
        issues += _near_none_issues(spec, heading, row[0])
        unit = row[-2]
        for name, cell in zip(header, row, strict=True):
            problem = _cell_issue(spec, name, cell, unit)
            if problem:
                issues.append(f"`{heading}` {row[0] or 'row'}: {problem}")
        issues += [f"`{heading}` {row[0]}: {p}" for p in _event_issues(spec, header, row)]
        order = _order_issue(spec, header, row) if spec.ordered else None
        if order:
            issues.append(f"`{heading}` {row[0]}: {order}")
        matured = _dates_issue(spec, header, row) if spec.not_before else None
        if matured:
            issues.append(f"`{heading}` {row[0]}: {matured}")
        if spec.ranked and row[header.index(spec.ranked)].isdecimal():
            ranks.append(int(row[header.index(spec.ranked)]))
    if ranks != sorted(ranks):
        issues.append(
            f"`{heading}`: rows must run in rank order, most senior first (ranks {ranks})."
        )
    if not rows:
        issues.append(f"`{heading}` needs at least one row.")
    seen = (
        {row[header.index(spec.series)] for row in rows if len(row) == len(header)}
        if spec.series
        else ()
    )
    if len(seen) > MAX_SERIES:
        issues.append(f"`{heading}`: at most {MAX_SERIES} distinct {spec.series} values are drawn.")
    keys = Counter(
        tuple(row[header.index(n)] for n in spec.unique)
        for row in rows
        if spec.unique and len(row) == len(header)
    )
    issues.extend(
        f"`{heading}`: {' / '.join(key)} is stated twice; one row names it once."
        for key, count in sorted(keys.items())
        if count > 1
    )
    if spec.one_unit and len({row[-2] for row in rows if len(row) == len(header)}) > 1:
        issues.append(f"`{heading}`: every row states one Reporting unit, as one scale is drawn.")
    return issues


def _misheaded(text: str, heading: str) -> tuple[str, ...]:
    """An optional table written under a near-miss heading (a hyphen for the dash, other case) is
    sent back naming the exact heading; otherwise its absence is the module's decision."""

    def plain(line: str) -> str:
        return " ".join(re.sub("[\u2010-\u2015-]", "-", line).lower().split())

    near = [line for line in text.splitlines() if plain(line) == plain(f"### {heading}")]
    return (f"Write the heading exactly as `### {heading}`, not `{near[0]}`.",) if near else ()


def _absent_issues(text: str, spec: OwnerTable, heading: str) -> tuple[str, ...]:
    near = _misheaded(text, spec.heading) if spec.optional or spec.bare else ()
    if spec.optional or near:  # An optional case not supplied is not asked for, nor drawn.
        return near
    return (f"Add `{heading}` inside ## Findings, with its table.",)


def _confidence_issues(text: str, heading: str) -> tuple[str, ...]:
    """`confidence` reads the table; a refusal is its reason, nothing is repaired. A blocked
    module's one not-assessable row is the form it was asked to write, so it is no refusal."""
    got = confidence.from_handoff(text)
    if isinstance(got, confidence.Refused) and not got.blocked:
        return (f"`{heading}`: {got.reason}.",)
    return ()


def _resolved(spec: OwnerTable, money: str | None) -> OwnerTable:
    """A `MONEY` table in the handoff's money unit; unchanged when there is none (`NO_MONEY`)."""
    if spec.chart_unit == MONEY and money:
        return replace(spec, chart_unit=money, money_table=True)
    return spec


def _unit_issue(spec: OwnerTable, unit: str) -> str | None:
    """What is wrong with a stated number whose row states `unit`, in a period table."""
    if spec.chart_unit == MONEY:
        return f"a number is stated, but {NO_MONEY}"
    if unit != spec.chart_unit:
        return (
            f"a number in {unit} cannot be charted as {spec.chart_unit}; {_unit_advice(spec, unit)}"
        )
    return None


def _adjusted(spec: OwnerTable) -> OwnerTable | None:
    """CP-1's leverage or interest-cover table headed with the adjusted names; None for any other
    table (only those two have a twin)."""
    columns = cp1_check.CHART_COLUMNS.get(spec.heading)
    if columns is None or spec.value_columns != columns:
        return None
    return replace(spec, value_columns=tuple(cp1_check.ADJUSTED_TWIN[c] for c in columns))


def _stated_header(spec: OwnerTable, rows: list[list[str]]) -> list[str]:
    """The header a chart table is asked for: its own, or for CP-1's two ratio tables the one with
    the adjusted names when that is what the handoff wrote (an issuer that states only an adjusted
    EBITDA)."""
    header, twin = _chart_header(spec), _adjusted(spec)
    if rows and twin is not None and rows[0] == _chart_header(twin):
        return rows[0]
    return header


def _header_issue(spec: OwnerTable, heading: str, header: list[str]) -> str:
    """The refusal of a chart table's header. The two ratio tables name both accepted headers: the
    adjusted one is for an issuer that states only an adjusted EBITDA."""
    twin = _adjusted(spec)
    if twin is None:
        return f"`{heading}` needs the table headed `| {' | '.join(header)} |`."
    return (
        f"`{heading}` needs the table headed `| {' | '.join(_chart_header(spec))} |` or, for an "
        f"issuer that states only adjusted EBITDA, `| {' | '.join(_chart_header(twin))} |`."
    )


def _no_rows_issues(spec: OwnerTable, heading: str, body: list[list[str]]) -> list[str]:
    """A period table with a header and no row states no figure and no gap; a step table's own
    check refuses it."""
    return [] if body or spec.steps else [f"`{heading}` needs at least one row."]


def chart_issues(
    text: str, table: MarkdownRoute | OwnerTable, *, money: str | None = None
) -> tuple[str, ...]:
    """A chart table's cells reach the page as they are, so each must already be chart-ready.
    `money` is the handoff's money unit (`money_unit`); a `MONEY` table states it, and without
    one no figure of it is stated."""
    spec = _resolved(_owner_table(table), money)
    heading = f"### {spec.heading}"
    if heading not in text.splitlines():
        return _absent_issues(text, spec, heading)
    if spec.scored:
        return _confidence_issues(text, heading)
    rows = _stated_rows(text, heading)
    header = _stated_header(spec, rows)
    if not rows or rows[0] != header:
        return (_header_issue(spec, heading, header),)
    if spec.columns:
        return tuple(_row_table_issues(spec, heading, header, rows[2:]))
    stated: list[list[str]] = []
    body, issues = _first_table(heading, rows[2:])
    issues += _no_rows_issues(spec, heading, body)
    skipped = False
    for row in body:
        if len(row) != len(header):
            skipped = True
            issues.append(f"`{heading}` row needs {len(header)} cells: {' | '.join(row)}")
            continue
        period, *cells, unit, basis = row
        values = cells[: len(spec.value_columns)]  # the id cell of a bridge is not a value
        stated.append(row)
        if not basis:
            issues.append(f"`{heading}` {period}: Basis and limitation is blank.")
        for value in values:
            if value.startswith(NOT_SUPPLIED) and value.removeprefix(NOT_SUPPLIED).strip():
                continue
            if not PLAIN_NUMBER.fullmatch(value):
                issues.append(
                    f"`{heading}` {period}: `{value} |` must be a plain number "
                    "or `Not supplied: <reason>`."
                )
            elif problem := _unit_issue(spec, unit):
                issues.append(f"`{heading}` {period}: {problem}")
    if spec.steps and not skipped:  # a skipped row moves first and last; its length is the repair
        issues += _step_issues(spec, heading, stated, reconcile=not issues)
    return tuple(issues)


def _coverage_value_issue(field: str, value: str, unit: str) -> str | None:
    if value.startswith(NOT_SUPPLIED):
        return None if value.removeprefix(NOT_SUPPLIED).strip() else "give a reason for the gap"
    if not value:
        return "provide a value or `Not supplied: <reason>`"
    if unit == "text":
        known = field != "period kind" or value in COVERAGE_PERIOD_KINDS
        return None if known else f"choose a period kind from {', '.join(COVERAGE_PERIOD_KINDS)}"
    if unit == "date":
        return None if _iso_date(value) else "write a valid ISO date (YYYY-MM-DD)"
    if unit == "yes/no":
        return None if value in {"Yes", "No"} else "write Yes, No, or a reasoned gap"
    return _coverage_quantity_issue(field, value, unit)


def _coverage_quantity_issue(field: str, value: str, unit: str) -> str | None:
    if unit == "level":
        return None if value in ("1", "2", "3", "4", "5") else "copy a level from 1 to 5"
    if unit in ("count", "notches"):
        return None if re.fullmatch(r"[0-9]+", value) else "write a nonnegative whole count"
    if unit == "months":
        months = _decimal(value)
        return None if months is not None and months >= 0 else "write nonnegative months"
    if field == "maturities in the next 24 months":
        maturities = _decimal(value)
        if maturities is not None and maturities < 0:
            return "write a nonnegative amount for maturities"
    return (
        None
        if PLAIN_NUMBER.fullmatch(value)
        else "write a plain decimal or `Not supplied: <reason>`"
    )


def _without_plus(cell: str) -> str:
    """A headroom as compared and read: one leading `+` dropped; a minus is never touched."""
    return cell[1:] if cell.startswith("+") and not cell.startswith("+-") else cell


def _coverage_row_issue(row: list[str], fields: dict[str, str], money: str | None) -> str | None:
    field, period, value, unit, basis = row
    expected = fields.get(field)
    if expected is None:
        return f"unknown field `{field}`"
    if not period or not basis:
        return "write both the Period and Basis"
    expected_unit = money or MONEY if expected == MONEY else expected
    units = ("fraction", "%") if expected_unit == "fraction or %" else (expected_unit,)
    unit_issue = None
    if unit not in units:
        choices = " or ".join(f"`{choice}`" for choice in units)
        source = ", matching the source when it states one" if len(units) > 1 else ""
        unit_issue = f"write Unit as {choices}{source}"
    if field == LEGAL_HEADROOM:
        value = _without_plus(value)
    value_issue = (
        NO_MONEY
        if expected_unit == MONEY and not value.startswith(NOT_SUPPLIED)
        else _coverage_value_issue(field, value, expected)
    )
    if unit_issue and value_issue:
        return f"{unit_issue}. {value_issue[0].upper()}{value_issue[1:]}"
    return unit_issue or value_issue


def _coverage_periods(findings: str, header_search: str | None) -> dict[str, str] | str:
    table = heading_table(findings, "Period table", raw_cells=True)
    if not isinstance(table, str) and table[0] == cp1_check.PERIOD_HEADER:
        periods = {period: end for period, _, end in table[1] if _iso_date(end)}
        return (periods or PERIOD_TABLE_DATES) if header_search is not None else periods
    return _periods_by_header(header_search) if header_search is not None else {}


def _period_search_lines(text: str) -> list[str]:
    """Findings lines for the fallback, with code and comments blanked before reading headings."""
    lines: list[str] = []
    fence, in_comment, inside = None, False, False
    for raw in text.splitlines():
        line, fence, in_comment = _unwrap_line(raw, fence, in_comment)
        if line is not None and line.startswith("## "):
            inside = line.rstrip() == "## Findings"
            line = None
        lines.append((line or "") if inside else "")
    return lines


def _periods_by_header(text: str) -> dict[str, str] | str:
    lines = _period_search_lines(text)
    header = cp1_check.PERIOD_HEADER
    candidates = [
        table[1]
        for at, line in enumerate(lines[:-1])
        if (row := table_row(line)) is not None
        and (at == 0 or table_row(lines[at - 1]) is None)
        and method_scripts._cells(row, plain=False) == header
        and len(method_scripts._cells(lines[at + 1], plain=False)) == len(header)
        and not isinstance(
            table := method_scripts._table_after(lines, at - 1, "Period table", raw_cells=True), str
        )
    ]
    if len(candidates) > 1:
        return (
            f"found multiple Period tables in `## Findings` headed `{PERIOD_TABLE_HEADER}`. "
            "Keep only one Period table"
        )
    if not candidates:
        return PERIOD_TABLE_REQUIRED
    return {period: end for period, _, end in candidates[0] if _iso_date(end)} or PERIOD_TABLE_DATES


def _coverage_period_issues(
    periods: dict[str, str], values: dict[str, dict[str, str]]
) -> list[str]:
    issues = []
    for period, end in periods.items():
        if period not in values:
            issues.append(f"include all fields for Period table period `{period}`")
        elif values[period].get("period end date") != end:
            issues.append(f"`{period}` period end date must equal the Period table's `{end}`")
    return issues


def _fiscal_year_end_issues(
    periods: dict[str, str], values: dict[str, dict[str, str]]
) -> list[str]:
    """A fiscal year's `fiscal year end` is the Period table's End for it; a gap is allowed. A
    period whose `period end date` already disagrees is reported by `_coverage_period_issues`."""
    return [
        f"`{period}` fiscal year end must equal the Period table's `{end}`"
        for period, end in periods.items()
        if values.get(period, {}).get("period kind") == "FY"
        and values[period].get("period end date") == end
        and _iso_date(stated := values[period].get("fiscal year end", ""))
        and stated != end
    ]


# Coverage amount field -> (table heading, its row or column label, whether the label is a row
# of period columns). Only amounts with exactly one counterpart; ratios, signed flows (capex,
# working capital), cash (it can differ from the balance sheet line) and adjusted measures
# are not tied.
_COVERAGE_TIES = {
    "revenue": ("Chart data: revenue and EBITDA", "Revenue", False),
    "EBITDA reported": ("T4.4 Income statement", "EBITDA (Reported)", True),
    "FCF": (BRIDGE_TABLE, "Free Cash Flow", True),
    "total debt": ("T4.6 Balance sheet", "Total Debt", True),
    "net debt": (NET_DEBT_HEADING, "Net debt", False),
}


def _tied_cell(text: str, tie: tuple[str, str, bool], period: str) -> tuple[str, str] | None:
    """The one (figure, unit) the handoff's own table writes for the period, else None."""
    heading, label, by_line = tie
    table = heading_table(text, heading)
    if isinstance(table, str):
        return None
    header, rows = table
    unit_at = next((at for at, name in enumerate(header) if name.endswith("nit")), None)
    if unit_at is None or header.count(period if by_line else label) != 1:
        return None
    column = header.index(period if by_line else label)
    key = label if by_line else period
    found = [r for r in rows if len(r) == len(header) and r[0].split(" / ")[0].strip() == key]
    return (found[0][column], found[0][unit_at]) if len(found) == 1 else None


def _coverage_tie_issues(text: str, rows: list[list[str]]) -> list[str]:
    """A Coverage amount that differs from the same handoff's own table for the same period, in
    the same currency and scale (US$m = USD millions; thousands rescaled). Gaps and cells in
    another currency, a mixed or unreadable unit, or a repeated row are not compared."""
    seen = Counter((row[0], row[1]) for row in rows)
    issues = []
    for field, period, value, unit, _ in rows:
        tie = _COVERAGE_TIES.get(field)
        if tie is None or seen[field, period] != 1:
            continue
        written = _bridge_number(value)
        cell = _tied_cell(text, tie, period)
        if written is None or cell is None:
            continue
        scale = 1 if cell[1] == unit else _bridge_scale([cell[1]], unit)
        table_figure = _bridge_number(cell[0])
        if scale is None or table_figure is None:
            continue
        expected = table_figure.scaleb(-3) if scale == 1000 else table_figure
        if scale == 1000:  # a rescaled figure is shown rounded to the Coverage cell's places
            exponent = cast(int, written.as_tuple().exponent)
            with localcontext(Context(prec=100)):
                expected = expected.quantize(Decimal(1).scaleb(exponent), rounding=ROUND_HALF_UP)
        if written != expected:
            issues.append(
                f"`{field}` {period} is `{value}` but the handoff's `{tie[0]}` writes "
                f"`{cell[0]}` {cell[1]}; make them equal, or state a gap"
            )
    return issues


def _coverage_findings(text: str) -> list[str]:
    in_comment = False
    visible = []
    for line in _findings(text):
        line, in_comment = _strip_comments(line, in_comment)
        visible.append(line)
    return visible


def _forecast_coverage_period_issues(text: str, values: dict[str, dict[str, str]]) -> list[str]:
    periods = cpos_forecast.coverage_periods(text)
    if periods:
        if values.keys() == set(periods):
            return []
        return [f"write the first two forecast periods: {' and '.join(periods)}"]
    if values.keys() == {"Not supplied"} and all(
        value.startswith(NOT_SUPPLIED) for value in values["Not supplied"].values()
    ):
        return []
    return ["use `Not supplied` as Period and give a reason for each gap without a dated horizon"]


# Each CP-2G Coverage ratio's cell in the published forecast year.
_FORECAST_RATIOS = {"net leverage": "net_leverage", "interest cover": "coverage"}


def _forecast_case(side: str, cases: Collection[str]) -> str | None:
    """The published case a `(Base)` or `(Downside)` field names. Downside is the one the
    Forecast page shows as its Downside case: the stress case, else the model's own drivers."""
    if side == "Base":
        return "REFERENCE"
    return next((case for case in ("DOWNSIDE", "DOWNSIDE_DRIVERS") if case in cases), None)


def _ratio_agrees(stated: str, calculated: str) -> bool:
    """The stated ratio is the calculated one rounded half up to the places it states, and to
    two (the places a multiple is drawn with) when it states fewer. Sign included."""
    stated = stated.replace(",", "")
    places = max(_decimals(stated), 2)
    with localcontext() as context:
        context.prec = len(stated) + len(calculated) + 10
        rounded = Decimal(calculated).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return rounded == Decimal(stated)


def _ratio_repair(stated: str, case: str | None, cell: dict[str, str | None] | None) -> str | None:
    if case is None or cell is None:
        return "the inputs block states no downside case; write `Not supplied: <reason>`"
    amount = cell["amount"]
    if amount is None:
        return (
            f"the forecast calculated from your inputs block (case {case}) has no value "
            f"({cell['reason']}); write `Not supplied: <reason>`"
        )
    if _ratio_agrees(stated, amount):
        return None
    shown = Decimal(amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return (
        f"`{stated}` disagrees with the forecast calculated from your inputs block "
        f"(case {case}): write `{shown}`, the calculated value rounded half up to two decimal "
        "places, or correct the inputs block"
    )


def _forecast_coverage_ratio_issues(text: str, rows: list[list[str]]) -> list[str]:
    """Every stated number must be the publisher's calculation of that case and year. A
    reasoned gap states no number, so it needs no calculation."""
    stated = [row for row in rows if PLAIN_NUMBER.fullmatch(row[2])]
    if not stated:
        return []
    try:
        cases = cpos_forecast.calculated_cases(text)
    except ValueError as error:
        why = str(error).rstrip(".")
        return [
            (
                f"no forecast can be calculated from the inputs block ({why}), so no ratio can "
                "be checked; correct the block or write `Not supplied: <reason>`"
            )
        ]
    periods = cpos_forecast.coverage_periods(text)
    issues = []
    for field, period, value, _, _ in stated:
        for metric, key in _FORECAST_RATIOS.items():
            for side in ("Base", "Downside"):
                if field != f"{metric} ({side})" or period not in periods:
                    continue
                case = _forecast_case(side, cases)
                year = None if case is None else cases[case][periods.index(period)]
                if problem := _ratio_repair(value, case, None if year is None else year[key]):
                    issues.append(f"`{field}` for {period}: {problem}")
    return issues


def _scorecard_coverage_issues(text: str, values: dict[str, dict[str, str]]) -> list[str]:
    if len(values) != 1:
        return ["use one assessment period for the T2.13 scorecard"]
    try:
        assessment = None if blocked(text) else scorecard.parse_scorecard(text)
    except scorecard.ScorecardError:
        return ["repair T2.13 and T2.14 before copying the scorecard levels"]
    levels = {} if assessment is None else {row.factor: row.level for row in assessment.factors}
    issues = []
    for factor, value in next(iter(values.values())).items():
        level = levels.get(factor)
        if level is None and not value.startswith(NOT_SUPPLIED):
            issues.append(f"`{factor}` has no written level in T2.13; give a reason for the gap")
        elif level is not None and value != str(level):
            issues.append(f"`{factor}` must match the written T2.13 level `{level}`")
    return issues


_STRESS_CASE_HEADERS = ("name", "case", "scenario", "scenario id")
_STRESS_METRICS = {
    "net leverage": ("stressed net leverage", "x"),
    "net leverage (x)": ("stressed net leverage", "x"),
    "all-in cover (x)": ("interest cover", "x"),
    "interest cover (x)": ("interest cover", "x"),
    "ebitda / net cash interest": ("interest cover", "x"),
    "fcf / debt, fraction": ("FCF / debt", "fraction"),
    "fcf / debt (%)": ("FCF / debt", "%"),
}


def _downside_cases(findings: str) -> tuple[tuple[str, str], ...]:
    table = register_table(findings, "T2DS.1", raw_cells=True)
    if isinstance(table, str):
        return ()
    written, rows = table
    header = [_plain(cell).casefold() for cell in written]
    for column in _STRESS_CASE_HEADERS:
        if column in header:
            at = header.index(column)
            return tuple(
                (label, _downside_case_id(header, row, label))
                for row in rows
                if (label := _plain(row[at]))
            )
    return ()


def _downside_coverage_fields(fields: dict[str, str], cases: tuple[str, ...]) -> dict[str, str]:
    return {
        f"{field} ({case})": unit
        for case in cases or ("Not assessed",)
        for field, unit in fields.items()
    }


def _downside_case_id(header: list[str], row: list[str], label: str) -> str:
    if "scenario id" in header:
        return _plain(row[header.index("scenario id")])
    prefix = label.partition(" ")[0]
    return prefix if re.fullmatch(r"s\d+", prefix) else label


def _downside_recorded_metrics(
    findings: str, cases: tuple[tuple[str, str], ...]
) -> dict[str, set[tuple[str, str]]]:
    table = register_table(findings, "T2DS.4")
    if isinstance(table, str):
        return {}
    header, rows = table
    if header[0].casefold() in _STRESS_CASE_HEADERS:
        header, *rows = map(list, zip(header, *rows, strict=True))
    aliases = {label: label for label, _ in cases}
    aliases.update({ident: label for label, ident in cases if ident})
    cells: dict[str, set[tuple[str, str]]] = {}
    for metric, *values in rows:
        spec = _STRESS_METRICS.get(metric.casefold())
        if spec is None:
            continue
        field, unit = spec
        for key, source_value in zip(header[1:], values, strict=True):
            if (case := aliases.get(key)) is not None:
                cells.setdefault(f"{field} ({case})", set()).add((source_value, unit))
    return cells


def _downside_metric_issue(value: str, unit: str, recorded: tuple[str, str]) -> str | None:
    written, written_unit = recorded
    if written.casefold().startswith(("not supplied:", "not calculated:", "not calculable:")):
        reason = written.partition(":")[2].strip()
        copied = value.startswith(NOT_SUPPLIED) and _plain(value[len(NOT_SUPPLIED) :]) == reason
        return None if copied else "give the written T2DS.4 gap"
    numeric = written.removesuffix(written_unit).strip()
    if PLAIN_NUMBER.fullmatch(numeric) and (numeric, written_unit) != (value, unit):
        return f"copy the T2DS.4 amount `{numeric}` in `{written_unit}`"
    return None


def _downside_case_issues(
    findings: str, cases: tuple[tuple[str, str], ...], rows: list[list[str]]
) -> list[str]:
    names = {label for label, _ in cases}
    if len(cases) != len(names):
        return ["give each scenario in T2DS.1 a distinct name"]
    keys = [ident for _, ident in cases if ident]
    if len(keys) != len(set(keys)):
        return ["give each scenario in T2DS.1 a distinct identifier"]
    if len({row[1] for row in rows}) != 1:
        return ["use one assessment period for the T2DS.1 scenarios"]
    if not cases and any(not row[2].startswith(NOT_SUPPLIED) for row in rows):
        return ["without a named case, give a gap reason for each metric"]
    recorded = _downside_recorded_metrics(findings, cases)
    return [
        f"`{field}`: {issue}"
        for field, _, value, unit, _ in rows
        if len(cells := recorded.get(field, set())) == 1
        and (issue := _downside_metric_issue(value, unit, next(iter(cells))))
    ]


_RATING_COLUMNS = {
    "agency": ("agency",),
    "scope": ("issuer/instrument", "instrument", "rated scope"),
    "rating": ("rating",),
    "outlook": ("outlook/watch", "outlook"),
    "rating date": ("effective date", "rating date", "date"),
    "notches to next trigger": ("notches to next trigger",),
    "status": ("status",),
}
_PAST_RATING = re.compile(r"^(?:superseded|withdrawn|replaced|historical)\b", re.IGNORECASE)
_ABSENT_RATING = {"", "—", "–", "n/a", "not stated", "not assessed", "insufficient information"}


def _rating_columns(header: list[str]) -> dict[str, int]:
    labels = [_plain(cell).casefold() for cell in header]
    return {
        field: labels.index(label)
        for field, aliases in _RATING_COLUMNS.items()
        if (label := next((name for name in aliases if name in labels), None)) is not None
    }


def _current_ratings(findings: str) -> list[dict[str, str]]:
    for register in ("T2R.1", "T2R.2"):
        table = register_table(findings, register)
        if isinstance(table, str):
            continue
        columns = _rating_columns(table[0])
        if not {"agency", "scope", "rating"} <= columns.keys():
            continue
        records = [{field: row[at] for field, at in columns.items()} for row in table[1]]
        if current := [record for record in records if _is_rating_scope(record)]:
            return current
    return []


def _is_rating_scope(record: dict[str, str]) -> bool:
    return (
        not _PAST_RATING.search(record.get("status", ""))
        and not _missing_rating(record["agency"])
        and not _missing_rating(record["scope"])
    )


def _missing_rating(value: str) -> bool:
    return value.casefold().strip("[]") in _ABSENT_RATING or value.casefold().startswith(
        "not supplied:"
    )


def _rating_value_issue(field: str, value: str, written: str) -> str | None:
    if _missing_rating(written):
        return _rating_gap_issue(value, written)
    if field == "notches to next trigger":
        written = written.removesuffix(" notches").removesuffix(" notch")
        if not re.fullmatch(r"[0-9]+", written):
            written = ""
    if field == "rating date" and not _iso_date(written):
        written = ""
    if _missing_rating(written):
        return _rating_gap_issue(value, written)
    return None if _plain(value) == written else f"copy the rating register cell `{written}`"


def _rating_gap_issue(value: str, written: str) -> str | None:
    if not value.startswith(NOT_SUPPLIED):
        return "give a gap for undated or absent evidence"
    reason = written.partition(":")[2].strip()
    if reason and _plain(value[len(NOT_SUPPLIED) :]) != reason:
        return "copy the rating register's stated gap reason"
    return None


def _rating_scope_issues(records: list[dict[str, str]], scopes: list[str]) -> list[str]:
    issues = []
    if len(scopes) != len({scope.casefold() for scope in scopes}):
        issues.append("give each current agency and rated scope one register row")
    if any(" / " in row["agency"] and " / " in row["rating"] for row in records):
        issues.append("separate combined agency and rating cells when the evidence identifies each")
    return issues


def _ratings_coverage_issues(
    findings: str, rows: list[list[str]], fields: dict[str, str], money: str | None
) -> list[str]:
    records = _current_ratings(findings)
    scopes = [f"{row['agency']} / {row['scope']}" for row in records]
    wanted = {
        f"{field} ({scope})": (field, unit, source.get(field, ""))
        for scope, source in zip(scopes or ["Not assessed"], records or [{}], strict=True)
        for field, unit in fields.items()
    }
    periods, issues = _coverage_rows(rows, {key: spec[1] for key, spec in wanted.items()}, money)
    if len(periods) != 1:
        issues.append("use one assessment Period for the current ratings")
    issues += _rating_scope_issues(records, scopes)
    for key, _, value, _, _ in rows:
        if key in wanted:
            field, _, written = wanted[key]
            if issue := _rating_value_issue(field, value, written):
                issues.append(f"`{key}`: {issue}")
    return issues


def _recovery_scope_named(label: str) -> bool:
    return (
        bool(label)
        and label.casefold() != RECOVERY_NO_SCOPE.casefold()
        and not label.casefold().startswith(("not supplied:", "not activated:", "not applicable:"))
    )


def _owner_source_rows(
    table: tuple[list[str], list[list[str]]] | str, columns: tuple[str, ...]
) -> list[tuple[str, ...]]:
    if isinstance(table, str):
        return []
    header, rows = table
    labels = [re.sub(r"\s+", "", column.casefold()) for column in header]
    if any(labels.count(column) != 1 for column in columns):
        return []
    indices = [labels.index(column) for column in columns]
    return [tuple(row[index] for index in indices) for row in rows]


def _recovery_scoped_values(
    field: str, selections: list[tuple[str, ...]], unit: str
) -> list[tuple[str, str, str]]:
    named = [
        (f"{field} ({' / '.join(scope)})", unit, value)
        for *scope, value in selections
        if all(_recovery_scope_named(label) for label in scope)
    ]
    if named:
        return named
    reasons = {row[-1] for row in selections if _stated_gap(row[-1])}
    written = next(iter(reasons)) if len(reasons) == 1 else ""
    return [(f"{field} ({RECOVERY_NO_SCOPE})", unit, written)]


def _recovery_coverage_issues(
    findings: str, rows: list[list[str]], fields: dict[str, str], money: str | None
) -> list[str]:
    recoveries = _owner_source_rows(
        heading_table(findings, RECOVERY_BY_CLASS), ("scenario", "class", "recovery%")
    )
    fulcrums = _owner_source_rows(
        register_table(findings, "T4E.6"), ("scenario/evrange", "fulcrumclass/range")
    )
    source = _recovery_scoped_values(RECOVERY_FIELD, recoveries, fields[RECOVERY_FIELD])
    source += _recovery_scoped_values(FULCRUM_FIELD, fulcrums, fields[FULCRUM_FIELD])
    expected = {key: (unit, written) for key, unit, written in source}
    periods, issues = _coverage_rows(rows, {key: spec[0] for key, spec in expected.items()}, money)
    if len(periods) != 1:
        issues.append("use one Period for the recovery assessment")
    if len({key.casefold() for key, _, _ in source}) != len(source):
        issues.append("give each class/scenario and fulcrum range a distinct source label")
    for field, _, value, _, _ in rows:
        if field not in expected:
            continue
        written = expected[field][1]
        if not written and not _stated_gap(value):
            issues.append(f"`{field}` needs a gap when its source states no value")
        if written and _plain(value) != written:
            issues.append(f"`{field}` must copy the written value `{written}`")
    statuses = _owner_source_rows(register_table(findings, "T4E.1"), ("status",))
    if (
        statuses
        and all(DISTRESS_NOT_MET.match(status) for (status,) in statuses)
        and any(not _stated_gap(value) for _, _, value, _, _ in rows)
    ):
        issues.append("a documented inactive distress gate permits only reasoned gaps")
    return issues


def _legal_test_values(findings: str, test: str) -> tuple[str, str, str] | None:
    table = heading_table(findings, "Chart data: covenant headroom")
    if isinstance(table, str):
        return None
    header, records = table
    wanted = ("Test", "Threshold", "Headroom", "Reporting unit")
    if not set(wanted) <= set(header):
        return None
    name, threshold, headroom, unit = (header.index(label) for label in wanted)
    matches = [row for row in records if row[name] == test]
    if len(matches) != 1:
        return None
    point = matches[0]
    reporting = point[unit]
    headroom_value = point[headroom]
    if reporting not in {"x", "%", "bp", "bps", "pp"} and not _millions_of(
        reporting, CURRENCY_CODES
    ):
        return None
    if not _stated_gap(headroom_value):
        headroom_value = headroom_value.removesuffix(reporting).strip()
    return point[threshold], headroom_value, reporting


def _legal_test_issues(findings: str, values: dict[str, str], fields: dict[str, str]) -> list[str]:
    test = values.get(LEGAL_TEST, "")
    paired = (LEGAL_LEVEL, LEGAL_HEADROOM)
    if _stated_gap(test):
        return [
            f"`{field}` needs a gap when no tightest test is named"
            for field in paired
            if not _stated_gap(values.get(field, ""))
        ]
    recorded = _legal_test_values(findings, _plain(test))
    if recorded is None:
        return ["name one exact, distinct tightest test from Chart data: covenant headroom"]
    threshold, headroom, unit = recorded
    fields.update(dict.fromkeys(paired, unit))
    copied = {field: _plain(values.get(field, "")) for field in paired}
    wanted = dict(zip(paired, (threshold, headroom), strict=True))
    copied[LEGAL_HEADROOM] = _without_plus(copied[LEGAL_HEADROOM])
    wanted[LEGAL_HEADROOM] = _without_plus(headroom)
    return [
        f"`{field}` must copy the covenant headroom table's `{written}`"
        for field, written in zip(paired, (threshold, headroom), strict=True)
        if copied[field] != wanted[field]
    ]


def _legal_coverage_issues(
    text: str, findings: str, rows: list[list[str]], fields: dict[str, str], money: str | None
) -> list[str]:
    values = {field: value for field, _, value, _, _ in rows}
    blockers = {field for field in values if LEGAL_BLOCKER.fullmatch(field)}
    scoped = {**fields, **dict.fromkeys(blockers or {NO_ASSESSED_BLOCKER}, "yes/no")}
    issues = _legal_test_issues(findings, values, scoped)
    issues += _legal_capacity_issues(findings, rows)
    periods, row_issues = _coverage_rows(rows, scoped, money)
    issues += row_issues
    if len(periods) != 1:
        issues.append("use one Period for the current covenant assessment")
    if len(blockers) != len({" ".join(_plain(key).casefold().split()) for key in blockers}):
        issues.append("give each blocker one distinct name")
    if NO_ASSESSED_BLOCKER in blockers and (
        len(blockers) != 1 or not _stated_gap(values[NO_ASSESSED_BLOCKER])
    ):
        issues.append("use the unassessed blocker only as a sole blocker with a reasoned gap")
    if blocked(text) and any(not _stated_gap(value) for value in values.values()):
        issues.append("the source gate requires a gap for every covenant value")
    return issues


def _legal_capacity_issues(findings: str, rows: list[list[str]]) -> list[str]:
    table = register_table(findings, "T4C.5")
    remaining: dict[str, list[str]] = {}
    if not isinstance(table, str):
        header, register = table
        if {"Basket / Test", "Remaining Capacity"} <= set(header):
            label, capacity = (
                header.index(column) for column in ("Basket / Test", "Remaining Capacity")
            )
            for row in register:
                remaining.setdefault(row[label], []).append(row[capacity])
    return [
        f"`{field}` must copy one T4C.5 Remaining Capacity summary in the same unit"
        for field, _, value, unit, _ in rows
        if field in LEGAL_CAPACITY_FIELDS
        and not _stated_gap(value)
        and remaining.get(field) != [f"{value} {unit}"]
    ]


def _refinancing_path_row_issues(rows: list[list[str]]) -> list[str]:
    seen: set[str] = set()
    issues = []
    for at, (path, feasibility, likelihood) in enumerate(rows, 1):
        name = " ".join(_plain(path).casefold().split())
        if not name or path.startswith(NOT_SUPPLIED):
            issues.append(f"row {at}: name the path")
        elif name in seen:
            issues.append(f"row {at}: `{path}` repeats a path")
        elif name == NO_ASSESSED_PATH.casefold() and (
            path != NO_ASSESSED_PATH
            or len(rows) != 1
            or (feasibility, likelihood) != ("Not assessed", "Not assessed")
        ):
            issues.append(f"row {at}: use `{NO_ASSESSED_PATH}` only as the sole unassessed row")
        seen.add(name)
        for column, value in zip(
            REFINANCING_PATH_COLUMNS[1:], (feasibility, likelihood), strict=True
        ):
            if value not in PATH_LEVELS:
                issues.append(f"row {at}: {column} must be one of {', '.join(PATH_LEVELS)}")
    return issues


_LEGAL_FLOOR = re.compile(r"(.+) ([A-Z]{3}) (?:units?|thousand|million|billion)")


def _legal_floor(cell: str) -> bool:
    floor = _LEGAL_FLOOR.fullmatch(cell)
    return bool(
        floor
        and floor[2] in CURRENCY_CODES
        and not floor[1].startswith("-")
        and PLAIN_NUMBER.fullmatch(floor[1])
    )


def _legal_share(cell: str) -> bool:
    return bool(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?%", cell))


def _legal_basket_issue(row: list[str]) -> str | None:
    _, kind, floor, share, ratio = row
    issues = []
    if not kind or kind.casefold().startswith("not supplied") and not _stated_gap(kind):
        issues.append("give Type as stated or `Not supplied: <reason>`")
    if not (_legal_floor(floor) or _stated_gap(floor)):
        issues.append(
            f'give Floor "{floor}" as a nonnegative amount, ISO currency and scale '
            "(e.g. 250 USD million), or `Not supplied: <reason>`"
        )
    if not (_legal_share(share) or _stated_gap(share)):
        issues.append(
            f'give Share of EBITDA "{share}" as a nonnegative percentage (e.g. 10%) '
            "or `Not supplied: <reason>`"
        )
    if not ratio or ratio.casefold().startswith("not supplied") and not _stated_gap(ratio):
        issues.append("give Ratio test as stated or `Not supplied: <reason>`")
    if not issues:
        return None
    return ". ".join([issues[0], *(issue[0].upper() + issue[1:] for issue in issues[1:])])


def _legal_basket_names(findings: str) -> set[str]:
    table = register_table(findings, "T4C.5")
    if isinstance(table, str):
        return set()
    header, rows = table
    columns = [column.casefold() for column in header]
    if "basket / test" not in columns:
        return set()
    at = columns.index("basket / test")
    return {row[at] for row in rows}


def _legal_basket_issues(text: str, findings: str, rows: list[list[str]]) -> list[str]:
    stated = [_plain(row[0]) for row in rows]
    names = [" ".join(name.casefold().split()) for name in stated]
    gaps_only = blocked(text) or NO_ASSESSED_BASKET.casefold() in names
    issues = [
        f"row {at} ({stated[at - 1] or 'unnamed basket'}): {issue}"
        for at, row in enumerate(rows, 1)
        if not gaps_only and (issue := _legal_basket_issue(row)) is not None
    ]
    if len(names) != len(set(names)):
        issues.append("give each basket a distinct name")
    if gaps_only:
        no_basket = len(rows) == 1 and rows[0][0] == NO_ASSESSED_BASKET
        if not no_basket or not all(_stated_gap(cell) for cell in rows[0][1:]):
            issues.append(f"use `{NO_ASSESSED_BASKET}` as the sole row and give explicit gaps")
        return issues
    labels = _legal_basket_names(findings)
    for at, (name, row) in enumerate(zip(stated, rows, strict=True), 1):
        if name in labels and row[0] and not row[0].startswith(NOT_SUPPLIED):
            continue
        if not name or name == "Not supplied" or name.startswith(NOT_SUPPLIED):
            issues.append(f"row {at} (unnamed basket): name the basket")
            issues.append(f"row {at} (unnamed basket): use basket names from T4C.5")
        else:
            issues.append(f'row {at} ("{name}"): use basket names from T4C.5')
    return issues


def _typed_findings_table(
    text: str, name: str, columns: tuple[str, ...], where: str
) -> tuple[str, list[list[str]]] | str:
    lines = _coverage_findings(text)
    if lines.count(f"### {name}") != 1:
        return f"{where}: write one table under this exact heading in Findings."
    findings = "\n".join(lines)
    table = heading_table(findings, name, raw_cells=True)
    if isinstance(table, str):
        return f"{where}: {table}."
    header, rows = table
    if tuple(header) != columns or not rows:
        return f"{where} needs populated rows headed `| {' | '.join(columns)} |`."
    return findings, rows


_RATE_GRID_HEADINGS = ("Interest rate shock", "T2F.3 Interest rate shock")
_HUNDRED_BP = re.compile(r"\+?100(?:\s*bp(?:s)?)?", re.IGNORECASE)


def _cash_amount(cell: str) -> Decimal | None:
    figure = method_scripts.bare(cell)
    if figure.startswith("(") and figure.endswith(")"):
        return _decimal(f"-{figure[1:-1]}")
    return _decimal(figure.lstrip("+"))


def _rate_grid_copy_issue(findings: str, value: str) -> str | None:
    if _stated_gap(value):
        return None
    try:
        source = method_scripts_cp2e._shock_cell(
            findings, method_scripts._loaded(method_scripts_cp2e.RATE_FX).tables
        )
    except method_scripts._NotChecked:
        return "give a reasoned gap without one readable T2F.5 +100 bps impact"
    currency = method_scripts.currency_of(value)
    scale = method_scripts.scale_of(value)
    amount = _cash_amount(value)
    written = _cash_amount(source.cell)
    if (
        not currency
        or not scale
        or source.value is None
        or source.unit != f"{currency} {scale}"
        or written is None
        or amount != written.copy_abs()
    ):
        return (
            "copy the T2F.5 +100 bps impact magnitude in the same currency and scale or give a gap"
        )
    return None


def rate_grid_issues(text: str) -> tuple[str, ...]:
    """Reconcile an optional report view to the method's settled rate register."""
    lines = _coverage_findings(text)
    headings = [
        name for name in _RATE_GRID_HEADINGS for line in lines if line.rstrip() == f"### {name}"
    ]
    where = "CP-2E `### Interest rate shock`"
    if not headings:
        return ()
    if len(headings) != 1:
        return (f"{where}: write one interest-rate shock table in Findings.",)
    findings = "\n".join(lines)
    table = heading_table(findings, headings[0])
    if isinstance(table, str):
        return (f"{where}: {table}.",)
    cells = _owner_source_rows(table, ("rateshock", "addedannualinterestafterhedges"))
    if not cells:
        return (f"{where}: supply rows with Rate shock and Added annual interest after hedges.",)
    selected = [value for step, value in cells if _HUNDRED_BP.fullmatch(step)]
    if len(selected) > 1:
        return (f"{where}: write one 100 bp row for the assessed hedge basis.",)
    issue = _rate_grid_copy_issue(findings, selected[0]) if selected else None
    return (f"{where}: {issue}.",) if issue else ()


_YIELD_BASIS = re.compile(r"^Yield basis: (YTM|YTW|YTC)\.(?:\s|$)")
_MARKET_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?=T\d|\s|$)")
_ASSIGNED_DATE = re.compile(r"\b(?:assigned|test date|testing only|unverified)\b", re.IGNORECASE)
_STATED_YIELD = re.compile(
    rf"(?:mid |bid |ask |last |evaluated )?(YTM|YTW|YTC)\s+({PLAIN_NUMBER.pattern})\s*%",
    re.IGNORECASE,
)


def _market_observation_dates(findings: str) -> dict[str, str]:
    observed = _owner_source_rows(register_table(findings, "T3E.1"), ("security_id", "timestamp"))
    counts = Counter(name for name, _ in observed)
    return {
        name: date_match[1]
        for name, stamp in observed
        if counts[name] == 1
        and not _ASSIGNED_DATE.search(stamp)
        and (date_match := _MARKET_DATE.match(stamp))
    }


def _market_observation_yields(findings: str) -> dict[tuple[str, str], list[str]]:
    observations = _owner_source_rows(register_table(findings, "T3E.2"), ("security_id", "yield"))
    stated: dict[tuple[str, str], list[str]] = {}
    for name, value in observations:
        if _stated_gap(value):
            continue
        for clause in value.split(";"):
            if match := _STATED_YIELD.fullmatch(clause.strip()):
                stated.setdefault((name, match[1].upper()), []).append(match[2])
    return stated


def _market_point_issues(row: list[str], as_of: str, observed: str | None) -> list[str]:
    name, _, _, _, quote_date, _, unit, _ = row
    issues = []
    if unit != "%":
        issues.append(f"{name}: use % for numeric Yield")
    if not _iso_date(quote_date) or quote_date > as_of:
        issues.append(f"{name}: cite an actual Quote date on or before {as_of} or leave a gap")
    elif observed != quote_date:
        issues.append(f"{name}: Quote date needs one matching dated T3E.1 observation")
    return issues


def market_yield_issues(text: str, as_of: str) -> tuple[str, ...]:
    """Check the usable points without rewriting the underlying market register."""
    where = f"CP-3D `### {MARKET_YIELD_HEADING}`"
    columns = (*YIELD_COLUMNS, *CHART_LAST_COLUMNS)
    checked = _typed_findings_table(text, MARKET_YIELD_HEADING, columns, where)
    if isinstance(checked, str):
        return (checked,)
    findings, rows = checked
    observed = _market_observation_dates(findings)
    stated = _market_observation_yields(findings)
    issues: list[str] = []
    conventions: set[str] = set()
    for row in rows:
        name, _, value, _, _, _, _, basis = row
        if not PLAIN_NUMBER.fullmatch(value):
            continue
        issues += _market_point_issues(row, as_of, observed.get(_plain(name)))
        if (match := _YIELD_BASIS.match(basis)) is None:
            issues.append(f"{name}: name the yield basis at the start of Basis and limitation")
        else:
            conventions.add(match[1])
            if stated.get((_plain(name), match[1])) != [value]:
                issues.append(f"{name}: copy one exact labelled yield from T3E.2")
    if len(conventions) > 1:
        issues.append("use one yield basis across numeric points")
    return tuple(f"{where}: {issue}." for issue in issues)


def split_cell_issues(module: str, text: str, *, as_of: str | None = None) -> tuple[str, ...]:
    if module == "CP-3":
        return _security_split_issues("\n".join(_coverage_findings(text)), as_of)
    schemas = {
        "CP-3C": (REFINANCING_PATH_HEADING, REFINANCING_PATH_COLUMNS),
        "CP-4": (LEGAL_BASKETS_HEADING, LEGAL_BASKETS_COLUMNS),
    }
    if module not in schemas:
        return ()
    name, columns = schemas[module]
    heading = f"### {name}"
    where = f"{module} `{heading}`"
    checked = _typed_findings_table(text, name, columns, where)
    if isinstance(checked, str):
        return (checked,)
    findings, rows = checked
    issues = (
        _refinancing_path_row_issues(rows)
        if module == "CP-3C"
        else _legal_basket_issues(text, findings, rows)
    )
    return tuple(f"{where}: {issue}." for issue in issues)


def _security_split_issues(findings: str, as_of: str | None) -> tuple[str, ...]:
    tables = cpos_security_tables
    instruments = tables.table_rows(findings, tables.INSTRUMENTS)
    peers = tables.table_rows(findings, tables.COMPARABLES)
    instruments_issues = (
        [instruments]
        if isinstance(instruments, str)
        else tables.instrument_issues(findings, instruments, as_of)
    )
    peer_issues = (
        [peers]
        if isinstance(peers, str)
        else tables.comparable_issues(peers, [] if isinstance(instruments, str) else instruments)
    )
    return tuple(
        f"CP-3 `### {name}`: {issue}."
        for name, issues in (
            (tables.INSTRUMENTS, instruments_issues),
            (tables.COMPARABLES, peer_issues),
        )
        for issue in issues
    )


def _security_coverage_issues(findings: str, rows: list[list[str]]) -> list[str]:
    instruments = cpos_security_tables.table_rows(findings, cpos_security_tables.INSTRUMENTS)
    if isinstance(instruments, str):
        return ["write the typed Instrument data before copying its Coverage fields"]
    wanted = cpos_security_tables.coverage_values(instruments)
    _, issues = _coverage_rows(rows, {key: value[2] for key, value in wanted.items()}, None)
    issues.extend(
        f"`{field}` must copy Instrument data's Period, Value, Unit and Basis"
        for field, period, value, unit, basis in rows
        if field in wanted and (period, _plain(value), unit, _plain(basis)) != wanted[field]
    )
    return issues


def coverage_issues(
    module: str,
    text: str,
    *,
    money: str | None,
    cash_bridge: bool = False,
    capital_structure: bool = False,
) -> tuple[str, ...]:
    if _coverage_fields(module) is None:
        return ()
    heading = f"### {COVERAGE_HEADING}"
    where = f"{module} `{heading}`"
    checked = _typed_findings_table(text, COVERAGE_HEADING, COVERAGE_COLUMNS, where)
    if isinstance(checked, str):
        return (checked,)
    findings, rows = checked
    selection = (
        _coverage_periods(findings, text if capital_structure else None) if module == "CP-1" else {}
    )
    periods = {} if isinstance(selection, str) else selection
    capital_issues: list[str] = []
    if module == "CP-1" and capital_structure:
        rows, capital_issues = _split_capital_structure(findings, rows, money, periods)
        if isinstance(selection, str):
            capital_issues.insert(0, selection)
    issues = _coverage_details(module, text, (findings, rows, periods), money, cash_bridge)
    issues += capital_issues
    return tuple(f"{where}: {issue}." for issue in issues)


def _coverage_details(
    module: str,
    text: str,
    checked: tuple[str, list[list[str]], dict[str, str]],
    money: str | None,
    cash_bridge: bool = False,
) -> list[str]:
    findings, rows, periods = checked
    fields = _coverage_fields(module, cash_bridge=cash_bridge) or {}
    if module == "CP-2H":
        return _ratings_coverage_issues(findings, rows, fields, money)
    if module == "CP-3":
        return _security_coverage_issues(findings, rows)
    if module == "CP-4":
        return _legal_coverage_issues(text, findings, rows, fields, money)
    if module == "CP-4C":
        return _recovery_coverage_issues(findings, rows, fields, money)
    cases = _downside_cases(findings) if module == "CP-2A" else ()
    if module == "CP-2A":
        fields = _downside_coverage_fields(fields, tuple(label for label, _ in cases))
    by_period, issues = _coverage_rows(rows, fields, money)
    if module == "CP-1":
        issues += _coverage_period_issues(periods, by_period)
        issues += _fiscal_year_end_issues(periods, by_period)
        issues += _coverage_tie_issues(text, rows)
    if module == "CP-2G":
        period_issues = _forecast_coverage_period_issues(text, by_period)
        issues += period_issues or _forecast_coverage_ratio_issues(text, rows)
    if module == "CP-2":
        issues += _scorecard_coverage_issues(text, by_period)
    if module == "CP-2A":
        issues += _downside_case_issues(findings, cases, rows)
    return issues


def _is_capital_field(field: str) -> bool:
    return field in CAPITAL_FIXED_FIELDS or SHARE_FIELD.fullmatch(field) is not None


def _debt_stack_facilities(findings: str) -> list[str]:
    """The distinct Facility names of the debt stack table as written; none when it has no
    readable table or no rows."""
    table = heading_table(findings, DEBT_STACK_HEADING, raw_cells=True)
    if isinstance(table, str) or not table[0] or table[0][0] != "Facility":
        return []
    return list(dict.fromkeys(row[0] for row in table[1] if row and row[0]))


def _split_capital_structure(
    findings: str, rows: list[list[str]], money: str | None, periods: dict[str, str]
) -> tuple[list[list[str]], list[str]]:
    """Take the capital-structure rows out of the Coverage rows and check them as one set under
    the Period table's latest End date. Nothing is computed: each row is validated as written."""
    facilities = _debt_stack_facilities(findings)
    fields = {**CAPITAL_FIXED_FIELDS, **{f"share of EV ({name})": "%" for name in facilities}}
    taken = [row for row in rows if _is_capital_field(row[0])]
    rest = [row for row in rows if not _is_capital_field(row[0])]
    issues: list[str] = []
    carrying = sorted({row[1] for row in taken})
    if len(carrying) > 1:
        issues.append(
            f"write the capital-structure rows once, under one Period, not {', '.join(carrying)}"
        )
    elif periods and carrying and periods.get(carrying[0]) != max(periods.values()):
        issues.append(
            f"write the capital-structure rows under the Period with the Period table's latest "
            f"End date `{max(periods.values())}`, not `{carrying[0]}`"
        )
    seen: dict[str, str] = {}
    for at, row in enumerate(taken, 1):
        field, _, value, _, _ = row
        if field in seen:
            issues.append(f"capital-structure row {at}: `{field}` repeats")
        if problem := _coverage_row_issue(row, fields, money):
            issues.append(f"capital-structure row {at} (`{field}`): {problem}")
        seen.setdefault(field, value)
    if missing := fields.keys() - seen.keys():
        issues.append(f"the capital-structure rows need {', '.join(sorted(missing))}")
    issues += _capital_basis_issues(seen)
    issues += _worked_share_issues(findings, taken, seen.get("enterprise value", NOT_SUPPLIED))
    return rest, issues


WORKED_OUT = "Worked out from"


def _debt_stack_amounts(findings: str) -> dict[str, str]:
    """Each Facility's Amount cell as written (its first row when a name repeats)."""
    table = heading_table(findings, DEBT_STACK_HEADING, raw_cells=True)
    if isinstance(table, str) or "Amount" not in table[0] or table[0][0] != "Facility":
        return {}
    at = table[0].index("Amount")
    amounts: dict[str, str] = {}
    for row in table[1]:
        if len(row) > at:
            amounts.setdefault(row[0], row[at])
    return amounts


def _names_figure(basis: str, cell: str) -> bool:
    """The cell as written, standing alone: not inside a longer number (a sentence-ending full
    stop or comma does not join it to the next word)."""
    return re.search(rf"(?<!\d)(?<!\d[.,]){re.escape(cell)}(?![.,]?\d)", basis) is not None


def _worked_share_issues(findings: str, rows: list[list[str]], ev: str) -> list[str]:
    """A share whose Basis starts `Worked out from` names the stated enterprise value and the
    facility's stated amount as written (substring match; nothing is recomputed)."""
    amounts = _debt_stack_amounts(findings)
    issues = []
    for field, _, _, _, basis in rows:
        match = SHARE_FIELD.fullmatch(field)
        if match is None or not basis.startswith(WORKED_OUT):
            continue
        amount = amounts.get(match[1], "")
        if ev.startswith(NOT_SUPPLIED):
            issues.append(f"`{field}` Basis `{WORKED_OUT}` needs a stated `enterprise value`")
        elif amount.startswith(NOT_SUPPLIED):
            issues.append(
                f"`{field}` Basis `{WORKED_OUT}` needs the facility's stated amount, not `{amount}`"
            )
        elif not (_names_figure(basis, ev) and amount and _names_figure(basis, amount)):
            issues.append(
                f"`{field}` Basis `{WORKED_OUT}` must name the stated enterprise value `{ev}` "
                f"and the facility's stated amount `{amount}` as written"
            )
    return issues


def _capital_basis_issues(seen: dict[str, str]) -> list[str]:
    issues = []
    for stem in ("enterprise value", "equity value"):
        basis = seen.get(f"{stem} basis")
        if basis is None:
            continue
        gap = basis.startswith(NOT_SUPPLIED)
        if not gap and basis not in CAPITAL_BASES:
            issues.append(f"`{stem} basis` is `book value` or `market value`, not `{basis}`")
        stated = seen.get(stem, NOT_SUPPLIED)
        if gap and not stated.startswith(NOT_SUPPLIED):
            issues.append(f"state the basis of a stated `{stem}`")
        if not gap and stated.startswith(NOT_SUPPLIED):
            issues.append(f"`{stem} basis` is `Not supplied: <reason>` when `{stem}` is")
    return issues


def _coverage_rows(
    rows: list[list[str]], fields: dict[str, str], money: str | None
) -> tuple[dict[str, dict[str, str]], list[str]]:
    by_period: dict[str, dict[str, str]] = {}
    issues = []
    for at, row in enumerate(rows, 1):
        field, period, value, _, _ = row
        seen = by_period.setdefault(period, {})
        if field in seen:
            issues.append(f"row {at}: `{field}` repeats for `{period}`")
        if problem := _coverage_row_issue(row, fields, money):
            issues.append(f"row {at} (`{field}`, `{period}`): {problem}")
        seen[field] = value
    for period, seen in by_period.items():
        if missing := fields.keys() - seen.keys():
            issues.append(f"`{period}` needs {', '.join(sorted(missing))}")
    return by_period, issues


def _table_error_issues(
    sections: list[dict[str, Any]], fault_lines: set[int]
) -> tuple[list[str], set[str]]:
    extra: list[str] = []
    error_sections: set[str] = set()
    for sec in sections:
        for block in sec["blocks"]:
            if block["type"] != "tableError":
                continue
            error_sections.add(sec["heading"])
            start = block["line"]
            end = start + block["raw"].count("\n")
            if any(start <= line <= end for line in fault_lines):
                continue
            msg = str(block["message"])
            if msg not in extra:
                extra.append(msg)
    return extra, error_sections


def parser_parity_issues(text: str, faults: Sequence[str], existing: Sequence[str]) -> list[str]:
    """Run the issuer library's parser and reader checks so delivery faults surface in the loop."""
    try:
        sections = parse_source(text.removeprefix("\ufeff"))
    except ValueError as error:
        return [f"The library parser refused this handoff: {error}"]
    fault_lines = {
        int(m[1]) for fault in faults if (m := re.search(r"(?:at |: )line (\d+)", fault))
    }
    extra, error_sections = _table_error_issues(sections, fault_lines)
    covered = (*existing, *extra)
    for problem in reader_problems(sections):
        heading = (
            "Reader summary"
            if problem == "Reader summary is not in its two tables"
            else problem.removesuffix(" is not in its fixed table")
        )
        if heading not in error_sections and not any(
            f"`### {heading}`" in item for item in covered
        ):
            extra.append(problem)
    return extra
