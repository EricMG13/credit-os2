"""T1-Q36: a trial exported by the observer then applied by hand is already applied for it."""

from __future__ import annotations

import contextlib
import io
import sys
from pathlib import Path

import test_dev_observe as t

from tools import dev_observe, dev_route


def test_manual_apply_of_exported_trial_is_recognised_by_observer(
    tmp_path: Path, monkeypatch: object
) -> None:
    """Spec 2026-11-27-dev-coordinator.md l.54: the same evidence is accepted once; a repeat
    returns its previous result. The observer must not re-apply an artifact applied manually."""
    root, db_path = tmp_path / "evidence", tmp_path / "dev.sqlite"
    db = dev_observe.open_db(db_path)
    policy = t.approved_policy(db_path)
    t.add_trial(db, root, db_path, stages=("baseline", "incumbent_replay", "challenger_replay"))
    policy_file = tmp_path / "policy.json"
    policy_file.write_text(policy.model_dump_json())
    out, man = tmp_path / "trial.json", tmp_path / "manifest.json"
    argv = ["dev_observe", "--db", str(db_path), "export-trial", "run-1", "trial-1"]
    argv += ["--evidence-root", str(root), "--output", str(out), "--manifest", str(man)]
    argv += ["--registry", str(db_path), "--route-policy", str(policy_file)]
    monkeypatch.setattr(sys, "argv", argv)  # type: ignore[attr-defined]
    with contextlib.redirect_stdout(io.StringIO()):
        assert dev_observe.main() == 0
    dev_route.apply_trial(out, man, root, db_path, "manual-canary-1")
    # Reconciliation must not raise: the evidence was applied once already.
    dev_observe.apply_completed_reviews(db, db_path, root, policy)
    assert db.execute("SELECT COUNT(*) FROM applied_trials").fetchone()[0] == 1
