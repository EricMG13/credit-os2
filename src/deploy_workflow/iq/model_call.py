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


def _findings_lines(sections: Sequence[Mapping[str, Any]]) -> list[tuple[str, str]]:
    """Return `(heading, line)` pairs for sentence lines inside `## Findings` H3 blocks."""
    out: list[tuple[str, str]] = []
    parent = ""
    for section in sections:
        level = int(section["level"])
        heading = str(section["heading"])
        if level <= 2:
            parent = heading if level == 2 else ""
            continue
        if parent != "Findings" or level != 3:
            continue
        for block in section.get("blocks", ()):
            if block.get("type") != "text":
                continue
            text = str(block["text"])
            if text.startswith("```"):
                continue
            start = int(block["line"])
            numbered = [(start + index, line) for index, line in enumerate(text.splitlines())]
            for item in prose_checks._sentence_lines(numbered):
                if item.text.strip():
                    out.append((heading, item.text))
    return out


def read_call(sections: Sequence[Mapping[str, Any]], *, portfolio: bool) -> ModelCall | None:
    """Return the parsed CP-6 ModelCall when single and valid, else None."""
    lines = _findings_lines(sections)
    for sizing in (portfolio, not portfolio):
        values = [
            extracted
            for heading, line in lines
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
