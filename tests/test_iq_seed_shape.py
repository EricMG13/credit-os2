"""The IQ seed publishes the payload shape a real publication writes (the web types need it)."""

from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from proof import iq_seed

CATALOGUE_FIELDS = ("issuer", "title", "period", "metrics")
RUN_FIELDS = ("issuer", "title", "period", "modules", "evidence")
EVIDENCE_FIELDS = (
    "sources",
    "unused",
    "unrecorded",
    "noSourcesModules",
    "handoffs",
    "zip",
    "downloads",
    "record",
)
RECORD_FIELDS = ("hashes", "instructions", "calls", "cap")


def _published(root: Path):
    layout = Layout(root)
    iq_seed.publish(layout, "base")
    with closing(library_store.open_db(layout.engine / "library", read_only=True)) as db:
        rows = db.execute("SELECT folder, catalogue_json FROM runs ORDER BY folder").fetchall()
        return {
            row["folder"]: (
                json.loads(row["catalogue_json"]),
                library_store.get_run_payload(db, row["folder"]),
            )
            for row in rows
        }


def test_seed_publishes_the_shape_a_real_publication_writes():
    with TemporaryDirectory() as root:
        published = _published(Path(root).resolve())
    assert set(published) == {run.folder for run in iq_seed._SCENARIOS["base"]}
    for folder, (catalogue, payload) in published.items():
        assert all(field in catalogue for field in CATALOGUE_FIELDS), folder
        assert isinstance(catalogue["metrics"], dict), folder
        assert payload["catalogue"] == catalogue, folder
        run = payload["run"]
        assert all(field in run for field in RUN_FIELDS), folder
        assert run["modules"], folder
        assert all(field in run["evidence"] for field in EVIDENCE_FIELDS), folder
        assert all(field in run["evidence"]["record"] for field in RECORD_FIELDS), folder
        assert payload["outputs"], folder
        assert payload["handoffs"], folder
