"""BACKEND-Q-002: a Bottom line under its reader `Lead:` line that then says `Not assessable:`
is blocked, in the library cards, the library builder and the Changes snapshot alike."""

from __future__ import annotations

import json
from typing import Any

import pytest

from deploy_workflow import changes, update_library
from deploy_workflow.inbox.layout import Layout
from react_frontend import _report_entries, library_cards

LEAD_BLOCKED = "Lead: No executed agreement was supplied\nNot assessable: the terms are missing."
PLAIN_BLOCKED = "Not assessable: the terms are missing."
LEAD_NORMAL = "Lead: Leverage is moderate\nLeverage is 3.1x and covenant headroom is wide."


def _sections(text: str) -> list[dict[str, Any]]:
    return [
        {"heading": "Findings", "level": 2, "line": 1, "blocks": []},
        {
            "heading": "Bottom line",
            "level": 3,
            "line": 2,
            "blocks": [{"type": "text", "line": 3, "end": 4, "text": text}],
        },
    ]


CASES = [(LEAD_BLOCKED, True), (PLAIN_BLOCKED, True), (LEAD_NORMAL, False)]


@pytest.mark.parametrize(("text", "blocked"), CASES)
def test_library_cards_blocked_reader(text: str, blocked: bool) -> None:
    assert library_cards._blocked({}, _sections(text)) is blocked


@pytest.mark.parametrize(("text", "blocked"), CASES)
def test_update_library_blocked_output_reader(text: str, blocked: bool) -> None:
    assert update_library._blocked_output({}, _sections(text)) is blocked


def _handoff(bottom: str) -> bytes:
    return (
        "## Findings\n\n### Bottom line\n\n"
        f"{bottom}\nBasis: the run.\n\n### Key findings\n\nNothing further.\n"
    ).encode()


@pytest.mark.parametrize(
    ("text", "lead"),
    [
        ("Lead: No agreement\nNot assessable: terms missing.", "CP-3"),
        ("Not assessable: terms missing.", "CP-3"),
        ("Lead: Leverage moderate\nLeverage is 3.1x.", "CP-2"),
    ],
)
def test_changes_snapshot_does_not_lead_with_a_blocked_module(text: str, lead: str) -> None:
    identity = {"pathway": "custom", "run": "r", "as_of": "2026-03-31"}
    snapshot = changes._snapshot(
        identity, (), {"CP-2": _handoff(text), "CP-3": _handoff("Spreads are tight.")}
    )
    assert snapshot["summary"]["lead_module"] == lead


def _published(tmp_path: Any, candidates: list[tuple[str, str]]) -> dict[str, Any]:
    from tests.test_react_library_cards import publication

    layout: Layout = publication(tmp_path, candidates)
    raw = (layout.engine / "library" / "data.js").read_text()
    snapshot = json.loads(raw.removeprefix("window.CREDIT_OS_DATA=").removesuffix(";"))
    snapshot["catalogue"]["real"] = [{"id": "case", "name": "Issuer", "date": "2026-03-31"}]
    return snapshot


def test_report_entry_marks_a_blocked_module_under_its_lead_not_assessable(tmp_path: Any) -> None:
    entry = _report_entries(
        _published(tmp_path, [("CP-2", "Credit view."), ("CP-4", LEAD_BLOCKED)])
    )
    assert entry["case"]["not_assessable"] == ["CP-4"]
