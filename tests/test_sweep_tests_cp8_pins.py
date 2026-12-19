"""TESTS-Q-025: a prior run pins no CP-8 handoff."""

from __future__ import annotations

from pathlib import Path

from library_fixtures import make_run, method

from deploy_workflow.changes import find_viable_priors


# TESTS-Q-025: docs/rulings/2026-11-30-cp8-history.md; CP-8 compares earlier runs' module
# handoffs, so a prior's own CP-8 handoff is never a pinned comparison source.
def test_prior_pins_exclude_its_own_cp8_handoff(tmp_path: Path) -> None:
    make_run(tmp_path, "prior1", as_of="2025-01-05", cp8="x", modules=("CP-0", "CP-1", "CP-8"))
    found, _overflow = find_viable_priors(
        tmp_path,
        method=method(),
        folder="current",
        issuer_id="nbg",
        issuer_name="Northbridge Synthetic Group",
        case_kind="public",
        pathway="credit_snapshot",
        as_of="2025-03-31",
    )
    assert [prior.folder for prior, _ in found] == ["prior1"]
    assert sorted(found[0][1]) == ["CP-0", "CP-1"]
