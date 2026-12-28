"""A queued custom run lists and replies with its chosen modules, not the custom preset."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from test_react_frontend_run_metadata_events import HYBRID_CASES, hybrid_run
from web_serving import short_root

from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout, ensure_layout
from react_frontend import run_activity

COMPLETED_PLAN = [
    ["CP-0", "waiting"],
    ["CP-1", "waiting"],
    ["CP-1A", "waiting"],
    ["CP-2", "waiting"],
    ["CP-4", "waiting"],
    ["Report", "waiting"],
]


@pytest.fixture
def root() -> Iterator[Path]:
    yield from short_root()


def _queued_custom(root: Path) -> Layout:
    layout = ensure_layout(root)
    runs.save(
        layout,
        runs.Record(
            id="custom-q",
            pathway="custom",
            folder="custom-q",
            status="queued",
            claimed_at="2026-10-31T11:00:00Z",
            issuer_name="Harbour Packaging",
            submitted_by="analyst",
            files=("annual-report.pdf",),
            modules=("CP-2", "CP-4"),
        ),
    )
    return layout


def test_listing_of_a_queued_custom_run_shows_the_completed_custom_plan(root: Path) -> None:
    reply = run_activity.listing(_queued_custom(root))
    [run] = reply.body["runs"]
    assert run["modules"] == COMPLETED_PLAN


def test_reply_of_a_queued_custom_run_shows_the_completed_custom_plan(root: Path) -> None:
    reply = run_activity.reply(_queued_custom(root), "custom-q")
    assert reply.body["modules"] == COMPLETED_PLAN


@pytest.mark.parametrize(("audit", "damage", "log"), HYBRID_CASES)
def test_ak8_activity_returns_only_verified_analytical_outputs(
    root: Path, audit: str, damage: str, log: str
) -> None:
    layout = ensure_layout(root)
    record, expected = hybrid_run(layout.runs / "hybrid", audit, damage, log, retained=True)
    runs.save(layout, record)
    assert run_activity.reply(layout, record.id).body["module_outputs"] == expected
