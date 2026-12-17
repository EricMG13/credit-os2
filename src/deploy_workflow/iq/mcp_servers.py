"""Admin-managed registry of credential-free HTTPS MCP servers."""

import sqlite3
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal, cast
from urllib.parse import urlsplit

from deploy_workflow.accounts.store import Account, utc_text, write_transaction
from deploy_workflow.iq.outbound import Label
from deploy_workflow.research.webfetch import DEFAULT_PORT, UrlRefused, check_url

State = Literal["approved", "removed"]
_Code = Literal["bad_url", "bad_name", "bad_label", "name_taken", "reason_required"]


class Forbidden(PermissionError):
    """The actor is not an enabled Admin."""


class Missing(LookupError):
    """No server is visible for that id."""


class RevisionConflict(ValueError):
    def __init__(self, server: "Server") -> None:
        super().__init__("revision_conflict")
        self.server_id = server.id
        self.rev = server.rev
        self.state = server.state


class Refused(ValueError):
    def __init__(self, code: _Code) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Server:
    id: int
    name: str
    url: str
    host: str
    label: Label
    state: State
    rev: int


@dataclass(frozen=True)
class NewServer:
    name: str
    url: str
    label: str


@dataclass(frozen=True)
class Removal:
    rev: int
    reason: str


def _positive_sqlite_int(value: object) -> bool:
    return type(value) is int and 0 < value < 2**63


def _require_admin(account: Account) -> None:
    if (
        type(account.profile_type) is not str
        or account.profile_type != "admin"
        or account.disabled is not False
        or not _positive_sqlite_int(account.id)
    ):
        raise Forbidden("forbidden")


def _nonblank_text(value: object) -> bool:
    if type(value) is not str or not value.strip() or "\x00" in value:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _host(url: object) -> str:
    # Even empty query and fragment delimiters are refused.
    if type(url) is not str or "?" in url or "#" in url:
        raise Refused("bad_url")
    try:
        target = check_url(url)
    except UrlRefused:
        raise Refused("bad_url") from None
    if target.port != DEFAULT_PORT:
        raise Refused("bad_url")
    # The transport parser can ignore text after a bracketed host or an empty port.
    authority = urlsplit(url).netloc.lower()
    host = f"[{target.host}]" if authority.startswith("[") else target.host
    if authority != host and (not authority.startswith(f"{host}:") or authority.endswith(":")):
        raise Refused("bad_url")
    return target.host


def approve(db: sqlite3.Connection, admin: Account, new: NewServer, *, now: datetime) -> Server:
    """Record a new approval, keeping the name reserved for the life of the record."""
    _require_admin(admin)
    if not _nonblank_text(new.name):
        raise Refused("bad_name")
    host = _host(new.url)
    if type(new.label) is not str or new.label not in ("public", "private"):
        raise Refused("bad_label")
    label = cast(Label, new.label)
    with write_transaction(db):
        if db.execute("SELECT 1 FROM mcp_servers WHERE name = ?", (new.name,)).fetchone():
            raise Refused("name_taken")
        cursor = db.execute(
            """
            INSERT INTO mcp_servers (name, url, host, label, state, rev, approved_by, approved_at)
            VALUES (?, ?, ?, ?, 'approved', 1, ?, ?)
            """,
            (new.name, new.url, host, label, admin.id, utc_text(now)),
        )
        server_id = cast(int, cursor.lastrowid)
    return Server(server_id, new.name, new.url, host, label, "approved", 1)


def _find(db: sqlite3.Connection, server_id: int) -> Server:
    if not _positive_sqlite_int(server_id):
        raise Missing("not_found")
    found = db.execute(
        "SELECT id, name, url, host, label, state, rev FROM mcp_servers WHERE id = ?",
        (server_id,),
    ).fetchone()
    if found is None:
        raise Missing("not_found")
    return Server(*found)


def remove(
    db: sqlite3.Connection, server_id: int, admin: Account, change: Removal, *, now: datetime
) -> Server:
    """Withdraw approval once and retain the audit fields with the original record."""
    _require_admin(admin)
    with write_transaction(db):
        server = _find(db, server_id)
        if (
            server.state != "approved"
            or not _positive_sqlite_int(change.rev)
            or change.rev != server.rev
        ):
            raise RevisionConflict(server)
        if not _nonblank_text(change.reason):
            raise Refused("reason_required")
        db.execute(
            """
            UPDATE mcp_servers
            SET state = 'removed', rev = rev + 1, removed_by = ?, removed_at = ?, removed_reason = ?
            WHERE id = ?
            """,
            (admin.id, utc_text(now), change.reason, server.id),
        )
    return replace(server, state="removed", rev=server.rev + 1)


def approved(db: sqlite3.Connection) -> tuple[Server, ...]:
    rows = db.execute(
        """
        SELECT id, name, url, host, label, state, rev FROM mcp_servers
        WHERE state = 'approved' ORDER BY id
        """
    )
    return tuple(Server(*row) for row in rows)


def get(db: sqlite3.Connection, server_id: int) -> Server:
    server = _find(db, server_id)
    if server.state != "approved":
        raise Missing("not_found")
    return server
