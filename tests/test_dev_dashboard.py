"""The local coordinator view projects the ledger without changing it."""

from __future__ import annotations

import argparse
from http import HTTPStatus
from pathlib import Path
from typing import Any

from tools.dev_dashboard import dashboard
from tools.dev_ledger import connect, decision_run, start_run


def test_uninitialized_dashboard_does_not_create_a_database(tmp_path: Path) -> None:
    path = tmp_path / "dev.sqlite"
    status, contents = dashboard(path, "/local/", {})
    assert status == HTTPStatus.OK
    assert b"No ledger yet" in contents
    assert not path.exists()


def test_dashboard_shows_ranked_decisions_and_escapes_ledger_content(tmp_path: Path) -> None:
    path = tmp_path / "dev.sqlite"
    with connect(path) as db:
        start_run(db, argparse.Namespace(run="run-1", spec="s", plan="p", cap=0, workers=1))
        for ident, kind in (("D-03", "verified"), ("D-04", "applied"), ("D-05", "owner")):
            decision_run(
                db,
                argparse.Namespace(
                    run="run-1",
                    id=ident,
                    expected_revision=1,
                    command="note",
                    payload=f'{{"kind":"{kind}","summary":"<script>run</script>"}}',
                ),
            )
    status, contents = dashboard(path, "/local/", {"run": ["run-1"], "decision": ["D-05"]})
    assert status == HTTPStatus.OK
    assert contents.index(b"Needs your decision") < contents.index(b"Applied")
    assert contents.index(b"Applied") < contents.index(b"Verified")
    assert b"run run-1, decision D-05" in contents
    assert b"&lt;script&gt;run&lt;/script&gt;" in contents
    assert b"<script>run</script>" not in contents
    assert dashboard(path, "/local/", {"run": ["unknown"]})[0] == HTTPStatus.NOT_FOUND


def test_dashboard_links_a_replaced_decision_to_its_latest_resolution(tmp_path: Path) -> None:
    path = tmp_path / "dev.sqlite"
    with connect(path) as db:
        start_run(db, argparse.Namespace(run="run-1", spec="s", plan="p", cap=0, workers=1))
        records = [
            ("D-01", "note", '{"kind":"owner","summary":"Choose periods","urgency":"Today"}'),
            ("D-02", "decision", '{"summary":"Matched periods","supersedes":"D-01"}'),
            ("D-03", "decision", '{"summary":"Use June only","supersedes":"D-02"}'),
        ]
        for ident, command, payload in records:
            decision_run(
                db,
                argparse.Namespace(
                    run="run-1",
                    id=ident,
                    expected_revision=1 if ident != "D-03" else 2,
                    command=command,
                    payload=payload,
                ),
            )
    status, contents = dashboard(path, "/local/", {"run": ["run-1"], "decision": ["D-01"]})
    assert status == HTTPStatus.OK
    assert b"Needs your decision" not in contents
    assert b"Draft change request" not in contents
    assert b"Urgency</dt><dd>Today" in contents
    assert b'run=run-1&amp;decision=D-03#detail">D-03</a>' in contents


def test_model_notices_follow_the_selected_run(tmp_path: Path) -> None:
    from tools.dev_dashboard import model_decisions

    with connect(tmp_path / "dev.sqlite") as db:
        db.executescript(
            """
            CREATE TABLE dev_route_notifications (decision_id TEXT, message TEXT);
            INSERT INTO dev_route_notifications VALUES ('D-legacy','Legacy note');
            INSERT INTO dev_route_notifications VALUES ('D-own','Own run');
            INSERT INTO dev_route_notifications VALUES ('D-other','Other run');
            CREATE TABLE dev_route_notification_runs (decision_id TEXT, run_id TEXT);
            INSERT INTO dev_route_notification_runs VALUES ('D-own','run-1');
            INSERT INTO dev_route_notification_runs VALUES ('D-other','run-2');
            """
        )
        markup = model_decisions(db, "run-1")
    assert "Own run" in markup
    assert "Other run" not in markup
    assert "Legacy note" in markup and "Project notice" in markup


def test_recorded_worker_progress_appears_in_timeline_without_adding_a_decision(
    tmp_path: Path,
) -> None:
    from tools.dev_ledger import launch_run

    path = tmp_path / "dev.sqlite"
    with connect(path) as db:
        start_run(db, argparse.Namespace(run="run-1", spec="s", plan="p", cap=0, workers=1))
        launch_run(
            db,
            argparse.Namespace(
                run="run-1",
                id="worker-1",
                expected_revision=1,
                reserve=0,
                spec="s",
                plan="p",
                role="builder",
            ),
        )
        decision_run(
            db,
            argparse.Namespace(
                run="run-1",
                id="P-01",
                expected_revision=1,
                command="note",
                payload='{"kind":"progress","attempt":"worker-1","summary":"Review running"}',
            ),
        )
        assert db.execute("SELECT revision FROM runs WHERE id='run-1'").fetchone()[0] == 1
    status, contents = dashboard(path, "/local/", {"run": ["run-1"]})
    assert status == HTTPStatus.OK
    assert b"No decisions have been recorded" in contents
    assert b"Run progress" in contents
    assert b"worker-1 \xc2\xb7 Review running" in contents
    assert b"<dt>Active</dt><dd>1</dd>" in contents


def test_superseded_work_is_separate_from_eligible_results() -> None:
    from tools.dev_dashboard import stage

    attempt = {"id": "worker", "state": "settled", "revision": 1}
    activity = {"results": {"worker": {"returncode": 0}}, "revalidated": {}}
    assert stage(attempt, activity, revision=2) == "Superseded"
    activity["revalidated"]["worker"] = 2
    assert stage(attempt, activity, revision=2) == "Awaiting verification"


def test_progress_note_cannot_supersede_an_owner_decision(tmp_path: Path) -> None:
    import pytest

    with connect(tmp_path / "dev.sqlite") as db:
        start_run(db, argparse.Namespace(run="run-1", spec="s", plan="p", cap=0, workers=1))
        args = argparse.Namespace(
            run="run-1",
            id="P-01",
            expected_revision=1,
            command="note",
            payload='{"kind":"progress","summary":"Checking","supersedes":"D-01"}',
        )
        with pytest.raises(ValueError, match="only a summary"), db:
            decision_run(db, args)
        assert db.execute("SELECT count(*) FROM decisions").fetchone()[0] == 0


def test_rejected_launch_is_logged_once_and_resolves_on_same_attempt(tmp_path: Path) -> None:
    import pytest

    from tools.dev_ledger import launch_run

    path = tmp_path / "dev.sqlite"
    args = argparse.Namespace(
        run="run-1", id="A:1", expected_revision=1, reserve=0, spec="bad", plan="p", role="builder"
    )
    with connect(path) as db:
        start_run(db, argparse.Namespace(run="run-1", spec="s", plan="p", cap=0, workers=1))
        for _ in range(2):
            with pytest.raises(ValueError, match="approved spec and plan"), db:
                launch_run(db, args)
        assert db.execute("SELECT count(*) FROM attempts").fetchone()[0] == 0
        assert (
            db.execute("SELECT count(*) FROM events WHERE kind='launch-rejected'").fetchone()[0]
            == 1
        )
        assert b"launch-notice" in dashboard(path, "/view/", {})[1]
        args.spec = "s"
        launch_run(db, args)
    _, contents = dashboard(path, "/view/", {})
    assert b"launch-notice" not in contents
    assert b"Launch recovered" in contents


def test_worker_elapsed_distinguishes_settlement_from_a_result() -> None:
    from tools.dev_dashboard import worker_elapsed

    assert worker_elapsed({"launch": 12, "settle": 75}) == "Time to settlement · 1m 03s"
    assert worker_elapsed({"launch": 12, "worker-result": 20}) == "Time to result · 8s"
    assert (
        worker_elapsed({"launch": 12, "claude-start": 16, "claude-stop": 20}) == "Agent time · 4s"
    )


DASHBOARD_CSS = Path(__file__).resolve().parents[1] / "tools" / "dev_dashboard" / "dashboard.css"


def _background_for(selector: str) -> str | None:
    """The last `background` any rule whose selector list names `selector` declares."""
    import re

    found: str | None = None
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", DASHBOARD_CSS.read_text()):
        if selector in [part.strip() for part in selectors.split(",")]:
            match = re.search(r"background:\s*([^;]+);", body)
            if match:
                found = match.group(1).strip()
    return found


def test_u21_17_hovered_and_selected_decisions_have_different_fills() -> None:
    hovered = _background_for(".decision:hover")
    selected = _background_for('.decision[aria-current="true"]')
    assert hovered is not None and selected is not None
    assert hovered != selected


def test_u21_17_selected_decision_is_also_marked_outside_its_fill() -> None:
    import re

    css = DASHBOARD_CSS.read_text()
    rules = [
        body
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
        if '.decision[aria-current="true"]' in [part.strip() for part in selectors.split(",")]
    ]
    assert any(re.search(r"(box-shadow|border-left|outline|font-weight)", body) for body in rules)


def test_u21_17_a_decision_without_a_summary_does_not_show_its_raw_payload(tmp_path: Path) -> None:
    path = tmp_path / "dev.sqlite"
    with connect(path) as db:
        start_run(db, argparse.Namespace(run="run-1", spec="s", plan="p", cap=0, workers=1))
        decision_run(
            db,
            argparse.Namespace(
                run="run-1",
                id="D-03",
                expected_revision=1,
                command="note",
                payload='{"kind":"applied","urgency":"Today"}',
            ),
        )
    _, contents = dashboard(path, "/local/", {"run": ["run-1"], "decision": ["D-03"]})
    text = contents.decode()
    assert "D-03" in text
    assert "&quot;kind&quot;" not in text and "&#x27;kind&#x27;" not in text
    assert '{"' not in text


def test_u21_17_an_unknown_run_links_only_to_runs_that_exist(tmp_path: Path) -> None:
    path = tmp_path / "dev.sqlite"
    with connect(path) as db:
        start_run(db, argparse.Namespace(run="run-1", spec="s", plan="p", cap=0, workers=1))
    status, contents = dashboard(path, "/local/", {"run": ["unknown"]})
    text = contents.decode()
    assert status == HTTPStatus.NOT_FOUND
    assert "Run not found" in text
    assert "run=unknown" not in text
    assert 'value="run-1"' in text


def test_u21_18_the_decision_queue_names_the_snapshot_it_was_drawn_from(tmp_path: Path) -> None:
    import re

    path = tmp_path / "dev.sqlite"
    with connect(path) as db:
        start_run(db, argparse.Namespace(run="run-1", spec="s", plan="p", cap=0, workers=1))
    _, contents = dashboard(path, "/local/", {"run": ["run-1"]})
    queue = re.search(r"<h2>Decision queue</h2>(.*?)</section>", contents.decode(), re.DOTALL)
    assert queue is not None
    assert re.search(r"as of|snapshot|loaded", queue.group(1), re.IGNORECASE)


def _timed_out_report() -> tuple[dict[str, Any], dict[str, Any]]:
    attempt = {
        "id": "worker-1",
        "state": "settled",
        "revision": 1,
        "settled": 2,
        "reserved": 2,
    }
    report = {"run": "run-1", "revision": 1, "attempts": [attempt]}
    activity = {
        "results": {"worker-1": {"timed_out": True}},
        "revalidated": {},
        "timing": {},
        "updates": {},
        "rejected": {},
        "timeline": [],
    }
    return report, activity


def test_u21_18_a_timed_out_worker_is_counted_where_the_summary_says_it_is() -> None:
    import re

    from tools.dev_dashboard import progress_panel

    report, activity = _timed_out_report()
    panel = progress_panel("/local/", report, activity)
    assert re.search(r"<b[^>]*>Timed out</b>", panel)
    counts = dict(re.findall(r"<dt>([^<]+)</dt><dd>(\d+)</dd>", panel))
    # The lane reads Timed out, so the summary names it rather than filing it under Failed.
    assert any("Timed out" in label and value == "1" for label, value in counts.items())
    assert counts.get("Failed") != "1"


def test_u21_18_a_timed_out_lane_is_marked_differently_from_a_routine_lane() -> None:
    import re

    from tools.dev_dashboard import worker_row

    report, activity = _timed_out_report()
    (attempt,) = report["attempts"]
    timed_out = worker_row(attempt, activity, "Timed out")
    routine = worker_row(attempt, activity, "Awaiting verification")

    def opening_tag(markup: str, word: str) -> str:
        match = re.search(rf"<(b|strong|span)([^>]*)>{word}</", markup)
        assert match is not None
        return match.group(2).strip()

    assert opening_tag(timed_out, "Timed out") != opening_tag(routine, "Awaiting verification")
