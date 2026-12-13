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
_AMP_ENTITY = re.compile(r"&amp;", re.IGNORECASE)
_PAST_RUN = re.compile(r"\b(?:earlier|prior|previous) run\b", re.IGNORECASE)


def has_carry_marker(task: HandoffTask) -> bool:
    head = task.instructions.decode("utf-8").partition(METHOD_MARK)[0]
    return f"\n\n{CARRY_PIN}." in f"\n\n{head}"


def _match_text(text: str) -> str:
    text = _AMP_ENTITY.sub("&", text).replace("&", " and ")
    return " ".join(re.sub(r"[*_`]", "", text).split())


def _cites(basis: list[str], name: str, code: str) -> bool:
    name_pattern = re.escape(_match_text(name))
    citation = re.compile(
        rf"(?i:(?<!\w){name_pattern}(?: handoff| module)?) *\( *{re.escape(code)} *\)"
    )
    return any(citation.search(item) for item in basis)


def _acknowledges_blocked(items: tuple[str, ...], name: str, code: str, notice_count: int) -> bool:
    """With multiple notices, other wording is refused by design. The refusal gives the words."""
    if notice_count < 2:
        code_pattern = rf"(?<![\w-]){re.escape(code.casefold())}(?![\w-])"
        return any(
            "blocked" in item and (name.casefold() in item or re.search(code_pattern, item))
            for item in map(str.casefold, items)
        )
    name_pattern = re.escape(_match_text(name))
    status = re.compile(
        rf"(?<![\w-]){name_pattern}(?: *\( *{re.escape(code)} *\))? is Blocked(?![\w-])",
        re.IGNORECASE,
    )
    return any(status.search(_match_text(item)) for item in items)


def carry_issues(task: HandoffTask, text: str) -> tuple[str, ...]:
    """Require carry on marked instructions unless the consumer itself is Blocked."""
    if not has_carry_marker(task) or blocked(text):
        return ()
    required = next((m.required for m in modules() if m.module_id == task.module_id), ())
    names = module_names(task.run.pathway)
    notices = request_notices(task)
    items = limitation_texts(text)
    basis = [
        item
        for line in _BASIS_LINE.finditer(text)
        for item in _match_text(line[0]).split(";")
        if not _PAST_RUN.search(item)
    ]
    issues: list[str] = []
    for code in required:
        if code == "CP-0" or code not in task.handoffs:
            continue
        name = names.get(code, code)
        label = f"{name} ({code})"
        if notices and blocked(task.handoffs[code].decode("utf-8")):
            if _acknowledges_blocked(items, name, code, len(notices)):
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
