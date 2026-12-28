"""Synthetic coverage of the launch hold for a planned CP-2 handoff."""

import pytest
from library_fixtures import make_run
from test_changes import PATHWAY, snapshot_context
from test_changes_direction import SYNTHETIC_PRIOR_CP2
from test_cpos_history_pins import pre_history

from deploy_workflow.owners import cpos_launch


@pytest.mark.parametrize("legacy_pair", [False, True])
@pytest.mark.parametrize("prior_cp2", [False, True])
def test_synthetic_hold_covers_credit_direction_for_blocked_current_cp2(
    tmp_path, monkeypatch, legacy_pair, prior_cp2
):
    workspace = tmp_path / "ws"
    context, folder = snapshot_context(tmp_path)
    modules = ("CP-0", "CP-1", "CP-2") if prior_cp2 else ("CP-0", "CP-1")
    answers = {"CP-2": SYNTHETIC_PRIOR_CP2.decode()} if prior_cp2 else {}
    make_run(
        workspace, "prior", as_of="2024-12-31", pathway=PATHWAY, modules=modules, answers=answers
    )
    if legacy_pair:
        pre_history(monkeypatch)

    projected_sizes = []
    real_hold = cpos_launch._cp8_hold

    def record_hold(*args):
        projected_sizes.append(args[-1])
        return real_hold(*args)

    monkeypatch.setattr(cpos_launch, "_cp8_hold", record_hold)
    prepared = cpos_launch.prepare(
        context, folder, workspace / "runs/current", config="sol-medium", cap="15"
    )
    plan = prepared.plan
    assert plan.direction_comparison and "CP-2" in prepared.ordered
    sources = {
        name: (prepared.directory / entry.path).read_bytes()
        for name, entry in plan.sources.items()
        if name.startswith("prior/")
    }
    assert ("prior/CP-2.md" in sources) == prior_cp2
    projected = {
        module: sources[f"prior/{module}.md"]
        for module in prepared.ordered
        if f"prior/{module}.md" in sources
    }
    unflagged = plan.model_copy(update={"direction_comparison": False})
    base_size = 0 if legacy_pair else len(unflagged.comparison_pack(sources, projected))
    current = {**projected, "CP-2": b"---\nmodule_status: Blocked\n---\n"}
    dispatched = plan.comparison_pack(sources, current)
    direction_size = len(dispatched) - len(unflagged.comparison_pack(sources, current))
    assert direction_size > 0
    assert projected_sizes == [base_size + direction_size]
