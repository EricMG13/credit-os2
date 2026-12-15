"""The front page and its files, served before sign-in, behind a switch only tests can reach
(``make_server(..., passcode_routes=True)``).

The page and the list of its files are read once, at the start. A served file comes from that list,
never from a path built out of the request. Nothing here logs a cookie, a token or a hash.
"""

from __future__ import annotations

import logging
import re
import stat
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

from deploy_workflow import http_base
from deploy_workflow.accounts import sessions, store

from . import auth_gate, auth_routes

__all__ = [
    "MOST_ASSETS",
    "OPEN_POSTS",
    "PasscodeRoutes",
    "check_switch",
    "front_assets",
    "read_front_page",
    "with_renewal",
]

log = logging.getLogger(__name__)

MOST_ASSETS = 16
ASSET_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.(js|css|woff2|svg)", re.ASCII)
HASHED = re.compile(r"-[A-Za-z0-9_-]{8,}\.")
TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".woff2": "font/woff2",
    ".svg": "image/svg+xml",
}
POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'"
)
PREFIX = "/front-assets/"
OPEN_GETS = frozenset({"/sign-in", "/auth/me", *auth_gate.SIGN_IN_ASSETS})
OPEN_POSTS = frozenset({"/auth/sign-in", "/auth/invite", "/auth/sign-out"})


def front_assets(dist: Path) -> dict[str, Path]:
    """Name to file for each regular, non-link file of ``dist/front-assets`` with an allowed name.

    Each other entry is logged once, by name. More than ``MOST_ASSETS`` raises ``ValueError``: an
    arbitrary sixteen is never served. A missing folder is an empty list."""
    folder = dist / "front-assets"
    if folder.is_symlink():
        log.warning("front-assets is a link and is not served")
        return {}
    try:
        entries = sorted(folder.iterdir())
    except (FileNotFoundError, NotADirectoryError):
        return {}
    found: dict[str, Path] = {}
    for path in entries:
        if not ASSET_NAME.fullmatch(path.name):
            reason = "its name is not allowed"
        elif not stat.S_ISREG(path.lstat().st_mode):  # lstat: a link is not a regular file
            reason = "it is not a regular file"
        else:
            found[path.name] = path
            continue
        log.warning("front asset %s not served: %s", http_base.printable(path.name), reason)
    if len(found) > MOST_ASSETS:
        raise ValueError(f"the front page has more than {MOST_ASSETS} files in front-assets")
    return found


def check_switch(local_user: str | None, provider_factory: object | None) -> None:
    """The front page replaces Entra sign-in and is an interactive mode: it cannot be combined with
    a local user or an Entra provider."""
    if local_user is not None or provider_factory is not None:
        raise ValueError("the front page cannot be combined with local-user mode or Entra sign-in")


def read_front_page(dist: Path) -> bytes | None:
    """The bytes of ``dist/front.html``, or None where there is none."""
    return http_base.read_regular(dist / "front.html", log)


def with_renewal(
    handler: http_base.Handler, reply: http_base.Reply, token: str | None, folder: Path
) -> http_base.Reply:
    """The reply to send: ``reply`` itself, or, when ``token`` was renewed, still names a live
    session and the reply does not itself set or clear the session cookie, a copy with the renewed
    cookie added and its ``Cache-Control`` (any letter case) replaced by ``no-store``, so that no
    shared cache can store a reply that carries a session. The token does not change."""
    name = auth_gate.session_cookie_name(handler)
    if (
        token is None
        or auth_gate.sets_session_cookie(reply, name)
        or not auth_gate.still_live(folder, token)
    ):
        return reply
    renewed = auth_routes._cookie(
        name=name,
        value=token,
        path="/",
        max_age=int(sessions.SESSION_LENGTH.total_seconds()),
        secure=auth_routes._is_secure(handler),
    )
    headers = {k: v for k, v in reply.headers.items() if k.lower() != "cache-control"}
    headers["Cache-Control"] = "no-store"
    return http_base.Reply(reply.status, reply.body, headers, cookies=(*reply.cookies, renewed))


def _refused(status: int, text: str) -> http_base.Reply:
    """A refusal that, like every reply of these routes, says ``Referrer-Policy: no-referrer``."""
    return http_base.Reply(status, {"error": text}, {"Referrer-Policy": "no-referrer"})


def _security_headers() -> dict[str, str]:
    return {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


@dataclass(frozen=True)
class PasscodeRoutes:
    """The routes of the front page for one server: its page, its files and sign-out."""

    accounts: Path
    page: bytes | None
    assets: dict[str, Path] = field(default_factory=dict)

    def is_open(self, method: str, path: str) -> bool:
        """Whether the gate lets this method and path through without a session."""
        if method == "POST":
            return path in OPEN_POSTS
        return method == "GET" and (
            path in OPEN_GETS or (path.startswith(PREFIX) and path[len(PREFIX) :] in self.assets)
        )

    def get(
        self,
        handler: http_base.Handler,
        url: urllib.parse.SplitResult,
        account: store.Account | None = None,
    ) -> http_base.Reply | None:
        if url.path == "/sign-in":
            return self._front_page(handler, url, account)
        if url.path.startswith(PREFIX) and url.path[len(PREFIX) :] in self.assets:
            return self._asset(self.assets[url.path[len(PREFIX) :]])
        return None

    def post(
        self,
        handler: http_base.Handler,
        url: urllib.parse.SplitResult,
        account: store.Account | None,
    ) -> http_base.Reply | None:
        """Only sign-out is answered here; the sign-in and invite routes come in a later change."""
        if url.path == "/auth/sign-out":
            if url.query or url.fragment:
                return _refused(400, "invalid sign-out request")
            return self._sign_out(handler)
        return None

    def _front_page(
        self,
        handler: http_base.Handler,
        url: urllib.parse.SplitResult,
        account: store.Account | None,
    ) -> http_base.Reply:
        if url.query or url.fragment:
            return _refused(400, "a query is not accepted here")
        if (redirect := auth_routes._canonical_localhost(handler, url)) is not None:
            return redirect
        if account is not None:
            return http_base.Reply(303, b"", {"Location": "/workspace", **_security_headers()})
        if self.page is None:
            return _refused(404, "not found")
        return http_base.Reply(
            200,
            self.page,
            {
                "Content-Type": "text/html; charset=utf-8",
                "Content-Security-Policy": f"{POLICY}; frame-ancestors 'none'",
                "X-Frame-Options": "DENY",
                **_security_headers(),
            },
        )

    @staticmethod
    def _asset(path: Path) -> http_base.Reply:
        data = http_base.read_regular(path, log)
        if data is None:
            return _refused(404, "not found")
        cache = "public, max-age=31536000, immutable" if HASHED.search(path.name) else "no-store"
        headers = {
            "Content-Type": TYPES[path.suffix],
            "Cache-Control": cache,
            "Referrer-Policy": "no-referrer",
        }
        return http_base.Reply(200, data, headers)

    def _sign_out(self, handler: http_base.Handler) -> http_base.Reply:
        """End the request's session and clear its cookie, sent in ``cookies`` as the spec says."""
        name = auth_gate.session_cookie_name(handler)
        token = auth_gate.session_token(handler.headers.get_all("Cookie") or [], name=name)
        if token is not None:
            db = store.open_db(self.accounts, create=False)
            try:
                sessions.end_session(db, token)
            finally:
                db.close()
        cleared = auth_routes._cookie(
            name=name, value="", path="/", max_age=0, secure=auth_routes._is_secure(handler)
        )
        return http_base.Reply(204, b"", _security_headers(), cookies=(cleared,))
