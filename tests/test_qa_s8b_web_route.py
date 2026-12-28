"""S8b web route: a delivered view.json's audit marker and compaction line reach `runs[key].modules`
(library_index.module_notes via view_fields, then store.attach_module_notes). Synthetic only."""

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


def test_store_takes_notes_from_the_delivery_of_the_shown_output() -> None:
    first, second = "runs/run-a/deliveries/aaa", "runs/run-a/deliveries/zzz"
    other = "Written after the model's context was summarised; check its figures."
    runs = {
        "a": {
            "folder": "run-a",
            "modules": {
                # Shown output is the first-sorting delivery's: its notes, not the later one's.
                "CP-4": {"default": "run-a/deliveries/aaa/CP-4.md"},
                "CP-1": {"default": "run-a/deliveries/aaa/CP-1.md"},
                # A root handoff belongs to no delivery; an unreadable delivery states nothing.
                "CP-2": {"default": "run-a/CP-2.md"},
                "CP-3": {"default": "run-a/deliveries/bad/CP-3.md"},
                "CP-6": {"default": None},
            },
        },
        "b": {"folder": "run-b", "modules": {"CP-4": {"default": "run-b/deliveries/q/CP-4.md"}}},
    }
    notes = {"CP-4": {"compactionLine": LINE}, "CP-2": {"compactionLine": LINE}}
    manifests = {
        first: ({}, {"moduleNotes": notes}),
        second: ({}, {"moduleNotes": {"CP-4": {"compactionLine": other}}}),
        "runs/run-a/deliveries/bad": "unreadable",
        "runs/run-b/deliveries/q": ({}, {"mode": "candidate"}),
    }
    attach_module_notes(runs, manifests)
    modules = runs["a"]["modules"]
    assert modules["CP-4"]["compactionLine"] == LINE
    assert all("compactionLine" not in modules[m] for m in ("CP-1", "CP-2", "CP-3", "CP-6"))
    assert runs["b"]["modules"]["CP-4"] == {"default": "run-b/deliveries/q/CP-4.md"}
