"""The front page, its files, interactive sign-in, invites and the account directory.

The page and the list of its files are read once, at the start. A served file comes from that list,
never from a path built out of the request. Sign-in and invite follow the spec's three steps (count,
judge, finish) with the hash outside any transaction. Nothing here logs a passcode, a code, a
cookie, a token or a hash.
"""

from __future__ import annotations

import logging
import re
import ssl
import stat
import urllib.parse
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from deploy_workflow import http_base
from deploy_workflow.accounts import attempts, credentials, invites, sessions, store

from . import auth_gate

__all__ = [
    "MOST_ASSETS",
    "OPEN_POSTS",
    "PasscodeRoutes",
    "device_cookie_name",
    "front_assets",
    "read_front_page",
    "utc_now",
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
MAX_BODY = 16384
DEVICE_COOKIE = "credit_os_device"
HOST_DEVICE_COOKIE = "__Host-credit_os_device"
DEVICE_LENGTH = 400 * 24 * 3600
RESET_PATH = re.compile(r"/auth/accounts/([1-9][0-9]{0,17})/reset", re.ASCII)
CREATE_KEYS = frozenset({"name", "email", "profile_type"})
OPEN_GETS = frozenset({"/sign-in", "/auth/me", *auth_gate.SIGN_IN_ASSETS})
OPEN_POSTS = auth_gate.SESSION_POSTS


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


def read_front_page(dist: Path) -> bytes | None:
    """The bytes of ``dist/front.html``, or None where there is none."""
    return http_base.read_regular(dist / "front.html", log)


def _cookie(*, name: str, value: str, path: str, max_age: int, secure: bool) -> str:
    attributes = [
        f"{name}={value}",
        f"Path={path}",
        f"Max-Age={max_age}",
        "HttpOnly",
        "SameSite=Lax",
    ]
    if secure:
        attributes.append("Secure")
    return "; ".join(attributes)


def _is_secure(handler: http_base.Handler) -> bool:
    return (
        isinstance(handler.connection, ssl.SSLSocket)
        or getattr(handler.server, "origin_scheme", "http") == "https"
    )


def _account_payload(account: store.Account) -> dict[str, object]:
    return {
        "id": account.id,
        "display_name": account.display_name,
        "profile_type": account.profile_type,
    }


def _canonical_localhost(handler: http_base.Handler) -> http_base.Reply | None:
    """Move loopback-IP navigation onto the cookie's canonical localhost host."""
    port = getattr(handler.server, "advertised_port", None)
    hosts = handler.headers.get_all("Host") or []
    if (
        getattr(handler.server, "origin_scheme", "http") == "http"
        and len(hosts) == 1
        and port is not None
        and auth_gate.loopback_ip_host(hosts[0], port)
    ):
        location = f"http://localhost:{port}/sign-in"
        return http_base.Reply(302, b"", {"Location": location, **_security_headers()})
    return None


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
    renewed = _cookie(
        name=name,
        value=token,
        path="/",
        max_age=int(sessions.SESSION_LENGTH.total_seconds()),
        secure=_is_secure(handler),
    )
    headers = {k: v for k, v in reply.headers.items() if k.lower() != "cache-control"}
    headers["Cache-Control"] = "no-store"
    return http_base.Reply(reply.status, reply.body, headers, cookies=(*reply.cookies, renewed))


def _refused(status: int, text: str) -> http_base.Reply:
    """A refusal that, like every reply of these routes, says ``Referrer-Policy: no-referrer``."""
    return _say(status, {"error": text})


def _security_headers() -> dict[str, str]:
    return {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


def _say(status: int, body: object, cookies: tuple[str, ...] = ()) -> http_base.Reply:
    """A JSON reply carrying both security headers."""
    return http_base.Reply(status, body, _security_headers(), cookies=cookies)


def utc_now() -> datetime:
    """The one clock of these routes; read again before each step, never carried over."""
    return datetime.now(UTC)


def device_cookie_name(handler: http_base.Handler) -> str:
    """``__Host-credit_os_device`` over HTTPS, else ``credit_os_device``."""
    https = getattr(handler.server, "origin_scheme", "http") == "https"
    return HOST_DEVICE_COOKIE if https else DEVICE_COOKIE


def _cookie_token(handler: http_base.Handler, name: str) -> str | None:
    return auth_gate.session_token(handler.headers.get_all("Cookie") or [], name=name)


def _fields(
    handler: http_base.Handler, url: urllib.parse.SplitResult, keys: frozenset[str], error: str
) -> dict[str, str] | http_base.Reply:
    """The body as exactly ``keys``, each valid UTF-8 text; else the 400 (a query is 400 too)."""
    if url.query or url.fragment:
        return _refused(400, error)
    try:
        value = handler.json_body(MAX_BODY)
    except http_base.Reply as reply:  # 400, 411 or 413, with the no-referrer header added
        return http_base.Reply(reply.status, reply.body, {**reply.headers, **_security_headers()})
    if (
        not isinstance(value, dict)
        or set(value) != keys
        or not all(isinstance(v, str) and credentials.is_text(v) for v in value.values())
    ):
        return _refused(400, error)
    return {str(k): str(v) for k, v in value.items()}


def _signed_in(handler: http_base.Handler, signed: credentials.SignedIn) -> http_base.Reply:
    """200 with the session cookie and, for a browser new to the account, the device cookie."""
    secure = _is_secure(handler)
    cookies = [
        _cookie(
            name=auth_gate.session_cookie_name(handler),
            value=signed.session,
            path="/",
            max_age=int(sessions.SESSION_LENGTH.total_seconds()),
            secure=secure,
        )
    ]
    if signed.device is not None:
        cookies.append(
            _cookie(
                name=device_cookie_name(handler),
                value=signed.device,
                path="/",
                max_age=DEVICE_LENGTH,
                secure=secure,
            )
        )
    shown = _account_payload(signed.account)
    return _say(200, {"account": shown}, tuple(cookies))


def _admin(
    account: store.Account | None, url: urllib.parse.SplitResult
) -> store.Account | http_base.Reply:
    """The signed-in enabled Admin, or today's refusal (401, 403) or the 400 for a query."""
    if account is None or account.disabled:
        return _refused(401, "sign in first")
    if account.profile_type != "admin":
        return _refused(403, "only an Admin can do this")
    if url.query or url.fragment:
        return _refused(400, "invalid account request")
    return account


def _actor_refusal(error: store.StoreError) -> http_base.Reply:
    """The Admin was changed between the gate and the store: today's words."""
    if isinstance(error, store.ActorDisabled):
        return _refused(401, "sign in first")
    if isinstance(error, store.NotAdmin):
        return _refused(403, "only an Admin can do this")
    raise error


def _create_refusal(error: store.StoreError) -> http_base.Reply:
    if isinstance(error, invites.InvalidName):
        return _refused(400, "invalid name")
    if isinstance(error, invites.InvalidEmail):
        return _refused(400, "invalid email")
    if isinstance(error, invites.EmailInUse):
        return _refused(409, "email in use")
    if isinstance(error, store.Conflict):
        return _refused(409, "name in use")
    return _actor_refusal(error)


def _reset_refusal(error: store.StoreError) -> http_base.Reply:
    if isinstance(error, invites.ResetYourself):
        return _refused(409, "reset yourself")
    if isinstance(error, store.Missing):
        return _refused(404, "account not found")
    if isinstance(error, invites.AccountDisabled):
        return _refused(409, "account disabled")
    if isinstance(error, invites.EmailUnusable):
        return _refused(409, "email unusable")
    return _actor_refusal(error)


def _admin_reply(
    status: int, summary: dict[str, object], invite: invites.Invite
) -> http_base.Reply:
    """The account as an Admin sees it, at the mutation clock, and the code, shown once."""
    shown = {"code": invite.code, "expires_at": store.utc_text(invite.expires_at)}
    return _say(status, {"account": summary, "invite": shown})


def _empty_body(handler: http_base.Handler) -> bool:
    """Whether the request carries no body (no ``Transfer-Encoding`` and absent/zero length)."""
    if handler.headers.get_all("Transfer-Encoding"):
        return False
    if not handler.headers.get_all("Content-Length"):
        return True
    try:
        return handler.content_length() == 0
    except http_base.Reply:
        return False


@dataclass(frozen=True)
class PasscodeRoutes:
    """The routes of the front page for one server: its page and files, sign-in, invite, sign-out
    and the Admin account routes. One ``MinuteLimit`` is shared by both posts."""

    accounts: Path
    page: bytes | None
    assets: dict[str, Path] = field(default_factory=dict)
    limit: attempts.MinuteLimit = field(default_factory=attempts.MinuteLimit)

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
        if url.path == "/auth/accounts":
            return self._list(url, account)
        return None

    def post(
        self,
        handler: http_base.Handler,
        url: urllib.parse.SplitResult,
        account: store.Account | None,
    ) -> http_base.Reply | None:
        """Sign-in, invite, sign-out and the Admin routes; None for any other path."""
        path = url.path
        if path == "/auth/sign-out":
            if url.query or url.fragment:
                return _refused(400, "invalid sign-out request")
            return self._sign_out(handler)
        if path == "/auth/sign-in":
            return self._sign_in(handler, url)
        if path == "/auth/invite":
            return self._invite(handler, url)
        return self._accounts_post(handler, url, account)

    def _accounts_post(
        self,
        handler: http_base.Handler,
        url: urllib.parse.SplitResult,
        account: store.Account | None,
    ) -> http_base.Reply | None:
        if url.path == "/auth/accounts":
            return self._create(handler, url, account)
        reset = RESET_PATH.fullmatch(url.path)
        if reset is not None:
            return self._reset(handler, url, account, int(reset[1]))
        return None

    def _front_page(
        self,
        handler: http_base.Handler,
        url: urllib.parse.SplitResult,
        account: store.Account | None,
    ) -> http_base.Reply:
        if url.query or url.fragment:
            return _refused(400, "a query is not accepted here")
        if (redirect := _canonical_localhost(handler)) is not None:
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
        if not _empty_body(handler):
            return _refused(400, "invalid sign-out request")
        name = auth_gate.session_cookie_name(handler)
        token = auth_gate.session_token(handler.headers.get_all("Cookie") or [], name=name)
        if token is not None:
            db = store.open_db(self.accounts, create=False)
            try:
                sessions.end_session(db, token)
            finally:
                db.close()
        cleared = _cookie(
            name=name, value="", path="/", max_age=0, secure=_is_secure(handler)
        )
        return http_base.Reply(204, b"", _security_headers(), cookies=(cleared,))

    def _sign_in(
        self, handler: http_base.Handler, url: urllib.parse.SplitResult
    ) -> http_base.Reply:
        fields = _fields(handler, url, frozenset({"email", "passcode"}), "invalid sign-in request")
        if isinstance(fields, http_base.Reply):
            return fields
        key = credentials.normalise_email(fields["email"])
        if key is None:  # such an email belongs to no account: the ordinary 401, no count, no hash
            return _say(401, {"error": "not recognised"})
        device = _cookie_token(handler, device_cookie_name(handler))
        if device is None and not self.limit.admit(utc_now()):  # no cookie: the limit applies
            return _say(429, {"error": "busy"})
        pending = self._count_sign_in(key, device)
        if isinstance(pending, http_base.Reply):
            return pending
        return self._judge_sign_in(handler, pending, fields["passcode"], device)

    def _judge_sign_in(
        self,
        handler: http_base.Handler,
        pending: credentials.PendingSignIn,
        passcode: str,
        device: str | None,
    ) -> http_base.Reply:
        """Steps 2 and 3: the hash with no connection open, then a fresh one to finish."""
        if not credentials.judge_sign_in(pending, passcode):
            return _say(401, {"error": "not recognised"})
        db = store.open_db(self.accounts, create=False)
        try:
            signed = credentials.finish_sign_in(
                db,
                pending,
                now=utc_now(),
                old_session=_cookie_token(handler, auth_gate.session_cookie_name(handler)),
                device=device,
            )
        finally:
            db.close()
        if signed is None:
            return _say(401, {"error": "not recognised"})
        return _signed_in(handler, signed)

    def _count_sign_in(
        self, key: str, device: str | None
    ) -> credentials.PendingSignIn | http_base.Reply:
        """Step 1: for a device cookie, the lookup and then the limit; then count the attempt."""
        db = store.open_db(self.accounts, create=False)
        try:
            known = device is not None and credentials.knows_browser(db, key, device)
            if device is not None and not known and not self.limit.admit(utc_now()):
                return _say(429, {"error": "busy"})
            pending = credentials.begin_sign_in(db, key, device=device, now=utc_now())
        finally:
            db.close()
        return _say(429, {"error": "locked"}) if pending is None else pending

    def _invite(self, handler: http_base.Handler, url: urllib.parse.SplitResult) -> http_base.Reply:
        keys = frozenset({"email", "code", "passcode"})
        fields = _fields(handler, url, keys, "invalid invite request")
        if isinstance(fields, http_base.Reply):
            return fields
        if len(fields["passcode"]) < credentials.MIN_LENGTH:  # before anything about the account
            return _say(422, {"error": "passcode too short"})
        if len(fields["passcode"]) > credentials.MAX_LENGTH:
            return _say(422, {"error": "passcode too long"})
        key = credentials.normalise_email(fields["email"])
        if key is None:
            return _say(401, {"error": "invite not recognised"})
        return self._invite_steps(handler, key, fields)

    def _invite_steps(
        self, handler: http_base.Handler, key: str, fields: dict[str, str]
    ) -> http_base.Reply:
        """The limit before the store, then count, judge (one hash, none open) and finish."""
        if not self.limit.admit(utc_now()):
            return _say(429, {"error": "busy"})
        db = store.open_db(self.accounts, create=False)
        try:
            pending = invites.begin(db, key, now=utc_now())
        finally:
            db.close()
        if pending is None:
            return _say(429, {"error": "locked"})
        if not invites.judge(pending, fields["code"]):
            return _say(401, {"error": "invite not recognised"})
        chosen = credentials.prepare_passcode(fields["passcode"])  # outside any transaction
        db = store.open_db(self.accounts, create=False)
        try:
            signed = invites.finish(
                db,
                pending,
                chosen,
                now=utc_now(),
                old_session=_cookie_token(handler, auth_gate.session_cookie_name(handler)),
                device=_cookie_token(handler, device_cookie_name(handler)),
            )
        finally:
            db.close()
        if signed is None:
            return _say(401, {"error": "invite not recognised"})
        return _signed_in(handler, signed)

    def _list(
        self, url: urllib.parse.SplitResult, account: store.Account | None
    ) -> http_base.Reply:
        """Every reader gets the four plain fields; only an Admin also gets email and state."""
        if url.query or url.fragment:
            return _refused(400, "invalid accounts request")
        if account is None or account.disabled:
            return _refused(401, "sign in first")
        db = store.open_db(self.accounts, create=False)
        try:
            db.execute("BEGIN")
            try:
                # The gate's read may be stale by now.
                viewer = store.account_by_id(db, account.id)
                if viewer is None or viewer.disabled:
                    return _refused(401, "sign in first")
                states = utc_now() if viewer.profile_type == "admin" else None
                return _say(200, {"accounts": store.account_directory(db, states_at=states)})
            finally:
                db.rollback()
        finally:
            db.close()

    def _create(
        self,
        handler: http_base.Handler,
        url: urllib.parse.SplitResult,
        account: store.Account | None,
    ) -> http_base.Reply:
        actor = _admin(account, url)
        if isinstance(actor, http_base.Reply):
            return actor
        fields = _fields(handler, url, CREATE_KEYS, "invalid account request")
        if isinstance(fields, http_base.Reply):
            return fields
        if fields["profile_type"] not in store.PROFILE_TYPES:
            return _refused(400, "invalid account request")
        db = store.open_db(self.accounts, create=False)
        try:
            try:
                summary, invite = invites.create_account_summary_as_admin(
                    db,
                    actor.id,
                    name=fields["name"],
                    email=fields["email"],
                    profile_type=fields["profile_type"],
                    now=utc_now(),
                )
            except (
                store.ActorDisabled,
                store.NotAdmin,
                store.Conflict,
                invites.InvalidName,
                invites.InvalidEmail,
                invites.EmailInUse,
            ) as error:
                return _create_refusal(error)
            return _admin_reply(201, summary, invite)
        finally:
            db.close()

    def _reset(
        self,
        handler: http_base.Handler,
        url: urllib.parse.SplitResult,
        account: store.Account | None,
        target: int,
    ) -> http_base.Reply:
        actor = _admin(account, url)
        if isinstance(actor, http_base.Reply):
            return actor
        if not _empty_body(handler):
            return _refused(400, "invalid account request")
        db = store.open_db(self.accounts, create=False)
        try:
            try:
                summary, invite = invites.reset_summary_as_admin(
                    db, actor.id, target, now=utc_now()
                )
            except (
                store.ActorDisabled,
                store.NotAdmin,
                store.Missing,
                invites.ResetYourself,
                invites.AccountDisabled,
                invites.EmailUnusable,
            ) as error:
                return _reset_refusal(error)
            return _admin_reply(200, summary, invite)
        finally:
            db.close()
