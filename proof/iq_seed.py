"""Publish deterministic IQ fixtures through the real Library store."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from deploy_workflow import update_library
from deploy_workflow.accounts import store as account_store
from deploy_workflow.credit_os import library_store
from deploy_workflow.credit_os.store import issuer_groups, visual_catalogue
from deploy_workflow.inbox import runs as scheduler_runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import store as iq_store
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
    pathway: str = PATHWAY
    cp6: str | None = None


def _cp6(body: str, *, heading: str = "Action bias", bottom: str = "Committee view.") -> str:
    return (
        "# CP-6 handoff\n\n## Request\nTest.\n\n## Findings\n\n"
        f"### Bottom line\n\n{bottom}\n\n### {heading}\n\n{body}\n\n## Sources\n- fixture\n"
    )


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


def _bias_run(
    folder: str,
    issuer_id: str,
    name: str,
    bias: str,
    *,
    case_kind: str | None = "public",
) -> _Run:
    body = f"Final Action Bias: {bias}."
    return _Run(folder, issuer_id, name, case_kind=case_kind, cp6=_cp6(body))


_BIAS_TEXT = (
    "S1:Starter Position,S2:Starter Position,H1:Core Hold,N2:Neutral,O1:Overweight,"
    "U2:Underweight,A2:Add / Increase,R2:Reduce / Trim,E2:Exit,V2:Avoid,D1:Core Hold"
)
_Z1 = _cp6("Final Sizing Posture: Include.", heading="Portfolio posture")
_B1 = _cp6("Final Action Bias: Core Hold.", bottom="Not assessable: missing data.")
_BIAS_NAMES = {"N2": "Neutral Corp", "U2": "Underweight Corp"}
_ORDER1 = (
    _Run("P1", "XP", "Example P", JUNE, JULY, cp6=_cp6("Final Action Bias: Watchlist.")),
    _bias_run("P2", "XP", "Example P", "Core Hold"),
    _Run("W1", "XW", "Example W", JUNE, JULY, cp6=_cp6("Final Action Bias: Core Hold.")),
    _bias_run("W2", "XW", "Example W", "Watchlist"),
    _Run("Z1", "XZ", "Example Z", cp6=_Z1),
    _Run("B1", "XB", "Example B", cp6=_B1),
    _bias_run("C1", "XC", "Example C", "Core Hold.\n\nFinal Action Bias: Avoid"),
    *(
        _bias_run(f, f"X{f}", _BIAS_NAMES.get(f, f"Example {f}"), b)
        for f, b in (pair.split(":", 1) for pair in _BIAS_TEXT.split(","))
    ),
    _bias_run("Q1", "XQ", "Example Q", "Avoid", case_kind="private"),
    _bias_run("N1", "XN", "Example N", "Core Hold", case_kind=None),
    _bias_run("U1", "XU", "Example U", "Core Hold", case_kind="synthetic"),
)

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
    "order1": _ORDER1,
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
        "pathway": run.pathway,
        "assessmentScope": "standard",
        "publicationVerified": True,
    }
    summary = json.dumps(record)
    run_content = json.dumps({k: v for k, v in asdict(run).items() if k != "cp6" or v is not None})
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
        "pathway": run.pathway,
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
            extras: dict[str, Any] = {}
            if run.cp6 is not None:
                extras = {"modules": ("CP-0", "CP-1", "CP-6"), "answers": {"CP-6": run.cp6}}
            make_run(
                scratch,
                run.folder,
                issuer_id=f"t{run.folder.lower()}",
                issuer_name=run.name,
                as_of=run.as_of,
                pathway=run.pathway,
                **extras,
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


def _s(
    run_id: str,
    grade: str,
    who: str = "a",
    at: str = "2025-10-02T09:00:00+00:00",
    *,
    extra: tuple[str, str] = ("public", "published"),
) -> tuple[str, str, str, str, str, str, str | None, str | None, str | None]:
    return (run_id, grade, who, at, extra[0], extra[1], None, None, None)


def _wd(
    run_id: str, grade: str, at: str, wb: str, reason: str
) -> tuple[str, str, str, str, str, str, str | None, str | None, str | None]:
    return (run_id, grade, "a", at, "public", "withdrawn", wb, "2025-10-02T13:00:00+00:00", reason)


_MW_RUNS = ("S1", "H1", "N2", "O1", "U2", "A2", "R2", "E2", "V2", "Z1", "B1", "C1")
_ORDER1_SEEDS = (
    _s("P2", "Modest UW", "b", "2025-10-02T11:00:00+00:00"),
    _s("P2", "MW"),
    _s("P2", "Strong UW", "a", "2025-10-02T08:00:00+00:00", extra=("public", "replaced")),
    _wd("P2", "Strong OW", "2025-10-02T12:00:00+00:00", "admin", "superseded"),
    _s("W1", "Modest UW", "a", "2025-07-02T09:00:00+00:00"),
    _s("S2", "Modest OW"),
    *(_s(f, "MW") for f in _MW_RUNS),
    _s("N1", "Modest UW"),
    _s("Q1", "Strong OW", "b", "2025-10-02T13:00:00+00:00", extra=("private", "published")),
    _s("U1", "Strong OW", "b", "2025-10-02T13:00:00+00:00", extra=("private", "published")),
    _wd("D1", "Strong UW", "2025-10-02T09:00:00+00:00", "a", "retracted"),
)


def _topic_id(db: sqlite3.Connection, key: str) -> int:
    row = db.execute("SELECT id FROM topics WHERE key = ?", (key,)).fetchone()
    if row is not None:
        return int(row[0])
    created = db.execute(
        "INSERT INTO topics (key, rev, kind) VALUES (?, 1, 'issuer') RETURNING id", (key,)
    ).fetchone()
    if created is None:
        raise RuntimeError(f"Could not create topic {key}.")
    return int(created[0])


def seed_order1_inputs(accounts_dir: Path, layout: Layout) -> None:
    """Seed synthetic Order 1 recommendations into iq.db for the proof service."""
    with closing(account_store.open_db(accounts_dir, create=False)) as db:
        authors = {p.email.split("@", 1)[0]: p.id for p in account_store.list_accounts(db)}
    with closing(library_store.open_db(layout.engine / "library", read_only=True)) as db:
        meta = {
            r["folder"]: (r["issuer_key"], r["as_of"], r["delivery_sha256"], r["case_kind"])
            for r in db.execute(
                "SELECT folder, issuer_key, as_of, delivery_sha256, case_kind FROM runs"
            )
        }
    sql = (
        "INSERT INTO inputs (topic_id, kind, author_id, grade, run_id, run_as_of, run_digest,"
        " run_case_kind, label, state, committed_at, rev, withdrawn_by, withdrawn_at,"
        " withdrawn_reason) VALUES (?, 'recommendation', ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)"
    )
    with iq_store.Store(accounts_dir)._write() as db:
        for run_id, grade, who, at, label, state, wb, wat, reason in _ORDER1_SEEDS:
            key, as_of, digest, kind = meta[run_id]
            wb_id = None if wb is None else authors[wb]
            row = (_topic_id(db, key), authors[who], grade, run_id, as_of, digest, kind, label)
            db.execute(sql, row + (state, at, wb_id, wat, reason))
