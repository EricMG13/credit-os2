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


def _strip_fenced(lines: list[tuple[int, str]], fenced: bool) -> tuple[list[tuple[int, str]], bool]:
    """Drop fence markers and fenced lines, carrying `fenced` across blocks."""
    kept: list[tuple[int, str]] = []
    for number, line in lines:
        if line.lstrip().startswith(prose_checks.FENCE):
            fenced = not fenced
            continue
        if not fenced:
            kept.append((number, line))
    return kept, fenced


def _findings_lines(sections: Sequence[Mapping[str, Any]]) -> list[tuple[str, str]]:
    """Return `(heading, line)` pairs for sentence lines inside `## Findings` H3 and subsections."""
    out: list[tuple[str, str]] = []
    parent = ""
    h3_heading: str | None = None
    fenced = False
    for section in sections:
        level = int(section["level"])
        heading = str(section["heading"]).strip()
        if not fenced:
            if level <= 2:
                parent = heading if level == 2 else ""
                h3_heading = None
            elif level == 3:
                h3_heading = heading if parent == "Findings" else None
        for block in section.get("blocks", ()):
            if block.get("type") != "text":
                continue
            start = int(block["line"])
            lines = str(block["text"]).split("\n")
            kept, fenced = _strip_fenced(
                [(start + index, line) for index, line in enumerate(lines)], fenced
            )
            if h3_heading is None or not kept:
                continue
            for item in prose_checks._sentence_lines(kept):
                if item.text.strip():
                    out.append((h3_heading, item.text))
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
