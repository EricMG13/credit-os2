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

from deploy_vii.contracts import AuditMarker, ModuleView
from deploy_workflow.method_scripts import is_gap_cell, launcher_register_start, register_table
from deploy_workflow.owners.cpos_launch_methods import PHASES

COMPACTION_START = "Written after the model's context was summarised"
AUDIT_MODULE = "CP-5"
REGISTER = "T5.9"
AUDIT_HREF = f"#modules/{AUDIT_MODULE}"
SEVERITY_ORDER = ("Critical", "Material", "Minor", "Other")
_MODULE_SEPARATOR = r"\s*(?:[,;/]|<br\s*/?>)\s*|\s+(?:and|&)\s+"
_LOG = logging.getLogger(__name__)


def _module_labels(modules: Sequence[ModuleView], names: Mapping[str, str]) -> dict[str, str]:
    labels: dict[str, str] = {}
    for module in modules:
        if module.module_id == AUDIT_MODULE:
            continue
        codes = (module.module_id, *module.aliases)
        labels.update((code.casefold(), module.module_id) for code in codes)
        for code in codes:
            phase = PHASES.get(code)
            for name in (names.get(code), phase.name if phase else None):
                if name:
                    labels[name.casefold()] = module.module_id
                    labels[f"{name} ({code})".casefold()] = module.module_id
                    labels[f"{code} ({name})".casefold()] = module.module_id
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
    if not any(m.module_id == AUDIT_MODULE for m in modules):
        return {}
    table = register_table(
        "\n".join(audit_lines), REGISTER, start_pattern=launcher_register_start(REGISTER)
    )
    if isinstance(table, str):
        if not table.startswith("the handoff has no "):
            _LOG.warning("%s %s could not be read: %s", AUDIT_MODULE, REGISTER, table)
        return {}
    header, rows = table
    columns = {name.casefold(): i for i, name in enumerate(header)}
    if not {"severity", "module"} <= columns.keys():
        _LOG.warning("%s %s lacks Severity or Module", AUDIT_MODULE, REGISTER)
        return {}
    labels = _module_labels(modules, names)
    # Prefer complete names, including names that contain a delimiter.
    alternatives = "|".join(map(re.escape, sorted(labels, key=len, reverse=True))) or "(?!)"
    module_cell = re.compile(rf"(?:^|{_MODULE_SEPARATOR})({alternatives})(?=$|{_MODULE_SEPARATOR})")
    counts: dict[str, dict[str, int]] = {}
    status_at = columns.get("status")
    for index, row in enumerate(rows, 1):
        severity, module = row[columns["severity"]], row[columns["module"]]
        if is_gap_cell(severity) or is_gap_cell(module):
            continue
        if status_at is not None and re.match(r"closed(?!\w)", row[status_at], re.IGNORECASE):
            continue
        matched = {labels[name] for name in module_cell.findall(module.casefold())}
        if not matched:
            _LOG.warning("%s %s row %d names no delivered module", AUDIT_MODULE, REGISTER, index)
        label = _severity(severity.casefold())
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
