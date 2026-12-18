"""Publish deterministic IQ fixtures through the real Library store."""

from __future__ import annotations

import hashlib
import json
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from deploy_workflow import update_library
from deploy_workflow.credit_os import library_store
from deploy_workflow.credit_os.store import issuer_groups, visual_catalogue
from deploy_workflow.inbox import runs as scheduler_runs
from deploy_workflow.inbox.layout import Layout
from tests.library_fixtures import make_run

PATHWAY = "credit_snapshot"
JUNE = "2025-06-30"
SEPTEMBER = "2025-09-30"
JULY = "2025-07-02T09:00:00Z"
OCTOBER = "2025-10-02T09:00:00Z"
OCTOBER_LATE = "2025-10-02T15:00:00Z"


@dataclass(frozen=True)
class _Run:
    folder: str
    issuer_id: str | None
    name: str
    as_of: str = SEPTEMBER
    published_at: str | None = OCTOBER
    case_kind: str | None = "public"


_P0 = _Run("P0", None, "Example P", JUNE, JULY)
_P1 = replace(_P0, folder="P1", issuer_id="XP")
_P2 = _Run("P2", "XP", "Example P")
_P3 = replace(_P2, folder="P3")
_BASE = (
    _P1,
    _P2,
    _Run("Q1", "XQ", "Example Q", case_kind="private"),
    _Run("N1", "XN", "Example N", case_kind=None),
    _Run("U1", "XU", "Example U", case_kind="synthetic"),
)
_OTHER_ISSUERS = _BASE[2:]
_R1 = _Run("R1", "X2", "Example P", "2025-12-31", "2026-01-05T09:00:00Z")
_THREE_NAMES = (
    _Run("A1", None, "Example P", JUNE, JULY),
    _Run("B1", None, "Example P Holdings", JUNE, JULY),
    _Run("C1", None, "Curated P", JUNE, JULY),
)
_TIE_RUNS = (_P1, *_OTHER_ISSUERS)
_STALE_P0 = replace(_P0, as_of=SEPTEMBER, published_at=OCTOBER)

_SCENARIOS = {
    "base": _BASE,
    "mixed": (
        *_BASE,
        _Run("M1", "XM", "Example M", JUNE, JULY),
        _Run("M2", "XM", "Example M", case_kind="private"),
    ),
    "same-day": (*_BASE, replace(_P3, published_at=OCTOBER_LATE)),
    "same-day-swapped": (*_TIE_RUNS, replace(_P2, published_at=OCTOBER_LATE), _P3),
    "named": (_P0,),
    "renamed": (_P0, replace(_P2, folder="P1", issuer_id="X1")),
    "replaced": (_R1,),
    "retained-replaced": (_P0, _R1),
    "three-names-a": _THREE_NAMES,
    "three-names-b": (
        *_THREE_NAMES,
        *(_Run(f"D{n}", "X1", row.name) for n, row in enumerate(_THREE_NAMES, 1)),
    ),
    "ties-equal": (*_TIE_RUNS, _P2, _P3),
    "ties-equal-renamed": (*_TIE_RUNS, replace(_P2, folder="P3"), replace(_P3, folder="P2")),
    "ties-missing": (
        *_TIE_RUNS,
        replace(_P2, published_at=None),
        replace(_P3, published_at="not a time"),
    ),
    "ties-one-missing": (*_TIE_RUNS, _P2, replace(_P3, published_at=None)),
    "empty": (),
    "base-legacy": _BASE,
    "g-named": (_Run("G0", None, "Example G", JUNE, JULY),),
    "stale-x1": (_STALE_P0, replace(_P0, folder="E1", issuer_id="X1")),
    "stale-x2": (_STALE_P0, replace(_P0, folder="E2", issuer_id="X2")),
}


_Real = tuple[dict[str, Any], dict[str, Any]]


def _write(
    run: _Run, key: str, heading: str, real: _Real, *, latest: bool
) -> library_store.RunWrite:
    real_catalogue, real_payload = real
    catalogue = {
        **real_catalogue,
        "id": run.folder,
        "name": heading,
        "date": run.as_of,
        "latest": latest,
        "issuer": (run.issuer_id or run.folder).upper(),
    }
    record: dict[str, object] = {
        "folder": run.folder,
        "runKey": run.folder,
        "runId": run.folder,
        "issuerKey": key,
        "issuerId": run.issuer_id,
        "issuerHeading": heading,
        "issuerName": heading,
        "caseKind": run.case_kind,
        "asOf": run.as_of,
        "publishedAt": run.published_at,
        "pathway": PATHWAY,
        "assessmentScope": "standard",
        "publicationVerified": True,
    }
    summary = json.dumps(record)
    run_content = json.dumps({**asdict(run), "pathway": PATHWAY})
    hashes = [
        hashlib.sha256(f"{purpose}:{run_content}".encode()).hexdigest()
        for purpose in ("delivery", "workflow", "completion", "fingerprint")
    ]
    row: library_store.RunRow = {
        "folder": run.folder,
        "run_key": run.folder,
        "run_id": run.folder,
        "issuer_key": key,
        "issuer_id": run.issuer_id,
        "issuer_name": run.name,
        "recorded_name": run.name,
        "as_of": run.as_of,
        "pathway": PATHWAY,
        "case_kind": run.case_kind,
        "assessment_scope": "standard",
        "published_at": run.published_at,
        "publication_verified": 1,
        "latest": int(latest),
        "delivery_sha256": hashes[0],
        "workflow_sha256": hashes[1],
        "completion_sha256": hashes[2],
        "run_fingerprint_sha256": hashes[3],
        "catalogue_json": json.dumps(catalogue),
        "run_summary_json": summary,
        "not_assessable_json": "[]",
        "delivered_with_gaps_json": "[]",
        "updated_at": OCTOBER,
    }
    payload = {
        **real_payload,
        "run": {**real_payload["run"], **record},
        "catalogue": catalogue,
    }
    return library_store.RunWrite(row, payload)


def _real_publication(selected: tuple[_Run, ...]) -> dict[str, _Real]:
    """Publish the runs through the real publisher in a scratch workspace; read each back."""
    if not selected:
        return {}
    with TemporaryDirectory() as name:
        scratch = Path(name).resolve()
        for run in selected:
            # A unique issuer id per run keeps run ids distinct (P2 and P3 share issuer and date).
            make_run(
                scratch,
                run.folder,
                issuer_id=f"t{run.folder.lower()}",
                issuer_name=run.name,
                as_of=run.as_of,
            )
        published = update_library.update_library(scratch)
        if published.excluded or {row["id"] for row in published.runs} != {
            run.folder for run in selected
        }:
            raise ValueError(f"The scratch publication differs from the seed: {published.excluded}")
        found: dict[str, _Real] = {}
        with closing(library_store.open_db(scratch / "library", read_only=True)) as db:
            for run in selected:
                payload = library_store.get_run_payload(db, run.folder)
                row = db.execute(
                    "SELECT catalogue_json FROM runs WHERE folder=?", (run.folder,)
                ).fetchone()
                if payload is None or row is None:
                    raise ValueError(f"The scratch publication has no run {run.folder}.")
                found[run.folder] = json.loads(row["catalogue_json"]), payload
        return found


def runs(scenario: str) -> tuple[library_store.RunWrite, ...]:
    """Build complete publication rows for one named scenario."""
    selected = _SCENARIOS[scenario]
    real = _real_publication(selected)
    groups, _ = issuer_groups({run.folder: (run.name, run.issuer_id) for run in selected})
    latest: dict[str, str] = {}
    identities: dict[str, tuple[str, str]] = {}
    for run in selected:
        fields = groups[run.folder]
        key = fields["issuerKey"]
        if key is None:
            raise ValueError("Every seed run must have an issuer key.")
        identities[run.folder] = key, fields["issuerHeading"] or run.name
        latest[key] = max(latest.get(key, ""), run.as_of)
    return tuple(
        _write(run, key, heading, real[run.folder], latest=run.as_of == latest[key])
        for run in selected
        for key, heading in (identities[run.folder],)
    )


def publish(layout: Layout, scenario: str) -> library_store.PublicationState:
    """Use current publisher digests so start-up serves these rows unchanged."""
    directory = layout.engine / "library"
    legacy = scenario.endswith("-legacy")
    if legacy and library_store.db_path(directory).exists():
        raise ValueError("A legacy fixture requires a fresh Library store.")
    digests = update_library._build_digests(update_library._method_inputs(), visual_catalogue())
    meta = {**digests, "runs_digest": update_library._runs_digest(layout.engine)}
    if not legacy:
        meta["case_kind_checked_by"] = digests["publisher_code_digest"]
    directory.mkdir(parents=True, exist_ok=True)
    with closing(library_store.open_db(directory, create=True)) as db:
        return library_store.rebuild_atomic(db, runs=runs(scenario), meta_updates=meta)


def _admission(layout: Layout, folder: str, status: scheduler_runs.Status) -> None:
    layout.state.mkdir(parents=True, exist_ok=True)
    scheduler_runs.save(
        layout,
        scheduler_runs.Record(
            id=folder, pathway=PATHWAY, folder=folder, status=status, claimed_at=""
        ),
    )


def hide(layout: Layout, folder: str) -> None:
    """Hide a run using a real unfinished scheduler record."""
    _admission(layout, folder, "running")


def admit(layout: Layout, folder: str) -> None:
    """Admit a previously hidden run using a finished scheduler record."""
    _admission(layout, folder, "finished")
