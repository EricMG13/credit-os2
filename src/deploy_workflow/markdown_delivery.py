"""Literal Markdown-to-report adapter, separate from native analytical contracts.

Existing report/index/table/prose components own presentation. This adapter
retains the actual handoffs, text and source lines; it performs no financial
calculation, journal promotion or analytical execution.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Context, Decimal
from pathlib import Path
from typing import Any, Literal

from deploy_vii.bindings import Binding, BindingMap, validate_bindings
from deploy_vii.contracts import (
    Citation,
    Fact,
    ModuleView,
    ReportTable,
    Run,
    Source,
    TableColumn,
    TableRow,
    View,
)
from deploy_vii.cp6_committee import METHOD_ACTION_BIASES, SIZING_POSTURES
from deploy_vii.display import UnitClass
from deploy_vii.period_order import order_periods
from deploy_vii.registry import modules
from deploy_vii.report_view import (
    Block,
    BlockTab,
    CallItem,
    CallWithheld,
    FactCoord,
    Figure,
    Pathway,
    ReportView,
    _call,
    _ChartPoint,
    _figure_of_points,
    _figure_with_note,
    _prose_lines,
    _refs_by_fact,
    _Slot,
    _slot,
    _Spec,
    _spec_of,
    _unplaced,
    build_index,
    pathways,
)
from deploy_workflow.audit_marker import AUDIT_MODULE, audit_markers, compaction_line
from deploy_workflow.credit_os_chips import module_names
from deploy_workflow.drawn_names import Names, table_texts
from deploy_workflow.handoff_delivery import (
    CODE_OR_COMMENT,
    FENCE,
    SOURCE_NUMBER,
    DeliveryRequest,
    MarkdownLayout,
    MarkdownRoute,
    heading_of,
    hide_comments,
    hide_fenced,
    is_gap,
    model_inputs,
    names_issuer,
    physical_lines,
    plain,
    section,
    source_decimal,
    table_row,
    with_receipt,
)
from deploy_workflow.handoff_writers import writers_sentence
from deploy_workflow.method_scripts import blocked
from deploy_workflow.model_handoff_delivery import (
    TABLE_SEPARATOR,
    build_model,
    literal_tables,
)
from deploy_workflow.owners.cpos_cp1_check import ADJUSTED_TWIN
from deploy_workflow.owners.cpos_cp1_statements import money_unit
from deploy_workflow.owners.cpos_forecast import model_files
from deploy_workflow.prose_checks import findings_sentence_lines

CHART_TYPED = {
    "x": ("MULTIPLE", Decimal(1)),
    "US$m": ("MILLIONS", Decimal(1000000)),
    "%": ("PERCENT", Decimal(1)),
}
CHART_UNITS: dict[str, UnitClass] = {"x": "multiple", "US$m": "amount", "%": "percent"}
# CP-1's money figures state the issuer's own currency: `US$m` or its code and `m` (`GBPm`).
MONEY_UNIT = re.compile(r"US\$m|[A-Z]{3}m", re.ASCII)


def _currency_of(unit: str | None) -> str | None:
    """The currency a money unit states: `USD` for `US$m`, the code of `GBPm`; None when no unit
    is stated (nothing is assumed)."""
    if unit is None:
        return None
    return "USD" if unit == "US$m" else unit[:3]


STRIP_FIGURES = {
    "model-chart-strip": ("S.1", "S.2", "S.3", "S.4"),
    "metric-strip": ("S.1", "S.2", "S.3"),
    "maturity-wall": ("S.4",),
    "yield-against-maturity": ("RV.1",),
}


LIST_ITEM = re.compile(r"[ \t]*(?:[-*+]|\d{1,3}[.)])[ \t]")
# A complete `<!-- ... -->` span on one line; inline code spans are matched first and kept.


def visible(line: str) -> str:
    """The line without its complete HTML comment spans (inline code is left as written)."""
    return CODE_OR_COMMENT.sub(lambda m: m[0] if m[0][0] == "`" else "", line)


@dataclass(frozen=True)
class _Paragraph:
    """Consecutive physical lines that one fact quotes; a fenced block's text is kept as written."""

    lines: tuple[tuple[int, str], ...]
    code: bool = False

    def _has_basis(self) -> bool:
        return (
            not self.code
            and len(self.lines) > 1
            and visible(self.lines[-1][1]).strip().startswith("Basis: ")
        )

    @property
    def basis(self) -> str | None:
        if not self._has_basis():
            return None
        return plain(" ".join(visible(self.lines[-1][1]).split()))

    @property
    def text(self) -> str:
        if self.code:
            return " ".join(line.strip() for _, line in self.lines)
        kept = self.lines[:-1] if self._has_basis() else self.lines
        return plain(" ".join(" ".join(visible(line).split()) for _, line in kept))


@dataclass(frozen=True)
class _ProseGroup:
    """The paragraphs under one heading line; `path` is its parent headings and itself."""

    line: int
    heading: str
    path: str
    paragraphs: tuple[_Paragraph, ...]


def _opens_with(text: str | None, prefix: str) -> bool:
    """Whether a fact opens with `prefix`, as written or after its list marker (`- `, `2. `)."""
    shown = plain(text or "")
    return shown.startswith(prefix) or LIST_ITEM.sub("", shown, count=1).startswith(prefix)


def _table_lines(tables: list[ReportTable], facts: list[Fact]) -> set[int]:
    """Physical lines a recognised table consumed: header, separator and every row."""
    cited = {f.fact_id: int(f.citations[0].locator.split()[-1]) for f in facts if f.citations}
    spans = [[cited[fid] for row in t.rows for fid in row.fact_ids if fid in cited] for t in tables]
    return {n for rows in spans if rows for n in range(min(rows) - 2, max(rows) + 1)}


def _prose_groups(lines: list[str], in_table: set[int]) -> list[_ProseGroup]:
    """Every non-blank line outside a table lands in a paragraph under its nearest heading.

    Each list item (with its wrapped lines) and each pipe line that no table consumed is a
    paragraph of its own, and a fenced block is one paragraph including its fences, so none is
    dropped or folded into its neighbour; `#1 risk` is text, not a heading.
    """
    groups: dict[int, list[_Paragraph]] = {}
    titles: dict[int, tuple[str, str]] = {0: ("Document", "Document")}
    parents: list[tuple[int, str]] = []
    key, code = 0, False
    pending: list[tuple[int, str]] = []

    def close() -> None:
        nonlocal pending
        if pending:
            groups.setdefault(key, []).append(_Paragraph(tuple(pending), code))
            pending = []

    for number, line in enumerate(lines, 1):
        found = heading_of(line)
        if code and found and found[0] == 2:
            close()  # An unclosed fence ends at the next section.
            code = False
        if code:
            if line.strip():  # A blank line inside a fence has nothing to quote.
                pending.append((number, line))
            if FENCE.match(line):
                close()
                code = False
        elif FENCE.match(line):
            close()
            pending, code = [(number, line)], True
        elif found:
            close()
            level, text = found
            text = text or "Untitled"
            while parents and parents[-1][0] >= level:
                parents.pop()
            parents.append((level, text))
            key = number
            titles[key] = (text, " > ".join(t for lv, t in parents if lv > 1) or text)
        elif not visible(line).strip() or number in in_table:
            close()
        elif line.startswith("|"):
            close()
            pending = [(number, line)]
            close()
        else:
            if LIST_ITEM.match(visible(line)):
                close()
            pending.append((number, line))
    close()
    return [_ProseGroup(k, *titles[k], tuple(p)) for k, p in groups.items()]


def _prose_labels(groups: list[_ProseGroup]) -> list[str]:
    """Distinct labels: the heading text, else its parent path, else the path with its line."""
    labels = []
    for group in groups:
        same = [g for g in groups if g.heading == group.heading]
        if len(same) == 1:
            labels.append(group.heading)
        elif len([g for g in same if g.path == group.path]) == 1:
            labels.append(group.path)
        else:
            labels.append(f"{group.path} (line {group.paragraphs[0].lines[0][0]})")
    return labels


def gap_limitations(raw: str) -> tuple[str, ...]:
    """One limitation per data row of each Gaps pipe table (cells joined by `; `) and one per
    blank-line-separated Gaps paragraph, in handoff order. HTML comments are hidden first and
    `###` lines only separate groups. A bare `None.` states no gap and is not carried. No Gaps
    section gives `()`; the handoff's own text is copied, nothing is added."""
    lines = hide_comments(physical_lines(raw), "gaps")
    if "## Gaps" in lines:
        levels = (2,)  # A `### Gaps` subsection elsewhere does not compete with the section.
    elif "### Gaps" in lines:
        levels = (3,)
    else:
        return ()
    found: list[str] = []
    paragraph: list[str] = []
    in_table = 0  # Pipe lines seen in the current table: the first two are header and separator.
    fenced = False  # Fenced code in a Gaps section is not a gap statement.

    def close() -> None:
        text = plain(" ".join(paragraph))
        if text and text.rstrip(".").casefold() != "none":
            found.append(text)
        paragraph.clear()

    for _, text in section(lines, "Gaps", levels):
        stripped = text.strip()
        if FENCE.match(text):
            close()
            fenced = not fenced
            in_table = 0
            continue
        if fenced:
            continue
        if stripped.startswith("|"):
            close()
            in_table += 1
            if in_table > 2:
                body = stripped[1:-1] if stripped.endswith("|") else stripped[1:]
                cells = [c.strip().replace(r"\|", "|") for c in re.split(r"(?<!\\)\|", body)]
                if any(plain(c) for c in cells):
                    found.append(plain("; ".join(cells)))
            continue
        in_table = 0
        if not stripped or heading_of(stripped) is not None:
            close()
        else:
            if LIST_ITEM.match(text):
                close()  # Each list item is its own limitation, without its marker.
                stripped = LIST_ITEM.sub("", text, count=1).strip()
            paragraph.append(stripped)
    close()
    return tuple(found)


def literal_module(
    module_id: str, raw: bytes
) -> tuple[ModuleView, Source, dict[str, tuple[str, str]]]:
    """Retain tables and wrapped prose with exact physical-line citations."""
    return _literal_view(module_id, raw)[:3]


def _literal_view(
    module_id: str, raw: bytes
) -> tuple[ModuleView, Source, dict[str, tuple[str, str]], dict[str, int]]:
    """`literal_module` plus the line of the heading that owns each table and prose entry."""
    digest = hashlib.sha256(raw).hexdigest()
    source, facts, tables, _ = literal_tables(module_id, raw, digest)
    raw_lines = physical_lines(raw.decode("utf-8"))
    lines = hide_comments(raw_lines, module_id)
    shown = hide_fenced(lines)  # A `#` line inside a fence is code, not a heading.
    headings = [(n, found[1]) for n, line in enumerate(shown, 1) if (found := heading_of(line))]
    metadata: dict[str, tuple[str, str]] = {}
    fact_map = {f.fact_id: f for f in facts}
    section_of: dict[str, int] = {}
    for i, table in enumerate(tables):
        first = fact_map[table.rows[0].fact_ids[0]].citations[0]
        number = int(first.locator.split()[-1])
        owner = next(((n, title) for n, title in reversed(headings) if n < number), None)
        if owner is None:
            raise ValueError(f"{module_id}: the table at line {number} is before the first heading")
        section_of[table.table_id], heading = owner
        tables[i] = table.model_copy(
            update={"title": heading + " — " + (table.row_header or "Table")}
        )
        metadata[table.table_id] = (heading, "table")
    owner_line = dict(section_of)
    groups = _prose_groups(lines, _table_lines(tables, facts))
    section_prose: dict[int, list[str]] = {}
    for group in groups:
        section_prose[group.line] = [p.text for p in group.paragraphs]
    for i, table in enumerate(tables):
        # The unit and limitation sentences of a table's own section travel with the table, so a
        # table route does not publish the numbers without them. The cited prose stays in Evidence.
        if sentences := section_prose.get(section_of[table.table_id]):
            tables[i] = table.model_copy(update={"limitation": " ".join(sentences)})
    for index, (group, heading) in enumerate(zip(groups, _prose_labels(groups), strict=True)):
        table_id = f"prose-{module_id}-{index}"
        rows = []
        for number, paragraph in enumerate(group.paragraphs):
            fact_id = f"{table_id}.r{number}.c0"
            facts.append(
                Fact(
                    fact_id=fact_id,
                    label=heading,
                    table_id=table_id,
                    row_id=f"r{number}",
                    field="c0",
                    text=paragraph.text,
                    value_class="source",
                    basis=(
                        paragraph.basis
                        or "Literal wrapped paragraph from the model-authored handoff; "
                        "no new analysis."
                    ),
                    citations=tuple(
                        Citation(
                            source_id=module_id,
                            source_sha256=digest,
                            locator=f"line {n}",
                            quote=raw_lines[n - 1],
                        )
                        for n, _ in paragraph.lines
                    ),
                )
            )
            rows.append(
                TableRow(
                    row_id=f"r{number}",
                    label=f"{heading} — paragraph {number + 1}",
                    fact_ids=(fact_id,),
                )
            )
        tables.append(
            ReportTable(
                table_id=table_id,
                title=heading,
                row_header="Paragraph",
                columns=(TableColumn(field="c0", label="Text"),),
                rows=tuple(rows),
            )
        )
        metadata[table_id] = (heading, "prose")
        owner_line[table_id] = group.line
    descriptor = next((m for m in modules() if m.module_id == module_id), None)
    if descriptor is None:
        raise ValueError(f"{module_id}: not a module in the registry")
    return (
        ModuleView(
            module_id=module_id,
            title=descriptor.title,
            aliases=descriptor.aliases,
            status="blocked" if blocked(raw.decode("utf-8")) else "candidate",
            artifact_sha256=digest,
            facts=tuple(facts),
            tables=tuple(tables),
            limitations=(
                (
                    "Literal checked analytical handoff, not native contract acceptance; "
                    "source qualifications and gaps remain."
                ),
                *gap_limitations(raw.decode("utf-8")),
            ),
        ),
        source,
        metadata,
        owner_line,
    )


BLOCKED_REASON = (
    "The call is withheld because the Committee decision reports its module status as Blocked."
)
_POSTURE_SECTIONS = ("Final Sizing Posture", "Portfolio posture")
_POSTURE_END = re.compile(r"\.(?=\s|$)|[,;:—–(]|\s+-(?=\s|$)")


@dataclass(frozen=True)
class _PostureOutcome:
    """What CP-6's handoff says about the call: the item shown, or why the call is withheld."""

    item: CallItem | None = None
    withheld: CallWithheld | None = None
    reason: str | None = None


def extract_call_value(heading: str, line: str, *, sizing: bool) -> str | None:
    """Extract a normalized CP-6 posture or bias value from one Findings sentence line."""
    if sizing and heading not in _POSTURE_SECTIONS:
        return None
    prefix = "Final Sizing Posture:" if sizing else "Final Action Bias:"
    clean = re.sub(r"[*_`]", "", line).lstrip()
    if not clean.startswith(prefix):
        return None
    value = _POSTURE_END.split(clean[len(prefix) :], maxsplit=1)[0]
    return " ".join(value.split())


def resolve_call_values(
    values: Sequence[str], *, choices: Collection[str]
) -> tuple[Literal["ok", "conflict", "unknown"], tuple[str, ...]]:
    """Deduplicate extracted CP-6 values in order and classify them against `choices`."""
    unique = tuple(dict.fromkeys(values))
    if not unique:
        raise ValueError("resolve_call_values requires at least one value")
    if len(unique) > 1:
        return "conflict", unique
    if unique[0] in choices:
        return "ok", (unique[0],)
    return "unknown", (unique[0],)


def _prose_facts_by_line(
    module: ModuleView, metadata: dict[str, tuple[str, str]]
) -> dict[int, tuple[Fact, int]]:
    return {
        int(citation.locator.split()[-1]): (fact, citation_index)
        for fact in module.facts
        if (meta := metadata.get(fact.table_id)) and meta[1] == "prose"
        for citation_index, citation in enumerate(fact.citations)
    }


def _find_posture_records(
    lines: list[tuple[str, int, str]],
    fact_by_line: dict[int, tuple[Fact, int]],
    *,
    portfolio: bool,
) -> tuple[bool, str, str, list[tuple[Fact, int, str]]] | None:
    for sizing in (portfolio, not portfolio):
        label = "Portfolio posture" if sizing else "Action bias"
        prefix = "Final Sizing Posture:" if sizing else "Final Action Bias:"
        records: list[tuple[Fact, int, str]] = []
        for title, number, line in lines:
            extracted = extract_call_value(title, line, sizing=sizing)
            if extracted is not None and (location := fact_by_line.get(number)):
                records.append((*location, extracted))
        if records:
            return sizing, label, prefix, records
    return None


def _portfolio_call(
    module: ModuleView | None,
    text: str,
    metadata: dict[str, tuple[str, str]],
    refs: dict[tuple[str, str], tuple[str, ...]],
    *,
    portfolio: bool = True,
) -> _PostureOutcome | None:
    """Copy the pathway's preferred written formulation, or state why the call is withheld."""
    if module is None or module.module_id != "CP-6" or module.status == "blocked":
        return None
    found = _find_posture_records(
        findings_sentence_lines(text),
        _prose_facts_by_line(module, metadata),
        portfolio=portfolio,
    )
    if found is None:
        prefix = "Final Sizing Posture:" if portfolio else "Final Action Bias:"
        return _PostureOutcome(
            withheld="no_posture",
            reason=f'The call is withheld because the Committee decision has no "{prefix}" line.',
        )
    sizing, label, prefix, records = found
    fact, citation_index, value = records[0]
    fact_id = fact.fact_id
    duplicate_paragraphs = (
        portfolio and sizing and any(other.fact_id != fact_id for other, _, _ in records)
    )
    choices = SIZING_POSTURES if sizing else METHOD_ACTION_BIASES
    status, values = resolve_call_values([item for _, _, item in records], choices=choices)
    if status == "conflict" and not duplicate_paragraphs:
        return _PostureOutcome(
            withheld="unknown_posture",
            reason=(
                f"The call is withheld because the Committee decision gives conflicting values "
                f'after "{prefix}": {", ".join(map(repr, values))}.'
            ),
        )
    # build_index adds C/S references in the order of the fact's citations.
    source_refs = tuple(
        ref for ref in refs.get((module.module_id, fact_id), ()) if ref.startswith(("C", "S"))
    )
    if duplicate_paragraphs or len(source_refs) != len(fact.citations):
        raise ValueError(
            "markdown_posture: one explicit terminal CP-6 posture with a citation required"
        )
    if status == "unknown":
        return _PostureOutcome(
            withheld="unknown_posture",
            reason=(
                f'The call is withheld because the Committee decision writes "{value[:80]}" after '
                f'"{prefix}", which is not one of the method\'s values: {", ".join(choices)}.'
            ),
        )
    return _PostureOutcome(
        item=CallItem(
            kind="fact",
            label=label,
            value_text=values[0],
            ref_id=source_refs[citation_index],
        )
    )


def _handoff_names(module_id: str, raw: bytes | None) -> Names:
    """The names a module's handoff writes in its tables; none for a module without one."""
    if raw is None:
        return Names({})
    lines = hide_comments(physical_lines(raw.decode()), module_id)
    return Names({module_id: table_texts(hide_fenced(lines))})


def _yield_observations(
    module: ModuleView, table: ReportTable, as_of: date, names: Names
) -> tuple[ModuleView, tuple[str, ...], tuple[_ChartPoint, ...]]:
    """Type explicit yield cells for the existing figure; retain the literal table unchanged. The
    figure and its table draw each instrument without a closing code (D216); facts keep it."""
    if (
        module.module_id not in {"CP-3", "CP-3D"}
        or table.row_header != "Instrument"
        or tuple(c.label for c in table.columns) != ("Maturity", "Price basis", "Yield, %")
    ):
        raise ValueError("markdown_yield: expected Instrument / Maturity / Price basis / Yield, %")
    facts = {f.fact_id: f for f in module.facts}
    tid = "chart-" + table.table_id
    values, rows, points = [], [], []
    seen = set()
    maturities: dict[str, str] = {}
    for index, row in enumerate(table.rows):
        maturity, basis, source = (facts[fid] for fid in row.fact_ids)
        if (
            maturity.status != "known"
            or maturity.text is None
            or date.fromisoformat(maturity.text).isoformat() != maturity.text
            or date.fromisoformat(maturity.text) <= as_of
            or basis.text not in {"Assume clean", "Assume dirty"}
        ):
            raise ValueError(
                "markdown_yield: future ISO maturity and explicit price assumption required"
            )
        if maturities.setdefault(row.label, maturity.text) != maturity.text:
            raise ValueError("markdown_yield: conflicting maturities for one instrument")
        key = (row.label, basis.text)
        if key in seen:
            raise ValueError(
                "markdown_yield: duplicate instrument/maturity/price-basis observation"
            )
        seen.add(key)
        amount = None
        decimals = None
        if source.status == "known":
            token = source.text or ""
            if len(token) > 64 or re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?", token) is None:
                raise ValueError(
                    "markdown_yield: yield must be a finite plain percentage-point token"
                )
            value = Decimal(token)
            # Decimal construction is exact; this is unit representation, not a yield calculation.
            amount = value.scaleb(-2, context=Context(prec=max(28, len(value.as_tuple().digits))))
            decimals = min(6, len(token.partition(".")[2]))
        fact_id = f"{tid}.r{index}.value"
        values.append(
            Fact(
                fact_id=fact_id,
                table_id=tid,
                row_id=f"r{index}",
                field="value",
                label=row.label,
                amount=amount,
                status=source.status,
                unit="PERCENT",
                period=as_of.isoformat(),
                decimals=decimals,
                citations=source.citations,
                limitation=source.limitation,
                basis=(
                    "Conditional model yield copied from Markdown; "
                    "percentage points / 100 for display, no repricing."
                ),
                value_class="source",
            )
        )
        category = f"{maturity.text} · {names.draw(row.label)}"
        rows.append(
            TableRow(row_id=f"r{index}", label=f"{category} · {basis.text}", fact_ids=(fact_id,))
        )
        points.append(_ChartPoint(series=basis.text, category=category, fact_id=fact_id))
    if len(seen) != 2 * len(maturities):
        raise ValueError(
            "markdown_yield: both price-basis rows required; retain missing yields as blanks"
        )
    if not any(f.amount is not None for f in values):
        raise ValueError(
            "markdown_yield: at least one numeric observation required; missing is not zero"
        )
    typed = ReportTable(
        table_id=tid,
        title="Conditional maturity yield numeric view",
        row_header="Observation",
        columns=(TableColumn(field="value", label="Yield, %"),),
        rows=tuple(rows),
    )
    updated = module.model_copy(
        update={"facts": (*module.facts, *values), "tables": (*module.tables, typed)}
    )
    points.sort(key=lambda p: (p.category, p.series))
    return updated, tuple(dict.fromkeys(p.series for p in points)), tuple(points)


def _token_decimals(token: str, chart_unit: str | None) -> int:
    """Places to show a copied source token: as many as it was written to, at most six.

    A `%` chart reads the token as a fraction (0.0725 is 7.25%), so two of its places are the
    percent scaling. A gap has no digits to show and keeps the class default.
    """
    written = len(found[1]) if (found := re.search(r"\.(\d+)", token)) else 0
    return min(6, max(0, written - 2) if chart_unit == "%" else written)


_OPEN_BUCKET = re.compile(r"\bthereafter\b", re.IGNORECASE)


def _categories_in_order(
    points: tuple[_ChartPoint, ...],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(the points' categories in the one period order, those of them it cannot place).

    `deploy_vii.period_order` decides: oldest fiscal year to latest, then YTD, LTM, pro forma and
    forecasts; a category it cannot read as a period keeps its authored place after the others.
    """
    return order_periods(tuple(dict.fromkeys(p.category for p in points)), str)


def _chronological(points: tuple[_ChartPoint, ...]) -> tuple[_ChartPoint, ...]:
    """The points with their categories in period order, whatever order the table was written in.

    Only the order of the points changes, never a value or label, and no point is dropped; within
    a category the authored order stays. Called only for a chart route's period (or maturity
    year) categories; `_undated_note` states the categories that could not be placed.
    """
    place = {category: i for i, category in enumerate(_categories_in_order(points)[0])}
    return tuple(sorted(points, key=lambda p: place[p.category]))


def _undated_note(points: tuple[_ChartPoint, ...]) -> str:
    """The sentence a figure owes for categories drawn outside the period order (`_strip_figure`
    states it under the chart, less the leading space); empty when every category was placed. A
    maturity ladder's open bucket (any category with the word `thereafter`: `Thereafter`,
    `2027 and thereafter`) is rightly last and is not such a gap."""
    unplaced = [c for c in _categories_in_order(points)[1] if not _OPEN_BUCKET.search(c)]
    if not unplaced:
        return ""
    return (
        " Drawn last, in the order written, because no period could be read from the label: "
        + ", ".join(unplaced)
        + "."
    )


def _is_money(route: MarkdownRoute) -> bool:
    """CP-1's money strips: their unit is the issuer's own currency, not fixed to US$m."""
    return route.module_id == "CP-1" and route.chart_unit == "US$m"


def _require_reporting_unit(
    facts: dict[str, Fact], row: TableRow, columns: list[str], column: str, route: MarkdownRoute
) -> str | None:
    """Refuse a number its own `Reporting unit` cell places in another unit than the chart's
    (a money strip takes `US$m` or a currency code and `m`); a table without that column makes no
    claim. Returns the unit stated. Nothing is converted or relabelled."""
    if "Reporting unit" not in columns:
        return None
    own = (facts[row.fact_ids[columns.index("Reporting unit")]].text or "").strip()
    if _is_money(route) and MONEY_UNIT.fullmatch(own):
        return own
    if own != route.chart_unit:
        raise ValueError(
            f"markdown_chart: {row.label} {column} is reported in {own or 'no unit'}, "
            f"not {route.chart_unit}; write `Not supplied: reported in <unit>`"
        )
    return own


def _figure_money(
    facts: dict[str, Fact],
    selected: list[TableRow],
    columns: list[str],
    route: MarkdownRoute,
) -> str | None:
    """The one money unit a figure's stated cells give (a figure is one unit); with none stated,
    the one unit its rows' Reporting unit cells give; None when neither names one."""
    stated: dict[str, str] = {}
    for row in selected:
        for column in route.value_columns:
            source = facts[row.fact_ids[columns.index(column)]]
            token = source.text or ""
            if source.amount is not None or source.status != "known" or is_gap(token):
                continue
            own = _require_reporting_unit(facts, row, columns, column, route)
            if own is not None:
                stated.setdefault(own, f"{row.label} {column}")
    if len(stated) > 1:
        raise ValueError(
            "markdown_chart: a figure states one unit, but "
            + " and ".join(f"{where} is in {unit}" for unit, where in stated.items())
        )
    if stated or "Reporting unit" not in columns:
        return next(iter(stated), None)
    rows = {
        (facts[row.fact_ids[columns.index("Reporting unit")]].text or "").strip()
        for row in selected
    }
    return rows.pop() if len(rows) == 1 and MONEY_UNIT.fullmatch(next(iter(rows))) else None


NO_UNIT = "unit not stated"  # stands in only while a figure with no unit is built; see _unitless


def _unitless(figure: Figure) -> Figure:
    """The figure as built with `NO_UNIT`, drawn with no unit: a chart's unit and its table twin's
    scale may both be absent, so none is stated rather than one assumed."""
    twin = figure.chart.table_twin.model_copy(update={"scale": None})
    chart = figure.chart.model_copy(update={"unit": None, "table_twin": twin})
    return figure.model_copy(update={"chart": chart})


type _StripSpec = tuple[str, str, str, tuple[str, ...], tuple[_ChartPoint, ...], UnitClass]


def _strip_figure(
    block_id: str,
    module: ModuleView,
    refs: Mapping[tuple[str, str], tuple[str, ...]],
    fig_id: str,
    spec: _StripSpec,
) -> Figure:
    """One figure of a chart strip from its (module, title, unit, series, points, unit class).

    The table twin's note carries `_undated_note`: the shell draws that note under the chart,
    where it draws the summary only for a figure set beside a table."""
    _, title, unit, series, points, unit_class = spec
    figure = _figure_of_points(
        block_id,
        module,
        refs,
        fig_id=fig_id,
        title=title,
        kind="grouped" if fig_id in {"S.4", "RV.1"} else "line",
        unit_class=unit_class,
        unit=unit or NO_UNIT,
        series=series,
        points=points,
        placement="above",
        summary=(
            "Exact selected handoff/Model observations. Dates, definitions and "
            "limitations remain in the source evidence; gaps are not zero."
        ),
    )
    figure = _figure_with_note(figure, _undated_note(points).strip())
    return figure if unit else _unitless(figure)


def _headed_route(
    route: MarkdownRoute, module: ModuleView, meta: dict[str, tuple[str, str]]
) -> MarkdownRoute:
    """A CP-1 leverage or interest-cover route reads the adjusted names when its table is headed
    with them (an issuer that states only an adjusted EBITDA), so the strip is labelled with
    them; a table headed with neither set, or a mix, is left to the selector's own refusal."""
    twin = tuple(ADJUSTED_TWIN.get(c, "") for c in route.value_columns)
    if route.kind != "chart" or route.module_id != "CP-1" or "" in twin:
        return route
    for table in module.tables:
        labels = {c.label for c in table.columns}
        headed = meta[table.table_id] == (route.heading, "table") and set(twin) <= labels
        if headed and not set(route.value_columns) & labels:
            return route.model_copy(update={"value_columns": twin})
    return route


def _handoff_money(raw: bytes | None) -> str | None:
    """The money unit the handoff's statement tables state (`US$m`, `GBPm`); None when they state
    no single currency, so nothing is assumed."""
    return None if raw is None else money_unit(raw.decode())


def _numeric_observations(
    module: ModuleView,
    table: ReportTable,
    route: MarkdownRoute,
    money: str | None = None,
    names: Names | None = None,
) -> tuple[ModuleView, tuple[str, ...], tuple[_ChartPoint, ...], str]:
    """Copy explicitly selected cells into the existing charts without calculating finance. With
    `names`, series and categories are drawn without a closing code (D216); selectors, facts and
    ordering use the written text."""
    columns = [column.label for column in table.columns]
    labels = [row.label for row in table.rows]
    if (
        len(set(columns)) != len(columns)
        or len(set(labels)) != len(labels)
        or len(set(route.value_columns)) != len(route.value_columns)
        or len(set(route.row_labels)) != len(route.row_labels)
        or not set(route.value_columns) <= set(columns)
        or not set(route.row_labels) <= set(labels)
    ):
        raise ValueError("markdown_chart: unique source rows and columns must match selectors")
    selected = [row for row in table.rows if not route.row_labels or row.label in route.row_labels]
    facts = {fact.fact_id: fact for fact in module.facts}
    figure_unit = _figure_money(facts, selected, columns, route) if _is_money(route) else None
    # A money figure with no stated cell takes the handoff's money unit, else no unit.
    label_unit = (figure_unit or money or "") if _is_money(route) else route.chart_unit or ""
    tid = "chart-" + route.block_id + "-" + str(route.figure_id)
    values: list[Fact] = []
    rows: list[TableRow] = []
    points: list[_ChartPoint] = []
    draw = (names or Names({})).draw
    for row in selected:
        for column in route.value_columns:
            source = facts[row.fact_ids[columns.index(column)]]
            if re.search(r"per\s+share|USD\s*/\s*share|million.*shares", row.label, re.IGNORECASE):
                raise ValueError(
                    "markdown_chart: share/per-share quantities are not monetary totals"
                )
            amount = source.amount
            missing = source.status != "known"
            if amount is not None or module.module_id == "CP-MODEL":
                expected, scale = CHART_TYPED[route.chart_unit or ""]
                if (
                    source.unit != expected
                    or source.scale != scale
                    or (expected == "MILLIONS" and source.currency != "USD")
                    or (amount is not None and not amount.is_finite())
                ):
                    raise ValueError("markdown_chart: typed source unit/currency differs")
            else:
                token = source.text or ""
                missing = missing or is_gap(token)
                if not missing:
                    _require_reporting_unit(facts, row, columns, column, route)
                    if len(token) > 64 or not SOURCE_NUMBER.fullmatch(token):
                        raise ValueError(
                            "markdown_chart: selected value must be an exact finite number "
                            "or explicit gap"
                        )
                    amount = source_decimal(token)
            series, category = (
                (row.label, column)
                if route.orientation == "period-columns"
                else (column, row.label)
            )
            if module.module_id == "CP-MODEL":
                points.append(_ChartPoint(series=series, category=category, fact_id=source.fact_id))
                continue
            fid = f"{tid}.r{len(values)}.value"
            values.append(
                Fact(
                    fact_id=fid,
                    table_id=tid,
                    row_id=f"r{len(values)}",
                    field="value",
                    label=source.label,
                    amount=amount,
                    status="missing" if missing else "known",
                    unit=CHART_TYPED[route.chart_unit or ""][0],
                    scale=CHART_TYPED[route.chart_unit or ""][1],
                    currency=(
                        _currency_of(figure_unit or money or None) if _is_money(route) else "USD"
                    )
                    if route.chart_unit == "US$m"
                    else None,
                    period=category,
                    decimals=source.decimals
                    if source.amount is not None
                    else _token_decimals(source.text or "", route.chart_unit),
                    citations=source.citations,
                    limitation=(source.limitation or source.text or "Missing source observation")
                    if missing
                    else source.limitation,
                    basis=source.basis
                    or "Exact selected handoff value; no new financial calculation.",
                    value_class=source.value_class,
                    calculation_id=source.calculation_id,
                    calculation_status=source.calculation_status,
                    formula=source.formula,
                    denominator=source.denominator,
                )
            )
            label = f"{draw(series)} · {draw(category)}"
            rows.append(TableRow(row_id=f"r{len(rows)}", label=label, fact_ids=(fid,)))
            points.append(_ChartPoint(series=series, category=category, fact_id=fid))
    if not points:
        raise ValueError("markdown_chart: no selected observations")
    chronological = tuple(
        replace(p, series=draw(p.series), category=draw(p.category))
        for p in _chronological(tuple(points))
    )
    all_series = tuple(dict.fromkeys(draw(p.series) for p in points))
    if module.module_id == "CP-MODEL":
        return module, all_series, chronological, label_unit
    typed = ReportTable(
        table_id=tid,
        title=route.label or table.title,
        row_header="Observation",
        columns=(TableColumn(field="value", label=label_unit or "Value"),),
        rows=tuple(rows),
    )
    return (
        module.model_copy(
            update={"facts": (*module.facts, *values), "tables": (*module.tables, typed)}
        ),
        all_series,
        chronological,
        label_unit,
    )


def require_issuer(run: Run, aliases: tuple[str, ...], module_id: str, lines: list[str]) -> None:
    """The handoff's title or Request section must name the run's issuer."""
    names = (run.issuer_name, *aliases, run.issuer_id)
    request = "\n".join(line for _, line in section(lines, "Request"))
    # Each declaration is matched alone: joined, whitespace folding would let the title end and
    # the Request start assemble one name ("Ford" + "Otosan").
    if not any(names_issuer(declaration, names) for declaration in (lines[0], request)):
        raise ValueError(
            "markdown_issuer: handoff title or Request must identify the selected issuer: "
            + module_id
        )


def _section_sentences(bound: tuple[Binding, ...], modules: list[ModuleView]) -> tuple[str, ...]:
    """Unit and limitation sentences written beside the bound tables in their handoff sections."""
    tables = {(m.module_id, t.table_id): t for m in modules for t in m.tables}
    found = (tables.get((e.fact_coord.module_id, str(e.fact_coord.table_id))) for e in bound)
    return tuple(dict.fromkeys(t.limitation for t in found if t is not None and t.limitation))


def _registers(
    bound: tuple[Binding, ...],
    modules: list[ModuleView],
    refs: Mapping[tuple[str, str], tuple[str, ...]],
) -> list[_Slot]:
    """One register per whole table, and one per route for the rows a route selected.

    A partial selection binds each selected row separately; rows of one table that share a
    label are one register, so a route's rows are one tab and tab labels stay distinct.
    """
    by_module = {m.module_id: m for m in modules}
    slots: list[_Slot] = []
    merged: dict[tuple[str, str | None, str], int] = {}
    for entry in bound:
        coord = entry.fact_coord
        slot = _slot(entry, by_module[coord.module_id], refs)
        key = (coord.module_id, coord.table_id, slot.label)
        if coord.row_id is None or key not in merged:
            merged[key] = len(slots)
            slots.append(slot)
        else:
            held = slots[merged[key]]
            slots[merged[key]] = replace(held, rows=held.rows + slot.rows)
    return slots


EXECUTION_WORDS = {
    "live-provider": (
        "Produced by a live model run and accepted by the CP-OS check; "
        "not native contract acceptance."
    ),
    "retained-response-replay": "Replayed from a retained response; no new model call was made.",
    "host-session": "Produced in a host session and accepted by the CP-OS check.",
    "synthetic": "Synthetic test content, not issuer analysis.",
}


def coverage_record(
    module_views: list[ModuleView],
    metadata: dict[str, dict[str, tuple[str, str]]],
    owner_lines: dict[str, dict[str, int]],
    entries: dict[str, list[Binding]],
    source_of: dict[tuple[str, str], str],
) -> dict[str, Any]:
    """Where each handoff table and prose section went: every block its rows were bound to, in
    binding order (`evidence` for rows no route took). A chart route binds a typed copy of its
    table; `source_of` maps the copy's id back to the source table. CP-MODEL is derived from
    CP-1/CP-2 and has no handoff lines, so it is not in the record."""
    modules: dict[str, list[dict[str, Any]]] = {}
    for module in (m for m in module_views if m.module_id in owner_lines):
        lines = owner_lines[module.module_id]
        modules[module.module_id] = [
            {
                "id": t.table_id,
                "heading": metadata[module.module_id][t.table_id][0],
                "kind": metadata[module.module_id][t.table_id][1],
                "line": lines[t.table_id],
                "blocks": list(
                    dict.fromkeys(
                        b.block_id
                        for b in entries[module.module_id]
                        if source_of.get((module.module_id, b.fact_coord.table_id or ""))
                        == t.table_id
                        or b.fact_coord.table_id == t.table_id
                    )
                ),
            }
            for t in module.tables
            if t.table_id in lines  # a typed chart table repeats its source table's section
        ]
    return {"schema": "delivery-coverage/1", "modules": modules}


def _headings_with_content(raw: str, name: str) -> list[tuple[int, str, bool, bool]]:
    """Each heading line of level two or deeper (outside fences and comments) with content before
    the next heading of any level, as (line, text, has non-table content, has table lines). A
    line inside a fence is content; a pipe line followed by a separator line, as the reader reads
    them, is a table."""
    found: dict[int, tuple[str, bool, bool]] = {}
    current: tuple[int, str] | None = None
    fenced = False
    run: list[str] = []

    def separator(text: str) -> bool:
        row = table_row(text)
        return row is not None and TABLE_SEPARATOR.fullmatch(row) is not None

    def flush() -> None:
        nonlocal run
        if current is not None and run:
            is_table = any(separator(nxt) for nxt in run[1:])
            text, prose, tabular = found.get(current[0], (current[1], False, False))
            found[current[0]] = (text, prose or not is_table, tabular or is_table)
        run = []

    for number, line in enumerate(hide_comments(physical_lines(raw), name), 1):
        head = heading_of(line)
        if fenced and head and head[0] == 2:
            fenced = False
        if not fenced and table_row(line) is not None:
            run.append(line)
            continue
        flush()
        if FENCE.match(line):
            fenced = not fenced
        elif not fenced and head:
            current = (number, head[1]) if head[0] >= 2 else None
            continue
        elif not (line if fenced else visible(line)).strip():
            continue
        if current is not None:
            text, _, tabular = found.get(current[0], (current[1], False, False))
            found[current[0]] = (text, True, tabular)
    flush()
    return [(n, t, p, b) for n, (t, p, b) in found.items()]


def check_coverage(raw_by_module: dict[str, str], record: dict[str, Any]) -> None:
    """Refuse a delivery in which a handoff section with content lacks a prose entry (for its
    non-table content) or a table entry (for its tables) at its heading line."""
    for module_id, raw in raw_by_module.items():
        presented = {(e["line"], e["kind"]) for e in record["modules"].get(module_id, [])}
        for number, heading, prose, tabular in _headings_with_content(raw, module_id):
            for kind, needed in (("prose", prose), ("table", tabular)):
                if needed and (number, kind) not in presented:
                    raise ValueError(
                        f"delivery_coverage: {module_id} line {number} {heading} "
                        f"is not presented ({kind})"
                    )


@dataclass
class _Build:
    """The mutable state `markdown_files` accumulates while it loads and routes the handoffs."""

    module_views: list[ModuleView] = field(default_factory=list)
    sources: list[Source] = field(default_factory=list)
    metadata: dict[str, dict[str, tuple[str, str]]] = field(default_factory=dict)
    files: dict[str, bytes] = field(default_factory=dict)
    owner_lines: dict[str, dict[str, int]] = field(default_factory=dict)
    entries: dict[str, list[Binding]] = field(default_factory=dict)
    used: set[tuple[str, str]] = field(default_factory=set)
    source_of: dict[tuple[str, str], str] = field(default_factory=dict)  # chart copy -> its table
    yield_charts: dict[str, tuple[str, tuple[str, ...], tuple[_ChartPoint, ...]]] = field(
        default_factory=dict
    )
    strip_charts: dict[str, dict[str, _StripSpec]] = field(default_factory=dict)


def _check_layout_blocks(request: DeliveryRequest, layout: MarkdownLayout, preset: Pathway) -> None:
    """The layout's blocks and routes must name the pathway's blocks and the supplied modules."""
    if len(set(layout.blocks)) != len(layout.blocks) or not set(layout.blocks) <= set(
        preset.blocks
    ):
        raise ValueError("markdown_layout: unique blocks must belong to the selected pathway")
    if {route.block_id for route in layout.routes} != set(layout.blocks):
        raise ValueError("markdown_layout: every requested block needs explicit handoff routes")
    if any(
        (
            r.module_id not in request.handoffs
            and not (r.module_id == "CP-MODEL" and request.model is not None)
        )
        or r.block_id not in layout.blocks
        for r in layout.routes
    ):
        raise ValueError("markdown_layout: routes must name supplied modules and selected blocks")


def _check_layout_kinds(layout: MarkdownLayout) -> None:
    """Literal presentation takes table and prose blocks and whole tables; strips take charts."""
    if any(
        _spec_of(block_id).kind not in {"dense", "prose", "keyvalue", "period_grid"}
        and block_id not in {"yield-against-maturity", *STRIP_FIGURES}
        for block_id in layout.blocks
    ):
        raise ValueError("markdown_layout: literal presentation supports table and prose blocks")
    if any(
        route.kind in {"table", "chart"}
        and (route.prefix is not None or _spec_of(route.block_id).kind == "prose")
        for route in layout.routes
    ):
        raise ValueError("markdown_layout: preserve complete table columns in a table block")
    if any(
        route.kind != "chart"
        and route.block_id in STRIP_FIGURES
        and route.block_id != "yield-against-maturity"
        for route in layout.routes
    ):
        raise ValueError("markdown_layout: a chart strip block takes only chart routes")


def _load_handoff(
    request: DeliveryRequest, base: Path, layout: MarkdownLayout, module_id: str
) -> tuple[ModuleView, Source, dict[str, tuple[str, str]], dict[str, int], bytes]:
    """One handoff read, hash-checked and made into its literal view with its execution words."""
    spec = request.handoffs[module_id]
    raw = (base / spec.path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != spec.sha256:
        raise ValueError(f"Changed handoff: {module_id}")
    require_issuer(request.run, layout.issuer_aliases, module_id, physical_lines(raw.decode()))
    module, source, meta, lines = _literal_view(module_id, raw)
    words: tuple[str, ...] = ()
    if request.module_execution is not None:
        if module_id not in request.module_execution:
            raise ValueError(f"module_execution: no execution named for {module_id}")
        words = (EXECUTION_WORDS[request.module_execution[module_id]],)
    if module_id in request.module_compaction:
        words = (*words, compaction_line(request.module_compaction[module_id]))
    if words:
        module = module.model_copy(update={"limitations": (*words, *module.limitations)})
    return module, source, meta, lines, raw


def _load_handoffs(request: DeliveryRequest, base: Path, layout: MarkdownLayout) -> _Build:
    """Every supplied handoff as a literal module view, in the request's order."""
    build = _Build()
    for module_id in request.handoffs:
        module, source, meta, lines, raw = _load_handoff(request, base, layout, module_id)
        build.owner_lines[module_id] = lines
        build.module_views.append(module)
        build.sources.append(source)
        build.metadata[module_id] = meta
        build.files[module_id + ".md"] = raw
    return build


def _mark_audit(request: DeliveryRequest, build: _Build) -> None:
    """Each module carries the audit marker the audit handoff writes for it."""
    audit_lines = physical_lines(build.files.get(f"{AUDIT_MODULE}.md", b"").decode())
    tagged = hide_comments(audit_lines, AUDIT_MODULE, strip_inline=False)
    visible = hide_comments(audit_lines, AUDIT_MODULE)
    audit_lines = [
        tag if tag.startswith("<!-- table-id: ") else line
        for tag, line in zip(tagged, visible, strict=True)
    ]
    markers = audit_markers(
        build.module_views,
        module_names(request.run.pathway),
        hide_fenced(audit_lines),
    )
    build.module_views = [
        m.model_copy(update={"audit_marker": markers[m.module_id]}) if m.module_id in markers else m
        for m in build.module_views
    ]


def _add_model(request: DeliveryRequest, base: Path, layout: MarkdownLayout, build: _Build) -> None:
    """Publish CP-MODEL from the annual CP-1 and current CP-2 handoffs when one is requested."""
    if request.model is None:
        return
    if not {"CP-1", "CP-2"} <= set(request.handoffs) or "CP-MODEL" in request.handoffs:
        raise ValueError("markdown_model: annual CP-1 and current CP-2 handoffs required")
    inputs = model_inputs(request.model, request.handoffs)
    publication = build_model(
        request.run,
        inputs,
        {k: (base / v.path).read_bytes() for k, v in inputs.items()},
        request.model,
        layout.issuer_aliases,
    )
    build.module_views.append(publication.module)
    build.sources.extend(publication.sources)
    build.files.update(publication.files)
    build.metadata["CP-MODEL"] = {t.table_id: (t.title, "table") for t in publication.module.tables}


def _add_extra_files(request: DeliveryRequest, base: Path, build: _Build) -> None:
    """The comparison pack, published unchanged, once it still matches its hash."""
    if request.changes is None:
        return
    pack = (base / request.changes.path).read_bytes()
    if hashlib.sha256(pack).hexdigest() != request.changes.sha256:
        raise ValueError("Changed comparison pack: changes.json")
    build.files["changes.json"] = pack


def _add_forecast(request: DeliveryRequest, build: _Build) -> None:
    """The forecast files, from CP-2G when it was supplied and CP-1 otherwise."""
    if not request.forecast:
        return
    if "CP-1" not in request.handoffs:
        raise ValueError("markdown_forecast: a CP-1 handoff is required")
    origin = "CP-2G" if "CP-2G" in request.handoffs else "CP-1"
    build.files.update(
        model_files(
            build.files["CP-1.md"], build.files[f"{origin}.md"], origin, history=request.history
        )
    )


def _select_table(
    module: ModuleView, route: MarkdownRoute, meta: dict[str, tuple[str, str]]
) -> ReportTable:
    """The one table the route names, or the selector's refusal."""
    tables = [
        t
        for t in module.tables
        if meta[t.table_id] == (route.heading, "table" if route.kind == "chart" else route.kind)
        and (route.table_header is None or t.row_header == route.table_header)
        and (route.kind != "chart" or set(route.value_columns) <= {c.label for c in t.columns})
    ]
    if len(tables) != 1:
        raise ValueError(
            f"markdown_selector: expected one "
            f"{route.module_id}/{route.heading}/{route.table_header}"
        )
    return tables[0]


def _select_rows(
    module: ModuleView, table: ReportTable, route: MarkdownRoute, used: set[tuple[str, str]]
) -> list[TableRow]:
    """The table's rows not yet drawn that the route's prefix selects."""
    facts = {f.fact_id: f for f in module.facts}
    selected = [
        r
        for r in table.rows
        if all((module.module_id, fid) not in used for fid in r.fact_ids)
        and (route.prefix is None or _opens_with(facts[r.fact_ids[0]].text, route.prefix))
    ]
    if not selected and route.kind != "chart":
        raise ValueError(f"markdown_selector: no unused content for {route.heading}")
    return selected


def _adopt_typed(
    build: _Build, module: ModuleView, updated: ModuleView, table: ReportTable, route: MarkdownRoute
) -> str:
    """Replace the module by its copy carrying the typed chart table; return that table's id."""
    build.module_views[build.module_views.index(module)] = updated
    typed = updated.tables[-1]
    build.source_of[(module.module_id, typed.table_id)] = table.table_id
    build.metadata[module.module_id][typed.table_id] = (route.heading, "chart")
    return typed.table_id


def _route_chart(
    build: _Build, module: ModuleView, table: ReportTable, route: MarkdownRoute
) -> None:
    """A chart route: type its cells for one figure of the block's strip."""
    if route.figure_id not in STRIP_FIGURES.get(route.block_id, ()):
        raise ValueError("markdown_chart: figure does not belong to this pathway block")
    figure_specs = build.strip_charts.setdefault(route.block_id, {})
    if route.figure_id in figure_specs:
        raise ValueError("markdown_chart: exactly one selector per figure")
    raw = build.files.get(module.module_id + ".md")
    money = _handoff_money(raw) if _is_money(route) else None
    names = _handoff_names(module.module_id, raw)
    updated, series, points, label_unit = _numeric_observations(module, table, route, money, names)
    if module.module_id != "CP-MODEL":
        table_id = _adopt_typed(build, module, updated, table, route)
        build.entries[module.module_id].append(
            Binding(
                fact_coord=FactCoord(module_id=module.module_id, table_id=table_id),
                block_id=route.block_id,
                cell_slot=route.figure_id,
                unit_class=CHART_UNITS[route.chart_unit or ""],
            )
        )
        build.used.update((module.module_id, point.fact_id) for point in points)
    figure_specs[route.figure_id] = (
        module.module_id,
        route.label or table.title,
        label_unit,
        series,
        points,
        CHART_UNITS[route.chart_unit or ""],
    )


def _route_yield(
    build: _Build, as_of: date, module: ModuleView, table: ReportTable, route: MarkdownRoute
) -> None:
    """The yield-against-maturity route: one complete source table typed for its line figure."""
    if route.kind != "table" or route.block_id in build.yield_charts:
        raise ValueError("markdown_yield: exactly one complete source table required")
    names = _handoff_names(module.module_id, build.files.get(module.module_id + ".md"))
    updated, series, points = _yield_observations(module, table, as_of, names)
    table_id = _adopt_typed(build, module, updated, table, route)
    build.entries[module.module_id].append(
        Binding(
            fact_coord=FactCoord(module_id=module.module_id, table_id=table_id),
            block_id=route.block_id,
            cell_slot="conditional-yield",
            unit_class="percent",
        )
    )
    build.used.update((module.module_id, p.fact_id) for p in points)
    build.yield_charts[route.block_id] = (module.module_id, series, points)


def _route_table(
    build: _Build,
    module: ModuleView,
    table: ReportTable,
    route: MarkdownRoute,
    selected: list[TableRow],
) -> None:
    """A table or prose route: bind the whole table, or each selected row on its own."""
    entries = build.entries[module.module_id]
    groups = [None] if len(selected) == len(table.rows) else [r.row_id for r in selected]
    for row_id in groups:
        entries.append(
            Binding(
                fact_coord=FactCoord(
                    module_id=module.module_id, table_id=table.table_id, row_id=row_id
                ),
                block_id=route.block_id,
                cell_slot=f"{module.module_id}-{len(entries)}",
                unit_class=("amount" if table.table_id == "history" else "multiple")
                if module.module_id == "CP-MODEL" and table.table_id in {"history", "ratios"}
                else "text",
                label=route.label or table.title,
            )
        )
    build.used.update((module.module_id, fid) for r in selected for fid in r.fact_ids)


def _route_all(request: DeliveryRequest, layout: MarkdownLayout, build: _Build) -> None:
    """Bind every planned route to its handoff content, then the rest to the evidence block."""
    build.entries = {m.module_id: [] for m in build.module_views}
    for planned in layout.routes:
        module = next(m for m in build.module_views if m.module_id == planned.module_id)
        route = _headed_route(planned, module, build.metadata[module.module_id])
        table = _select_table(module, route, build.metadata[module.module_id])
        selected = _select_rows(module, table, route, build.used)
        if route.kind == "chart":
            _route_chart(build, module, table, route)
        elif route.block_id == "yield-against-maturity":
            _route_yield(build, request.run.as_of, module, table, route)
        else:
            _route_table(build, module, table, route, selected)
    _bind_remaining(build)


def _bind_remaining(build: _Build) -> None:
    """Rows no route used go to the evidence block."""
    for module in build.module_views:
        entries = build.entries[module.module_id]
        for table in module.tables:
            remaining = [
                r
                for r in table.rows
                if all((module.module_id, fid) not in build.used for fid in r.fact_ids)
            ]
            groups = [None] if len(remaining) == len(table.rows) else [r.row_id for r in remaining]
            for row_id in groups:
                entries.append(
                    Binding(
                        fact_coord=FactCoord(
                            module_id=module.module_id, table_id=table.table_id, row_id=row_id
                        ),
                        block_id="evidence",
                        cell_slot=f"{module.module_id}-{len(entries)}",
                        unit_class="text",
                    )
                )


@dataclass(frozen=True)
class _BlockContext:
    """What every block of the report is composed from."""

    layout: MarkdownLayout
    build: _Build
    view: View
    refs: dict[tuple[str, str], tuple[str, ...]]


def _module_view(build: _Build, module_id: str) -> ModuleView:
    return next(m for m in build.module_views if m.module_id == module_id)


def _strip_block(ctx: _BlockContext, block_id: str, title: str) -> Block:
    """A chart strip block: every requested figure, or the refusal naming the gap."""
    specs = ctx.build.strip_charts.get(block_id, {})
    if set(specs) != set(STRIP_FIGURES[block_id]):
        raise ValueError(
            "markdown_chart: supply every requested strip figure, preserving explicit gaps"
        )
    figures = [
        _strip_figure(
            block_id,
            _module_view(ctx.build, specs[fig_id][0]),
            ctx.refs,
            fig_id,
            specs[fig_id],
        )
        for fig_id in STRIP_FIGURES[block_id]
    ]
    return Block(
        block_id=block_id,
        title=title,
        kind="chart",
        owner=" · ".join(dict.fromkeys(spec[0] for spec in specs.values())),
        state="populated",
        full_analysis_route=next(iter(specs.values()))[0],
        width="full",
        figures=tuple(figures),
    )


def _yield_block(ctx: _BlockContext, block_id: str, title: str, owner: str) -> Block:
    """The yield-against-maturity block: its one line figure."""
    if block_id not in ctx.build.yield_charts:
        raise ValueError("markdown_chart: explicit numeric selectors required for each figure")
    module_id, series, points = ctx.build.yield_charts[block_id]
    figure = _figure_of_points(
        block_id,
        _module_view(ctx.build, module_id),
        ctx.refs,
        fig_id="RV.1",
        title="Conditional maturity yield by note maturity",
        kind="line",
        unit_class="percent",
        unit="%",
        series=series,
        points=points,
        placement="above",
        summary=(
            "Separate clean/dirty assumptions; categorical note maturities, not an "
            "observed or fitted curve. Raw values remain in the source table; labels use "
            "at most six decimal places."
        ),
    )
    return Block(
        block_id=block_id,
        title=title,
        kind="chart",
        owner=owner,
        state="populated",
        full_analysis_route=module_id,
        width="full",
        figures=(figure,),
    )


def _table_block(
    ctx: _BlockContext,
    block_spec: _Spec,
    bound: tuple[Binding, ...],
    owner: str,
    labels: tuple[str, ...],
) -> Block:
    """A register block: the first slot as the block's table and the others as tabs."""
    slots = _registers(bound, ctx.build.module_views, ctx.refs)
    primary, *further = slots
    tabs = tuple(
        BlockTab(label=s.label, row_header=s.row_header, columns=s.columns, rows=s.rows)
        for s in further
    )
    return Block(
        block_id=bound[0].block_id,
        title=block_spec.title,
        kind=block_spec.kind,
        owner=owner,
        state="populated",
        full_analysis_route=bound[0].fact_coord.module_id,
        width="full",
        row_header=primary.row_header,
        columns=primary.columns,
        rows=primary.rows,
        note=" · ".join(
            dict.fromkeys([*labels, *_section_sentences(bound, ctx.build.module_views)])
        )
        or None,
        tab_label=primary.label if tabs else None,
        tabs=tabs,
    )


def _block(ctx: _BlockContext, block_id: str) -> Block:
    """One block of the report, composed from the bindings routed to it."""
    bound = tuple(
        e for items in ctx.build.entries.values() for e in items if e.block_id == block_id
    )
    if not bound and block_id not in ctx.build.strip_charts:
        raise ValueError(f"markdown_content: selected block has no handoff content: {block_id}")
    block_spec = _spec_of(block_id)
    labels = tuple(
        dict.fromkeys(r.label for r in ctx.layout.routes if r.block_id == block_id and r.label)
    )
    owner = " · ".join(dict.fromkeys(e.fact_coord.module_id for e in bound))
    if block_spec.kind == "chart":
        if block_id in ctx.build.strip_charts:
            return _strip_block(ctx, block_id, block_spec.title)
        return _yield_block(ctx, block_id, block_spec.title, owner)
    if block_spec.kind == "prose":
        return Block(
            block_id=block_id,
            title=block_spec.title,
            kind="prose",
            owner=owner,
            state="populated",
            full_analysis_route=bound[0].fact_coord.module_id,
            width="full",
            lines=_prose_lines(bound, ctx.view, ctx.refs),
            note=" · ".join(labels) or None,
        )
    return _table_block(ctx, block_spec, bound, owner, labels)


def _call_band(
    request: DeliveryRequest,
    build: _Build,
    refs: dict[tuple[str, str], tuple[str, ...]],
    pathway: Pathway,
) -> tuple[tuple[CallItem, ...], CallWithheld | None, str | None]:
    """The call band, CP-6's written posture over it, and why the call is withheld if it is."""
    call, withheld = _call({m.module_id: m for m in build.module_views}, pathway)
    cp6 = next((m for m in build.module_views if m.module_id == "CP-6"), None)
    posture = _portfolio_call(
        cp6,
        build.files.get("CP-6.md", b"").decode(),
        build.metadata.get("CP-6", {}),
        refs,
        portfolio=pathway.id == "portfolio_decision",
    )
    reason: str | None = None
    if posture is not None and posture.item is not None:
        call, withheld = (posture.item,), None
    elif posture is not None:
        withheld, reason = posture.withheld, posture.reason
    elif cp6 is not None and cp6.status == "blocked":
        withheld, reason = "blocked", BLOCKED_REASON
    if reason is not None:
        call = (CallItem(kind="na", label="Assessment", value_text="Call withheld"),)
    if "CP-6" not in request.handoffs:
        withheld, reason = "not_requested", None
    return call, withheld, reason


def _delivery_record(request: DeliveryRequest, layout: MarkdownLayout) -> dict[str, object]:
    """The receipt's record of what the delivery is and what it published."""
    record: dict[str, object] = {
        "kind": "literal_handoff_delivery",
        "scope": " ".join(
            filter(None, (layout.scope, writers_sentence(request.module_writer, request.handoffs)))
        ),
        "analytical_runtime_executed": False,
        "cp_model_published": request.model is not None,
        **({"cp_forecast_published": True} if request.forecast else {}),
        "excel_output": False,
    }
    if request.signal_authority_schema is not None:
        record["signal_authority_schema"] = request.signal_authority_schema
    if request.signal_authority is not None:
        record["signal_authority"] = request.signal_authority
    return record


def markdown_files(request: DeliveryRequest, base: Path) -> dict[str, bytes]:
    """Select literal source sections into the existing requested pathway design."""
    layout = request.layout
    if layout is None:
        raise ValueError("markdown_layout: select explicit presentation routes")
    preset = next(p for p in pathways() if p.id == request.run.pathway)
    _check_layout_blocks(request, layout, preset)
    _check_layout_kinds(layout)
    build = _load_handoffs(request, base, layout)
    _mark_audit(request, build)
    _add_extra_files(request, base, build)
    _add_model(request, base, layout, build)
    _add_forecast(request, build)
    _route_all(request, layout, build)
    view = View(
        run=request.run,
        mode="candidate",
        modules=tuple(build.module_views),
        sources=tuple(build.sources),
        analytical_qualification="partial",
        native_host_qualification="unrun",
    )
    maps = tuple(
        BindingMap(module_id=module_id, entries=tuple(items))
        for module_id, items in build.entries.items()
    )
    pathway = preset.model_copy(
        update={
            "blocks": layout.blocks,
            "requested_modules": request.run.requested_modules,
            "title": layout.title or preset.title,
            "question": layout.question or preset.question,
        }
    )
    if issues := validate_bindings(view, maps, pathway=pathway):
        raise ValueError("markdown_bindings: " + "; ".join(issues))
    passports, index = build_index(view)
    refs = _refs_by_fact(index)
    ctx = _BlockContext(layout, build, view, refs)
    blocks = [_block(ctx, block_id) for block_id in layout.blocks]
    call, withheld, reason = _call_band(request, build, refs, pathway)
    report = ReportView(
        pathway=pathway,
        call=call,
        call_withheld=withheld,
        call_withheld_reason=reason,
        blocks=tuple(blocks),
        passports=passports,
        index=index,
        unplaced=_unplaced(view, pathway, maps),
    )
    files = build.files
    record_of = coverage_record(
        build.module_views, build.metadata, build.owner_lines, build.entries, build.source_of
    )
    check_coverage({m: files[m + ".md"].decode() for m in build.owner_lines}, record_of)
    files["coverage.json"] = (json.dumps(record_of, indent=2) + "\n").encode()
    files.update(
        {
            "view.json": view.__pydantic_serializer__.to_json(view, indent=2),
            "report-view.json": report.__pydantic_serializer__.to_json(report, indent=2),
        }
    )
    return with_receipt(files, _delivery_record(request, layout))
