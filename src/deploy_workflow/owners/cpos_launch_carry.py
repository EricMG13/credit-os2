"""Check required upstream citations (D-A6) and Blocked producer acknowledgements (D661)."""

from __future__ import annotations

import re

from deploy_vii.registry import modules
from deploy_workflow.credit_os_chips import module_names
from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.method_scripts import blocked
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners.cpos_launch_notice import request_notices
from deploy_workflow.prose_checks import limitation_texts

CARRY_PIN = "Upstream carry contract D-A6 v1"
CARRY_RULE = (
    f"{CARRY_PIN}. Cite each required upstream handoff, except Source readiness, "
    "in at least one Basis line; if told an upstream is Blocked, declare `module_status: "
    "Blocked` or name it and its Blocked status in `### Limitations`.\n\n"
)
_BASIS_LINE = re.compile(r"(?im)^[^\w\n]*(?:\d+\.[^\w\n]+)?Basis\*{0,2}:.*$")
_CLAUSE_END = re.compile(
    r"[.!?](?=\W|$)|;|\b(?:so|because|since|while|whereas|but|therefore|hence)\b"
)
_AMP_ENTITY = re.compile(r"&amp;", re.IGNORECASE)
_EARLIER_RUN = re.compile(r"\bearlier run\b", re.IGNORECASE)


def has_carry_marker(task: HandoffTask) -> bool:
    head = task.instructions.decode("utf-8").partition(METHOD_MARK)[0]
    return f"\n\n{CARRY_PIN}." in f"\n\n{head}"


def _citation_text(text: str) -> str:
    return " ".join(re.sub(r"[*_]", "", text.replace("&", " and ")).split())


def _cites(basis: list[str], name: str, code: str) -> bool:
    name_pattern = rf"(?<!\w){re.escape(_citation_text(name).casefold())}(?!\w)"
    code_pattern = rf"\(\s*{re.escape(code)}\s*\)"
    return any(
        re.search(code_pattern, item) and re.search(name_pattern, _citation_text(item).casefold())
        for item in basis
    )


def _blocked_items(text: str, notice_count: int) -> list[str]:
    items = [item.casefold() for item in limitation_texts(text)]
    if notice_count < 2:
        return [item for item in items if "blocked" in item]
    return [
        clause
        for item in items
        for clause in _CLAUSE_END.split(item)
        if re.search(r"\bblocked\b", clause)
    ]


def carry_issues(task: HandoffTask, text: str) -> tuple[str, ...]:
    """Require carry on marked instructions unless the consumer itself is Blocked."""
    if not has_carry_marker(task) or blocked(text):
        return ()
    required = next((m.required for m in modules() if m.module_id == task.module_id), ())
    names = module_names(task.run.pathway)
    notices = request_notices(task)
    items = _blocked_items(text, len(notices))
    basis = [
        item
        for line in _BASIS_LINE.finditer(text)
        for item in _AMP_ENTITY.sub("&", line[0]).split(";")
        if not _EARLIER_RUN.search(_citation_text(item))
    ]
    issues: list[str] = []
    for code in required:
        if code == "CP-0" or code not in task.handoffs:
            continue
        name = names.get(code, code)
        label = f"{name} ({code})"
        if notices and blocked(task.handoffs[code].decode("utf-8")):
            code_pattern = rf"(?<![\w-]){re.escape(code.casefold())}(?![\w-])"
            if any(name.casefold() in item or re.search(code_pattern, item) for item in items):
                continue
            issues.append(
                f"{label} is Blocked: declare `module_status: Blocked`, or write "
                f'"{name} is Blocked" without its code in `### Limitations`.'
            )
        elif not _cites(basis, name, code):
            issues.append(f"Cite {label} in at least one Basis line as `{label}`.")
    return tuple(issues)


def carry_rule(module_id: str) -> str:
    """``CARRY_RULE`` for a module with a registry-required producer other than CP-0, else none."""
    entry = next((m for m in modules() if m.module_id == module_id), None)
    return CARRY_RULE if entry and any(c != "CP-0" for c in entry.required) else ""
