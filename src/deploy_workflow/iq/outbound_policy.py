"""Resolve outbound locks from the current IQ session and Research Note."""

import json
import logging
import sqlite3

from deploy_workflow.iq import outbound, safelog
from deploy_workflow.storage_core.publications import NoteFileScanDto, is_note_web_locked

_LOG = logging.getLogger(__name__)


def _note_file_scans(
    db: sqlite3.Connection, idea_id: int, *, has_files: bool
) -> list[NoteFileScanDto]:
    query = (
        "SELECT sc.file_id, sc.scan_status, sc.matched_markers_json, "
        "sc.cleared_by, sc.cleared_reason, sc.scanned_at FROM main.note_file_scans sc "
    )
    if has_files:
        # Replacement retires recoverable scan failures. Marker hits remain binding.
        query += (
            "LEFT JOIN main.files f ON f.id = sc.file_id WHERE sc.idea_id = ? "
            "AND (f.state IS NOT 'replaced' OR sc.scan_status = 'marker_hit')"
        )
    else:
        query += "WHERE sc.idea_id = ?"
    scans = []
    rows = db.execute(query + " ORDER BY sc.file_id", (idea_id,))
    for file_id, status, markers_json, cleared_by, cleared_reason, scanned_at in rows:
        if not isinstance(markers_json, str):
            raise TypeError("attachment scan markers must be JSON text")
        scan = NoteFileScanDto.from_dict(
            {
                "file_id": file_id,
                "idea_id": idea_id,
                "scan_status": status,
                "matched_markers": json.loads(markers_json),
                "cleared_by": cleared_by,
                "cleared_reason": cleared_reason,
                "scanned_at": scanned_at,
            }
        )
        scans.append(scan)
    return scans


def _missing_attachment_scan(db: sqlite3.Connection, idea_id: int) -> bool:
    row = db.execute(
        "SELECT 1 FROM main.files f JOIN main.sessions s ON s.id = f.session_id "
        "LEFT JOIN main.note_file_scans sc ON sc.file_id = f.id AND sc.idea_id = s.idea_id "
        "WHERE s.idea_id = ? AND f.state = 'attached' AND sc.file_id IS NULL LIMIT 1",
        (idea_id,),
    ).fetchone()
    return row is not None


def _attachment_denial(db: sqlite3.Connection, idea_id: int, *, has_files: bool) -> str | None:
    locked, scan_reason = is_note_web_locked(_note_file_scans(db, idea_id, has_files=has_files))
    if locked:
        if not isinstance(scan_reason, str) or not (scan_reason := scan_reason.strip()):
            raise ValueError("invalid attachment scan denial")
        if scan_reason == "mnpi_marker_hit":
            return scan_reason
    if has_files and _missing_attachment_scan(db, idea_id):
        return "file_scan_unreadable"
    return scan_reason if locked else None


def _note_denial(db: sqlite3.Connection, idea_id: int) -> str | None:
    rows = db.execute(
        "SELECT lower(name), type FROM main.sqlite_schema "
        "WHERE lower(name) IN ('research_notes', 'note_file_scans', 'files')"
    ).fetchall()
    objects: dict[str, str] = dict(rows)
    if len(objects) != len(rows):
        raise ValueError("ambiguous Research Note schema")
    notes_schema = (objects.get("research_notes"), objects.get("note_file_scans"))
    if notes_schema == (None, None):
        # Older IQ stores have neither table.
        return None
    if notes_schema != ("table", "table") or objects.get("files") not in (None, "table"):
        raise ValueError("incomplete Research Note schema")
    row = db.execute(
        "SELECT mnpi_label, web_lock_reason FROM main.research_notes WHERE idea_id = ?", (idea_id,)
    ).fetchone()
    if row is None or row[0] not in ("public", "private"):
        raise ValueError("unknown Research Note label")
    note_label, lock_reason = row
    if (scan_reason := _attachment_denial(db, idea_id, has_files="files" in objects)) is not None:
        return scan_reason
    if lock_reason is None:
        return "private_session" if note_label == "private" else None
    if not isinstance(lock_reason, str):
        raise TypeError("Research Note lock reason must be text")
    if not lock_reason.strip():
        raise ValueError("Research Note lock reason must be non-blank")
    return lock_reason


def _denial_reason(db: sqlite3.Connection, session_id: str) -> str | None:
    row = db.execute(
        "SELECT idea_id, label FROM main.sessions WHERE id = ?", (session_id,)
    ).fetchone()
    if row is None or row[1] not in ("public", "private"):
        raise ValueError("unknown IQ session label")
    idea_id, label = row
    if idea_id is not None:
        if type(idea_id) is not int:
            raise TypeError("Research Note link must be an integer")
        if (note_reason := _note_denial(db, idea_id)) is not None:
            return note_reason
    if label == "private":
        return "private_session"
    if idea_id is None:
        files_obj = db.execute(
            "SELECT type FROM main.sqlite_schema WHERE lower(name) = 'files'"
        ).fetchall()
        if len(files_obj) > 1 or (files_obj and files_obj[0][0] != "table"):
            raise ValueError("ambiguous IQ files schema")
        if (
            files_obj
            and db.execute(
                "SELECT 1 FROM main.files WHERE session_id = ? AND state = 'attached' LIMIT 1",
                (session_id,),
            ).fetchone()
            is not None
        ):
            return "attachment_scan_not_recorded"
    return None


def policy_for(
    db: sqlite3.Connection,
    session_id: str,
    *,
    guard: outbound.Guard | None = None,
    notify: outbound.Notify | None = None,
) -> outbound.Policy:
    """Read locks at call time using the caller's database connection and snapshot."""
    try:
        reason = _denial_reason(db, session_id)
    except (sqlite3.Error, ValueError, TypeError, RecursionError) as error:
        safelog.error_frames(_LOG, "policy_for", error)
        reason = "policy_unreadable"
    return outbound.Policy(
        guard if guard is not None else outbound.Guard(), notify, deny_reason=reason
    )
