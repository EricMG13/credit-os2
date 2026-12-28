"""What changed since the last run: which earlier run CP-8 compares with, and the comparison pack.

Owner, 2026-11-11: CP-8 answers "what has changed since the last time I looked at this", in the
run itself. Everything here is Python and reads files only; nothing calls a provider.

Prior runs are admitted by the issuer library before comparison. Preset and purpose pathways
share history within issuer identity and case kind up to the current as-of date. Custom history
matches completed modules and effective phases. Explicit narrower presets and test adaptations
are excluded. An older preset without recorded selection must have delivered its own pathway lead.
The newest 25 viable priors are retained in chronological order by as-of date, first model call
and folder name. The latest supplies the immediate delta. A named folder restricts discovery.
Unreadable priors are skipped with a reason.

The pack is assembled before CP-8 runs and published unchanged. A frozen historical comparison
emits `cpos-changes/4`. Its `run_history` contains the selected priors and then the current run.
Each summary states the pathway, completed modules, scope, lead conclusion and available CP-2
confidence and ruled factor mean. `measure_series` and `limitations_history` follow that order.
Observations retain their decimal scale, period, unit, definition and handoff digest. A missing
observation has a null value and its reason. `overflow_count` counts older viable runs outside
the window. An older plan reproduces its /3 pack. Both schemas carry the immediate comparison
fields below. The library also reads /2, which lacks selection.

- `prior`: `{run, as_of, pathway, format: "current"|"earlier", methods_changed: [text], selection}`;
  `current`: `{as_of, pathway, format, selection}`. `selection` is `"preset"` when the run's modules
  were the pathway's own, `"explicit"` for a `--modules` subset and null when the run's manifest
  records neither. When a module is `New` or `Not run this time` and both are `"preset"`, the
  pathway's module set changed between the runs (CP-8's cause is `Method change`).
- `measures`: a list of `{key, label, unit, comparable, reason, prior, current, difference,
  same_period}`; `prior` and `current` are `{label, unit, value, period, definition,
  definition_resolved, definition_written}` or null when the run does
  not state the measure. `difference` is current minus prior, computed here with Decimal whenever
  both values are stated and the units are equal. `comparable` is "no" when the units differ, a
  value or a run is missing, or one run states a reported EBITDA metric and the other its adjusted
  twin (`Total debt / EBITDA` against `Total debt / adjusted EBITDA`: no difference), "yes" when
  the label and the definition texts (the table's "Basis and limitation") are equal once digits,
  page and locator words and punctuation are removed, and otherwise "judge": the difference is
  given, both definition texts are in the pack, and CP-8 states for that row `Same definition` or
  `Not comparable` (the checker enforces it). `reason` says why there is no difference or why a
  judgement is needed. `same_period` is true when both runs state the measure for the same fiscal
  year or period (`FY2024 / 2024-09-30` and `FY2024` are the same): two values for one period
  mean a definition or a correction, never the issuer changing. `definition` is the table's basis
  text, but where it says `identical definition` or `same measure` it is the basis of the table's
  row for the period before (`definition_resolved` true, the text as written in
  `definition_written`); a pointer by calculation ID is not followed (`definition_resolved` false).
  A year after an instrument word (`notes 2027`, `due 2030`) is part of the definition; page and
  locator numbers are not.
- `net_debt_change`: `{unit, prior_net_debt, change_in_gross_debt, change_in_cash,
  current_net_debt, convention, same_period, prior_period, current_period, prior_gross_debt,
  prior_cash, current_gross_debt, current_cash}`, only when both runs state gross debt, net debt
  and cash in one unit (gross and net debt are read only from the Gross debt and Net debt columns
  of CP-1's `### Net debt data` table; a run without that table does not state them, and `omitted`
  says which run), each under the same definition ("yes"), and each run's net debt is its gross
  debt less its cash. `same_period` is true when all three measures are (the rows of both runs are
  one period): a difference is then the analysis's, never the issuer's. The added keys are the
  stated balances and periods of the two rows, read and not computed; the schema is not bumped (a
  reader of `/3` ignores keys it does not know). A two-point identity of stated balances; it does
  not say what drove the change. An increase in cash reduces net debt.
- `maturity_profile`: `{unit, rows: [{period, prior, current, difference}]}` from the CP-1
  "Chart data: debt maturities" tables (the table directly under that heading), only when both
  runs have one in one unit.
- `omitted`: `{net_debt_change|maturity_profile: reason}` for each of the two left out.
- `modules`: `{module, title, ran_prior, ran_current, prior_bottom_line, current_bottom_line}` for
  every module in either run (CP-8 excluded): the first paragraph of `### Bottom line`, Basis line
  dropped; for an earlier-format handoff the "Bottom line" cell of its Reader summary; else null.
- `limitations`: `{earlier: [{ref, module, text}], current: [{ref, module, text}]}`: each item of
  either run's `### Limitations` (an earlier-format handoff: its Reader summary's "Main
  limitation"; a "No limitation changes ..." item is not a limitation) with a ref, `E1`, `E2` ...
  for the earlier run and `C1`, `C2` ... for the current one, in the order the handoffs are given
  (a run's modules in the order they ran), then the order in the handoff. CP-8 pairs them by
  meaning; Python does not.
- `credit_direction`: when the plan requests it and the current run has CP-2, the two written
  Credit Direction views, their CP-2 digests and any gaps. CP-8 judges comparability when both
  views are available.
"""

from __future__ import annotations

import hashlib
import heapq
import json
import logging
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import MAX_PREC, Decimal, localcontext
from pathlib import Path
from typing import Any, Literal, get_args

from pydantic import Field

from deploy_vii.contracts import Contract, Identifier, PathwayId
from deploy_workflow import confidence as confidence_method
from deploy_workflow.cp2_scorecard import ScorecardError, parse_scorecard
from deploy_workflow.credit_os.source import describe as describe_error
from deploy_workflow.credit_os_catalogue import (
    CHART_PREFIX,
    MixedPeriodForms,
    chart_row,
    is_reported,
    mixes_dated_and_fiscal,
    period_order,
)
from deploy_workflow.credit_os_catalogue import (
    definition_key as _definition_key,
)
from deploy_workflow.credit_os_chips import MODULE_NAMES
from deploy_workflow.library_index import (
    NO_ELIGIBLE_PRIOR,
    MethodHeadings,
    MethodText,
    Refused,
    admit_run,
    current_method,
    module_titles,
    read_pinned,
    reader_summary,
    sha256,
    workflow_run,
)
from deploy_workflow.owners.cpos_cp1_check import ADJUSTED_TWIN
from deploy_workflow.prose_checks import (
    bottom_line_text,
    is_earlier_format,
    limitation_texts,
    normalise_limitation,
)
from deploy_workflow.reader_summary import cells, crlf_lines
from deploy_workflow.recommendation import credit_score, mean_hundredths

log = logging.getLogger(__name__)

PRIOR_PREFIX = "prior/"
PACK_NAME = "changes.json"
PACK_SCHEMA = "cpos-changes/3"
HISTORY_SCHEMA = "cpos-changes/4"
MAX_HISTORY_RUNS = 25
PACK_SCHEMAS = ("cpos-changes/2", PACK_SCHEMA, HISTORY_SCHEMA)  # the shapes the library reads
FIRST_RUN = NO_ELIGIBLE_PRIOR
DELIVERED_WHOLE = " The changes since the last run are CP-8's handoff, delivered whole."
NO_LIMITATION = re.compile(r"no limitation changes\b", re.IGNORECASE)
NOT_SUPPLIED = "Not supplied"
NET_DEBT_TABLE = "Net debt data"  # CP-1's period-row table of gross debt, cash and net debt
# (key, CP-1 period-row table, value column): the five measures the library already quotes, then
# gross and net debt from the net debt table (owner, 2026-11-12, "Yes, add it"). The tables are
# `### Chart data: <name>`, except the net debt table, which the library does not draw.
CHART_MEASURES = (
    ("leverage", "leverage", "Total debt / EBITDA"),
    ("net_leverage", "leverage", "Net debt / EBITDA"),
    ("coverage", "interest cover", "EBITDA / cash interest"),
    ("cash", "liquidity", "Cash"),
    ("undrawn", "liquidity", "Undrawn committed facilities"),
    ("gross_debt", NET_DEBT_TABLE, "Gross debt"),
    ("net_debt", NET_DEBT_TABLE, "Net debt"),
)
# (key, row labels): read from the one CP-1 table row of that label, only when it states its unit.
ROW_MEASURES = (("free_cash_flow", ("free cash flow", "fcf")),)
# The net debt table's own Cash column: the cash of the net debt change, read from the same row as
# gross and net debt. It is not a measure of the pack (the liquidity table's `cash` is).
NET_DEBT_CASH = ("net_debt_cash", NET_DEBT_TABLE, "Cash")
MATURITIES = "debt maturities"
NET_DEBT_CONVENTION = (
    "net debt = gross debt - cash: an increase in cash reduces net debt, a decrease raises it; "
    "a two-point identity of the stated balances, not an analysis of what drove the change"
)
# The module a pathway's run is built around; an older run that did not record whether its
# modules were the preset's or a subset is a comparison base only if it delivered this one.
LEAD_MODULE = {
    "earnings_update": "CP-1B",
    "short_snapshot": "CP-L10",
    "credit_screening": "CP-L10",
}
DEFAULT_LEAD = "CP-2"
# A custom run's lead (PR 7a, ruling C16): CP-2 if it delivered, else the planned modules in reverse
# order, except these (the sources, the research questions, the evidence check, the comparison and
# the forecast owner lead nothing). The same rule is in reportView.ts.
NOT_A_CUSTOM_LEAD = frozenset({"CP-0", "CP-DR", "CP-5", "CP-8", "CP-MODEL"})
# What a custom run's CP-8 compares: the completed modules, less the comparison and the forecast.
COMPARED_AWAY = frozenset({"CP-8", "CP-MODEL"})


def custom_lead_order(planned: Sequence[str]) -> tuple[str, ...]:
    """The modules that may lead a custom run, first choice first."""
    rest = (m for m in reversed(planned) if m != "CP-2" and m not in NOT_A_CUSTOM_LEAD)
    return ("CP-2", *rest)


def lead_module(pathway: str, planned: Sequence[str], delivered: Collection[str]) -> str | None:
    """The module the Changes page leads with for a run: the pathway's fixed lead, or for a custom
    run the first of `custom_lead_order` it delivered (None when it delivered none of them)."""
    if pathway != "custom":
        return LEAD_MODULE.get(pathway, DEFAULT_LEAD)
    return next((m for m in custom_lead_order(planned) if m in delivered), None)


class PriorRun(Contract):
    """The earlier run CP-8 compares with, as the manifest records it."""

    folder: str
    run_id: Identifier
    as_of: str
    pathway: str
    earlier_format: bool
    methods_changed: tuple[str, ...]
    started_at: str | None
    modules: tuple[str, ...]
    issuer_id: str | None = Field(default=None, exclude_if=lambda v: v is None)
    case_kind: str | None = Field(default=None, exclude_if=lambda v: v is None)
    phase_selection: dict[str, tuple[str, ...]] = Field(
        default_factory=dict, exclude_if=lambda v: not v
    )
    workflow_sha256: str | None = Field(default=None, exclude_if=lambda v: v is None)
    manifest_sha256: str | None = Field(default=None, exclude_if=lambda v: v is None)
    handoff_sha256: dict[str, str] = Field(default_factory=dict, exclude_if=lambda v: not v)
    # How the run's modules were chosen, as its manifest records it (None: not recorded).
    selection: Literal["preset", "explicit"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )


def workspace_of(directory: Path) -> Path | None:
    """The workspace a run folder belongs to: the folder holding `runs/`, by the rule the launcher
    uses to refresh the library; None when the run folder is not directly inside a `runs` folder."""
    return directory.parent.parent if directory.parent.name == "runs" else None


def _fold(name: str) -> str:
    return " ".join(name.casefold().split())


def _launched_narrowed(workflow: Mapping[str, Any]) -> str | None:
    """Why a run's launch was not the pathway's plain preset (a test adaptation, an explicit
    module subset), or None."""
    adaptations = workflow.get("test_adaptations")
    if adaptations:
        return f"it was launched with a test adaptation ({', '.join(map(str, adaptations))})"
    if workflow.get("selection") == "explicit":
        return "it was launched with an explicit module subset"
    return None


def _names(modules: Collection[str]) -> str:
    return ", ".join(MODULE_NAMES.get(m, m) for m in sorted(modules))


def _custom_not_a_base(
    workflow: Mapping[str, Any], delivered: Sequence[str], planned: Sequence[str] | None
) -> str | None:
    """Why an earlier custom run is not the base of this custom run: a test adaptation, a module
    selection the launcher does not write, or completed modules that are not the planned ones.
    An explicit module subset is what a custom run is, so it does not disqualify."""
    if planned is None:
        raise ValueError("a custom run is compared by its planned modules; none were given")
    selection = workflow.get("selection")
    ran, plans = set(delivered) - COMPARED_AWAY, set(planned) - COMPARED_AWAY
    if adaptations := workflow.get("test_adaptations"):
        return f"it was launched with a test adaptation ({', '.join(map(str, adaptations))})"
    if selection not in ("preset", "explicit"):
        return (
            "it records no module selection"
            if selection is None
            else f"its module selection {selection!r} is not understood"
        )
    if missed := plans - ran:
        return f"it did not complete {_names(missed)}, which this run plans"
    if extra := ran - plans:
        return f"it also completed {_names(extra)}, which this run does not plan"
    return None


def _unrecorded_selection(selection: object, delivered: Sequence[str], pathway: str) -> str | None:
    """Why a run whose manifest records no module selection, or one this code does not know, is
    not a base (the `preset` selection is one: it needs nothing more)."""
    if selection == "preset":
        return None
    if selection is not None:
        return f"its module selection {selection!r} is not understood"
    lead = LEAD_MODULE.get(pathway, DEFAULT_LEAD)
    return None if lead in delivered else f"it records no module selection and did not run {lead}"


def _not_a_base(
    workflow: Mapping[str, Any],
    run: Mapping[str, Any],
    delivered: Sequence[str],
    me: Mapping[str, str],
    *,
    planned: Sequence[str] | None = None,
) -> str | None:
    """Why a run of the same issuer and pathway is not a comparison base, or None when it is.
    ``planned`` is this run's planned modules, which a custom run's comparison needs."""
    if _fold(str(run.get("issuer_name", ""))) != _fold(me["issuer_name"]):
        return f"its issuer name is {run.get('issuer_name')!r}, not {me['issuer_name']!r}"
    if run.get("case_kind") != me["case_kind"]:
        return f"its case kind is {run.get('case_kind')!r}, not {me['case_kind']!r}"
    if me["pathway"] == "custom":
        return _custom_not_a_base(workflow, delivered, planned)
    if (narrowed := _launched_narrowed(workflow)) is not None:
        return narrowed
    return _unrecorded_selection(
        workflow.get("selection"), delivered, run.get("pathway", me["pathway"])
    )


PriorHandoffs = tuple[PriorRun, dict[str, bytes]]


@dataclass(frozen=True)
class _HistoryQuery:
    issuer_id: str
    issuer_name: str
    case_kind: str
    pathway: str
    as_of: date
    planned: Sequence[str] | None
    phases: Mapping[str, tuple[str, ...]]

    def includes(self, run: Mapping[str, Any]) -> bool:
        if str(run.get("issuer_id", "")).casefold() != self.issuer_id.casefold():
            return False
        if run.get("pathway") not in get_args(PathwayId):
            raise Refused("its pathway is not recognized")
        if (run.get("pathway") == "custom") != (self.pathway == "custom"):
            return False
        day = run.get("as_of")
        if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
            raise Refused("its as-of date is not an ISO calendar date")
        return date.fromisoformat(day) <= self.as_of


def _candidate(
    path: Path, query: _HistoryQuery, method: tuple[MethodText, MethodHeadings]
) -> PriorHandoffs | None:
    workflow_raw, workflow, run = workflow_run(path)
    if not query.includes(run):
        return None
    deliveries: dict[str, dict[str, Any]] = {}
    record = admit_run(path, path.parent.parent / "library", method, deliveries)
    delivered = deliveries[path.name]
    if sha256(workflow_raw) != delivered["workflow_sha256"]:
        raise Refused("workflow.json changed during comparison discovery")
    why = _not_a_base(
        workflow,
        run,
        tuple(delivered["handoffs"]),
        {"issuer_name": query.issuer_name, "case_kind": query.case_kind, "pathway": query.pathway},
        planned=query.planned,
    )
    if why is not None:
        raise Refused(why)
    if query.pathway == "custom":
        phases = {parent: list(values) for parent, values in query.phases.items()}
        if delivered["manifest"]["run"].get("phase_selection", {}) != phases:
            raise Refused("its analysis scope differs")
    handoffs: dict[str, bytes] = {}
    earlier = False
    pins = delivered["handoffs"]
    for module in dict.fromkeys((*record["requested_modules"], *pins)):
        if module == "CP-8" or module not in pins:
            continue
        pin = pins[module]
        raw = read_pinned(path, pin["path"], pin["sha256"])
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as error:
            raise Refused(f"its delivered {module} handoff is not valid UTF-8") from error
        handoffs[module] = raw
        earlier |= is_earlier_format(text)
    prior = PriorRun(
        folder=path.name,
        issuer_id=record["issuer_id"],
        case_kind=record["case_kind"],
        phase_selection={
            k: tuple(v) for k, v in delivered["manifest"]["run"].get("phase_selection", {}).items()
        },
        run_id=record["run_id"],
        as_of=record["as_of"],
        pathway=record["pathway"],
        earlier_format=earlier,
        methods_changed=tuple(record["method_changes"]),
        started_at=record["execution"]["started_at"],
        modules=tuple(handoffs),
        selection=workflow.get("selection"),
        manifest_sha256=delivered["manifest_sha256"],
        workflow_sha256=delivered["workflow_sha256"],
        handoff_sha256={m: delivered["handoffs"][m]["sha256"] for m in handoffs},
    )
    return prior, handoffs


def find_viable_priors(  # noqa: PLR0913 - the identity of the run and the library's method record
    workspace: Path,
    *,
    folder: str,
    issuer_id: str,
    issuer_name: str,
    case_kind: str,
    pathway: str,
    as_of: str,
    method: tuple[MethodText, MethodHeadings] | None = None,
    only: str | None = None,
    skipped: list[str] | None = None,
    planned: Sequence[str] | None = None,
    phase_selection: Mapping[str, tuple[str, ...]] | None = None,
) -> tuple[list[PriorHandoffs], int]:
    """The newest 25 viable priors in chronological order, plus the number left out."""
    if pathway == "custom" and planned is None:
        raise ValueError("a custom run is compared by its planned modules; none were given")
    method = method or current_method()
    query = _HistoryQuery(
        issuer_id,
        issuer_name,
        case_kind,
        pathway,
        date.fromisoformat(as_of),
        planned,
        phase_selection or {},
    )
    runs = workspace / "runs"
    if not runs.is_dir():
        return [], 0
    found: list[tuple[tuple[str, str, str], PriorHandoffs]] = []
    total = 0
    for path in sorted(runs.iterdir()):
        if (
            path.name == folder
            or path.name.startswith(".")
            or path.is_symlink()
            or not path.is_dir()
        ):
            continue
        if only is not None and path.name != only:
            continue
        try:
            candidate = _candidate(path, query, method)
        except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
            log.warning("earlier run %s is not compared: %s", path.name, error)
            if skipped is not None:
                # The note is published: an OSError's own text holds the server's path.
                why = describe_error(error) if isinstance(error, OSError) else error
                skipped.append(f"{path.name}: {why}")
            continue
        if candidate is not None:
            prior = candidate[0]
            total += 1
            item = ((prior.as_of, prior.started_at or "", prior.folder), candidate)
            if len(found) < MAX_HISTORY_RUNS:
                heapq.heappush(found, item)
            else:
                heapq.heappushpop(found, item)
    return [candidate for _, candidate in sorted(found)], total - len(found)


def find_prior(workspace: Path, **criteria: Any) -> PriorHandoffs | None:
    """The immediate base of a historical comparison, for preview and single-base callers."""
    found, _ = find_viable_priors(workspace, **criteria)
    return found[-1] if found else None


def prior_sources(prior: PriorRun) -> dict[str, str]:
    """Source name -> path (inside the run folder) of each pinned copy of a prior handoff."""
    return {f"{PRIOR_PREFIX}{module}.md": f"{PRIOR_PREFIX}{module}.md" for module in prior.modules}


def describe_run(prior: PriorRun) -> str:
    """The earlier run in words: pathway, as-of date, folder and any caveat on the comparison."""
    flags = ", ".join(
        [
            *(["earlier format"] if prior.earlier_format else []),
            *(["earlier methods"] if prior.methods_changed else []),
        ]
    )
    caveat = f"; {flags}" if flags else ""
    return f"the {prior.pathway} run as of {prior.as_of} ({prior.folder}{caveat})"


def describe(prior: PriorRun | None) -> str:
    """The one line the run records and the approval summary shows about the comparison."""
    if prior is None:
        return f"changes: {FIRST_RUN}"
    return f"changes: CP-8 compares with {describe_run(prior)}"


# --- measures -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Observation:
    label: str
    unit: str | None
    value: str | None
    period: str | None
    definition: str | None
    written: str | None = None  # the text as the table wrote it, when `definition` is resolved

    cell: str | None = None  # the source cell, including any stated reason for a gap

    def record(self) -> dict[str, str | bool | None]:
        return {
            "label": self.label,
            "unit": self.unit,
            "value": self.value,
            "period": self.period,
            "definition": self.definition,
            "definition_resolved": self.written is not None,
            "definition_written": self.written,
        }


_PLAIN = re.compile(r"-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")
_BRACKETED = re.compile(r"\((\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(?:\s?[x%])?\)")
_MARK = re.compile(r"\s?[x%]$")  # a unit mark written beside the figure: the unit column says it


def number(cell: str) -> str | None:
    """A cell that is exactly one number, as written (a bracketed one negated, a Unicode minus
    read as a minus, a trailing `x` or `%` dropped); else None. A stated gap ("Not supplied: ...")
    and any other text are None: missing is never zero."""
    text = cell.replace("*", "").replace("\u2212", "-").strip()
    if not _PLAIN.fullmatch(text):
        text = _MARK.sub("", text)
    if _PLAIN.fullmatch(text):
        return text
    bracketed = _BRACKETED.fullmatch(text)
    return f"-{bracketed[1]}{bracketed[2] or ''}" if bracketed else None


def decimal(value: str) -> Decimal:
    return Decimal(value.replace(",", ""))


def _tables(text: str) -> list[list[list[str]]]:
    """Every Markdown table of the text, outside code fences, as rows of cells (header first, the
    separator row dropped)."""
    tables: list[list[list[str]]] = []
    run: list[list[str]] = []
    fenced = False
    for line in crlf_lines(text):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        if not fenced and line.lstrip().startswith("|") and line.rstrip().endswith("|"):
            row = cells(line)
            if not set("".join(row)) <= set("-: "):
                run.append(row)
        elif run:
            tables.append(run)
            run = []
    if run:
        tables.append(run)
    return tables


def _plain(label: str) -> str:
    """A row label compared: no emphasis, no trailing unit in brackets, lower case."""
    return " ".join(
        re.sub(r"\s*\([^)]*\)\s*$", "", label.replace("*", "").replace("`", "")).lower().split()
    )


# A measure either is read (Observation), is not stated (None), or is present but unusable (the
# reason, as a clause that follows "the earlier run" or "the current run").
Reading = Observation | str | None


POINTER = re.compile(r"\b(?:identical|same)\s+(?:definition|measure|basis)\b", re.IGNORECASE)


def _heading(chart: str) -> str:
    return chart if chart == NET_DEBT_TABLE else f"Chart data: {chart}"


def _followed(lines: list[str], chart: str, period: str, text: str | None) -> str | None:
    """The definition a basis cell points to, or None. A basis that says `identical definition` or
    `same measure` points to the basis of the table's row for the period before (the last row
    before it in the ordering rule's order, whatever the rows' forms); that is followed, and only
    that. A pointer by calculation ID (`C01-C04`) is not followed: the calculation table
    is another section of the handoff, and the text is then left as written."""
    if text is None or POINTER.search(text) is None:
        return None
    start = lines.index(f"### {_heading(chart)}")
    rows: list[tuple[tuple[int, ...], str]] = []
    header: list[str] = []
    for line in lines[start + 1 :]:
        if not line.startswith("|"):
            if rows or header:
                break
            continue
        row = cells(line)
        if not header:
            header = row
        elif not set("".join(row)) <= set("-: ") and len(row) == len(header):
            held = dict(zip(header, row, strict=True))
            key = period_order(held.get("Period", ""))
            if key is not None and held.get("Basis and limitation"):
                rows.append((key, held["Basis and limitation"]))
    here = period_order(period)
    before = [item for item in rows if here is not None and item[0] < here]
    if not before:
        return None
    earlier = max(before)[1]
    return None if POINTER.search(earlier) else earlier


def _held(row: Mapping[str, str], column: str) -> str | None:
    """The column a chart row holds for a measure: its reported name, else its adjusted twin (an
    issuer that states only an adjusted EBITDA heads the table with it); None when neither."""
    twin = ADJUSTED_TWIN.get(column)
    return column if column in row else twin if twin in row else None


def _chart_observation(lines: list[str], chart: str, column: str) -> Reading:
    try:
        found = chart_row(lines, chart, prefix="" if chart == NET_DEBT_TABLE else CHART_PREFIX)
    except MixedPeriodForms:  # Which is later depends on the year end: never a guess.
        return "mixes dated and fiscal-labelled periods in its table, so the latest is not chosen"
    except ValueError:  # Unplaceable or repeated periods, or no reported one: never a guess.
        return "has periods in its table that cannot be ordered, or no reported period"
    if found is None:
        return None
    row = found[0]
    held = _held(row, column)  # the reported name, else its adjusted twin
    if held is None:
        return None
    written = row.get("Basis and limitation") or None
    resolved = _followed(lines, chart, row.get("Period", ""), written)
    return Observation(
        held,
        row.get("Reporting unit") or None,
        number(row[held]),
        row.get("Period") or None,
        resolved or written,
        written if resolved else None,
        cell=row[held],
    )


def _latest_reported_column(header: Sequence[str]) -> int | str:
    """The index of the header's latest reported period column, or the reason there is none."""
    columns = [
        (key, i) for i, cell in enumerate(header) if i and (key := period_order(cell)) is not None
    ]
    if not columns or len({key for key, _ in columns}) != len(columns):
        return "has periods in its row that cannot be ordered"
    reported = [item for item in columns if is_reported(item[0])]
    if not reported:
        return "has only pro forma or forecast periods in its row"
    if mixes_dated_and_fiscal(header[i] for _, i in columns):
        return "mixes dated and fiscal-labelled periods in its row, so the latest is not chosen"
    return max(reported)[1]


def _row_observation(text: str, labels: Sequence[str]) -> Reading:
    """The latest reported cell of the one table row labelled `labels`: the last period column in
    rule order among the actual, YTD and LTM classes, never a pro forma or forecast column. None
    when no such row exists; a reason when more than one does, when no header cell is a period or
    two have one key, when no period column is a reported one, or when no unit is stated (a
    trailing `(unit)` in the label or a `Reporting unit` column)."""
    matches = [
        (table[0], row)
        for table in _tables(text)
        if len(table) > 1
        for row in table[1:]
        if row and _plain(row[0]) in labels and len(row) == len(table[0])
    ]
    if not matches:
        return None
    if len(matches) != 1:
        return "states it in more than one row"
    header, row = matches[0]
    at = _latest_reported_column(header)
    if isinstance(at, str):
        return at
    held = dict(zip(header, row, strict=True))
    unit = re.search(r"\(([^)]+)\)\s*$", row[0].replace("*", ""))
    stated = (unit[1].strip() if unit else None) or held.get("Reporting unit") or None
    if stated is None:
        return "states it with no unit"
    return Observation(
        _plain(row[0]),
        stated,
        number(row[at]),
        header[at],
        held.get("Basis and limitation") or None,
        cell=row[at],
    )


def _read(text: str) -> tuple[dict[str, Observation], dict[str, str]]:
    """The measures a CP-1 handoff states (the five chart measures, then the row measures), and
    the reason for each it holds but cannot use."""
    lines = crlf_lines(text)
    found: dict[str, Reading] = {
        key: _chart_observation(lines, chart, column) for key, chart, column in CHART_MEASURES
    }
    found.update({key: _row_observation(text, labels) for key, labels in ROW_MEASURES})
    found[NET_DEBT_CASH[0]] = _chart_observation(lines, NET_DEBT_CASH[1], NET_DEBT_CASH[2])
    seen = {key: item for key, item in found.items() if isinstance(item, Observation)}
    return seen, {key: item for key, item in found.items() if isinstance(item, str)}


def observations(text: str) -> dict[str, Observation]:
    """The measures a CP-1 handoff states."""
    return _read(text)[0]


def _clause(who: str, why: str | None) -> str:
    return f"the {who} run {why or 'does not state it'}"


FISCAL_YEAR_PERIOD = re.compile(r"FY(\d{4})(?: / (\d{4}-\d{2}-\d{2}))?")


def same_period(a: str, b: str) -> bool:
    """Whether two periods are one. `FY2024` and `FY2024 / 2024-09-30` are read as a fiscal year
    and its date; any other text (`2024-09-30`, `LTM Jun 2025`, `PF FY2024`) stands for itself in
    the date place. If both sides have one, they are the same only if equal; otherwise only the
    same fiscal year is the same period. This compares identity only; `period_order` is what
    orders periods."""

    def split(period: str) -> tuple[str | None, str | None]:
        found = FISCAL_YEAR_PERIOD.fullmatch(period.strip())
        if found:
            return found[1], found[2]
        return None, period.strip()

    (year_a, date_a), (year_b, date_b) = split(a), split(b)
    if date_a and date_b:
        return date_a == date_b
    return year_a is not None and year_a == year_b


def _other_ebitda(first: str, second: str) -> bool:
    """Whether two labels are a reported metric and its adjusted twin."""
    return ADJUSTED_TWIN.get(first) == second or ADJUSTED_TWIN.get(second) == first


def _compare(
    key: str,
    prior: Observation | None,
    current: Observation | None,
    prior_why: str | None,
    current_why: str | None,
) -> dict[str, Any]:
    stated = current if current is not None else prior
    if stated is None:
        raise ValueError(f"measure {key} is stated in neither run")
    comparable, reason, difference = "no", None, None
    one_period = (
        prior is not None
        and current is not None
        and prior.period is not None
        and current.period is not None
        and same_period(prior.period, current.period)
    )
    if prior is None or current is None:
        reason = _clause(*(("earlier", prior_why) if prior is None else ("current", current_why)))
    elif _other_ebitda(prior.label, current.label):
        reason = (
            f"the earlier run states `{prior.label}` and the current run `{current.label}`: "
            "different EBITDA measures, not one measure changing"
        )
    elif (
        prior.unit is None
        or current.unit is None
        or " ".join(prior.unit.split()) != " ".join(current.unit.split())
    ):
        reason = "the unit differs or is not stated"
    elif prior.value is None or current.value is None:
        reason = "a value is not stated"
    else:
        difference = format(decimal(current.value) - decimal(prior.value), "f")
        same = prior.label.casefold() == current.label.casefold() and _definition_key(
            prior.definition
        ) == _definition_key(current.definition)
        comparable = "yes" if same else "judge"
        reason = None if same else "the label or definition text differs; CP-8 judges"
    return {
        "key": key,
        "label": stated.label,
        "unit": stated.unit,
        "comparable": comparable,
        "reason": reason,
        "prior": None if prior is None else prior.record(),
        "current": None if current is None else current.record(),
        "difference": difference,
        "same_period": one_period,
    }


# What the pack reads each net debt input from, for the reason it leaves the change out.
_READS = {
    "gross_debt": f'the comparison reads the Gross debt column of the CP-1 "{NET_DEBT_TABLE}" '
    "table",
    "net_debt": f'the comparison reads the Net debt column of the CP-1 "{NET_DEBT_TABLE}" table',
    "net_debt_cash": f'the comparison reads the Cash column of the CP-1 "{NET_DEBT_TABLE}" table',
}


def _net_debt_change(by_key: Mapping[str, Mapping[str, Any]]) -> tuple[dict[str, Any] | None, str]:
    """The net debt change, or None and why not. It needs gross debt, net debt and cash stated in
    both runs in one unit under the same definition, and each run's net debt to be its gross debt
    less its cash."""
    pairs = {}
    for key in ("gross_debt", "net_debt", "net_debt_cash"):
        name = "cash" if key == "net_debt_cash" else key.replace("_", " ")
        measure = by_key.get(key)
        if measure is None:
            return None, f"{name} is not read from either run's CP-1 ({_READS[key]})"
        if measure["comparable"] == "no":
            return None, f"{name} cannot be compared ({measure['reason']})"
        if measure["comparable"] != "yes":
            return None, f"{name} is not comparable under one definition ({measure['comparable']})"
        pairs[key] = (decimal(measure["prior"]["value"]), decimal(measure["current"]["value"]))
    (pg, cg), (pn, cn), (pc, cc) = pairs["gross_debt"], pairs["net_debt"], pairs["net_debt_cash"]
    if pn != pg - pc or cn != cg - cc:
        return None, "a run's net debt is not its gross debt less its cash"
    units = {" ".join(by_key[k]["unit"].split()) for k in pairs}
    if len(units) != 1:
        return None, "debt and cash are in different units"
    return {
        "unit": str(by_key["net_debt_cash"]["unit"]),
        "prior_net_debt": format(pn, "f"),
        "change_in_gross_debt": format(cg - pg, "f"),
        "change_in_cash": format(cc - pc, "f"),
        "current_net_debt": format(cn, "f"),
        "convention": NET_DEBT_CONVENTION,
        "same_period": all(by_key[k]["same_period"] for k in pairs),
        "prior_period": str(by_key["net_debt"]["prior"]["period"]),
        "current_period": str(by_key["net_debt"]["current"]["period"]),
        "prior_gross_debt": format(pg, "f"),
        "prior_cash": format(pc, "f"),
        "current_gross_debt": format(cg, "f"),
        "current_cash": format(cc, "f"),
    }, ""


def _maturities(text: str) -> tuple[str | None, dict[str, str | None]] | None:
    """(unit, period -> value) of the table directly under the CP-1 debt maturities chart heading;
    None when the heading or that table is absent, has no unit or mixes units (white space aside),
    has a row of another width than its header, or repeats a period."""
    lines = crlf_lines(text)
    try:
        start = lines.index(f"### Chart data: {MATURITIES}")
    except ValueError:
        return None
    rows: list[list[str]] = []
    for line in lines[start + 1 :]:
        if line.startswith("|") and line.rstrip().endswith("|"):
            rows.append(cells(line))
        elif rows or line.strip():
            break  # the table follows the heading (blank lines aside) and ends at a non-row
    if (
        len(rows) < 3
        or rows[0][:2] != ["Period", "Debt maturing"]
        or "Reporting unit" not in rows[0]
    ):
        return None
    header = rows[0]
    if any(len(row) != len(header) for row in rows[2:]):
        return None  # a row that does not fit the header is not read as a gap
    body = [dict(zip(header, row, strict=True)) for row in rows[2:]]
    units = {" ".join(row["Reporting unit"].split()) for row in body}
    periods = [row["Period"] for row in body]
    if len(units) != 1 or "" in units or len(set(periods)) != len(periods):
        return None
    return units.pop(), {row["Period"]: number(row["Debt maturing"]) for row in body}


def _maturity_profile(prior_text: str, current_text: str) -> tuple[dict[str, Any] | None, str]:
    before, after = _maturities(prior_text), _maturities(current_text)
    if before is None or after is None:
        return None, "a run has no debt maturities table with one unit"
    if before[0] != after[0]:
        return None, "the maturity tables are in different units"
    # Rule order; a bucket the rule cannot place (`Thereafter`) sorts after every class (0-4).
    periods = sorted(set(before[1]) | set(after[1]), key=lambda p: (period_order(p) or (9,), p))
    rows = []
    for period in periods:
        then, now = before[1].get(period), after[1].get(period)
        rows.append(
            {
                "period": period,
                "prior": then,
                "current": now,
                "difference": None
                if then is None or now is None
                else format(decimal(now) - decimal(then), "f"),
            }
        )
    return {"unit": before[0], "rows": rows}, ""


# --- modules and limitations --------------------------------------------------------------------


def _bottom_line(text: str) -> str | None:
    if is_earlier_format(text):
        summary = reader_summary(text)
        return None if summary is None else summary["bottom_line"]
    return bottom_line_text(text)


def _limitations(text: str) -> tuple[str, ...]:
    if is_earlier_format(text):
        summary = reader_summary(text)
        items: tuple[str, ...] = () if summary is None else (summary["limitation"],)
    else:
        items = limitation_texts(text)
    return tuple(item for item in items if item.strip() and not NO_LIMITATION.match(item.strip()))


def _limitation_refs(texts: Mapping[str, str], letter: str) -> list[dict[str, str]]:
    """Every limitation item of a run with its ref: `E1`, `E2` ... or `C1`, `C2` ...; the order is
    the order of the modules as given, then of the items in the handoff."""
    refs: list[dict[str, str]] = []
    for module, text in texts.items():
        for item in _limitations(text):
            if normalise_limitation(item):
                refs.append({"ref": f"{letter}{len(refs) + 1}", "module": module, "text": item})
    return refs


def _format(text_by_module: Mapping[str, str]) -> str:
    return "earlier" if any(is_earlier_format(t) for t in text_by_module.values()) else "current"


def build_pack(  # noqa: PLR0913 - the two runs' texts and the current run's identity
    prior: PriorRun,
    prior_texts: Mapping[str, str],
    current_texts: Mapping[str, str],
    *,
    as_of: str,
    pathway: str,
    selection: str | None = None,
) -> dict[str, Any]:
    """The comparison pack (this module's docstring) for the prior run and the handoffs accepted so
    far in this run. CP-8 is not compared with itself. `selection` is how this run's modules were
    chosen (`preset`, `explicit` or None when not recorded)."""
    before = {m: t for m, t in prior_texts.items() if m != "CP-8"}
    now = {m: t for m, t in current_texts.items() if m != "CP-8"}
    seen_before, unread_before = _read(before["CP-1"]) if "CP-1" in before else ({}, {})
    seen_now, unread_now = _read(now["CP-1"]) if "CP-1" in now else ({}, {})
    measures = [
        _compare(
            key,
            seen_before.get(key),
            seen_now.get(key),
            unread_before.get(key),
            unread_now.get(key),
        )
        for key in (*(k for k, _, _ in CHART_MEASURES), *(k for k, _ in ROW_MEASURES))
        if key in seen_before or key in seen_now
    ]
    omitted: dict[str, str] = {}
    pack: dict[str, Any] = {
        "schema": PACK_SCHEMA,
        "prior": {
            "run": prior.folder,
            "as_of": prior.as_of,
            "pathway": prior.pathway,
            "format": "earlier" if prior.earlier_format else "current",
            "methods_changed": list(prior.methods_changed),
            "selection": prior.selection,
        },
        "current": {
            "as_of": as_of,
            "pathway": pathway,
            "format": _format(now),
            "selection": selection,
        },
        "measures": measures,
    }
    cash_key = NET_DEBT_CASH[0]
    cash = (
        [
            _compare(
                cash_key,
                seen_before.get(cash_key),
                seen_now.get(cash_key),
                unread_before.get(cash_key),
                unread_now.get(cash_key),
            )
        ]
        if cash_key in seen_before or cash_key in seen_now
        else []
    )
    change, why = _net_debt_change({m["key"]: m for m in (*measures, *cash)})
    if change is None:
        omitted["net_debt_change"] = why
    else:
        pack["net_debt_change"] = change
    if "CP-1" in before and "CP-1" in now:
        profile, why = _maturity_profile(before["CP-1"], now["CP-1"])
    else:
        profile, why = None, "a run has no CP-1 handoff"
    if profile is None:
        omitted["maturity_profile"] = why
    else:
        pack["maturity_profile"] = profile
    pack["omitted"] = omitted
    titles = module_titles(pathway)
    ids = list(dict.fromkeys((*now, *before)))
    pack["modules"] = [
        {
            "module": m,
            "title": titles.get(m, m),
            "ran_prior": m in before,
            "ran_current": m in now,
            "prior_bottom_line": _bottom_line(before[m]) if m in before else None,
            "current_bottom_line": _bottom_line(now[m]) if m in now else None,
        }
        for m in ids
    ]
    pack["limitations"] = {
        "earlier": _limitation_refs(before, "E"),
        "current": _limitation_refs(now, "C"),
    }
    return pack


def pack_bytes(pack: Mapping[str, Any]) -> bytes:
    return (json.dumps(pack, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


_NO_CREDIT_ASSESSMENT = "The credit analysis has no credit assessment table."


def _direction_side(raw: bytes | None) -> dict[str, Any]:
    """Read one CP-2 view and retain the digest even when its assessment is unavailable."""
    if raw is None:
        return {"view": None, "gap": "This run has no credit analysis handoff.", "source": None}
    view = None
    gap: str | None
    try:
        card = parse_scorecard(raw.decode("utf-8"))
    except ScorecardError:
        gap = "The credit scorecard could not be read."
    else:
        if card is None:
            gap = _NO_CREDIT_ASSESSMENT
        else:
            view = next(item.view for item in card.assessments if item.name == "Credit Direction")
            gap = "Credit Direction is written as Not assessed." if view is None else None
    return {"view": view, "gap": gap, "source": {"module": "CP-2", "sha256": sha256(raw)}}


def _credit_direction(earlier: dict[str, Any], now: dict[str, Any]) -> dict[str, Any]:
    gaps = [
        f"{label} run: {side['gap']}"
        for label, side in (("Earlier", earlier), ("Current", now))
        if side["gap"] is not None
    ]
    return {
        "label": "Credit Direction",
        "comparable": "no" if gaps else "judge",
        "reason": " ".join(gaps) if gaps else None,
        "prior": earlier,
        "current": now,
    }


def credit_direction_reservation_bytes(prior: bytes | None) -> int:
    """Size the pack entry before CP-2 writes its handoff."""
    # Every gap is a fixed sentence. For any given prior, the entry for a current handoff
    # without an assessment table is the largest.
    # Count the unknown digest by its fixed hex width. This object is only used for sizing.
    current = {
        "view": None,
        "gap": _NO_CREDIT_ASSESSMENT,
        "source": {"module": "CP-2", "sha256": ""},
    }
    entry = _credit_direction(_direction_side(prior), current)
    return (
        len(pack_bytes({"credit_direction": entry}))
        - len(pack_bytes({}))
        + (2 * hashlib.sha256().digest_size)
    )


HISTORY_LABELS = {key: column for key, _, column in CHART_MEASURES} | {
    "free_cash_flow": "Free cash flow"
}


def _assessment(text: str) -> tuple[str | None, str | None, str | None]:
    confidence = confidence_method.from_handoff(text)
    stated: str | None
    if isinstance(confidence, confidence_method.Score):
        stated = f"{confidence.value} ({confidence.band})"
    else:
        legacy = reader_summary(text) if confidence.absent else None
        stated = str(legacy["confidence"]) if legacy and legacy["confidence"] else None
    try:
        card = parse_scorecard(text)
    except ScorecardError as error:
        return stated, None, str(error)
    if card is None:
        return stated, None, None
    score = credit_score(card)
    if score.mean is None:
        return stated, None, score.reason
    return stated, mean_hundredths(score.mean), None


def history_observations(texts: Mapping[str, str], source: Mapping[str, Any]) -> dict[str, Any]:
    text = texts.get("CP-1")
    seen, unread = _read(text) if text is not None else ({}, {})
    points: dict[str, Any] = {}
    for key, label in HISTORY_LABELS.items():
        observation = seen.get(key, Observation(label, None, None, None, None))
        record = observation.record()
        reason = None
        if observation.value is None:
            absent = "This run has no CP-1 handoff." if text is None else "Measure not stated."
            reason = observation.cell or unread.get(key) or absent
        else:
            # Remove grouping while retaining exact decimal scale and trailing zeroes.
            record["value"] = format(decimal(observation.value), "f")
        points[key] = {**record, "reason": reason, "source": source}
    return points


def _snapshot(
    identity: dict[str, Any],
    methods: Sequence[str],
    handoffs: Mapping[str, bytes],
) -> dict[str, Any]:
    texts = {module: raw.decode("utf-8") for module, raw in handoffs.items() if module != "CP-8"}
    hashes = {module: sha256(handoffs[module]) for module in texts}
    bottoms = {m: _bottom_line(text) for m, text in texts.items()}
    usable = [
        m for m, bottom in bottoms.items() if bottom and not bottom.startswith("Not assessable:")
    ]
    lead = lead_module(identity["pathway"], tuple(texts), usable)
    module = lead if lead in texts else None
    confidence, mean, scorecard_gap = _assessment(texts.get("CP-2", ""))

    def source(module: str | None) -> dict[str, str | None]:
        return {"module": module, "sha256": hashes.get(module) if module else None}

    summary = {
        **identity,
        "modules": list(texts),
        "lead_module": module,
        "bottom_line": bottoms.get(module) if module else None,
        "confidence": confidence,
        "scorecard_avg": mean,
        "scorecard_gap": scorecard_gap,
        "assessment_source": source("CP-2"),
        "methods_changed": list(methods),
        "format": _format(texts),
        "source": source(module),
    }
    limitations = [
        {**item, "source": source(item["module"])} for item in _limitation_refs(texts, "L")
    ]
    return {
        "summary": summary,
        "observations": history_observations(texts, source("CP-1")),
        "limitations": limitations,
    }


def history_snapshot(prior: PriorRun, handoffs: Mapping[str, bytes]) -> dict[str, Any]:
    """Extract only the frozen longitudinal inputs from a verified historical run."""
    identity = {
        "run": prior.folder,
        "issuer_id": prior.issuer_id,
        "case_kind": prior.case_kind,
        "started_at": prior.started_at,
        "phase_selection": {k: list(v) for k, v in prior.phase_selection.items()},
        "as_of": prior.as_of,
        "pathway": prior.pathway,
        "selection": prior.selection,
    }
    return _snapshot(identity, prior.methods_changed, handoffs)


def _history_fields(snapshots: Sequence[Mapping[str, Any]], overflow: int) -> dict[str, Any]:
    if not 2 <= len(snapshots) <= MAX_HISTORY_RUNS + 1 or overflow < 0:
        raise ValueError(
            "history must contain 1–25 prior runs, the current run, and valid overflow"
        )
    summaries = [s["summary"] for s in snapshots]
    identities = [{key: row[key] for key in ("run", "as_of", "pathway")} for row in summaries]
    aligned = list(zip(identities, snapshots, strict=True))
    return {
        "schema": HISTORY_SCHEMA,
        "run_history": summaries,
        "overflow_count": overflow,
        "measure_series": [
            {
                "key": key,
                "label": label,
                "points": [{**identity, **s["observations"][key]} for identity, s in aligned],
            }
            for key, label in HISTORY_LABELS.items()
        ],
        "limitations_history": [{**identity, "items": s["limitations"]} for identity, s in aligned],
    }


def pack_builder(  # noqa: PLR0913 - frozen run inputs and the current run's identity
    prior: PriorRun,
    as_of: str,
    pathway: str,
    selection: str | None = None,
    *,
    history: Sequence[Mapping[str, Any]] | None = None,
    overflow_count: int = 0,
    current_run: str | None = None,
    issuer_id: str | None = None,
    case_kind: str | None = None,
    phase_selection: Mapping[str, Sequence[str]] | None = None,
    direction_comparison: bool = False,
) -> Callable[[Mapping[str, bytes], Mapping[str, bytes]], bytes]:
    """Emit /4 from frozen history. A legacy plan with no history still reproduces its /3 pack."""

    def build(sources: Mapping[str, bytes], handoffs: Mapping[str, bytes]) -> bytes:
        earlier = {
            name.removeprefix(PRIOR_PREFIX).removesuffix(".md"): raw.decode("utf-8")
            for name, raw in sources.items()
            if name.startswith(PRIOR_PREFIX)
        }
        with localcontext() as arithmetic:
            # Immediate differences in /4 retain the full scale of each written operand.
            if history is not None:
                arithmetic.prec = MAX_PREC
            pack = build_pack(
                prior,
                earlier,
                {m: raw.decode("utf-8") for m, raw in handoffs.items()},
                as_of=as_of,
                pathway=pathway,
                selection=selection,
            )
        if history is not None:
            if not history or history[-1]["summary"]["run"] != prior.folder:
                raise ValueError("the immediate comparison base must be the last frozen prior")
            identity = {
                "run": current_run,
                "issuer_id": issuer_id,
                "case_kind": case_kind,
                "started_at": None,
                "phase_selection": {k: list(v) for k, v in (phase_selection or {}).items()},
                "as_of": as_of,
                "pathway": pathway,
                "selection": selection,
            }
            pack.update(
                _history_fields([*history, _snapshot(identity, (), handoffs)], overflow_count)
            )
        if direction_comparison and "CP-2" in handoffs:
            pack["credit_direction"] = _credit_direction(
                _direction_side(sources.get(f"{PRIOR_PREFIX}CP-2.md")),
                _direction_side(handoffs["CP-2"]),
            )
        return pack_bytes(pack)

    return build


__all__ = [
    "FIRST_RUN",
    "PACK_NAME",
    "PACK_SCHEMAS",
    "PRIOR_PREFIX",
    "PriorRun",
    "build_pack",
    "credit_direction_reservation_bytes",
    "decimal",
    "describe",
    "describe_run",
    "find_prior",
    "find_viable_priors",
    "history_snapshot",
    "number",
    "observations",
    "pack_builder",
    "pack_bytes",
    "prior_sources",
    "workspace_of",
]
