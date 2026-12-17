"""The application's one sign-in check, run by its handler's ``check_origin`` after the checks every
request passes (target, ``Host``, ``Sec-Fetch-Site``, ``Origin``) and before ``Transfer-Encoding``
and the route.

The interactive router supplies the exact method and path pairs available without a session.
Nothing here logs or prints a cookie, token or hash.
"""

from __future__ import annotations

import logging
import re
import sqlite3
import urllib.parse
from collections.abc import Callable
from datetime import UTC, datetime
from http.cookies import CookieError, SimpleCookie
from pathlib import Path

from deploy_workflow import http_base
from deploy_workflow.accounts import sessions, store

log = logging.getLogger(__name__)
RENEWAL_WAIT_MS = 1000

__all__ = [
    "COOKIE",
    "HOST_COOKIE",
    "LIBRARY_PATHS",
    "SESSION_POSTS",
    "SIGN_IN_ASSETS",
    "check",
    "renew",
    "session_account",
    "session_cookie_name",
    "session_token",
    "sets_session_cookie",
    "still_live",
]

COOKIE = "credit_os_session"
HOST_COOKIE = "__Host-credit_os_session"
# The front page uses these shared brand assets.
SIGN_IN_ASSETS: frozenset[str] = frozenset(
    {"/symbol.svg", "/fonts/Geist-Regular.woff2", "/fonts/Geist-SemiBold.woff2"}
)
LIBRARY_PATHS = frozenset({"/library", "/library/", "/library/index.html", "/library.html"})


def loopback_ip_host(host: str, port: int) -> bool:
    """Whether a previously validated Host names this 127.0.0.1 listener."""
    return host == f"127.0.0.1:{port}" or (port == 80 and host == "127.0.0.1")


def session_cookie_name(handler: http_base.Handler) -> str:
    """Use the ``__Host-`` session cookie whenever requests arrive over HTTPS."""
    return HOST_COOKIE if getattr(handler.server, "origin_scheme", "http") == "https" else COOKIE


def session_token(headers: list[str], *, name: str = COOKIE) -> str | None:
    """The one well-formed session value among the ``Cookie`` headers, else None.

    A header that does not parse, or has no such cookie, counts as absent; the name twice (in one
    header or across headers) is no session. Never raises."""
    # Every occurrence of the text, wherever it sits (SimpleCookie starts a pair after a space
    # alone, and keeps only the last of a repeated name). More than one is no session, and the
    # parser is not consulted. By design this fails closed: a cookie whose name or value merely
    # contains the text also blocks sign-in.
    if sum(header.count(name) for header in headers) != 1:
        return None
    # The count rule leaves exactly one occurrence, so one header holds the name: parse it alone.
    header = next(h for h in headers if name in h)
    jar: SimpleCookie = SimpleCookie()
    try:
        jar.load(header)
    except CookieError:
        return None  # an unparseable header holds no session cookie
    if name not in jar:
        return None
    morsel = jar[name]
    # A quoted or backslash-escaped spelling decodes to a different ``value``: it is no session.
    if morsel.coded_value != morsel.value or not sessions.TOKEN.fullmatch(morsel.value):
        return None
    return morsel.value


def sets_session_cookie(reply: http_base.Reply, name: str) -> bool:
    """Whether the reply itself sets or clears the session cookie ``name``, in ``cookies`` or in a
    ``Set-Cookie`` header of any letter case. The renewed cookie is added only when it does not."""
    values = [*reply.cookies]
    values += [v for key, v in reply.headers.items() if key.lower() == "set-cookie"]
    return any(value.lstrip().startswith(f"{name}=") for value in values)


def session_account(
    headers: list[str], folder: Path, *, name: str = COOKIE
) -> store.Account | None:
    """The account the request's cookie names. A store error propagates (it is not 'no session')."""
    token = session_token(headers, name=name)
    if token is None:
        return None
    db = store.open_db(folder, create=False)
    try:
        return sessions.session_account(db, token, now=datetime.now(UTC))
    finally:
        db.close()


# The posts that start, replace or end a session (and are open when signed out) are never renewed.
SESSION_POSTS = frozenset({"/auth/sign-in", "/auth/invite", "/auth/sign-out"})
DISABLE = re.compile(r"/auth/accounts/[1-9][0-9]{0,17}/disable", re.ASCII)


def _quick_db(folder: Path) -> sqlite3.Connection:
    """The store for the renewal: a lock is waited for at most ``RENEWAL_WAIT_MS``."""
    db = store.open_db(folder, create=False)
    db.execute(f"PRAGMA busy_timeout={RENEWAL_WAIT_MS}")
    return db


def _failed(error: Exception) -> None:
    """Log a failed renewal read (SQLite's error name or ``unknown``; never a message or token)."""
    log.warning("session renewal failed (%s)", getattr(error, "sqlite_errorname", "unknown"))


def renew(handler: http_base.Handler, folder: Path, account: store.Account | None) -> str | None:
    """Extend the request's session when it was last used an hour ago or more; return its token if
    the store was written, else None. The store is read first and opened for writing only when a
    refresh is due. ``sqlite3.OperationalError`` (a locked store) fails open: logged, the request
    goes on, and the session is still valid by its stored expiry. Any other error is not caught."""
    path = urllib.parse.urlsplit(handler.path).path
    if account is None or (
        handler.command == "POST" and (path in SESSION_POSTS or DISABLE.fullmatch(path))
    ):
        return None
    token = session_token(
        handler.headers.get_all("Cookie") or [], name=session_cookie_name(handler)
    )
    if token is None:
        return None
    now = datetime.now(UTC)
    try:
        db = _quick_db(folder)
        try:
            if not sessions.refresh_due(db, token, now=now):
                return None
            return token if sessions.refresh(db, token, now=now) else None
        finally:
            db.close()
    except sqlite3.OperationalError as error:
        _failed(error)
        return None


def still_live(folder: Path, token: str) -> bool:
    """Whether ``token`` still names a live session, read just before its renewed cookie is sent,
    so a reply that finishes after a sign-out or a new sign-in does not put the old cookie back.
    The gap between this read and the browser is accepted. It fails closed: a store that cannot
    be read counts as not live, is logged, and no cookie is sent; the reply itself is unchanged."""
    try:
        db = _quick_db(folder)
        try:
            return sessions.session_account(db, token, now=datetime.now(UTC)) is not None
        finally:
            db.close()
    except (sqlite3.Error, OSError, store.StoreError) as error:
        _failed(error)
        return False


def check(
    handler: http_base.Handler,
    folder: Path,
    is_page: Callable[[str], bool],
    *,
    is_open: Callable[[str, str], bool],
) -> store.Account | None:
    """Let the request through (returning its account, or None where none is needed) or raise the
    reply that refuses it: 303 to ``/sign-in`` for a page, 401 for anything else."""
    path = urllib.parse.urlsplit(handler.path).path
    cookie_name = session_cookie_name(handler)
    account = session_account(handler.headers.get_all("Cookie") or [], folder, name=cookie_name)
    if account is not None:
        return account
    if is_open(handler.command, path):
        return None
    policy = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
    if handler.command == "GET" and (is_page(path) or path in LIBRARY_PATHS):
        raise http_base.Reply(303, b"", {"Location": "/sign-in", **policy})
    raise http_base.Reply(401, {"error": "sign in first"}, policy)
