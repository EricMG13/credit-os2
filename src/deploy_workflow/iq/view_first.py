"""D1021 view-first enforcement for IQ workflow steps and thesis publishing."""

from __future__ import annotations

import sqlite3
import unicodedata
from collections.abc import Sequence
from datetime import datetime
from typing import Final

from deploy_workflow.accounts.store import _UNPRINTABLE, utc_text

POINTS: Final[tuple[str, ...]] = ("direction", "call", "order_of_names", "what_would_change")
_LABELS = ("Direction", "The call", "Order of names", "What would change the view")
POINT_LABELS: Final[dict[str, str]] = dict(zip(POINTS, _LABELS, strict=True))
_NF = "Not found."


class ViewFirstRequired(Exception):
    """Analyst view-first points are missing for the requested step or publish."""

    def __init__(self, missing: Sequence[str]) -> None:
        self.missing: tuple[str, ...] = tuple(missing)
        super().__init__(f"View-first points required: {', '.join(self.missing)}")


def _pint(value: object, field: str) -> int:
    if type(value) is not int:
        raise TypeError(f"{field} must be an integer.")
    if not 1 <= value < 2**63:
        raise ValueError(f"{field} must be a positive 64-bit integer.")
    return value


def _vtext(text: object, field: str = "text") -> str:
    if not isinstance(text, str):
        raise TypeError(f"{field} must be a string.")
    if not 1 <= len(text) <= 2000 or not text.strip():
        raise ValueError(f"{field} must be 1..2000 non-blank characters.")
    if any(ch != "\n" and unicodedata.category(ch) in _UNPRINTABLE for ch in text):
        raise ValueError(f"{field} contains unprintable characters.")
    return text


def _check_tv(db: sqlite3.Connection, owner_id: int, tv_id: int) -> None:
    _pint(tv_id, "thesis_version_id")
    sql = "SELECT i.owner_id FROM thesis_versions tv JOIN ideas i ON i.id=tv.idea_id WHERE tv.id=?"
    row = db.execute(sql, (tv_id,)).fetchone()
    if row is None or row[0] != owner_id:
        raise LookupError(_NF)


def _check_scope(
    db: sqlite3.Connection, oid: int, sid: str | None, cid: str | None, tv_id: int | None
) -> None:
    if tv_id is not None:
        _check_tv(db, oid, tv_id)
    if sid is not None:
        row = db.execute("SELECT owner_id FROM sessions WHERE id=?", (sid,)).fetchone()
        if row is None or row[0] != oid:
            raise LookupError(_NF)
    if cid is not None:
        sql = "SELECT owner_id, session_id, thesis_version_id FROM iq_chains WHERE id=?"
        crow = db.execute(sql, (cid,)).fetchone()
        if crow is None or crow[0] != oid or (sid is not None and crow[1] != sid):
            raise LookupError(_NF)
        if tv_id is not None and crow[2] != tv_id:
            raise ValueError("Chain thesis version does not match thesis_version_id.")


def record(  # noqa: PLR0913 - signature fixed by plan PD-27-3
    db: sqlite3.Connection,
    *,
    owner_id: int,
    point: str,
    text: str,
    now: datetime,
    session_id: str | None = None,
    chain_id: str | None = None,
    thesis_version_id: int | None = None,
    subject_key: str | None = None,
) -> int:
    """Append one analyst view-first point inside the caller's write transaction."""
    if not db.in_transaction:
        raise ValueError("A write transaction is required.")
    _pint(owner_id, "owner_id")
    if point not in POINTS:
        raise ValueError("Unknown view-first point.")
    cleaned = _vtext(text)
    if subject_key is not None:
        _vtext(subject_key, field="subject_key")
    _check_scope(db, owner_id, session_id, chain_id, thesis_version_id)
    vals = (owner_id, session_id, chain_id, thesis_version_id, subject_key, point, cleaned)
    row = db.execute(
        "INSERT INTO iq_view_first (owner_id,session_id,chain_id,thesis_version_id,subject_key,"
        "point,text,created_at) VALUES (?,?,?,?,?,?,?,?) RETURNING id",
        (*vals, utc_text(now)),
    ).fetchone()
    return int(row[0])


def missing_points(  # noqa: PLR0913 - signature fixed by plan PD-27-3
    db: sqlite3.Connection,
    *,
    owner_id: int,
    required: Sequence[str],
    session_id: str | None = None,
    chain_id: str | None = None,
    thesis_version_id: int | None = None,
    subject_key: str | None = None,
) -> tuple[str, ...]:
    """Return required points not yet recorded for the exact scope."""
    _pint(owner_id, "owner_id")
    if thesis_version_id is not None:
        _pint(thesis_version_id, "thesis_version_id")
    sql = (
        "SELECT DISTINCT point FROM iq_view_first"
        " WHERE owner_id=? AND session_id IS ? AND chain_id IS ? AND thesis_version_id IS ?"
    )
    params: tuple[object, ...] = (owner_id, session_id, chain_id, thesis_version_id)
    if subject_key is not None:
        sql += " AND subject_key = ?"
        params = (*params, subject_key)
    present = {r[0] for r in db.execute(sql, params)}
    return tuple(p for p in required if p not in present)


def require_for_step(  # noqa: PLR0913 - signature fixed by plan PD-27-3
    db: sqlite3.Connection,
    *,
    owner_id: int,
    required: Sequence[str],
    session_id: str | None = None,
    chain_id: str | None = None,
    thesis_version_id: int | None = None,
    subject_key: str | None = None,
) -> None:
    """Raise ViewFirstRequired if any required point is absent for the exact scope."""
    missing = missing_points(
        db,
        owner_id=owner_id,
        required=required,
        session_id=session_id,
        chain_id=chain_id,
        thesis_version_id=thesis_version_id,
        subject_key=subject_key,
    )
    if missing:
        raise ViewFirstRequired(missing)


def check_publish_view_first(
    db: sqlite3.Connection, *, author_id: int, author_active: bool, thesis_version_id: int
) -> None:
    """Verify server-side view-first prerequisite apart from any publishing page."""
    if author_active is not True:
        raise PermissionError("Author account is disabled.")
    _pint(author_id, "author_id")
    _check_tv(db, author_id, thesis_version_id)
    sql = "SELECT 1 FROM iq_view_first WHERE owner_id=? AND thesis_version_id=? LIMIT 1"
    if db.execute(sql, (author_id, thesis_version_id)).fetchone() is None:
        raise ViewFirstRequired(POINTS)
