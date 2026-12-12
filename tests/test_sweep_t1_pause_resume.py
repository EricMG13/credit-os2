"""An attempt launched before a pause and resume stays preservable by a redirect."""

from __future__ import annotations

import json
from pathlib import Path

from tests.test_dev_ledger import call

PAUSE = json.dumps({"action": "pause"})
RESUME = json.dumps({"action": "resume"})
REDIRECT = json.dumps({"choice": "x", "reason": "assumptions hold", "revalidated_attempts": ["a1"]})


def settled_across_pause_resume(db: Path) -> None:
    assert call(db, "start", "r1", "s", "p", "1000", "2").returncode == 0
    assert call(db, "launch", "r1", "a1", "1", "10", "s", "p", "--role", "builder").returncode == 0
    assert call(db, "decision", "r1", "P-1", "1", PAUSE).returncode == 0
    assert call(db, "decision", "r1", "R-1", "2", RESUME).returncode == 0
    assert call(db, "settle", "r1", "a1", "5").returncode == 0


def test_redirect_preserves_attempt_launched_before_pause(tmp_path: Path) -> None:
    """Spec 'Running the coordinator locally' step 2: a redirect listing the attempt
    in revalidated_attempts with a reason preserves it; it is accepted at the current revision."""
    db = tmp_path / "l.sqlite"
    settled_across_pause_resume(db)
    assert call(db, "decision", "r1", "D-1", "3", REDIRECT).returncode == 0
    accepted = call(db, "accept", "r1", "a1", "4")
    assert accepted.returncode == 0, accepted.stderr


def test_unrevalidated_pre_pause_attempt_is_still_refused(tmp_path: Path) -> None:
    """Spec: a late result for a superseded decision is rejected unless revalidated."""
    db = tmp_path / "l.sqlite"
    settled_across_pause_resume(db)
    assert call(db, "accept", "r1", "a1", "3").returncode == 2


def test_attempt_superseded_by_earlier_redirect_cannot_be_revalidated(tmp_path: Path) -> None:
    """Spec: only an attempt named in revalidated_attempts survives a redirect."""
    db = tmp_path / "l.sqlite"
    settled_across_pause_resume(db)
    assert call(db, "decision", "r1", "D-0", "3", '{"choice":"y"}').returncode == 0
    assert call(db, "decision", "r1", "D-1", "4", REDIRECT).returncode == 2


def test_redirecting_pause_resume_supersedes_but_plain_and_note_do_not(tmp_path: Path) -> None:
    """Spec step 2: `supersedes` makes any payload a redirect; a note keeps the revision."""
    sup = '{"action":"pause","choice":"f","supersedes":"D-5"}'
    cases = [
        (sup, RESUME, 2),
        (PAUSE, '{"action":"resume","supersedes":"D-5"}', 2),
        (PAUSE, RESUME, 0),
    ]
    for n, (mid, last, want) in enumerate(cases):
        db = tmp_path / f"{n}.sqlite"
        assert call(db, "start", "r1", "s", "p", "1000", "4").returncode == 0
        assert (
            call(db, "decision", "r1", "D-5", "1", '{"kind":"owner","choice":"c"}').returncode == 0
        )
        launched = call(db, "launch", "r1", "a1", "2", "10", "s", "p", "--role", "builder")
        assert launched.returncode == 0
        assert call(db, "decision", "r1", "D-6", "2", mid).returncode == 0
        assert call(db, "note", "r1", "N-1", "3", '{"kind":"note","reason":"n"}').returncode == 0
        assert call(db, "decision", "r1", "R-1", "3", last).returncode == 0
        assert call(db, "settle", "r1", "a1", "5").returncode == 0
        assert call(db, "decision", "r1", "D-7", "4", REDIRECT).returncode == want
