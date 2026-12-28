"""Answer key for the provenance of the host width decision."""

import re
from pathlib import Path

HOST_RULING = Path(__file__).resolve().parents[1] / "docs/rulings/2026-12-16-host-mode-parallel.md"
TIMING_RECORD = "https://github.com/EricMG13/credit-os2/pull/937"


def test_host_ruling_links_caesars_timing_evidence() -> None:
    ruling = HOST_RULING.read_text(encoding="utf-8")
    timing_paragraphs = [
        paragraph
        for paragraph in ruling.split("\n\n")
        if "Caesars" in paragraph
        and re.search(r"\b(?:width|36|19|16)\b", paragraph)
        and not paragraph.lstrip().startswith("|")
    ]
    # The existing merge announcement already links this PR. The timing evidence needs its own link.
    assert any(f"]({TIMING_RECORD})" in paragraph for paragraph in timing_paragraphs)


def test_host_ruling_keeps_the_integrated_head_caveat() -> None:
    ruling = " ".join(HOST_RULING.read_text(encoding="utf-8").split())
    sentences = re.split(r"[.!?]\s+", ruling)
    assert any(
        "live execution on the integrated head" in sentence
        and re.search(
            r"\b(?:not verified|unverified|not (?:been )?confirmed)\b", sentence, re.IGNORECASE
        )
        for sentence in sentences
    )
