"""Pure IQ Signal release funnel, run source verification, and resume checks."""

from __future__ import annotations

import logging
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final

from deploy_workflow.accounts.store import utc_text
from deploy_workflow.handoff_contract import SignalAuthorityRevoked
from deploy_workflow.iq import chat, holds, labels, safelog, signal_carry
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.session_locks import SessionLocks as SessionLocks
from deploy_workflow.iq.spend import TOO_LONG, Hold
from deploy_workflow.library_index import Refused
from deploy_workflow.owners import cpos_history

WITHHELD: Final[str] = "signal_run_withheld"
_LOGGER = logging.getLogger(__name__)
_SHA256 = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class ReleaseOutcome:
    """A tool result cleared for release into the model context."""
    text: str
    count: int


@dataclass(frozen=True)
class WithheldOutcome:
    """A tool result withheld because a Signal source is no longer permitted."""
    cause: str
    confirmed: bool


class RunWithheld(Exception):
    """A historical run delivery is unpinned, unsealed, legacy-sourced, or Signal-backed."""
    code: Final[str] = WITHHELD

    def __init__(self) -> None:
        super().__init__(WITHHELD)


@dataclass(frozen=True)
class ReleaseDeps:
    """Dependencies required to verify and commit tool releases outside write locks."""
    store: ChatStore
    signal_root: Path
    clock: Callable[[], datetime]


@dataclass(frozen=True)
class _Prepared:
    text: str
    count: int
    sources: tuple[signal_carry.Carried, ...]


def run_sources(folder: Path, manifest_sha256: str) -> tuple[signal_carry.Carried, ...]:
    """Validate and extract Signal sources from a pinned, sealed historical delivery."""
    if (
        not isinstance(folder, Path)
        or folder.is_symlink()
        or not folder.is_dir()
        or type(manifest_sha256) is not str
        or _SHA256.fullmatch(manifest_sha256) is None
    ):
        raise RunWithheld()
    try:
        admitted = cpos_history.run_signal_authority(folder, manifest_sha256)
    except SignalAuthorityRevoked as exc:
        raise RunWithheld() from exc
    manifest_name = f"delivery-{manifest_sha256}.json"
    try:
        manifest = cpos_history.json_object(
            cpos_history.read_pinned(folder, manifest_name, manifest_sha256),
            manifest_name,
        )
    except (Refused, ValueError) as exc:
        raise RunWithheld() from exc
    if "signal_authority" not in manifest and "signal_authority_schema" not in manifest:
        raise RunWithheld()
    if manifest.get("legacy_signal_origins"):
        raise RunWithheld()
    if not admitted.items:
        return ()
    store_id = admitted.signal_store_id
    if not signal_carry.SG3_WITNESSED or store_id is None:
        raise RunWithheld()
    try:
        return tuple(
            signal_carry.Carried(
                i.source_id,
                i.source_kind,
                i.source_url,
                i.used_excerpt,
                i.ai_epoch,
                i.excerpt_epoch,
                store_id,
            )
            for i in admitted.items
        )
    except (TypeError, ValueError) as exc:
        raise RunWithheld() from exc


def check_first_send(
    db: sqlite3.Connection,
    signal_root: Path,
    session_id: str,
    message_id: int,
    *,
    now: datetime,
) -> None:
    """Copy session Signal sources to the new message and verify before inserting a hold."""
    if signal_carry.closed(db, session_id):
        raise signal_carry.NoLongerPermitted(confirmed=True)
    session_holder = signal_carry.Holder("session", session_id)
    message_holder = signal_carry.Holder("message", message_id)
    signal_carry.copy(db, session_holder, message_holder, now=now)
    all_sources = signal_carry.carried(db, (message_holder,))
    signal_carry.before_send(signal_root, all_sources)


def _check_owner(
    db: sqlite3.Connection, session_id: str, message_id: int, hold: Hold
) -> sqlite3.Row:
    owner = db.execute(
        """SELECT m.session_id, m.hold_id, h.model, h.cap, h.context_tokens
            FROM messages AS m LEFT JOIN holds AS h ON h.id = m.hold_id
            WHERE m.id = ?""",
        (message_id,),
    ).fetchone()
    if owner is None or owner["session_id"] != session_id:
        raise chat.Missing("The message does not belong to the chat.")
    if owner["hold_id"] is None or owner["hold_id"] != hold.id or hold.message_id != message_id:
        raise chat.Missing("The hold does not belong to the message.")
    return owner


def _result_cites(result: signal_carry.ToolResult) -> tuple[chat.Cite, ...]:
    raw: object = getattr(result, "cites", ())
    if not isinstance(raw, tuple):
        return ()
    return tuple(cite for cite in raw if isinstance(cite, chat.Cite))


def _verify_release(
    deps: ReleaseDeps,
    session_id: str,
    message_id: int,
    prepared: _Prepared,
    *,
    now: datetime,
) -> ReleaseOutcome | WithheldOutcome:
    try:
        decision = signal_carry.before_release(deps.signal_root, prepared.sources)
    except Exception as error:
        safelog.error_frames(_LOGGER, "Signal release check", error)
        cause, confirmed = signal_carry.CAUSE, False
    else:
        if isinstance(decision, signal_carry.Release):
            return ReleaseOutcome(prepared.text, prepared.count)
        cause, confirmed = decision.cause, decision.confirmed
    with deps.store.write() as db:
        signal_carry.close(db, session_id, message_id, now=now)
    return WithheldOutcome(cause, confirmed)


def release_result(
    deps: ReleaseDeps,
    session_id: str,
    message_id: int,
    result: signal_carry.ToolResult,
    hold: Hold,
) -> ReleaseOutcome | WithheldOutcome | labels.Held:
    """Commit non-held tool records, then verify Signal permissions outside the transaction."""
    now = deps.clock()
    with deps.store.write() as db:
        if signal_carry.closed(db, session_id):
            return WithheldOutcome(signal_carry.CAUSE, True)
        owner = _check_owner(db, session_id, message_id, hold)
        cites = _result_cites(result)
        substituted = not labels._files_are_current(db, session_id, cites)
        text = labels.FILE_REPLACED if substituted else result.text
        label: chat.Label = "public" if substituted else result.label
        current = chat.session(db, session_id)
        if label != "public" and current.label == "public":
            return labels.Held(labels.LABEL_CAUSE)
        size = len(text.encode("utf-8"))
        if not holds.fits(owner["model"], current.context_bytes + size, owner["context_tokens"]):
            return labels.Held(TOO_LONG)
        count = chat.authorise(db, message_id, owner["cap"])
        if count is None:
            return labels.Held(labels._CAP)
        session_holder = signal_carry.Holder("session", session_id)
        message_holder = signal_carry.Holder("message", message_id)
        if not substituted:
            signal_carry.carry(db, session_holder, result.sources, now=now)
            if result.origin == "sandbox":
                chat._append_event(
                    db, session_id, (message_id, "notice", "sandbox:not_checked"), utc_text(now)
                )
        signal_carry.copy(db, session_holder, message_holder, now=now)
        labels._store_cites(db, message_id, () if substituted else cites)
        chat.add_context(db, session_id, size)
        all_sources = signal_carry.carried(db, (message_holder,))
    prepared = _Prepared(text, count, all_sources)
    return _verify_release(deps, session_id, message_id, prepared, now=now)


def can_resume(db: sqlite3.Connection, session_id: str) -> bool:
    """Return whether the session is not closed by Signal and is loadable under SG-3."""
    if signal_carry.closed(db, session_id):
        return False
    holder = signal_carry.Holder("session", session_id)
    return signal_carry.loadable(db, (holder,)) == (holder,)
