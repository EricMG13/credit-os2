"""Regression tests for merged-PR review findings 6 and 7 (group C)."""

from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from deploy_workflow.model import copilot_adapter
from deploy_workflow.owners import cpos


def test_replayed_authority_write_goes_through_the_revocation_barrier(tmp_path: Path) -> None:
    """#6: resealing a retained module's authority must be refused once the purge began."""

    def halted(write: Any, *args: Any) -> None:
        raise cpos.ModuleHalted("cpos_halted: revocation purge started")

    task = SimpleNamespace(retain=halted)
    ctx = cpos._AttemptCtx(retained=b"retained response", module_id="CP-1")
    authority = tmp_path / "1.signal_authority.json"
    with pytest.raises(cpos.ModuleHalted):
        cpos._existing_attempt_authority(authority, tmp_path / "1.review.json", ctx, task)  # type: ignore[arg-type]
    assert not authority.exists()


def test_a_drain_timeout_purges_idle_modules_and_keeps_the_held_one(tmp_path: Path) -> None:
    """#7: a stalled writer keeps only its own module's files; the rest is purged."""
    idle = tmp_path / "requests" / "CP-1" / "fp" / "1.request.json"
    held = tmp_path / "requests" / "CP-1A" / "fp" / "1.request.json"
    for path in (idle, held):
        path.parent.mkdir(parents=True)
        path.write_bytes(b"{}")

    modules = SimpleNamespace(
        directory=tmp_path,
        stop_persistence=lambda: frozenset({"CP-1A"}),
        affected_modules_on_revocation=lambda: {"CP-1", "CP-1A"},
        purged_modules=set(),
        changes=None,
    )
    retained = {"CP-1": b"idle input", "CP-1A": b"held input"}
    inputs = {m: tmp_path / "inputs" / cpos._sha(raw) for m, raw in retained.items()}
    inputs["CP-1"].parent.mkdir()
    for path in inputs.values():
        path.write_bytes(b"x")
    error = KeyboardInterrupt("stop")
    with pytest.raises(cpos._PersistenceDrainTimeout):
        cpos._purge_unpublished_on_revocation(modules, retained, {}, ())  # type: ignore[arg-type]
    assert not idle.exists()
    assert held.exists()
    assert not inputs["CP-1"].exists()
    assert inputs["CP-1A"].exists()
    assert modules.purged_modules == {"CP-1"}  # the held module stays due for a purge
    cpos._purge_after_stop(
        error,
        lambda: cpos._purge_unpublished_on_revocation(modules, retained, {}, ()),  # type: ignore[arg-type]
    )
    assert error.__notes__ == ["revocation purge incomplete: artifact writes did not drain"]


def test_persist_counts_writers_per_module() -> None:
    """#7: stop_persistence names the modules whose writers are still open."""
    loop = cpos._ModuleLoop.__new__(cpos._ModuleLoop)
    loop._persistence_changed = threading.Condition()
    loop._active_writers = 0
    loop._writers_by_module = {}
    loop._purging = False
    with loop._persist("CP-1A"):
        # shorten the drain wait: the writer never leaves inside this block
        original = loop._persistence_changed.wait_for
        loop._persistence_changed.wait_for = lambda pred, timeout: original(pred, 0.01)  # type: ignore[method-assign]
        assert loop.stop_persistence() == frozenset({"CP-1A"})
    assert loop._writers_by_module == {}


def test_compaction_only_timeout_is_not_booked_as_a_known_zero_charge() -> None:
    """#8 (D1562): a timeout whose only usage is a compaction charge is unknown, not $0."""
    from tests.model._compaction import COMPLETE_CP8, START_CP8

    nano = {"totalNanoAiu": 5_000_000}
    used = {**COMPLETE_CP8["compactionTokensUsed"], "copilotUsage": nano}
    summary = {
        "model": "gpt-6.1-sol",
        "inputTokens": 100,
        "outputTokens": 10,
        "finishReason": "stop",
        "apiCallId": "summary",
        "copilotUsage": nano,
    }
    records = [
        {"type": "session.compaction_start", "data": START_CP8},
        {"type": "assistant.usage", "data": summary},
        {
            "type": "session.compaction_complete",
            "data": {**COMPLETE_CP8, "compactionTokensUsed": used},
        },
    ]
    assert copilot_adapter._timeout_usages(records, "gpt-6.1-sol", []) is None
