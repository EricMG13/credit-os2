"""Serve analyst inputs from the admitted Library publication and the account store."""

from __future__ import annotations

import logging
import re
import sqlite3
import unicodedata
from collections import defaultdict
from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal
from urllib.parse import SplitResult, parse_qs

from deploy_workflow import http_base
from deploy_workflow.accounts import entitlements
from deploy_workflow.accounts import store as account_store
from deploy_workflow.accounts.store import Account
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import direction, inputs, leading, model_call
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.inputs import RunRef
from deploy_workflow.iq.store import InputRow, RunMark, Snapshot
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE
from deploy_workflow.storage_core.protocols import StoreError

from . import admission, library_cards, market

PREFIX = "/connected/iq"
MAX_BODY = 16 * 1024

_LOG = logging.getLogger(__name__)
_FOLDER = re.compile(r"[\w. -]+")
_WITHDRAW = re.compile(r"/inputs/([^/]+)/withdraw")
_ASSIGN = re.compile(r"/unmatched/([^/]+)/assign")
_NOT_FOUND = "not_found"
_NOTE_KINDS = ("note", "research")
_DIRECTION_WORDS: dict[direction.Direction, str] = {
    "OW": "Overweight",
    "MW": "Market weight",
    "UW": "Underweight",
}
_MESSAGES = {
    "body_length_required": "A request body needs Content-Length.",
    "body_too_large": "A request body is at most 16 KiB.",
    "forbidden": "You do not have permission to do this.",
    "invalid_note": "Enter a plain-text note between 1 and 2,000 characters.",
    "invalid_request": "Invalid request.",
    "iq_unavailable": "Analyst inputs are switched off on this service.",
    "library_unavailable": "The library cannot be read right now.",
    "method_not_allowed": "Method not allowed.",
    "not_found": "No such analyst input or topic.",
    "private_case": "A note cannot be added to a private case.",
    "public_not_confirmed": "Confirm that the note holds only public information.",
    "reason_required": "Enter a plain-text reason between 1 and 500 characters.",
    "revision_conflict": "This changed elsewhere.",
    "source_matched": "This topic already belongs to a current issuer.",
    "unauthorized": "Sign in first.",
}

type Row = InputRow | RunMark
type ReplyBody = dict[str, object]


@dataclass(frozen=True)
class Deps:
    store: iq_store.Store
    layout: Layout
    accounts: Path
    desk: market.Desk | None
    host_private_dir: Path | None = None


@dataclass(frozen=True)
class Off:
    reason: iq_store.RefusalReason


@dataclass(frozen=True)
class Library:
    status: Literal["ready", "absent", "blocked", "unreadable"]
    runs: tuple[RunRef, ...]
    checked: bool
    run_keys: Mapping[str, str] = MappingProxyType({})

    @property
    def private_runs(self) -> frozenset[str]:
        return frozenset(run.folder for run in self.runs if run.label == "private")


@dataclass(frozen=True)
class _View:
    account: Account
    names: Mapping[int, str]
    folders: frozenset[str]
    folder: str | None
    coverage_owner_id: int | None = None


def is_iq_path(path: str) -> bool:
    return path.startswith(PREFIX + "/")


def _now() -> datetime:
    return datetime.now(UTC)


def _run_ref(row: Mapping[str, str | None], *, checked: bool) -> RunRef:
    recorded = row["recorded_name"]
    name = row["issuer_name"] if recorded is None else recorded
    folder, digest = row["folder"], row["delivery_sha256"]
    if folder is None or digest is None:
        raise library_store.LibraryStoreError("The published run is missing its folder or digest.")
    case_kind = row["case_kind"]
    return RunRef(
        folder=folder,
        issuer_id=row["issuer_id"],
        name=name or None,
        as_of=row["as_of"],
        published_at=row["published_at"],
        digest=digest,
        case_kind=case_kind,
        label=inputs.label_for(case_kind, checked=checked),
    )


def _begin_library(db: sqlite3.Connection, admitted: admission.AdmissionFilter) -> Library:
    try:
        db.execute("BEGIN")
        rows = library_store.list_runs(
            db,
            exclude_folders=admitted.unfinished,
            exclude_unreadable_stems=admitted.unreadable_stems,
        )
        meta = library_store.read_meta(db)
        marker = meta.get("case_kind_checked_by")
        checked = bool(marker) and marker == meta.get("publisher_code_digest")
        runs = tuple(_run_ref(row, checked=checked) for row in rows)
        keys = MappingProxyType({str(row["folder"]): str(row["run_key"]) for row in rows})
        return Library("ready", runs, checked, keys)
    except (library_store.LibraryStoreError, sqlite3.Error) as error:
        _LOG.warning("IQ library unavailable: unreadable (%s)", error)
        return Library("unreadable", (), False)


@contextmanager
def _library_session(layout: Layout) -> Iterator[tuple[Library, sqlite3.Connection | None]]:
    if not admission.has_library_db(layout):
        _LOG.warning("IQ library unavailable: absent")
        yield Library("absent", (), False), None
        return
    try:
        admitted = admission.admitted_filter(layout)
        if admitted.state_blocked:
            _LOG.warning("IQ library unavailable: blocked")
            yield Library("blocked", (), False), None
            return
        db = admission.open_library_ro(layout)
    except (library_store.LibraryStoreError, sqlite3.Error) as error:
        _LOG.warning("IQ library unavailable: unreadable (%s)", error)
        yield Library("unreadable", (), False), None
        return
    with closing(db):
        library = _begin_library(db, admitted)
        try:
            yield library, db if library.status == "ready" else None
        finally:
            if db.in_transaction:
                try:
                    db.execute("ROLLBACK")
                except sqlite3.Error as error:
                    _LOG.warning("IQ library rollback failed (%s).", type(error).__name__)


def _library(layout: Layout) -> Library:
    with _library_session(layout) as (library, _):
        return library


def _require_library(layout: Layout) -> Library:
    library = _library(layout)
    if library.status != "ready":
        raise _error(409, "library_unavailable")
    return library


@contextmanager
def _require_library_session(layout: Layout) -> Iterator[tuple[Library, sqlite3.Connection]]:
    with _library_session(layout) as (library, db):
        if library.status != "ready" or db is None:
            raise _error(409, "library_unavailable")
        yield library, db


def _find_run(library: Library, value: object) -> RunRef | None:
    if not isinstance(value, str) or value in {".", ".."} or not _FOLDER.fullmatch(value):
        return None
    return next((run for run in library.runs if run.folder == value), None)


def _require_run(library: Library, value: object) -> RunRef:
    run = _find_run(library, value)
    if run is None:
        raise http_base.refuse(404, "unknown report")
    return run


def _view(deps: Deps, account: Account, library: Library, folder: str | None = None) -> _View:
    with closing(account_store.open_db(deps.accounts, create=False)) as db:
        names = {
            person.id: account_store.effective_analyst_name(person) or person.display_name
            for person in account_store.list_accounts(db)
        }
    return _View(account, names, frozenset(run.folder for run in library.runs), folder)


def _author(account_id: int, viewer: _View) -> dict[str, str]:
    name = viewer.names.get(account_id)
    if name is None:
        _LOG.warning("IQ author account missing: %s", account_id)
        name = "Former account"
    return {"name": name, "initials": inputs.initials(name)}


def _row_id(row: Row) -> int | str:
    return row.id if isinstance(row, InputRow) else f"r{row.n}"


def _reviewed(row: Row, viewer: _View) -> ReplyBody:
    return {
        "id": _row_id(row),
        "rev": row.rev,
        "author": _author(row.author_id, viewer),
        "committedAt": row.committed_at,
        "mine": row.author_id == viewer.account.id,
    }


def _published(row: InputRow, viewer: _View) -> ReplyBody:
    return _reviewed(row, viewer) | {
        "runAsOf": row.run_as_of,
        "runAvailable": row.run_id in viewer.folders,
        "onThisRun": row.run_id is not None and row.run_id == viewer.folder,
        "text": row.text,
        "figuresUnchecked": row.kind != "reviewed" and inputs.has_figures(row.text or ""),
    }


def _withdrawn(row: Row, viewer: _View) -> ReplyBody:
    if row.withdrawn_by is None:
        raise RuntimeError("A withdrawn analyst input is missing its actor.")
    return {
        "id": _row_id(row),
        "author": _author(row.author_id, viewer),
        "committedAt": row.committed_at,
        "withdrawnBy": _author(row.withdrawn_by, viewer),
        "withdrawnAt": row.withdrawn_at,
        "reason": row.withdrawn_reason,
    }


def _conflict(error: iq_store.RevisionConflict) -> ReplyBody:
    return {"id": error.input_id, "rev": error.rev, "state": error.state}


def _refusal(code: str) -> ReplyBody:
    return {"error": code, "message": _MESSAGES[code]}


def _error(status: int, code: str) -> http_base.Reply:
    return http_base.Reply(status, _refusal(code))


def _method_not_allowed(allow: str) -> http_base.Reply:
    return http_base.Reply(405, _refusal("method_not_allowed"), {"Allow": allow})


def _read_json(handler: http_base.Handler) -> dict[str, object]:
    try:
        body = handler.json_body(MAX_BODY)
    except http_base.Reply as error:
        codes = {411: "body_length_required", 413: "body_too_large"}
        raise _error(error.status, codes.get(error.status, "invalid_request")) from None
    if not isinstance(body, dict):
        raise _error(400, "invalid_request")
    return body


def _text(value: object, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    trimmed = value.strip()
    if not 1 <= len(trimmed) <= limit:
        return None
    if any(c != "\n" and unicodedata.category(c) in {"Cc", "Cf", "Cs"} for c in value):
        return None
    return trimmed


def _public_inputs(snap: Snapshot, key: str) -> list[InputRow]:
    topic = inputs.topic_for(key, snap)
    if topic is None:
        return []
    return [row for row in snap.inputs if row.topic_id == topic.id and row.label == "public"]


def _input_order(row: Row) -> tuple[str, int]:
    return row.committed_at, row.id if isinstance(row, InputRow) else row.n


def _reviews(run: RunRef, rows: list[InputRow], snap: Snapshot) -> list[Row]:
    if run.label == "private":
        return [
            mark
            for mark in snap.run_marks
            if mark.run_id == run.folder and mark.state == "published"
        ]
    return [
        row
        for row in rows
        if row.run_id == run.folder and row.kind == "reviewed" and row.state == "published"
    ]


def _can_write(account: Account) -> bool:
    return account.profile_type in {"analyst", "admin"}


def _published_rec(row: InputRow, viewer: _View) -> ReplyBody:
    return _reviewed(row, viewer) | {
        "runAsOf": row.run_as_of,
        "runAvailable": row.run_id in viewer.folders,
        "onThisRun": row.run_id is not None and row.run_id == viewer.folder,
        "grade": row.grade,
    }


def _follower(row: InputRow, agrees: bool, viewer: _View) -> ReplyBody:
    verb = "Agrees" if agrees else "Differs"
    author_name = viewer.names[row.author_id]
    return _published_rec(row, viewer) | {
        "agrees": agrees,
        "label": f"{verb}: {row.grade}, {author_name}",
    }


def _cp6_sections(
    payload: dict[str, Any], output: dict[str, Any] | None
) -> list[dict[str, Any]] | None:
    if output is None or output.get("parseError"):
        return None
    sha256 = output.get("sha256")
    handoffs = payload.get("handoffs")
    if not isinstance(sha256, str) or not sha256 or not isinstance(handoffs, dict):
        return None
    sections = handoffs.get(sha256)
    if not isinstance(sections, list) or library_cards._blocked(output, sections):
        return None
    return sections


def _read_model_call(
    db: sqlite3.Connection, run: RunRef, run_key: str
) -> direction.ModelCall | None:
    if run.label != "public":
        return None
    payload = library_store.get_run_payload(db, run.folder)
    if payload is None:
        return None
    run_record = payload.get("run")
    if not isinstance(run_record, dict):
        return None
    modules = run_record.get("modules")
    if not isinstance(modules, dict) or not isinstance(modules.get("CP-6"), dict):
        return None
    output = library_cards._designated_output(payload, run_record, run_key, "CP-6")
    sections = _cp6_sections(payload, output)
    if sections is None:
        return None
    return model_call.read_call(
        sections, portfolio=run_record.get("pathway") == "portfolio_decision"
    )


def _comparison(grade: str, call: direction.ModelCall | None) -> ReplyBody:
    outcome = direction.compare(grade, call)
    if isinstance(outcome, direction.NoModelCall):
        return {"kind": "none", "text": "No model call to compare"}
    if isinstance(outcome, direction.Agrees):
        word = _DIRECTION_WORDS[outcome.direction]
        return {
            "kind": "agrees",
            "direction": outcome.direction,
            "text": f"Agrees with the model: {word}",
            "computed": True,
        }
    word = _DIRECTION_WORDS[outcome.analyst]
    return {
        "kind": "differs",
        "analyst": outcome.analyst,
        "modelValue": outcome.model_value,
        "text": f"Differs from the model: analyst {word}, model {outcome.model_value}",
        "computed": True,
    }


def _coverage_owner(layout: Layout, folder: Path | None, issuer_id: str | None) -> int | None:
    if folder is None or not issuer_id:
        return None
    try:
        if not (folder / HOST_PRIVATE_FILE).is_file():
            return None
        with closing(
            entitlements.open_host_private(folder, shared_root=layout.root, read_only=True)
        ) as db:
            owner = entitlements.get_coverage_owner(db, issuer_id)
    except (StoreError, sqlite3.DatabaseError, OSError) as error:
        _LOG.warning("Coverage owner unavailable (%s).", type(error).__name__)
        return None
    return owner.owner_user_id if owner is not None else None


def _leading_reply(
    db: sqlite3.Connection, run: RunRef, rows: list[InputRow], viewer: _View, run_key: str
) -> ReplyBody | None:
    coverage_owner_id = viewer.coverage_owner_id
    lead = (
        leading.leading(rows)
        if coverage_owner_id is None
        else leading.leading_for_coverage(rows, coverage_owner_id=coverage_owner_id)
    )
    withdrawn_recs = [
        row for row in rows if row.kind == "recommendation" and row.state == "withdrawn"
    ]
    if lead is None and not withdrawn_recs:
        return None
    if lead is None:
        return {
            "leader": None,
            "comparison": None,
            "followers": [],
            "withdrawn": [_withdrawn(row, viewer) for row in withdrawn_recs],
        }
    by_id = {row.id: row for row in rows if row.kind == "recommendation"}
    leader_row = by_id[lead.leader.id]
    leader = _published_rec(leader_row, viewer)
    leader["coverageOwner"] = leader_row.author_id == coverage_owner_id
    call = _read_model_call(db, run, run_key)
    return {
        "leader": leader,
        "comparison": _comparison(leader_row.grade or "", call),
        "followers": [_follower(by_id[f.row.id], f.agrees, viewer) for f in lead.others],
        "withdrawn": [_withdrawn(row, viewer) for row in withdrawn_recs],
    }


def _get_inputs(deps: Deps, url: SplitResult, account: Account) -> http_base.Reply:
    with _require_library_session(deps.layout) as (library, db):
        values = parse_qs(url.query, keep_blank_values=True).get("run", [])
        run = _require_run(library, values[0] if len(values) == 1 else None)
        issuer = inputs.issuer_of(run.folder, library.runs)
        snap = deps.store.snapshot(library.private_runs)
        rows = sorted(_public_inputs(snap, issuer.key), key=_input_order, reverse=True)
        viewer = replace(
            _view(deps, account, library, run.folder),
            coverage_owner_id=_coverage_owner(deps.layout, deps.host_private_dir, run.issuer_id),
        )
        notes = [row for row in rows if row.kind in _NOTE_KINDS and row.state == "published"]
        withdrawn = [row for row in rows if row.kind in _NOTE_KINDS and row.state == "withdrawn"]
        reviews = sorted(_reviews(run, rows, snap), key=_input_order, reverse=True)
        can_write = _can_write(account)
        run_key = library.run_keys.get(run.folder, run.folder)
        return http_base.Reply(
            200,
            {
                "run": {"folder": run.folder, "asOf": run.as_of, "latest": run == issuer.runs[0]},
                "canWrite": can_write,
                "canNote": can_write and run.label == "public",
                "notes": [_published(row, viewer) for row in notes],
                "withdrawn": [_withdrawn(row, viewer) for row in withdrawn],
                "reviewed": [_reviewed(row, viewer) for row in reviews],
                "leading": _leading_reply(db, run, rows, viewer, run_key),
            },
        )


def _badge(mark: inputs.Mark, viewer: _View) -> ReplyBody:
    author = (
        _author(mark.author_id, viewer)
        if mark.author_id is not None
        else {"name": None, "initials": None}
    )
    return {
        "kind": mark.kind,
        "dashed": mark.dashed,
        "others": mark.others,
        "differs": mark.differs,
        **author,
    }


def _model_calls(
    db: sqlite3.Connection,
    issuers: Mapping[str, inputs.Issuer],
    snap: Snapshot,
    run_keys: Mapping[str, str],
) -> dict[str, direction.ModelCall | None]:
    calls: dict[str, direction.ModelCall | None] = {}
    recs_by_topic: dict[int, set[str]] = defaultdict(set)
    for row in snap.inputs:
        if (
            row.kind == "recommendation"
            and row.state == "published"
            and row.label == "public"
            and row.run_id is not None
        ):
            recs_by_topic[row.topic_id].add(row.run_id)
    for key, group in issuers.items():
        topic = inputs.topic_for(key, snap)
        rec_runs = recs_by_topic.get(topic.id) if topic is not None else None
        if not rec_runs:
            continue
        for index, run in enumerate(group.runs):
            if run.label != "public":
                continue
            if (index == 0 or run.folder in rec_runs) and run.folder not in calls:
                run_key = run_keys.get(run.folder, run.folder)
                calls[run.folder] = _read_model_call(db, run, run_key)
    return calls


def _get_marks(deps: Deps, account: Account) -> http_base.Reply:
    with _require_library_session(deps.layout) as (library, db):
        snap = deps.store.snapshot(library.private_runs)
        viewer = _view(deps, account, library)
        issuers = inputs.issuers(library.runs)
        calls = _model_calls(db, issuers, snap, library.run_keys)
        latest = {
            run.folder: issuer.runs[0].folder for issuer in issuers.values() for run in issuer.runs
        }
        return http_base.Reply(
            200,
            {
                "issuers": {
                    item.latest: {**_badge(item.mark, viewer), "has": item.has, "needs": item.needs}
                    for item in inputs.issuer_marks(library.runs, snap, model_calls=calls).values()
                },
                "runs": {
                    folder: {**_badge(mark, viewer), "latestRun": latest[folder]}
                    for folder, mark in inputs.run_marks(
                        library.runs, snap, model_calls=calls
                    ).items()
                },
            },
        )


def _add(deps: Deps, run: RunRef, library: Library, new: iq_store.NewInput) -> tuple[Row, bool]:
    if run.label == "private":
        return deps.store.add_run_mark(
            run.folder,
            new.author_id,
            run_as_of=run.as_of,
            run_digest=run.digest,
            run_case_kind=run.case_kind,
            now=_now(),
        )
    issuer = inputs.issuer_of(run.folder, library.runs)
    return deps.store.add(issuer.key, new, now=_now())


def _post_input(handler: http_base.Handler, deps: Deps, account: Account) -> http_base.Reply:
    if not _can_write(account):
        raise _error(403, "forbidden")
    body = _read_json(handler)
    kind = body.get("kind")
    if not isinstance(kind, str) or kind not in ("note", "reviewed"):
        raise _error(400, "invalid_request")
    text = _text(body.get("text"), 2000) if kind == "note" else None
    if kind == "note" and text is None:
        raise _error(400, "invalid_note")
    library = _require_library(deps.layout)
    run = _require_run(library, body.get("run"))
    if kind == "note":
        if run.label == "private":
            raise _error(409, "private_case")
        if body.get("publicConfirmed") is not True:
            raise _error(400, "public_not_confirmed")
    viewer = _view(deps, account, library, run.folder)
    new = iq_store.NewInput(
        kind, account.id, text, run.folder, run.as_of, run.digest, run.case_kind, run.label
    )
    row, created = _add(deps, run, library, new)
    payload = (
        _published(row, viewer)
        if kind == "note" and isinstance(row, InputRow)
        else _reviewed(row, viewer)
    )
    return http_base.Reply(201 if created else 200, payload)


def _number(value: str) -> int:
    if len(value) <= 19 and value.isascii() and value.isdecimal():
        return int(value)
    raise _error(404, _NOT_FOUND)


def _withdrawal_row(deps: Deps, library: Library, raw_id: str, named_run: object) -> Row:
    run: RunRef | None = None
    if raw_id.startswith("r"):
        run = _find_run(library, named_run)
        if run is None or run.label != "private":
            raise _error(404, _NOT_FOUND)
    number = _number(raw_id if run is None else raw_id[1:])
    snap = deps.store.snapshot(library.private_runs)
    row: Row | None
    if run is None:
        row = next(
            (item for item in snap.inputs if item.id == number and item.label == "public"), None
        )
    else:
        folder = run.folder
        row = next(
            (mark for mark in snap.run_marks if mark.run_id == folder and mark.n == number),
            None,
        )
    if row is None:
        raise _error(404, _NOT_FOUND)
    return row


def _withdrawal_reason(row: Row, account: Account, value: object) -> str | None:
    owner = row.author_id == account.id
    if not owner and account.profile_type != "admin":
        raise _error(403, "forbidden")
    reason = _text(value, 500)
    reviewed = isinstance(row, RunMark) or row.kind == "reviewed"
    if reason is None and (value is not None or not (owner and reviewed)):
        raise _error(400, "reason_required")
    return reason


def _revision_field(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise _error(400, "invalid_request")
    return value


def _withdraw(
    handler: http_base.Handler, deps: Deps, account: Account, raw_id: str
) -> http_base.Reply:
    if not _can_write(account):
        raise _error(403, "forbidden")
    body = _read_json(handler)
    library = _require_library(deps.layout)
    row = _withdrawal_row(deps, library, raw_id, body.get("run"))
    reason = _withdrawal_reason(row, account, body.get("reason"))
    rev = _revision_field(body.get("rev"))
    viewer = _view(deps, account, library)
    try:
        result: Row
        if isinstance(row, RunMark):
            result = deps.store.withdraw_run_mark(
                row.run_id, row.n, rev=rev, actor_id=account.id, reason=reason, now=_now()
            )
        else:
            result = deps.store.withdraw(
                row.id, rev=rev, actor_id=account.id, reason=reason, now=_now()
            )
    except iq_store.Missing:
        raise _error(404, _NOT_FOUND) from None
    except iq_store.RevisionConflict as error:
        body = _refusal("revision_conflict") | {"current": _conflict(error)}
        raise http_base.Reply(409, body) from None
    return http_base.Reply(200, _withdrawn(result, viewer))


def _require_admin(account: Account) -> None:
    if account.profile_type != "admin":
        raise _error(403, "forbidden")


def _admin_input(row: InputRow, viewer: _View) -> ReplyBody:
    payload = _withdrawn(row, viewer) if row.state == "withdrawn" else _published(row, viewer)
    return payload | {"kind": row.kind, "state": row.state}


def _unmatched_issuer_topic(
    key: str,
    topic: inputs.IssuerTopic | None,
    snap: iq_store.Snapshot,
    with_inputs: set[int],
) -> dict[str, Any] | None:
    if topic is not None:
        return topic._asdict()
    stored = snap.topics.get(key)
    if stored is None or stored.id in with_inputs:
        return None
    return {"id": stored.id, "rev": stored.rev, "inputs": 0}


def _get_unmatched(deps: Deps, account: Account) -> http_base.Reply:
    _require_admin(account)
    library = _require_library(deps.layout)
    snap = deps.store.snapshot(library.private_runs)
    state = inputs.unmatched(library.runs, snap)
    issuers = inputs.issuers(library.runs)
    viewer = _view(deps, account, library)
    topics = {topic.id: topic for topic in snap.topics.values()}
    with_inputs = {row.topic_id for row in snap.inputs}
    selected: dict[int, list[ReplyBody]] = {topic_id: [] for topic_id in state.topics}
    for row in snap.inputs:
        if (
            row.topic_id in selected
            and row.label == "public"
            and row.state in {"published", "withdrawn"}
        ):
            selected[row.topic_id].append(_admin_input(row, viewer))
    return http_base.Reply(
        200,
        {
            "topics": [
                {"id": tid, "rev": topics[tid].rev, "key": topics[tid].key, "inputs": selected[tid]}
                for tid in state.topics
            ],
            "issuers": [
                {
                    "run": issuers[key].runs[0].folder,
                    "key": key,
                    "name": issuers[key].name,
                    "topic": _unmatched_issuer_topic(key, topic, snap, with_inputs),
                }
                for key, topic in state.issuers.items()
            ],
        },
    )


def _topic_revision(topic: iq_store.Topic | None) -> tuple[int, int] | None:
    return (topic.id, topic.rev) if topic is not None else None


def _move_conflict(source: tuple[int, int], target: tuple[int, int] | None) -> http_base.Reply:
    current = {
        "source": {"id": source[0], "rev": source[1]},
        "target": None if target is None else {"id": target[0], "rev": target[1]},
    }
    return http_base.Reply(409, _refusal("revision_conflict") | {"current": current})


def _target_selection(body: dict[str, object]) -> tuple[int, int] | None:
    if not {"targetTopicId", "targetRev"} <= body.keys():
        raise _error(400, "invalid_request")
    topic_id, rev = body["targetTopicId"], body["targetRev"]
    if topic_id is None and rev is None:
        return None
    return _revision_field(topic_id), _revision_field(rev)


def _assign(
    handler: http_base.Handler, deps: Deps, account: Account, raw_id: str
) -> http_base.Reply:
    _require_admin(account)
    body = _read_json(handler)
    reason = _text(body.get("reason"), 500)
    if reason is None:
        raise _error(400, "reason_required")
    library = _require_library(deps.layout)
    run = _require_run(library, body.get("run"))
    source_id = _number(raw_id)
    snap = deps.store.snapshot(library.private_runs)
    source = next((topic for topic in snap.topics.values() if topic.id == source_id), None)
    if source is None:
        raise _error(404, _NOT_FOUND)
    issuers = inputs.issuers(library.runs)
    if source.key in issuers:
        raise _error(409, "source_matched")
    issuer = inputs.issuer_of(run.folder, library.runs)
    key = body.get("targetKey")
    if not isinstance(key, str):
        raise _error(400, "invalid_request")
    if key != issuer.key:
        target = inputs.topic_for(issuer.key, snap)
        raise _move_conflict((source.id, source.rev), _topic_revision(target))
    try:
        moved = deps.store.move_inputs(
            source.id,
            issuer.key,
            source_rev=_revision_field(body.get("sourceRev")),
            target=_target_selection(body),
            actor_id=account.id,
            reason=reason,
            now=_now(),
        )
    except iq_store.Missing:
        raise _error(404, _NOT_FOUND) from None
    except iq_store.TopicConflict as error:
        raise _move_conflict(error.source, error.target) from None
    return http_base.Reply(200, {"target": moved.id, "rev": moved.rev})


def _collection(
    handler: http_base.Handler, url: SplitResult, deps: Deps, account: Account
) -> http_base.Reply:
    if handler.command == "GET":
        return _get_inputs(deps, url, account)
    if handler.command == "POST":
        return _post_input(handler, deps, account)
    raise _method_not_allowed("GET, POST")


def _get_only(path: str, deps: Deps, account: Account, *, method: str) -> http_base.Reply:
    if method != "GET":
        raise _method_not_allowed("GET")
    return _get_marks(deps, account) if path == "/marks" else _get_unmatched(deps, account)


def _dispatch(
    handler: http_base.Handler, url: SplitResult, deps: Deps, account: Account
) -> http_base.Reply:
    path = url.path.removeprefix(PREFIX)
    if path == "/inputs":
        return _collection(handler, url, deps, account)
    if path in {"/marks", "/unmatched"}:
        return _get_only(path, deps, account, method=handler.command)
    if match := _WITHDRAW.fullmatch(path):
        write = _withdraw
    elif match := _ASSIGN.fullmatch(path):
        write = _assign
    else:
        raise _error(404, _NOT_FOUND)
    if handler.command != "POST":
        raise _method_not_allowed("POST")
    return write(handler, deps, account, match[1])


def reply(
    handler: http_base.Handler, url: SplitResult, deps: Deps | Off | None, account: Account | None
) -> http_base.Reply | None:
    if deps is None or not is_iq_path(url.path):
        return None
    if account is None or account.disabled:
        raise _error(401, "unauthorized")
    if isinstance(deps, Off):
        body = _refusal("iq_unavailable")
        if account.profile_type == "admin":
            body["reason"] = deps.reason
        return http_base.Reply(409, body)
    return _dispatch(handler, url, deps, account)
