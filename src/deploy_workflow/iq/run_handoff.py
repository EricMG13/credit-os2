"""A5 Run Hand-off drafts and immutable completion binding for IQ Slice 2."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final, Literal, NamedTuple
from uuid import uuid4

from deploy_vii.contracts import DEACTIVATED_PATHWAYS, PATHWAY_MODULES
from deploy_workflow.accounts.store import utc_text
from deploy_workflow.iq import chat, view_first

ACTIVE_PURPOSES: Final[frozenset[str]] = (
    frozenset(PATHWAY_MODULES) - DEACTIVATED_PATHWAYS
) - frozenset({"custom"})
_DIGEST_RE, _HEX32_RE = re.compile(r"^[0-9a-f]{64}$"), re.compile(r"^[0-9a-f]{32}$")
_NF = "Not found."


class RunDraft(NamedTuple):
    id: str
    session_id: str
    owner_id: int
    issuer_key: str
    issuer_name: str
    purpose: str
    file_ids: tuple[int, ...]
    file_marks: dict[int, str]
    label: Literal["public", "private"]
    state: Literal["draft", "queued", "running", "stopped", "ready"]
    queue_reason: str | None
    continue_url: str | None
    returned_run_id: str | None
    delivery_digest: str | None
    rev: int
    created_at: str
    updated_at: str


class DraftResult(NamedTuple):
    draft: RunDraft
    created: bool


@dataclass(frozen=True)
class DraftRequest:
    session_id: str
    owner_id: int
    issuer_key: str
    issuer_name: str
    purpose: str
    file_ids: Sequence[int] = ()
    issuer_run_label: str | None = None
    queue_reason: str | None = None


@dataclass(frozen=True)
class DraftBindRequest:
    draft_id: str
    expected_session_id: str
    run_id: str
    delivery_digest: str


def _vtext(value: object, field: str, limit: int = 200) -> str:
    cleaned = view_first._vtext(value, field)
    if len(cleaned) > limit or "\n" in cleaned:
        raise ValueError(f"{field} exceeds limit or contains newline.")
    return cleaned


def _draft(r: sqlite3.Row) -> RunDraft:
    marks = {int(k): str(v) for k, v in json.loads(r[7]).items()}
    lbl: Literal["public", "private"] = "public" if r[8] == "public" else "private"
    fids = tuple(int(x) for x in json.loads(r[6]))
    return RunDraft(
        r[0],
        r[1],
        r[2],
        r[3],
        r[4],
        r[5],
        fids,
        marks,
        lbl,
        r[9],
        r[10],
        r[11],
        r[12],
        r[13],
        r[14],
        r[15],
        r[16],
    )


def _file_marks(db: sqlite3.Connection, sid: str, fids: Sequence[int]) -> tuple[str, str, bool]:
    if isinstance(fids, (str, bytes, bytearray, memoryview)) or not isinstance(fids, Sequence):
        raise TypeError("file_ids must be a sequence of integers.")
    ordered = tuple(dict.fromkeys(view_first._pint(fid, "file_ids") for fid in fids))
    marks: dict[str, str] = {}
    q = "SELECT mark, state FROM files WHERE id=? AND session_id=?"
    for fid in ordered:
        r = db.execute(q, (fid, sid)).fetchone()
        if r is None:
            raise LookupError(_NF)
        if r[1] != "attached":
            raise ValueError("File is not attached.")
        marks[str(fid)] = str(r[0])
    priv = any(m != "public" for m in marks.values())
    return json.dumps(ordered), json.dumps(marks, sort_keys=True), priv


def create_or_reopen_draft(
    db: sqlite3.Connection, req: DraftRequest, *, now: datetime
) -> DraftResult:
    """Create or reopen the active A5 run draft for (session, issuer_key, purpose)."""
    if not db.in_transaction:
        raise ValueError("A write transaction is required.")
    view_first._pint(req.owner_id, "owner_id")
    if type(req.session_id) is not str:
        raise LookupError(_NF)
    view_first._check_scope(db, req.owner_id, req.session_id, None, None)
    s_row = db.execute("SELECT label FROM sessions WHERE id = ?", (req.session_id,)).fetchone()
    if s_row is None:
        raise LookupError(_NF)
    session_label = s_row[0]
    ikey, iname = _vtext(req.issuer_key, "issuer_key"), _vtext(req.issuer_name, "issuer_name")
    purp = _vtext(req.purpose, "purpose", 80)
    if purp not in ACTIVE_PURPOSES or req.issuer_run_label not in (None, "public", "private"):
        raise ValueError("Invalid purpose or issuer run label.")
    qr = _vtext(req.queue_reason, "queue_reason", 400) if req.queue_reason is not None else None
    f_js, m_js, has_priv = _file_marks(db, req.session_id, req.file_ids)
    is_priv = session_label != "public" or req.issuer_run_label not in (None, "public") or has_priv
    lbl = "private" if is_priv else "public"
    at = utc_text(now)
    q_o = (
        "SELECT id, label FROM iq_run_drafts WHERE session_id=? AND issuer_key=? AND purpose=?"
        " AND state IN ('draft','queued','running','stopped')"
    )
    open_r = db.execute(q_o, (req.session_id, ikey, purp)).fetchone()
    if open_r is not None:
        eff = "public" if open_r[1] == "public" and lbl == "public" else "private"
        q_u = (
            "UPDATE iq_run_drafts SET issuer_name=?,file_ids=?,file_marks=?,label=?,queue_reason=?,"
            "continue_url=NULL,rev=rev+1,updated_at=? WHERE id=? RETURNING *"
        )
        upd = db.execute(q_u, (iname, f_js, m_js, eff, qr, at, open_r[0])).fetchone()
        return DraftResult(_draft(upd), False)
    q_i = (
        "INSERT INTO iq_run_drafts VALUES (?,?,?,?,?,?,?,?,?,'draft',?,NULL,NULL,NULL,1,?,?)"
        " RETURNING *"
    )
    vals = (
        uuid4().hex,
        req.session_id,
        req.owner_id,
        ikey,
        iname,
        purp,
        f_js,
        m_js,
        lbl,
        qr,
        at,
        at,
    )
    return DraftResult(_draft(db.execute(q_i, vals).fetchone()), True)


def record_draft_result(
    db: sqlite3.Connection,
    req: DraftBindRequest,
    *,
    now: datetime,
    verify: Callable[[RunDraft, str, str], None],
) -> RunDraft:
    """Bind a completed run and digest immutably to a draft without waking the session (D523)."""
    if not callable(verify):
        raise TypeError("verify must be callable.")
    if not db.in_transaction:
        raise ValueError("A write transaction is required.")
    rid = _vtext(req.run_id, "run_id", 160)
    if not isinstance(req.delivery_digest, str):
        raise TypeError("delivery_digest must be a string.")
    if not _DIGEST_RE.fullmatch(req.delivery_digest):
        raise ValueError("delivery_digest must be 64 lowercase hex characters.")
    if not isinstance(req.draft_id, str) or not _HEX32_RE.fullmatch(req.draft_id):
        raise LookupError(_NF)
    row = db.execute("SELECT * FROM iq_run_drafts WHERE id=?", (req.draft_id,)).fetchone()
    if row is None or str(row[1]) != req.expected_session_id:
        raise LookupError(_NF)
    if row[9] == "ready" and row[12] is None:
        raise ValueError("Run draft is already ready.")
    if row[12] is not None:
        if (str(row[12]), str(row[13]), str(row[9])) == (rid, req.delivery_digest, "ready"):
            return _draft(row)
        raise ValueError("Run draft result is already bound.")
    draft = _draft(row)
    verify(draft, rid, req.delivery_digest)
    at = utc_text(now)
    q_r = (
        "UPDATE iq_run_drafts SET state='ready',returned_run_id=?,delivery_digest=?,"
        "rev=rev+1,updated_at=? WHERE id=? RETURNING *"
    )
    with chat._savepoint(db):
        upd = db.execute(q_r, (rid, req.delivery_digest, at, req.draft_id)).fetchone()
        chat._append_event(db, req.expected_session_id, (None, "notice", "run ready"), at)
    return _draft(upd)
