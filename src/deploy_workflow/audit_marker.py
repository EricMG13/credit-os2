"""The audit marker a module page draws: how many findings CP-5 logged against the module, by
severity, and where CP-5's page is. Counts only: no CP-5 word is carried (D-A13).

The count is read from CP-5's delivered T5.9 register (the consolidated issue log), from its
`Severity` and `Module` columns only; no prose is parsed. A row whose Module cell names no delivered
module adds nothing, and a register lacking either column gives no marker.
"""

from __future__ import annotations

from collections.abc import Sequence

from deploy_vii.contracts import AuditMarker, Fact, ModuleView, ReportTable

COMPACTION_START = "Written after the model's context was summarised"
AUDIT_MODULE = "CP-5"
REGISTER = "T5.9"
# The CP-5 method's severity words, most severe first; a word it does not list follows, first seen.
SEVERITY_ORDER = ("Critical", "Material", "Minor")


def _cell(table: ReportTable, facts: dict[str, Fact], row_index: int, label: str) -> str | None:
    for position, column in enumerate(table.columns):
        if column.label == label:
            text = facts[table.rows[row_index].fact_ids[position]].text
            return text.strip() if text else None
    return None


def audit_markers(modules: Sequence[ModuleView]) -> dict[str, AuditMarker]:
    """The marker of each delivered module CP-5's T5.9 register names, keyed by module id."""
    audit = next((m for m in modules if m.module_id == AUDIT_MODULE), None)
    if audit is None:
        return {}
    delivered = {m.module_id for m in modules} - {AUDIT_MODULE}
    facts = {f.fact_id: f for f in audit.facts}
    counts: dict[str, dict[str, int]] = {}
    for table in audit.tables:
        if not table.title.startswith(REGISTER + " "):
            continue
        labels = {c.label for c in table.columns}
        if not {"Severity", "Module"} <= labels:
            continue
        for index in range(len(table.rows)):
            severity = _cell(table, facts, index, "Severity")
            module = _cell(table, facts, index, "Module")
            if severity and module in delivered:
                per_module = counts.setdefault(module, {})
                per_module[severity] = per_module.get(severity, 0) + 1

    def rank(word: str) -> int:
        return SEVERITY_ORDER.index(word) if word in SEVERITY_ORDER else len(SEVERITY_ORDER)

    return {
        module: AuditMarker(
            counts=tuple(sorted(per.items(), key=lambda item: rank(item[0]))),
            href=f"#modules/{AUDIT_MODULE}",
        )
        for module, per in counts.items()
    }


def compaction_line(tokens: int | None) -> str:
    """The limitation for a module written after its context was summarised, in words fixed here
    (S8-R6); the token count is drawn only when the run recorded one."""
    counted = "" if tokens is None else f" ({tokens:,} tokens before)"
    return f"{COMPACTION_START}{counted}; check its figures against the earlier modules."
