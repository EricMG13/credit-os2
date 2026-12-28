"""Read a published CP-6 model call from parsed handoff sections."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Any

from deploy_vii.cp6_committee import SIZING_POSTURES
from deploy_workflow import markdown_delivery, prose_checks
from deploy_workflow.iq.direction import (
    ACTION_BIAS_DIRECTIONS,
    ACTION_BIAS_LABEL,
    SIZING_LABEL,
    ModelCall,
)


def _sections_markdown(sections: Sequence[Mapping[str, Any]]) -> str:
    """Rebuild heading and text lines in order for `prose_checks.findings_sentence_lines`."""
    lines: list[str] = []
    for section in sections:
        hashes = "#" * int(section["level"])
        lines.append(f"{hashes} {section['heading']}")
        for block in section.get("blocks", ()):
            if block.get("type") == "text":
                lines.append(str(block["text"]))
    return "\n".join(lines)


def read_call(sections: Sequence[Mapping[str, Any]], *, portfolio: bool) -> ModelCall | None:
    """Return the parsed CP-6 ModelCall when single and valid, else None."""
    lines = prose_checks.findings_sentence_lines(_sections_markdown(sections))
    for sizing in (portfolio, not portfolio):
        values = [
            extracted
            for heading, _, line in lines
            if (extracted := markdown_delivery.extract_call_value(heading, line, sizing=sizing))
            is not None
        ]
        if values:
            break
    else:
        return None
    choices: Collection[str] = SIZING_POSTURES if sizing else ACTION_BIAS_DIRECTIONS
    status, unique = markdown_delivery.resolve_call_values(values, choices=choices)
    if status != "ok":
        return None
    return ModelCall(SIZING_LABEL if sizing else ACTION_BIAS_LABEL, unique[0])
