"""BACKEND-Q-001: a queued run with no run folder shows its pinned roster, not the default."""

from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from react_frontend import run_activity

PIN = ("CP-0", "CP-1", "CP-1A", "CP-1B")
EXPECTED = ["CP-0", "CP-1", "CP-1A", "CP-1B", "Report"]


def _queued(tmp_path, pin):
    layout = Layout(tmp_path)
    layout.state.mkdir(parents=True)
    layout.runs.mkdir(parents=True, exist_ok=True)
    runs.save(
        layout,
        runs.Record(
            id="q1",
            pathway="credit_snapshot",
            folder="q1",
            status="queued",
            claimed_at="2026-12-18T00:00:00Z",
            issuer_name="Acme",
            preset_modules=pin,
            prepared=True,
        ),
    )
    assert not (layout.runs / "q1").exists()
    return layout


def test_listing_shows_the_pinned_roster_before_the_run_folder_exists(tmp_path):
    layout = _queued(tmp_path, PIN)
    body = run_activity.listing(layout).body
    assert [m[0] for m in body["runs"][0]["modules"]] == EXPECTED


def test_reply_shows_the_pinned_roster_before_the_run_folder_exists(tmp_path):
    layout = _queued(tmp_path, PIN)
    body = run_activity.reply(layout, "q1").body
    assert [m[0] for m in body["modules"]] == EXPECTED


def test_without_a_pin_the_pathway_default_roster_is_shown(tmp_path):
    layout = _queued(tmp_path, None)
    listed = [m[0] for m in run_activity.listing(layout).body["runs"][0]["modules"]]
    replied = [m[0] for m in run_activity.reply(layout, "q1").body["modules"]]
    assert listed == replied
    assert listed[:4] == ["CP-0", "CP-1", "CP-1A", "CP-1B"]
    assert len(listed) > len(EXPECTED)
    assert listed[-1] == "Report"
