"""Fetch an exact SEC filing document into a session from a host-validated ask."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import stat
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from deploy_workflow import public_origin
from deploy_workflow.iq import outbound, safelog
from deploy_workflow.public_origin import Origin
from deploy_workflow.research.webfetch import (
    ConnectionLike,
    ConnectionTarget,
    Connector,
    ResponseLike,
)
from deploy_workflow.run_start import public_sources
from deploy_workflow.run_start.submissions import Refused
from deploy_workflow.signal import fetch

_LOG = logging.getLogger(__name__)


class SecRefused(Exception):
    def __init__(self, code: Literal["sec_refused", "redirect_refused"]) -> None:
        self.code = code
        super().__init__(code)


class NameTaken(Exception):
    def __init__(self) -> None:
        super().__init__("name_taken")


@dataclass(frozen=True)
class Into:
    db: sqlite3.Connection
    folder: Path
    turn: outbound.Turn
    policy: outbound.Policy


@dataclass(frozen=True)
class Stored:
    name: str
    sha256: str
    origin: Origin
    label: outbound.Label


@dataclass
class NoRedirect:
    connect: Connector
    refused: bool = False

    def __call__(self, target: ConnectionTarget) -> ConnectionLike:
        return _Connection(self.connect(target), self)


@dataclass
class _Connection:
    inner: ConnectionLike
    connector: NoRedirect

    def request(self, method: str, url: str, *, headers: Mapping[str, str]) -> None:
        self.inner.request(method, url, headers=headers)

    def getresponse(self) -> ResponseLike:
        response = self.inner.getresponse()
        if 300 <= response.status < 400:
            self.connector.refused = True
            # Signal's fetch closes this connection in its finally before the refusal leaves.
            raise fetch.FetchRefused("redirect_refused")
        return response

    def close(self) -> None:
        self.inner.close()


class _Desk(public_sources.Desk):
    def report_store_error(self, action: str, error: Exception) -> None:
        safelog.error_frames(_LOG, "sec_contact", error)


def no_redirect(desk: public_sources.Desk) -> tuple[public_sources.Desk, NoRedirect]:
    """Wrap the desk connector for this fetch, with a cache isolated from Start run."""
    inner = desk.wiring.connect
    if inner is None:
        # Use Signal's pinned connector, the same default as fetch.Wiring.
        inner = fetch._pinned_connection
    connector = NoRedirect(inner)
    wrapped = _Desk(desk.root, replace(desk.wiring, connect=connector))
    wrapped.slots = desk.slots
    return wrapped, connector


def _reuse(path: Path, sha256: str) -> bool:
    try:
        mode = os.lstat(path).st_mode
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(mode) or stat.S_IMODE(mode) & 0o077:
        raise NameTaken()
    if public_origin.file_sha256(path) != sha256:
        raise NameTaken()
    return True


def _put(path: Path, body: bytes, sha256: str) -> bool:
    if _reuse(path, sha256):
        return False
    fd, staged = tempfile.mkstemp(dir=path.parent, suffix=".part")
    created = False
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(body)
        try:
            # Creating the final name by link keeps an interrupted write off that name.
            os.link(staged, path)
        except FileExistsError:
            # Another writer published first. Check its file below.
            pass
        else:
            created = True
        if not created and not _reuse(path, sha256):
            raise NameTaken()
    finally:
        try:
            Path(staged).unlink(missing_ok=True)
        except OSError:
            if created:
                path.unlink(missing_ok=True)
            raise
    return created


def _store(into: Into, origin: Origin, body: bytes) -> Stored:
    db = into.db
    path = into.folder / origin.name
    created = committed = False
    db.execute("BEGIN IMMEDIATE")
    try:
        prior = db.execute(
            "SELECT origin FROM sec_files WHERE session_id = ? "
            "AND json_extract(origin, '$.name') = ?",
            (into.turn.session_id, origin.name),
        ).fetchone()
        if prior is not None:
            saved = public_origin.parse(json.loads(prior[0]), legacy=True)
            if not isinstance(saved, Origin) or saved != replace(
                origin, fetched_at=saved.fetched_at
            ):
                raise NameTaken()
            origin = saved
        else:
            raw = json.dumps(
                origin.as_json(), sort_keys=True, separators=(",", ":"), ensure_ascii=False
            )
            db.execute(
                "INSERT INTO sec_files (session_id, origin) VALUES (?, ?)",
                (into.turn.session_id, raw),
            )
        into.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        created = _put(path, body, origin.sha256)
        db.execute("COMMIT")
        committed = True
    finally:
        # Remove this call's file before releasing the writer lock.
        try:
            if created and not committed:
                path.unlink(missing_ok=True)
        finally:
            if db.in_transaction:
                db.execute("ROLLBACK")
    return Stored(origin.name, origin.sha256, origin, "public")


def handle(desk: public_sources.Desk, into: Into, arguments: object, *, now: datetime) -> Stored:
    """Commit the audit and notice, then fetch and store only the selected public document."""
    if type(now) is not datetime or now.utcoffset() is None:
        raise SecRefused("sec_refused")
    if not isinstance(desk, public_sources.Desk):
        raise SecRefused("sec_refused")
    query = outbound.sec_query(arguments)
    outbound.authorise(into.db, into.turn, query, now=now, policy=into.policy)
    sec = query.sec
    if sec is None:
        raise SecRefused("sec_refused")
    wrapped, connector = no_redirect(desk)
    code: Literal["sec_refused", "redirect_refused"]
    try:
        ask = public_sources.Ask(sec.cik, sec.accession, sec.document, now.astimezone(UTC).date())
        got = public_sources.fetch_document(wrapped, ask)
        name = public_sources.stored_name(got.filing, got.row)
        origin = public_sources.origin_of(wrapped, got, name)
        return _store(into, origin, got.body)
    except Refused:
        code = "redirect_refused" if connector.refused else "sec_refused"
    except (OSError, sqlite3.Error, ValueError, OverflowError, RecursionError) as error:
        safelog.error_frames(_LOG, "sec_fetch", error)
        code = "sec_refused"
    raise SecRefused(code) from None
