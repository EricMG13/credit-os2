"""S8b web route: a delivered view.json's audit marker and compaction line reach `runs[key].modules`
(library_index.module_notes via view_fields, then store.attach_module_notes). Synthetic text only."""

from __future__ import annotations

import logging
from pathlib import Path

from test_qa_s8b_marker_compaction_date import FINDING_ROW, _deliver

from deploy_workflow.credit_os.store import attach_module_notes
from deploy_workflow.library_index import module_notes, view_fields

LINE = "Written after the model's context was summarised (9 tokens before); check its figures."


def test_notes_read_from_a_real_delivery(tmp_path: Path) -> None:
    modules = _deliver(tmp_path, finding=FINDING_ROW, compaction={"CP-4": 259070})
    fields = view_fields({"mode": "candidate", "modules": list(modules.values())})
    assert fields["moduleNotes"] == {
        "CP-4": {
            "auditMarker": {"counts": [["Critical", 1]], "href": "#modules/CP-5"},
            "compactionLine": (
                "Written after the model's context was summarised (259,070 tokens before); "
                "check its figures against the earlier modules."
            ),
        }
    }


def test_older_view_states_no_notes() -> None:
    assert "moduleNotes" not in view_fields(
        {"mode": "candidate", "modules": [{"module_id": "CP-4"}]}
    )
    assert "moduleNotes" not in view_fields({"mode": "candidate"})


def test_malformed_marker_is_dropped_and_logged(caplog) -> None:
    view = {
        "modules": [{"module_id": "CP-4", "audit_marker": {"counts": "x"}, "limitations": [LINE]}]
    }
    with caplog.at_level(logging.WARNING):
        notes = module_notes(view)
    assert notes == {"CP-4": {"compactionLine": LINE}}
    assert "CP-4 audit_marker" in caplog.text


def test_store_puts_notes_on_the_runs_own_modules_only() -> None:
    notes = {"CP-4": {"compactionLine": LINE}, "CP-9": {"compactionLine": LINE}}
    runs = {
        "a": {"folder": "run-a", "modules": {"CP-4": {"outputs": []}, "CP-1": {"outputs": []}}},
        "b": {"folder": "run-b", "modules": {"CP-4": {"outputs": []}}},
    }
    manifests = {
        "runs/run-a/deliveries/x": ({}, {"moduleNotes": notes}),
        "runs/run-b/deliveries/y": ({}, {"mode": "candidate"}),
        "runs/run-a/deliveries/z": "unreadable",
    }
    attach_module_notes(runs, manifests)
    assert runs["a"]["modules"]["CP-4"]["compactionLine"] == LINE
    assert "compactionLine" not in runs["a"]["modules"]["CP-1"]
    assert runs["b"]["modules"]["CP-4"] == {"outputs": []}
    assert "CP-9" not in runs["a"]["modules"]
