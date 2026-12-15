"""B3b answer key, part 1: the harness the other files import, and K3.1 (cookies, HTTPS, device
cookies), K3.2, K3.3, K3.4 (a good code, every refusal alike) and K3.14 (sign-out). K3.4's 422 and
lock and all of K3.5 are in ``test_passcode_limits.py``.

The server runs behind the test-only switch; every request is real HTTP and a hash is counted by
watching ``hashlib.scrypt``. The helpers are imported by the other three files.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from http.client import HTTPConnection
from pathlib import Path
from typing import Any, NamedTuple

import pytest
from test_invites import (
    NEW_BROWSER,
    SNAPSHOT,
    Browser,
    make_active,
    prepared,
    watch_scrypt,
    write,
)
from test_session_renewal import ORIGIN, running

from deploy_workflow.accounts import attempts, invites, sessions, store
from react_frontend import Server

SESSION = "credit_os_session"
DEVICE = "credit_os_device"
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
DEVICE_FLAGS = {"HttpOnly", "SameSite=Lax", "Path=/", f"Max-Age={400 * 24 * 3600}"}
SESSION_AGE = int(sessions.SESSION_LENGTH.total_seconds())
NOT_RECOGNISED = {"error": "not recognised"}
INVITE_REFUSED = {"error": "invite not recognised"}
PAST = "2020-01-01T00:00:00+00:00"


class Answer(NamedTuple):
    status: int
    headers: list[tuple[str, str]]
    body: bytes

    @property
    def json(self) -> Any:
        return json.loads(self.body)

    @property
    def cookies(self) -> list[str]:
        return [v for k, v in self.headers if k.lower() == "set-cookie"]

    @property
    def shape(self) -> tuple[Any, ...]:
        """Status, body bytes and every header but Date: what two refusals must share."""
        found = sorted((k.lower(), v) for k, v in self.headers if k.lower() != "date")
        return (self.status, self.body, tuple(found))


@dataclass(frozen=True)
class Site:
    server: Server
    accounts: Path

    @property
    def https(self) -> bool:
        return bool(self.server.origin_scheme == "https")

    def db(self) -> closing[sqlite3.Connection]:
        return closing(store.open_db(self.accounts))


def _serve(tmp_path: Path, environ: dict[str, str]) -> Iterator[Site]:
    with running(tmp_path / "accounts", tmp_path, environ) as server:
        yield Site(server, tmp_path / "accounts")


@pytest.fixture
def site(tmp_path: Path) -> Iterator[Site]:
    yield from _serve(tmp_path, {})


@pytest.fixture
def secure_site(tmp_path: Path) -> Iterator[Site]:
    yield from _serve(tmp_path, {"CREDIT_OS_HTTPS_ORIGIN": ORIGIN})


def _headers(site: Site, browser: Browser, extra: dict[str, str | None] | None) -> dict[str, str]:
    host = "credit.example" if site.https else f"127.0.0.1:{site.server.server_address[1]}"
    jar = [
        f"{'__Host-' * site.https}{name}={value}"
        for name, value in ((SESSION, browser.session), (DEVICE, browser.device))
        if value is not None
    ]
    headers: dict[str, str | None] = {"Host": host, "Origin": f"http{'s' * site.https}://{host}"}
    if jar:
        headers["Cookie"] = "; ".join(jar)
    return {k: v for k, v in (headers | (extra or {})).items() if v is not None}


def send(site: Site, method: str, path: str, body: bytes, headers: dict[str, str]) -> Answer:
    connection = HTTPConnection("127.0.0.1", site.server.server_address[1], timeout=30)
    try:
        connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        for name, value in headers.items():
            connection.putheader(name, value)
        if method == "POST":
            connection.putheader("Content-Type", "application/json")
            connection.putheader("Content-Length", str(len(body)))
        connection.endheaders(message_body=body or None)
        reply = connection.getresponse()
        return Answer(reply.status, reply.msg.items(), reply.read())
    finally:
        connection.close()


def post(
    site: Site,
    path: str,
    body: object = None,
    browser: Browser = NEW_BROWSER,
    extra: dict[str, str | None] | None = None,
) -> Answer:
    """A POST; `body` is a value to send as JSON, or bytes to send as they are."""
    data = (
        body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else b""
    )
    return send(site, "POST", path, data, _headers(site, browser, extra))


def get(site: Site, path: str, browser: Browser = NEW_BROWSER) -> Answer:
    return send(site, "GET", path, b"", _headers(site, browser, None))


def sign_in(site: Site, email: str, passcode: str, browser: Browser = NEW_BROWSER) -> Answer:
    return post(site, "/auth/sign-in", {"email": email, "passcode": passcode}, browser)


def use_invite(
    site: Site, email: str, code: str, passcode: str, browser: Browser = NEW_BROWSER
) -> Answer:
    body = {"email": email, "code": code, "passcode": passcode}
    return post(site, "/auth/invite", body, browser)


def me(site: Site, token: str) -> Any:
    return get(site, "/auth/me", Browser(token)).json["account"]


def fresh_email() -> str:
    return f"{secrets.token_hex(6)}@example.org"


def new_passcode() -> str:
    return secrets.token_urlsafe(12)


def other_code() -> str:
    """A well-formed code that belongs to no invite."""
    return invites.print_code("".join(secrets.choice(invites.ALPHABET) for _ in range(12)))


def make_user(site: Site, profile: str = "reader") -> store.Account:
    """An account that signs in with `prepared()[0]`."""
    with site.db() as db:
        return make_active(db, "Pat Example", fresh_email(), profile, now=datetime.now(UTC))


def make_invited(site: Site, profile: str = "reader") -> tuple[store.Account, str]:
    with site.db() as db:
        account, invite = invites.create_account(
            db, name="Ivy Invited", email=fresh_email(), profile_type=profile, now=datetime.now(UTC)
        )
    return account, invite.code


def session_for(site: Site, account: store.Account, ago: timedelta = timedelta(0)) -> str:
    with site.db() as db:
        return sessions.mint_session(db, account.id, now=datetime.now(UTC) - ago)


def device_for(site: Site, account: store.Account) -> str:
    with site.db() as db, store.write_transaction(db):
        return attempts.mint_device_in(db, account.id, now=datetime.now(UTC))


def rows(site: Site, query: str, *params: object) -> list[tuple[Any, ...]]:
    with site.db() as db:
        return [tuple(r) for r in db.execute(query, params)]


def snapshot(site: Site, tables: int = 5) -> list[tuple[Any, ...]]:
    """The store's rows: accounts, sessions, devices, invites and (by default) the counts."""
    return [row for sql in SNAPSHOT[:tables] for row in rows(site, sql)]


def gone(site: Site, token: str) -> bool:
    """Whether no session row holds this token."""
    sql = "SELECT COUNT(*) FROM sessions WHERE token_hash=?"
    return rows(site, sql, hashlib.sha256(token.encode()).hexdigest()) == [(0,)]


def parts(line: str) -> tuple[str, str, set[str]]:
    first, *flags = line.split("; ")
    name, _, value = first.partition("=")
    return name, value, set(flags)


def by_name(answer: Answer) -> dict[str, tuple[str, str, set[str]]]:
    return {parts(line)[0]: parts(line) for line in answer.cookies}


@pytest.mark.parametrize("minutes", [5, 61])
def test_k31_sign_in_sets_one_session_and_one_device_cookie(site: Site, minutes: int) -> None:
    user = make_user(site)
    old = session_for(site, user, timedelta(minutes=minutes))
    answer = sign_in(site, user.email, prepared()[0], Browser(old))
    assert answer.status == 200
    shown = {"id": user.id, "display_name": user.display_name, "profile_type": "reader"}
    assert answer.json == {"account": shown}
    jar = by_name(answer)
    assert len(answer.cookies) == 2 and set(jar) == {SESSION, DEVICE}
    _, token, flags = jar[SESSION]
    assert {"HttpOnly", "SameSite=Lax", "Path=/", f"Max-Age={SESSION_AGE}"} <= flags
    assert "Secure" not in flags and TOKEN.fullmatch(token)
    _, device, device_flags = jar[DEVICE]
    assert DEVICE_FLAGS <= device_flags and TOKEN.fullmatch(device)
    assert gone(site, old)
    assert rows(site, "SELECT COUNT(*) FROM sessions WHERE account_id=?", user.id) == [(1,)]
    assert me(site, token)["id"] == user.id


def test_k31_over_https_both_cookies_are_host_bound_and_secure(secure_site: Site) -> None:
    user = make_user(secure_site)
    answer = sign_in(secure_site, user.email, prepared()[0])
    assert answer.status == 200
    jar = by_name(answer)
    assert set(jar) == {f"__Host-{SESSION}", f"__Host-{DEVICE}"}
    assert {"Secure", f"Max-Age={SESSION_AGE}", "HttpOnly"} <= jar[f"__Host-{SESSION}"][2]
    assert {"Secure", *DEVICE_FLAGS} <= jar[f"__Host-{DEVICE}"][2]


def test_k31_over_https_a_known_browser_gets_no_second_device_cookie(secure_site: Site) -> None:
    user = make_user(secure_site)
    device = by_name(sign_in(secure_site, user.email, prepared()[0]))[f"__Host-{DEVICE}"][1]
    answer = sign_in(secure_site, user.email, prepared()[0], Browser(None, device))
    assert answer.status == 200
    assert [parts(c)[0] for c in answer.cookies] == [f"__Host-{SESSION}"]


def test_k31_a_device_cookie_of_someone_else_is_replaced_and_still_works_for_them(
    site: Site,
) -> None:
    ann, ben = make_user(site), make_user(site)
    theirs = device_for(site, ben)
    answer = sign_in(site, ann.email, prepared()[0], Browser(None, theirs))
    assert answer.status == 200
    mine = by_name(answer)[DEVICE][1]
    assert TOKEN.fullmatch(mine) and mine != theirs
    assert rows(site, "SELECT COUNT(*) FROM devices WHERE account_id=?", ann.id) == [(1,)]
    again = sign_in(site, ben.email, prepared()[0], Browser(None, theirs))
    assert again.status == 200 and DEVICE not in by_name(again)
    assert rows(site, "SELECT COUNT(*) FROM devices WHERE account_id=?", ben.id) == [(1,)]


def test_k32_four_kinds_of_refusal_are_one_reply_and_each_costs_one_hash(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    typed, other = prepared()[0], new_passcode()
    active, disabled, (invited, _) = make_user(site), make_user(site), make_invited(site)
    with site.db() as db:
        write(db, "UPDATE accounts SET disabled=1 WHERE id=?", disabled.id)
    calls = watch_scrypt(monkeypatch)
    answers = []
    for email, passcode in (  # each differs from a good sign-in in one thing
        (active.email, other),
        (fresh_email(), typed),
        (disabled.email, typed),
        (invited.email, typed),
    ):
        calls.clear()
        answers.append(sign_in(site, email, passcode))
        assert len(calls) == 1
    assert (answers[0].status, answers[0].json) == (401, NOT_RECOGNISED)
    assert len({a.shape for a in answers}) == 1
    assert all(a.cookies == [] for a in answers)


def test_k33_six_wrong_attempts_lock_a_new_browser_alike_and_a_known_one_still_signs_in(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = make_user(site)
    device = by_name(sign_in(site, user.email, prepared()[0]))[DEVICE][1]
    calls = watch_scrypt(monkeypatch)
    runs = []
    for email in (user.email, fresh_email()):
        calls.clear()
        runs.append([sign_in(site, email, new_passcode()) for _ in range(6)])
        assert [a.status for a in runs[-1]] == [401] * 5 + [429]
        assert runs[-1][5].json == {"error": "locked"}
        assert len(calls) == 5  # a locked bucket judges nothing
    assert [a.shape for a in runs[0]] == [a.shape for a in runs[1]]
    assert sign_in(site, user.email, prepared()[0], Browser(None, device)).status == 200


def test_k34_a_good_code_signs_in_with_two_hashes_and_ends_the_session_sent(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = session_for(site, make_user(site), timedelta(minutes=61))
    for length in (12, 1024):  # both ends of the passcode rule are allowed
        invited, code = make_invited(site)
        chosen = ("a" * length)[: length - 12] + secrets.token_urlsafe(9)
        calls = watch_scrypt(monkeypatch)
        answer = use_invite(site, invited.email, code, chosen, Browser(old))
        assert answer.status == 200 and len(calls) == 2
        jar = by_name(answer)
        assert len(answer.cookies) == 2 and set(jar) == {SESSION, DEVICE}
        assert me(site, jar[SESSION][1])["id"] == invited.id
        assert sign_in(site, invited.email, chosen).status == 200  # the passcode is stored
        assert rows(site, "SELECT COUNT(*) FROM invites WHERE account_id=?", invited.id) == [(0,)]
        monkeypatch.undo()
    assert gone(site, old)


def refusal_cases(site: Site) -> dict[str, tuple[str, str]]:
    """Email and code for each way an invite is refused, each by one thing."""
    cases = {name: make_invited(site) for name in ("repeat", "expired", "disabled", "wrong")}
    wrong = other_code()
    with site.db() as db:
        write(
            db, "UPDATE invites SET expires_at=? WHERE account_id=?", PAST, cases["expired"][0].id
        )
        write(db, "UPDATE accounts SET disabled=1 WHERE id=?", cases["disabled"][0].id)
    answer = {name: (account.email, code) for name, (account, code) in cases.items()}
    answer["wrong"] = (answer["wrong"][0], wrong)
    answer["malformed"] = (make_invited(site)[0].email, "not-a-code")
    answer["unknown"] = (fresh_email(), wrong)
    return answer


def test_k34_every_invite_refusal_is_the_same_401_with_one_hash(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    cases = refusal_cases(site)
    assert use_invite(site, *cases["repeat"], new_passcode()).status == 200
    calls = watch_scrypt(monkeypatch)
    answers = []
    for label, (email, code) in cases.items():
        calls.clear()  # "repeat" now sends the code it already used
        answers.append(use_invite(site, email, code, new_passcode()))
        assert (answers[-1].status, answers[-1].json) == (401, INVITE_REFUSED), label
        assert len(calls) == 1, label
    assert len({a.shape for a in answers}) == 1 and answers[0].cookies == []


def test_k314_sign_out_with_a_stale_session_clears_once_and_writes_no_refresh(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = make_user(site)
    token = session_for(site, user, timedelta(minutes=61))
    refreshed: list[str] = []
    real = sessions.refresh
    monkeypatch.setattr(sessions, "refresh", lambda *a, **k: refreshed.append("x") or real(*a, **k))
    answer = post(site, "/auth/sign-out", None, Browser(token))
    assert answer.status == 204 and len(answer.cookies) == 1
    name, value, flags = parts(answer.cookies[0])
    assert (name, value) == (SESSION, "") and "Max-Age=0" in flags and "Path=/" in flags
    assert refreshed == []
    assert rows(site, "SELECT COUNT(*) FROM sessions WHERE account_id=?", user.id) == [(0,)]
    assert get(site, "/auth/me", Browser(token)).json == {"account": None}
