"""Check required upstream citations (D-A6) and Blocked producer acknowledgements (D661)."""

from __future__ import annotations

import re

from deploy_vii.registry import dependencies, modules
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
_EARLIER_RUN = re.compile(r"\bearlier run\b", re.IGNORECASE)


def has_carry_marker(task: HandoffTask) -> bool:
    head = task.instructions.decode("utf-8").partition(METHOD_MARK)[0]
    return f"\n\n{CARRY_PIN}." in f"\n\n{head}"


def _citation_text(text: str) -> str:
    return " ".join(re.sub(r"[*_]", "", text.replace("&", " and ")).split())


def _cites(basis: list[str], name: str, code: str) -> bool:
    citation = re.compile(
        rf"(?i:(?<!\w){re.escape(_citation_text(name))}(?!\w))[^()]*\(\s*{re.escape(code)}\s*\)"
    )
    return any(citation.search(_citation_text(item)) for item in basis)


def _blocked_items(task: HandoffTask, text: str, count: int, names: dict[str, str]) -> list[str]:
    """With multiple notices, accept explicit status statements or Blocked lists only.

    Other wording is refused by design and costs one retry with the exact words to use.
    """
    items = limitation_texts(text)
    if count < 2:
        return [item for item in map(str.casefold, items) if "blocked" in item]
    codes = dependencies(task.run.requested_modules).keys() | task.handoffs.keys()
    forms = {
        code.lower().replace("-", "_"): rf"{re.escape(_citation_text(names[code]).casefold())}"
        rf"(?: handoff| module)?(?: ?\( ?{re.escape(code.lower())} ?\))?|{re.escape(code.lower())}"
        for code in sorted(codes & names.keys())
    }
    ref = rf"(?:the |both ){{0,2}}(?:{'|'.join(forms.values())})(?![\w-])"
    listing = rf"{ref}(?:(?: ?, ?(?:and )?| and | (?=the |both )){ref})*+"
    link = r"(?:is|are|was|were|remains?|(?:has|have)(?: since)? been)"
    status = rf" {link}(?: still| also| both| now| currently| marked)? blocked(?![\w-])"
    nouns = r"(?: upstream| required| modules?| handoffs?| inputs?| producers?){1,3}"
    delimiter = r"(?: ?: ?| ?(?P<paren>\()(?:e\.g\.,)? ?| )"
    # Consume a list without a status once, so the search skips its unchecked suffixes.
    statement = re.compile(
        rf"\b(?:(?<!\bneither )(?<!\bnor )(?P<subject>{listing})(?P<status>{status})?"
        rf"|(?:the )?blocked{nouns}(?: are| include)?{delimiter}"
        rf"(?P<listed>{listing})(?(paren) ?\)|(?=$|[.!?;])))"
    )
    aliases = re.compile("|".join(rf"(?P<{key}>{form})(?![\w-])" for key, form in forms.items()))
    return [
        name.lastgroup.replace("_", "-")
        for item in items
        for match in statement.finditer(_citation_text(item.replace("`", "")).casefold())
        if match["status"] or match["listed"]
        for name in aliases.finditer(match["subject"] or match["listed"])
        if name.lastgroup is not None
    ]


def carry_issues(task: HandoffTask, text: str) -> tuple[str, ...]:
    """Require carry on marked instructions unless the consumer itself is Blocked."""
    if not has_carry_marker(task) or blocked(text):
        return ()
    required = next((m.required for m in modules() if m.module_id == task.module_id), ())
    names = module_names(task.run.pathway)
    notices = request_notices(task)
    items = _blocked_items(task, text, len(notices), names)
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
