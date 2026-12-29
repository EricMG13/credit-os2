"""Coverage: what each published run's module handoffs hold, across issuers.

Read from the admitted publication only (docs/rulings/2026-11-24-coverage-page.md). Every text is
the module's own; nothing is averaged, differenced or scored. ``at`` only sorts and screens."""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
from collections import Counter
from collections.abc import Collection, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any, TypedDict, Unpack

from deploy_workflow import analysis_projection
from deploy_workflow.accounts.entitlements import canonical_issuer_id
from deploy_workflow.credit_os import library_store
from deploy_workflow.credit_os.handoff_fields import READER_STATED_GAP, STATED_GAP
from deploy_workflow.credit_os_catalogue import CONTEXT_NOT_USED
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq.connector_observations import (
    ObservationAccess,
    ObservationScope,
    _authority,
    project_coverage_observation,
)
from deploy_workflow.iq.connectors import ConnectorError, ConnectorUnavailable
from deploy_workflow.library_index import module_titles as pathway_module_titles
from deploy_workflow.owners.cpos_cp1_check import ADJUSTED_TWIN
from deploy_workflow.prose_checks import without_lead_lines
from deploy_workflow.signal.feedview import read_transaction
from deploy_workflow.signal.store import StoreError
from react_frontend import (
    admission,
    coverage_market,
    coverage_peers,
    coverage_periods,
    coverage_typed,
)
from react_frontend import market as market_desk
from react_frontend import screens as screen_service
from react_frontend.coverage_engine.service_projections import json_safe
from react_frontend.failure_streak import FailureStreak
from react_frontend.library_cards import _blocked, _bottom_line, _designated_output, lead_summary

_LOG = logging.getLogger(__name__)
MARKET_UNAVAILABLE = "market data unavailable"
NEWS_UNAVAILABLE = "news unavailable"
BASE_PATHWAY = "credit_snapshot"
NO_COLUMN = frozenset({"CP-MODEL"})  # The Model is a destination, not an analytical module.
SUMMARY_FIELDS = (
    ("bottomLine", "Bottom line", "text"),
    ("confidence", "Confidence", "choice"),
    ("limitation", "Limitation", "text"),
)
# A CP-1 chart table may be headed with the adjusted names; they are the same measures, so the
# adjusted heading joins its reported field and the fact keeps the heading the module wrote.
_REPORTED = {adjusted: reported for reported, adjusted in ADJUSTED_TWIN.items()}
_NO_GAP_PHRASE = (
    r"(?:"
    r"none(?:\s++(?:identified|noted|stated|reported|found|applicable))?"
    r"|no\s++(?:material\s++|stated\s++)?gaps?(?:\s++(?:identified|noted|stated|reported|found))?"
    r"|nil|n/a|n\.a\.?|not\s++applicable"
    r")"
)
_NO_GAP = re.compile(
    rf"^(?:{_NO_GAP_PHRASE}(?:\s*+[—–-]\s*+{_NO_GAP_PHRASE})?|[—–-]++)[\s.;]*+$",
    re.IGNORECASE,
)
_SOURCE_COLUMN = re.compile(r"source|basis|reference|citation", re.IGNORECASE)
_BULLET_PREFIX = re.compile(r"^\s*+(?:[-*•]\s++)++")
_SLUG = re.compile(r"[^a-z0-9]+")
_BULLET_LEAD = re.compile(r"^[-*] ")


@cache
def _method() -> tuple[dict[str, tuple[str, ...]], dict[str, str], dict[str, str]]:
    """Each pathway's requested modules, each pathway's title and each module's title."""
    from deploy_vii.registry import modules
    from deploy_vii.report_view import pathways

    listed = list(pathways())
    return (
        {item.id: tuple(item.requested_modules) for item in listed},
        {item.id: item.title for item in listed},
        {module.module_id: module.title for module in modules()},
    )


@cache
def _pathway_titles(pathway: str | None) -> dict[str, str]:
    """Module titles for a pathway, falling back to registry titles when pathway is unset."""
    return pathway_module_titles(pathway) if pathway else _method()[2]


def columns() -> list[dict[str, str]]:
    """The fixed columns: the Full credit assessment's analytical modules, in plan order."""
    requested, _, titles = _method()
    return [
        {"code": code, "title": titles.get(code, code)}
        for code in requested[BASE_PATHWAY]
        if code not in NO_COLUMN
    ]


def _clean_gap_line(line: str) -> str:
    return _BULLET_PREFIX.sub("", line.strip()).strip("*_ \t")


def _is_no_gap_text(text: str) -> bool:
    remaining = [
        cleaned
        for line in text.splitlines()
        if (cleaned := _clean_gap_line(line)) and not cleaned.casefold().startswith("basis:")
    ]
    return all(_NO_GAP.fullmatch(line) is not None for line in remaining)


def _is_no_gap_row(cells: list[str], headers: Sequence[str] = ()) -> bool:
    non_source = [
        cell
        for idx, cell in enumerate(cells)
        if idx >= len(headers) or _SOURCE_COLUMN.search(headers[idx]) is None
    ]
    relevant = non_source if non_source else cells
    return all(
        not (cleaned := cell.strip("*_ \t")) or _NO_GAP.fullmatch(cleaned) is not None
        for cell in relevant
    )


def _stated_gaps(
    output: dict[str, Any],
    sections: list[dict[str, Any]],
    tables: dict[object, dict[str, Any]] | None = None,
) -> int:
    """What the handoff itself states as missing: chart tables written as a stated gap, single
    stated-gap chart cells (`Not supplied:`, `Not calculable:`, `Not applicable:`), and the
    entries of its `## Gaps` section."""
    count = len(output.get("chartGaps") or [])
    charts = output.get("charts") or []
    table_map = (_table_index(sections) if tables is None else tables) if charts else {}
    for chart in charts:
        table = table_map.get(chart.get("table"))
        rows = table["rows"] if table is not None else []
        count += sum(
            bool(READER_STATED_GAP.match(row["cells"][at]))
            for row in rows
            for at in chart["columns"]
        )
    inside = False
    for section in sections:
        if section["level"] <= 2:
            inside = section["level"] == 2 and section["heading"] == "Gaps"
        if not inside:
            continue
        for block in section["blocks"]:
            if block["type"] == "table":
                headers = block.get("headers", [])
                count += sum(not _is_no_gap_row(row["cells"], headers) for row in block["rows"])
            elif block["type"] == "text" and not _is_no_gap_text(block["text"]):
                count += 1
    return count


def _cell(
    workspace: dict[str, Any], record: dict[str, Any], key: str, code: str
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The module's state in this run and its designated output when one can be read."""
    output = _designated_output(workspace, record, key, code)
    if output is None:
        # The run's own plan, as its manifest records it; without one nothing is said of the plan.
        asked = record.get("requested")
        if not isinstance(asked, list):
            return {"state": "plan-unknown"}, None
        return {"state": "no-handoff" if code in asked else "not-in-pathway"}, None
    sections = workspace.get("handoffs", {}).get(output["sha256"], [])
    if output.get("parseError"):
        return {"state": coverage_typed.UNREADABLE}, None
    if _blocked(output, sections):
        return {"state": "not-assessable"}, output
    cell = {"state": "assessed", "gaps": _stated_gaps(output, sections)}
    typed = coverage_typed.read(code, sections)
    if (
        output.get("issue")
        or output.get("tableWarnings")
        or typed.state == coverage_typed.UNREADABLE
        or typed.unknown
    ):
        cell["issue"] = True  # A fixed table was not in its shape, so its figures are not read.
    if typed.unknown:  # Field names no list holds are counted, never dropped silently.
        cell["unknownFields"] = typed.unknown
    return cell, output


def _number(text: str) -> float | None:
    return coverage_typed.number(text)


def _slug(*parts: str) -> str:
    return "/".join(_SLUG.sub("-", part.casefold()).strip("-") for part in parts)


def _table_index(sections: list[dict[str, Any]]) -> dict[object, dict[str, Any]]:
    """Index table blocks by line number, keeping the first match for duplicate lines."""
    tables: dict[object, dict[str, Any]] = {}
    for section in sections:
        for block in section["blocks"]:
            if block["type"] == "table":
                tables.setdefault(block["line"], block)
    return tables


def _table(sections: list[dict[str, Any]], line: object) -> dict[str, Any] | None:
    for section in sections:
        for block in section["blocks"]:
            if isinstance(block, dict) and block["type"] == "table" and block["line"] == line:
                return block
    return None


def _row_label(chart: dict[str, Any], cells: list[str]) -> str | None:
    """The row's own name in a row chart; a period table has none."""
    label = chart.get("label")
    if label is None:
        return None
    return " · ".join(cells[at] for at in ([label] if isinstance(label, int) else label))


def _chart_facts(
    code: str, chart: dict[str, Any], table: dict[str, Any]
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """One (field, fact) per stated cell of a typed chart table's numeric columns."""
    headers = table["headers"]
    periods = headers[0] == "Period"
    # A row table's own Direction column ("Passes below", ...) is carried for headroom.
    direction = headers.index("Direction") if not periods and "Direction" in headers else None
    found = []
    for row in table["rows"]:
        cells = row["cells"]
        for at in chart["columns"]:
            text = cells[at]
            if not text:
                continue
            measure = _REPORTED.get(headers[at], headers[at])
            field = {
                "id": _slug(code, chart["title"], measure),
                "module": code,
                "group": chart["title"],
                "label": measure,
                "kind": "number",
                # A row table's rows are each issuer's own names, so they are not ranked together.
                "series": "period" if periods else "row",
            }
            fact = {
                "period": cells[0] if periods else None,
                "row": _row_label(chart, cells),
                "text": text,
                "at": _number(text),
                "gap": bool(STATED_GAP.match(text)),
                "unit": cells[-2],
                "basis": cells[-1],
                "line": row["line"],
            }
            quoted = chart.get("quoted")
            if isinstance(quoted, int):
                fact["quoteDate"] = cells[quoted]
            if measure != headers[at]:
                fact["heading"] = headers[at]
            if direction is not None and cells[direction]:
                fact["direction"] = cells[direction]
            found.append((field, fact))
    return found


def _summary_facts(
    code: str, summary: dict[str, Any]
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """The Reader summary's call and findings, as the module wrote them."""

    def field(name: str, label: str, kind: str) -> dict[str, Any]:
        return {
            "id": _slug(code, "reader summary", name),
            "module": code,
            "group": "Reader summary",
            "label": label,
            "kind": kind,
        }

    def fact(text: str, line: int, **more: Any) -> dict[str, Any]:
        return {"period": None, "row": None, "text": text, "at": None, "line": line, **more}

    found = [
        (field(name, label, kind), fact(str(summary[name]), summary["line"]))
        for name, label, kind in SUMMARY_FIELDS
    ]
    finding = field("finding", "Finding", "text")
    found.extend(
        (
            finding,
            fact(
                str(item["finding"]),
                item["line"],
                impact=str(item["impact"]),
                confidence=str(item["confidence"]),
            ),
        )
        for item in summary["findings"]
    )
    return found


def _passage(block: dict[str, Any]) -> dict[str, Any]:
    """A paragraph or list item without its marker, its `Basis:` line kept apart."""
    written = without_lead_lines(list(enumerate(block["text"].split("\n"), 1)))
    lines = [line for _, line in written]
    basis = lines.pop()[7:] if lines and lines[-1].startswith("Basis: ") else None
    text = _BULLET_LEAD.sub("", " ".join(lines).strip())
    fact = {"period": None, "row": None, "text": text, "at": None, "line": block["line"]}
    return fact if basis is None else {**fact, "basis": basis}


def _section_facts(
    code: str, output: dict[str, Any], sections: list[dict[str, Any]]
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """The current handoff's Findings: bottom line, key findings, limitations and confidence."""

    def field(name: str, label: str, kind: str) -> dict[str, Any]:
        return {
            "id": _slug(code, "reader summary", name),
            "module": code,
            "group": "Findings",
            "label": label,
            "kind": kind,
        }

    found = []
    lead = _bottom_line(sections)
    if lead is not None:
        found.append((field("bottomLine", "Bottom line", "text"), _passage(lead)))
    parent, line = "", None
    for section in sections:
        if section["level"] <= 2:
            parent = section["heading"] if section["level"] == 2 else ""
        if section["heading"] == "Confidence inputs":
            line = section["line"]
        if parent != "Findings" or section["level"] != 3:
            continue
        named = {
            "Key findings": ("finding", "Finding"),
            "Limitations": ("limitation", "Limitation"),
        }
        if section["heading"] in named:
            name, label = named[section["heading"]]
            found.extend(
                (field(name, label, "text"), _passage(block))
                for block in section["blocks"]
                if block["type"] == "text"
            )
    confidence = output.get("confidence")
    band = confidence.get("band") if isinstance(confidence, dict) else None
    if isinstance(band, str) and line is not None:
        fact = {"period": None, "row": None, "text": band, "at": None, "line": line}
        found.append((field("confidence", "Confidence", "choice"), fact))
    return found


def _held_levels(
    found: list[tuple[dict[str, Any], dict[str, Any]]], hold: str
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Each typed fact as a gap that says why it is not given: the level is not carried."""
    text = f"Not supplied: {hold}"
    return [
        (field, {**fact, "text": text, "at": None, "gap": True, "reason": hold})
        for field, fact in found
        if fact.get("typed")
    ]


def _output_facts(
    code: str,
    output: dict[str, Any],
    sections: list[dict[str, Any]],
    tables: dict[object, dict[str, Any]] | None = None,
    hold: str | None = None,
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    # An earlier-format handoff states its call in the Reader summary tables.
    if output.get("summary"):
        found = _summary_facts(code, output["summary"])
    else:
        found = _section_facts(code, output, sections)
    # A held run's scorecard levels and charts are withheld; its module-written text stays.
    withheld = hold is not None and code == "CP-2"
    charts = [] if withheld else output.get("charts") or []
    table_map = (_table_index(sections) if tables is None else tables) if charts else {}
    for chart in charts:
        table = table_map.get(chart.get("table"))
        # A bridge's steps are the module's own names, not a measure shared across issuers.
        if table is not None and chart.get("kind") != "waterfall":
            found.extend(_chart_facts(code, chart, table))
    typed = coverage_typed.read(code, sections)
    if typed.state == coverage_typed.TYPED:
        typed_facts = coverage_typed.facts(code, typed)
        found.extend(
            _held_levels(typed_facts, hold) if withheld and hold is not None else typed_facts
        )
    elif typed.state == coverage_typed.NOT_IN_RUN:  # An older run: exact mappings only.
        found.extend(m for f, fa in list(found) if (m := coverage_typed.older(f, fa)) is not None)
    # Where the fact is read, for the link to its run's Evidence page; the page draws neither.
    where = {"output": output["id"], "sha256": output["sha256"]}
    return [(field, {**fact, **where}) for field, fact in found]


def _run_cells(
    workspace: dict[str, Any],
    key: str,
    record: dict[str, Any],
    listed: dict[str, Any],
    fixed_columns: tuple[tuple[str, ...], frozenset[str]],
) -> tuple[dict[str, Any], list[tuple[str, dict[str, Any]]]]:
    _, pathway_titles, _ = _method()
    pathway = record.get("pathway") or None
    # The reader names a pathway varies (ruling R12); the registry's titles for any other run.
    module_titles = _pathway_titles(pathway)
    fixed, fixed_set = fixed_columns
    cells: dict[str, Any] = {}
    other: list[dict[str, Any]] = []
    assessed_outputs: list[tuple[str, dict[str, Any]]] = []
    for code in dict.fromkeys([*fixed, *record.get("modules", {})]):
        cell, output = _cell(workspace, record, key, code)
        if code in fixed_set:
            cells[code] = cell
        elif code not in NO_COLUMN and (
            output is not None or cell["state"] == coverage_typed.UNREADABLE
        ):
            other.append({"code": code, "title": module_titles.get(code, code), **cell})
        if output is not None and cell["state"] == "assessed":
            assessed_outputs.append((code, output))
    entry = {
        "key": key,
        "folder": record["folder"],
        "asOf": listed.get("date") or record.get("asOf") or None,
        "pathway": pathway,
        "pathwayTitle": pathway_titles.get(pathway or "", pathway),
        "cells": cells,
        "other": other,
    }
    return entry, assessed_outputs


_ASSESSMENT_PATHWAYS = ("credit_snapshot", "deep_credit_assessment", "lite_credit_assessment")
_NOT_A_LEAD = ("CP-3", "CP-6", "CP-8")
_SHA256 = re.compile(r"[a-f0-9]{64}")
DELIVERED, PARTIAL, UNVERIFIED, TEST_PREVIEW = "Delivered", "Partial", "Unverified", "Test preview"


def _published_lead(
    workspace: dict[str, Any], record: dict[str, Any], key: str
) -> dict[str, Any] | None:
    """The Library's `publishedLead` (issuerEntry.ts `leadIdentity`): the verified publication's
    reader-visible lead, with a located passage and not a decision module's."""
    if record.get("publicationVerified") is not True or record.get("pathway") == "relative_value":
        return None
    lead = lead_summary(workspace, record, key)
    if (
        lead is None
        or type(lead.get("line")) is not int
        or lead["line"] < 1
        or not _SHA256.fullmatch(str(lead.get("sha256")))
        or not lead.get("output")
        or lead.get("module") in _NOT_A_LEAD
    ):
        return None
    return lead


def run_state(workspace: dict[str, Any], record: dict[str, Any], key: str, preview: bool) -> str:
    """The Library's run state word for a published run (R17-18; `libraryRows/group.ts`
    `runStateOf`, D194): Test preview in a preview; Unverified where the publication is not verified
    or its scope is unverified; Partial where the run's scope is partial or it is a verified report
    that is not an issuer assessment (`isIssuerAssessment`); else Delivered."""
    if preview:
        return TEST_PREVIEW
    verified = record.get("publicationVerified") is True
    scope = (record.get("assessmentScope") or "unverified") if verified else "unverified"
    if scope == "unverified":
        return UNVERIFIED
    lead = _published_lead(workspace, record, key)
    standard = scope == "standard" and lead is not None
    pathway = record.get("pathway")
    assessment = standard and (
        pathway in _ASSESSMENT_PATHWAYS
        or (pathway == "custom" and lead is not None and lead["module"] == "CP-2")
    )
    return PARTIAL if scope == "partial" or (verified and not assessment) else DELIVERED


def _run_facts(
    workspace: dict[str, Any],
    assessed_outputs: list[tuple[str, dict[str, Any]]],
    hold: str | None = None,
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    handoffs = workspace.get("handoffs", {})
    facts: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for code, output in assessed_outputs:
        sections = handoffs.get(output["sha256"], [])
        facts.extend(_output_facts(code, output, sections, hold=hold))
    return facts


def _run_entry(
    workspace: dict[str, Any], key: str, record: dict[str, Any], listed: dict[str, Any]
) -> tuple[dict[str, Any], list[tuple[dict[str, Any], dict[str, Any]]]]:
    fixed = tuple(column["code"] for column in columns())
    entry, assessed_outputs = _run_cells(workspace, key, record, listed, (fixed, frozenset(fixed)))
    hold = analysis_projection.published_run_hold(record)
    return entry, _run_facts(workspace, assessed_outputs, hold)


def _order(issuer: dict[str, Any]) -> None:
    """Newest as-of date first; runs sharing a date keep the catalogue's order, as the Library's
    cards do, and each says how many others share its date."""
    runs = issuer["runs"]
    runs.sort(key=lambda run: run["asOf"] or "", reverse=True)  # Stable: equals keep their order.
    dates = [run["asOf"] for run in runs]
    counts = Counter(as_of for as_of in dates if as_of)
    for run, as_of in zip(runs, dates, strict=True):
        run["sharedWith"] = counts[as_of] - 1 if as_of else 0


def _absent_state(record: dict[str, Any], code: str) -> str:
    """Why a module has no handoff in the run, from the run's own plan."""
    asked = record.get("requested")
    if not isinstance(asked, list):
        return "plan-unknown"
    return "no-handoff" if code in asked else coverage_typed.NOT_IN_PATHWAY


def _typed_states(
    workspace: dict[str, Any],
    record: dict[str, Any],
    entry: dict[str, Any],
    outputs: list[tuple[str, dict[str, Any]]],
) -> dict[str, dict[str, Any]]:
    """Each typed module's state in the issuer's newest run: typed, not in this run, not in
    pathway or unreadable (a malformed table); any other cell state as the cell says it."""
    read = {
        code: coverage_typed.read(code, workspace.get("handoffs", {}).get(out["sha256"], []))
        for code, out in outputs
    }
    cells = {**{item["code"]: item for item in entry["other"]}, **entry["cells"]}
    states: dict[str, dict[str, Any]] = {}
    for code in coverage_typed.MODULE_FIELDS:
        if code in read:
            state: dict[str, Any] = {"state": read[code].state}
            if read[code].reason:
                state["reason"] = read[code].reason
            if read[code].unknown:
                state["unknownFields"] = read[code].unknown
        else:
            cell = cells.get(code)
            raw = cell["state"] if cell else _absent_state(record, code)
            state = {"state": coverage_typed.NOT_IN_PATHWAY if raw == "not-in-pathway" else raw}
        states[code] = state
    return states


def _issuer_periods(
    workspace: dict[str, Any], outputs: list[tuple[str, dict[str, Any]]], unreadable: bool
) -> tuple[list[coverage_periods.Period], list[dict[str, Any]]]:
    """The periods of the issuer's CP-1 (typed rows, else an older run's Period table) and those
    left out; an issuer whose CP-1 cannot be read has no period and says so."""
    sections = next(
        (
            workspace.get("handoffs", {}).get(out["sha256"], [])
            for code, out in outputs
            if code == "CP-1"
        ),
        None,
    )
    found: list[coverage_periods.Period] = []
    left: list[dict[str, Any]] = []
    if sections is not None:
        typed = coverage_typed.read("CP-1", sections)
        if typed.state == coverage_typed.TYPED:
            found, left = coverage_periods.from_typed(typed.rows)
        else:  # An older run, or a typed table that cannot be read: its period table.
            found, left = coverage_periods.from_period_table(sections)
    if not found and left in ([], [{"period": None, "reason": coverage_periods.NO_END}]):
        reason = coverage_periods.UNREADABLE if unreadable else coverage_periods.NO_END
        left = [{"period": None, "reason": reason}]
    return found, left


def _period_groups(
    held: dict[str, tuple[str, list[coverage_periods.Period], list[dict[str, Any]]]],
) -> tuple[dict[str, Any], dict[tuple[str, str], tuple[str, str]]]:
    """The reply's period groups and each (issuer, period label) -> its group."""
    listed = coverage_periods.groups({key: (name, found) for key, (name, found, _) in held.items()})
    left = [
        {"issuer": key, "name": name, **item}
        for key, (name, _, items) in held.items()
        for item in items
    ]
    where = {
        (member["issuer"], member["period"]): (group["id"], member["end"])
        for group in listed
        for member in group["members"]
    }
    return {"groups": listed, "leftOut": left, "opens": coverage_periods.opening(listed)}, where


def _run_start(catalogued: dict[str, Any]) -> list[dict[str, str]]:
    """A run's ratings as entered at run start, in the context's own keys (R15-20). The
    publication carries them on the catalogue entry, built from the run's pinned context.json
    (`ratings`: agency, scope, rating, outlook, as_of); none entered gives none."""
    return [
        {
            "agency": str(item.get("agency", "")),
            "scope": str(item.get("scope", "")),
            "rating": str(item.get("label", "")),
            "outlook": str(item.get("outlook", "")),
            "as_of": str(item.get("date", "")),
        }
        for item in catalogued.get("ratings") or ()
    ]


def _named(workspace: dict[str, Any], outputs: list[tuple[str, dict[str, Any]]]) -> list[str]:
    """The peer names written by the issuer's newest run's CP-1C handoff."""
    for code, out in outputs:
        if code == "CP-1C":
            return coverage_peers.named_peers(workspace.get("handoffs", {}).get(out["sha256"], []))
    return []


def _streak(desk: object, name: str) -> FailureStreak:
    """The failure streak `name` held on the desk the reply is read through (one desk per live
    application, shared by the HTTP threads and the evaluator thread). `setdefault` on the
    desk's own dict is one atomic step, so two first callers end with one streak."""
    streak: FailureStreak = vars(desk).setdefault(name, FailureStreak(_LOG))
    return streak


def credit_bands(desk: market_desk.Desk | None) -> dict[str, Any]:
    """The report reply's `creditBands`: the temperature bands an admin changed, so report pages
    mark figures as Coverage does; no key while they are the defaults the pages hold, or without a
    desk. Documented fail-open: a market store that cannot be read is logged (one traceback per
    failure streak) and the key is left out, so the report is still served and its pages mark by
    the default bands, each mark naming its band."""
    if desk is None:
        return {}
    streak = _streak(desk, "report_band_failures")
    try:
        bands = desk.bands()
    except (sqlite3.Error, OSError, StoreError, market_desk.MarketStoreCorrupt) as error:
        streak.failed(error, "Report: the temperature bands could not be read")
        return {}
    streak.succeeded("Report: the temperature bands are readable again")
    return {} if bands == market_desk.DEFAULT_BANDS else {"creditBands": bands}


def _market(
    desk: market_desk.Desk | None,
    snapshot: dict[str, Any],
    signal_root: Path | None,
    start: Mapping[str, Sequence[Mapping[str, str]]],
    unread: Collection[str],
) -> tuple[dict[str, Any] | None, str | None]:
    """(market, error): null without a desk. A store error is logged and sent as
    `market data unavailable` with the rest of the reply intact (R15-28, documented fail-open).
    A store that keeps failing logs one traceback per failure streak, held on the desk."""
    if desk is None:
        return None, None
    streak = _streak(desk, "market_failures")
    try:
        market = coverage_market.market_reply(
            desk.snapshot(),
            desk.bands(),
            market_desk.issuer_identities(snapshot, signal_root),
            start,
            unread,
        )
    except (sqlite3.Error, OSError, StoreError, market_desk.MarketStoreCorrupt) as error:
        streak.failed(error, "Coverage: the market store could not be read")
        return None, MARKET_UNAVAILABLE
    streak.succeeded("Coverage: the market store is readable again")
    return market, None


def _news(
    snapshot: dict[str, Any], signal_root: Path | None, desk: market_desk.Desk | None = None
) -> tuple[dict[str, Any] | None, str | None]:
    """(news, error): Signal's News per Library issuer key (R17-5); null, so the reply has no
    `news`, where Signal holds no store. An issuer with no linked Signal issuer is absent, never
    `count7d: 0`. The page reads the three latest stories; the 7-day id list is the notifier's
    alone. A Signal store error is logged and sent as `news unavailable` with the rest of the
    reply intact (documented fail-open, as R15-28). The failure streak is held on `desk`, the
    application's long-lived object (Signal's own loop is not threaded here); with no desk
    (preview) every failure is logged, as before."""
    streak = FailureStreak(_LOG) if desk is None else _streak(desk, "news_failures")
    try:
        # signal_root None on purpose: News links Signal issuers to the Library's own identities
        # (issuers.link_key); Signal-linked names would make a link justify itself. Nothing here
        # is matched with the RV book, so the market reply's names are not in play.
        library = screen_service.library_issuers(market_desk.issuer_identities(snapshot, None))
        found = screen_service.signal_news(signal_root, library, datetime.now(UTC))
    except (sqlite3.Error, OSError, StoreError) as error:
        streak.failed(error, "Coverage: the Signal store could not be read for News")
        return None, NEWS_UNAVAILABLE
    streak.succeeded("Coverage: the Signal store is readable again")
    if found is None:
        return None, None
    return {
        key: {k: v for k, v in item.items() if k != "recent"} for key, item in found.items()
    }, None


def _library_db_dir(layout: Layout) -> Path | None:
    directory = layout.engine / "library"
    return directory if os.path.lexists(library_store.db_path(directory)) else None


@contextmanager
def _open_publication(directory: Path) -> Iterator[sqlite3.Connection]:
    with closing(library_store.open_db(directory, read_only=True)) as db:
        # Pin metadata, rows and payloads to a single WAL snapshot.
        db.execute("BEGIN")
        yield db


def _db_run_rows(
    db: sqlite3.Connection, flt: admission.AdmissionFilter, meta: dict[str, str]
) -> list[dict[str, Any]]:
    if flt.state_blocked:
        return []
    rows = library_store.list_runs(
        db, exclude_folders=flt.unfinished, exclude_unreadable_stems=flt.unreadable_stems
    )
    order = {
        folder: i for i, folder in enumerate(json.loads(meta.get("catalogue_order_json", "[]")))
    }
    # list_runs already orders by descending date and then folder.
    return sorted(
        rows,
        key=lambda row: (
            order.get(row["folder"], len(order)),
            row["recorded_name"] or row["issuer_name"],
        ),
    )


def _db_run_payload(db: sqlite3.Connection, folder: str) -> dict[str, Any]:
    payload = library_store.get_run_payload(db, folder)
    if payload is None:
        raise library_store.LibraryStoreError(f"A listed library run has no payload: {folder}")
    return payload


def _admitted_models(
    models: list[dict[str, Any]], flt: admission.AdmissionFilter
) -> list[dict[str, Any]]:
    if flt.state_blocked:
        return []
    return [
        model
        for model in models
        if not flt.is_hidden(model.get("runId")) and not flt.is_hidden(model.get("runFolder"))
    ]


def _db_coverage_snapshot(db: sqlite3.Connection, flt: admission.AdmissionFilter) -> dict[str, Any]:
    meta = library_store.read_meta(db)
    catalogue, runs, outputs, handoffs = [], {}, {}, {}
    for row in _db_run_rows(db, flt, meta):
        part = _db_run_payload(db, row["folder"])
        run = part["run"]
        library_store.overlay_run_summary(run, json.loads(row["run_summary_json"]), row["folder"])
        catalogue.append(json.loads(row["catalogue_json"]))
        runs[row["run_key"]] = run
        outputs.update(part["outputs"])
        handoffs.update(part["handoffs"])
    catalogue_meta = json.loads(meta.get("catalogue_json", "{}"))
    issues = (
        catalogue_meta["issues"] if "issues" in catalogue_meta else json.loads(meta["issues_json"])
    )
    return {
        "catalogue": {"real": catalogue, "issues": issues},
        "workspace": {
            "runs": runs,
            "outputs": outputs,
            "handoffs": handoffs,
            "models": _admitted_models(json.loads(meta["models_json"]), flt),
        },
        "preview": json.loads(meta["preview_json"]),
    }


def coverage_for_layout(
    layout: Layout,
    *,
    desk: market_desk.Desk | None = None,
    signal_root: Path | None = None,
) -> dict[str, Any] | None:
    """Read legacy Coverage from the local publication, if present."""
    snapshot: dict[str, Any] | None
    if (directory := _library_db_dir(layout)) is not None:
        flt = admission.admitted_filter(layout)
        with _open_publication(directory) as db:
            snapshot = _db_coverage_snapshot(db, flt)
    else:
        published = admission.published(layout)
        snapshot = admission.admitted(published, layout) if published is not None else None
    return coverage(snapshot, desk=desk, signal_root=signal_root)


def _coverage_runs(
    snapshot: dict[str, Any], cols: list[dict[str, str]]
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    workspace = snapshot["workspace"]
    by_folder = {
        record.get("folder"): (key, record) for key, record in workspace.get("runs", {}).items()
    }
    fixed = tuple(column["code"] for column in cols)
    fixed_columns = (fixed, frozenset(fixed))
    issuers: dict[str, dict[str, Any]] = {}
    assessed: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    records: dict[str, dict[str, Any]] = {}
    by_catalogue = {c["id"]: c for c in snapshot["catalogue"].get("real", [])}
    for catalogued in snapshot["catalogue"].get("real", []):  # The catalogue's order.
        if catalogued["id"] not in by_folder:
            continue
        key, record = by_folder[catalogued["id"]]
        records[key] = record
        entry, assessed[key] = _run_cells(workspace, key, record, catalogued, fixed_columns)
        entry["state"] = run_state(workspace, record, key, bool(snapshot.get("preview")))
        issuer_key = str(record.get("issuerKey") or record["folder"])
        issuer = issuers.setdefault(
            issuer_key,
            {
                "key": issuer_key,
                "name": catalogued.get("name") or record.get("issuer") or issuer_key,
                "sector": (
                    record["sector"] if coverage_peers.sector_stated(record.get("sector")) else None
                ),
                "runs": [],
            },
        )
        issuer["runs"].append(entry)
    return issuers, assessed, records, by_catalogue


def _unavailable_observation(ref: ObservationScope) -> dict[str, Any]:
    return {
        "connector_id": ref["connector_id"],
        "observation_id": ref["observation_id"],
        "status": "unavailable",
    }


def _coverage_observation(
    host: sqlite3.Connection,
    ref: ObservationScope,
    scope: ObservationAccess,
    issuers: set[str],
) -> dict[str, Any]:
    if ref["actor"] != scope["actor"]:
        return _unavailable_observation(ref)
    try:
        item = project_coverage_observation(
            host,
            connector_id=ref["connector_id"],
            observation_id=ref["observation_id"],
            expected_version=ref.get("expected_version"),
            **scope,
        )
    except ConnectorError:
        return _unavailable_observation(ref)
    if canonical_issuer_id(item.issuer_id) not in issuers:
        return _unavailable_observation(ref)
    projected: dict[str, Any] = json_safe(asdict(item))
    return projected


def _coverage_connector_reply(
    host: sqlite3.Connection | None,
    refs: Sequence[ObservationScope],
    scope: ObservationAccess | None,
    records: Mapping[str, dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    if not refs:
        return {}
    unavailable = [_unavailable_observation(ref) for ref in refs]
    if host is None or scope is None:
        return {"connectorObservations": unavailable}
    admitted = {
        key
        for record in records.values()
        if isinstance(issuer := record.get("issuerKey"), str)
        and (key := canonical_issuer_id(issuer)) is not None
    }
    outside = scope.get("outside", ())
    with read_transaction(host):
        try:
            authority = _authority(scope["authority"], outside)
        except ConnectorUnavailable:
            return {"connectorObservations": unavailable}
        pinned = ObservationAccess(
            actor=scope["actor"], authority=authority, now=scope["now"], outside=outside
        )
        return {
            "connectorObservations": [
                _coverage_observation(host, ref, pinned, admitted) for ref in refs
            ]
        }


class _CoverageConnectorOptions(TypedDict, total=False):
    host_private: sqlite3.Connection | None
    connector_refs: Sequence[ObservationScope]
    connector_scope: ObservationAccess | None


def coverage(
    snapshot: dict[str, Any] | None,
    *,
    desk: market_desk.Desk | None = None,
    signal_root: Path | None = None,
    **connectors: Unpack[_CoverageConnectorOptions],
) -> dict[str, Any] | None:
    """Project admitted runs and connector observations in the request's scope."""
    if snapshot is None:
        return None
    workspace = snapshot["workspace"]
    cols = columns()
    issuers, assessed, records, by_catalogue = _coverage_runs(snapshot, cols)
    fields: dict[str, dict[str, Any]] = {}
    facts = []
    periods: dict[str, tuple[str, list[coverage_periods.Period], list[dict[str, Any]]]] = {}
    for issuer in issuers.values():
        _order(issuer)
        newest = issuer["runs"][0]["key"]  # The page reads facts of each issuer's newest run only.
        issuer["typed"] = _typed_states(
            workspace, records[newest], issuer["runs"][0], assessed[newest]
        )
        found, left = _issuer_periods(
            workspace,
            assessed[newest],
            issuer["typed"]["CP-1"]["state"] == coverage_typed.UNREADABLE,
        )
        periods[issuer["key"]] = (str(issuer["name"]), found, left)
        for field, fact in _run_facts(
            workspace, assessed[newest], analysis_projection.published_run_hold(records[newest])
        ):
            fields.setdefault(field["id"], field)
            facts.append({"field": field["id"], "issuer": issuer["key"], "run": newest, **fact})
    newest_run = {key: issuer["runs"][0]["key"] for key, issuer in issuers.items()}
    start = {
        key: _run_start(by_catalogue[records[run]["folder"]]) for key, run in newest_run.items()
    }
    named = {key: _named(workspace, assessed[run]) for key, run in newest_run.items()}
    for key, run in newest_run.items():
        terms = records[run].get("issuerTerms")
        if isinstance(terms, list) and terms:
            issuers[key]["aliases"] = [t for t in terms if isinstance(t, str)]
    groups, where = _period_groups(periods)
    ends_of: dict[str, dict[str, str]] = {}
    for (issuer_key, label), (_, end) in where.items():
        ends_of.setdefault(issuer_key, {})[label] = end
    for fact in facts:
        # Only a typed or mapped fact whose Period is, as written, an issuer's CP-1 period joins.
        ends = ends_of.get(fact["issuer"], {})
        matched = coverage_periods.match_label(fact["period"] or "", ends)
        if matched is not None and (fact.get("typed") or "mappedFrom" in fact):
            fact["group"] = where[(fact["issuer"], matched)][0]
    refused = {
        str(text).split(CONTEXT_NOT_USED, 1)[0]
        for text in snapshot["catalogue"].get("issues") or ()
        if CONTEXT_NOT_USED in str(text)
    }
    unread = {key for key, run in newest_run.items() if records[run]["folder"] in refused}
    market, market_error = _market(desk, snapshot, signal_root, start, unread)
    # Rating bucket order (R15-6): the market's, else the run-start composite's.
    buckets = {key: coverage_market.run_start_bucket(rows) for key, rows in start.items()}
    buckets.update({k: v["bucket"] for k, v in (market["issuers"] if market else {}).items()})
    ordered = sorted(issuers.values(), key=lambda item: str(item["name"]).casefold())
    news, news_error = _news(snapshot, signal_root, desk)
    connector_reply = _coverage_connector_reply(
        connectors.get("host_private"),
        connectors.get("connector_refs", ()),
        connectors.get("connector_scope"),
        records,
    )
    return {
        "columns": cols,
        "issuers": ordered,
        "fields": list(fields.values()),
        "facts": facts,
        "periodGroups": groups,
        "market": market,
        "marketError": market_error,
        "peers": coverage_peers.peers_reply(ordered, facts, groups, buckets, named),
        "preview": snapshot.get("preview"),
        **({} if news is None else {"news": news}),
        **({} if news_error is None else {"newsError": news_error}),
        **connector_reply,
    }
