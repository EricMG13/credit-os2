"""The audit marker a module page draws: how many findings CP-5 logged against the module, by
severity, and where CP-5's page is. Counts only: no CP-5 word is carried (D-A13).

The count is read from CP-5's delivered T5.9 register (the consolidated issue log), from its
`Severity` and `Module` columns; closed rows are skipped. Unplaced findings are logged.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Mapping, Sequence

from deploy_vii.contracts import AuditMarker, Fact, ModuleView, ReportTable
from deploy_workflow.method_scripts import _HEADING, _plain, _register_start
from deploy_workflow.owners.cpos_launch_methods import PHASES

COMPACTION_START = "Written after the model's context was summarised"
AUDIT_MODULE = "CP-5"
REGISTER = "T5.9"
AUDIT_HREF = f"#modules/{AUDIT_MODULE}"
SEVERITY_ORDER = ("Critical", "Material", "Minor", "Other")
_REGISTER_START = _register_start(REGISTER)
_MODULE_SEPARATOR = r"\s*(?:[,;/]|<br\s*/?>)\s*|\s+and\s+"
_GAP = re.compile(
    r"(?:none|n/a|n\.a\.?|not applicable|not supplied|not stated|not available"
    r"|\[?insufficient information\]?)(?:$|[.:]|\s*\()|^[-–—]$"
)
_LOG = logging.getLogger(__name__)


def _cell(table: ReportTable, facts: dict[str, Fact], row_index: int, label: str) -> str:
    for position, column in enumerate(table.columns):
        if column.label == label:
            text = facts[table.rows[row_index].fact_ids[position]].text
            return _plain(text or "").casefold()
    return ""


def _issue_table(table: ReportTable, facts: dict[str, Fact], lines: Sequence[str]) -> bool:
    if _REGISTER_START.match(f"<!-- table-id: {table.table_id} -->"):
        return True
    # Delivery generates ids. Check the heading or tag before the first table it introduces.
    first = facts[table.rows[0].fact_ids[0]].citations[0]
    for line in reversed(lines[: int(first.locator.split()[-1]) - 3]):
        if line.lstrip().startswith("|"):
            break
        if _HEADING.match(line):
            return _REGISTER_START.match(f"### {table.title}") is not None
        if _REGISTER_START.match(line):
            return True
    return False


def _module_labels(modules: Sequence[ModuleView], names: Mapping[str, str]) -> dict[str, str]:
    names = {**{code: phase.name for code, phase in PHASES.items()}, **names}
    labels: dict[str, str] = {}
    for module in modules:
        if module.module_id == AUDIT_MODULE:
            continue
        codes = (module.module_id, *module.aliases)
        labels.update((code.casefold(), module.module_id) for code in codes)
        for code in codes:
            if name := names.get(code):
                labels[name.casefold()] = module.module_id
                labels[f"{name} ({code})".casefold()] = module.module_id
    return labels


def _severity(cell: str) -> str:
    for label in SEVERITY_ORDER[:-1]:
        word = label.casefold()
        suffix = cell.removeprefix(word).lstrip()
        if cell.startswith(word) and (
            not suffix or unicodedata.category(suffix[0]).startswith("P")
        ):
            return label
    return "Other"


def audit_markers(
    modules: Sequence[ModuleView], names: Mapping[str, str], audit_lines: Sequence[str]
) -> dict[str, AuditMarker]:
    """The marker of each delivered module CP-5's T5.9 register names, keyed by module id."""
    audit = next((m for m in modules if m.module_id == AUDIT_MODULE), None)
    if audit is None:
        return {}
    labels = _module_labels(modules, names)
    # Prefer complete names, including names that contain a delimiter.
    alternatives = "|".join(map(re.escape, sorted(labels, key=len, reverse=True))) or "(?!)"
    module_cell = re.compile(rf"(?:^|{_MODULE_SEPARATOR})({alternatives})(?=$|{_MODULE_SEPARATOR})")
    facts = {f.fact_id: f for f in audit.facts}
    counts: dict[str, dict[str, int]] = {}
    for table in audit.tables:
        if not {"Severity", "Module"} <= {c.label for c in table.columns} or not _issue_table(
            table, facts, audit_lines
        ):
            continue
        for index in range(len(table.rows)):
            severity = _cell(table, facts, index, "Severity")
            module = _cell(table, facts, index, "Module")
            if not severity or not module or _GAP.match(severity) or _GAP.match(module):
                continue
            if _cell(table, facts, index, "Status") == "closed":
                continue
            matched = {labels[name] for name in module_cell.findall(module)}
            if not matched:
                _LOG.warning(
                    "%s %s row %d names no delivered module", AUDIT_MODULE, REGISTER, index + 1
                )
            label = _severity(severity)
            for module_id in matched:
                per_module = counts.setdefault(module_id, {})
                per_module[label] = per_module.get(label, 0) + 1

    return {
        module: AuditMarker(
            counts=tuple((label, per[label]) for label in SEVERITY_ORDER if label in per),
            href=AUDIT_HREF,
        )
        for module, per in counts.items()
    }


def compaction_line(tokens: int | None) -> str:
    """The limitation for a module written after its context was summarised, in words fixed here
    (S8-R6); the token count is drawn only when the run recorded one."""
    counted = "" if tokens is None else f" ({tokens:,} tokens before)"
    return f"{COMPACTION_START}{counted}; check its figures against the earlier modules."
