"""B3b answer key, part 3: the Admin routes (K3.10, K3.13) and the Admin rulings.

``POST /auth/accounts``, ``POST /auth/accounts/<id>/reset`` and ``GET /auth/accounts`` on the
application's own server behind the test-only switch. The server, requests and accounts come from
``test_passcode_routes``. Expected replies are written here by hand, from the spec's route table.
No network beyond the test's own localhost server.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import test_passcode_routes as rt
from test_invites import PRINTED, store_bytes, write
from test_passcode_routes import Site
from test_session_renewal import running

from deploy_workflow.accounts import invites, store

READER_FIELDS = {"id", "display_name", "profile_type", "disabled", "signed_in_at"}
ADMIN_FIELDS = READER_FIELDS | {"email", "state", "invite_expires_at"}
NOT_ADMIN = {"error": "only an Admin can do this"}
SIGN_IN_FIRST = {"error": "sign in first"}


@pytest.fixture
def site(tmp_path: Path) -> Iterator[Site]:
    with running(tmp_path / "accounts", tmp_path, {}) as server:
        yield Site(server, tmp_path / "accounts")


def actor(site: Site, profile: str) -> tuple[store.Account, rt.Browser]:
    account = rt.make_user(site, profile)
    return account, rt.Browser(rt.session_for(site, account))


def create(site: Site, who: rt.Browser, email: str, name: str = "Dana New") -> rt.Answer:
    body = {"name": name, "email": email, "profile_type": "analyst"}
    return rt.post(site, "/auth/accounts", body, who)


def reset(site: Site, who: rt.Browser, account_id: int) -> rt.Answer:
    return rt.post(site, f"/auth/accounts/{account_id}/reset", None, who)


def count(site: Site, table: str) -> int:
    return int(rt.rows(site, f"SELECT COUNT(*) FROM {table}")[0][0])


def untouched(site: Site) -> list[list[tuple[Any, ...]]]:
    """Sessions, devices and invites: what an Admin who lost the right must not change."""
    return [
        rt.rows(site, f"SELECT * FROM {t} ORDER BY 1") for t in ("sessions", "devices", "invites")
    ]


def on_first_hash(monkeypatch: pytest.MonkeyPatch, change: Callable[[], None]) -> None:
    """Run `change` when the next request first hashes: after the gate, before the store."""
    real, done = hashlib.scrypt, []

    def scrypt(password: bytes, **kwargs: Any) -> bytes:
        if not done:
            done.append(1)
            change()
        return real(password, **kwargs)

    monkeypatch.setattr(hashlib, "scrypt", scrypt)


def test_k310_an_invite_makes_an_invited_account_and_shows_its_code_once(site: Site) -> None:
    _, admin = actor(site, "admin")
    email = rt.fresh_email()
    made = datetime.now(UTC)
    answer = create(site, admin, email)
    assert answer.status == 201 and set(answer.json) == {"account", "invite"}
    account, invite = answer.json["account"], answer.json["invite"]
    assert PRINTED.fullmatch(invite["code"]) and set(invite) == {"code", "expires_at"}
    assert set(account) == ADMIN_FIELDS
    assert (account["display_name"], account["email"], account["profile_type"]) == (
        "Dana New",
        email,
        "analyst",
    )
    assert account["state"] == "invited" and account["disabled"] is False
    expires = datetime.fromisoformat(invite["expires_at"])
    assert datetime.fromisoformat(account["invite_expires_at"]) == expires
    assert abs(expires - (made + invites.VALID_FOR)) < timedelta(minutes=2)
    assert rt.use_invite(site, email, invite["code"], rt.new_passcode()).status == 200


def test_k310_the_code_is_in_the_one_reply_and_nowhere_else(
    site: Site, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    _, admin = actor(site, "admin")
    code = create(site, admin, rt.fresh_email()).json["invite"]["code"]
    listed = rt.get(site, "/auth/accounts", admin)
    seen = [listed.body.decode(), caplog.text, store_bytes(site.accounts).decode("latin-1")]
    for form in (code, str(invites.normalise_code(code))):
        assert all(form not in text for text in seen), form
    assert [k for a in listed.json["accounts"] for k in a if "code" in k or "hash" in k] == []


@pytest.mark.parametrize("profile", ["admin", "analyst", "reader"])
def test_k310_only_an_admin_list_holds_email_state_and_invite_expiry(
    site: Site, profile: str
) -> None:
    _, viewer = actor(site, profile)
    invited, code = rt.make_invited(site)
    answer = rt.get(site, "/auth/accounts", viewer)
    assert answer.status == 200 and code not in answer.body.decode()
    shown = {a["id"]: a for a in answer.json["accounts"]}
    assert {frozenset(a) for a in shown.values()} == {
        frozenset(ADMIN_FIELDS if profile == "admin" else READER_FIELDS)
    }
    if profile == "admin":
        assert (
            shown[invited.id]["state"] == "invited" and shown[invited.id]["email"] == invited.email
        )
        assert shown[invited.id]["invite_expires_at"] is not None
        assert {a["state"] for a in shown.values()} == {"active", "invited"}


@pytest.mark.parametrize("profile", ["analyst", "reader"])
@pytest.mark.parametrize("route", ["create", "reset"])
def test_k310_a_non_admin_is_403_on_invite_and_reset_and_nothing_is_made(
    site: Site, profile: str, route: str
) -> None:
    _, who = actor(site, profile)
    target = rt.make_user(site)
    before = rt.snapshot(site, 4)
    answer = (
        create(site, who, rt.fresh_email()) if route == "create" else reset(site, who, target.id)
    )
    assert (answer.status, answer.json) == (403, NOT_ADMIN) and answer.cookies == []
    assert rt.snapshot(site, 4) == before


@pytest.mark.parametrize("route", ["create", "reset", "list"])
def test_k310_signed_out_is_401_on_the_admin_routes(site: Site, route: str) -> None:
    target = rt.make_user(site)
    answer = {
        "create": lambda: create(site, rt.NEW_BROWSER, rt.fresh_email()),
        "reset": lambda: reset(site, rt.NEW_BROWSER, target.id),
        "list": lambda: rt.get(site, "/auth/accounts"),
    }[route]()
    assert (answer.status, answer.json) == (401, SIGN_IN_FIRST)


def test_k310_a_reset_gives_a_new_code_and_ends_the_old_passcode_and_sessions(site: Site) -> None:
    _, admin = actor(site, "admin")
    target, theirs = actor(site, "reader")
    answer = reset(site, admin, target.id)
    assert answer.status == 200 and set(answer.json) == {"account", "invite"}
    assert set(answer.json["account"]) == ADMIN_FIELDS
    assert answer.json["account"]["state"] == "invited"
    assert answer.json["account"]["invite_expires_at"] is not None
    assert PRINTED.fullmatch(answer.json["invite"]["code"])
    assert rt.sign_in(site, target.email, rt.prepared()[0]).status == 401  # the old passcode
    assert rt.get(site, "/auth/me", theirs).json == {"account": None}  # the old session
    redeemed = rt.use_invite(site, target.email, answer.json["invite"]["code"], rt.new_passcode())
    assert redeemed.status == 200


def test_k310_a_reset_of_a_disabled_account_is_409_and_of_no_account_is_404(site: Site) -> None:
    _, admin = actor(site, "admin")
    target = rt.make_user(site)
    with site.db() as db:
        write(db, "UPDATE accounts SET disabled=1 WHERE id=?", target.id)
    before = rt.snapshot(site, 4)
    disabled = reset(site, admin, target.id)
    assert (disabled.status, disabled.json) == (409, {"error": "account disabled"})
    assert rt.snapshot(site, 4) == before
    missing = reset(site, admin, 99999)
    assert (missing.status, missing.json) == (404, {"error": "account not found"})


def test_k313_an_admin_resetting_themselves_is_409_and_passcode_sessions_and_invite_stand(
    site: Site,
) -> None:
    me, admin = actor(site, "admin")
    rt.device_for(site, me)
    soon = store.utc_text(datetime.now(UTC) + timedelta(days=1))
    with site.db() as db:
        write(
            db,
            "INSERT INTO invites VALUES (?, ?, ?, ?, ?)",
            me.id,
            bytes(64),
            bytes(16),
            soon,
            soon,
        )
    before = rt.snapshot(site, 4)
    answer = reset(site, admin, me.id)
    assert (answer.status, answer.json) == (409, {"error": "reset yourself"})
    assert rt.snapshot(site, 4) == before
    assert rt.get(site, "/auth/me", admin).json["account"]["id"] == me.id


def test_a_name_that_has_run_out_is_409_name_in_use_and_nothing_is_made(site: Site) -> None:
    _, admin = actor(site, "admin")
    emails = [f"{'k' * 39}{n}{'m' * 50}@example.org" for n in "1234"]  # one name, one long tag
    with site.db() as db:
        for email in emails[:3]:
            invites.create_account(
                db, name="Kim Name", email=email, profile_type="reader", now=datetime.now(UTC)
            )
    before = count(site, "accounts"), count(site, "invites")
    answer = create(site, admin, emails[3], "Kim Name")
    assert (answer.status, answer.json) == (409, {"error": "name in use"})
    assert (count(site, "accounts"), count(site, "invites")) == before


@pytest.mark.parametrize(
    ("change", "refused"),
    [
        ("UPDATE accounts SET profile_type='analyst' WHERE id=?", (403, NOT_ADMIN)),
        ("UPDATE accounts SET disabled=1 WHERE id=?", (401, SIGN_IN_FIRST)),
    ],
    ids=["demoted", "disabled"],
)
@pytest.mark.parametrize("route", ["create", "reset"])
def test_an_admin_changed_between_the_gate_and_the_store_is_refused_and_nothing_is_made(
    site: Site, monkeypatch: pytest.MonkeyPatch, change: str, refused: tuple[int, Any], route: str
) -> None:
    boss, admin = actor(site, "admin")
    target = rt.make_user(site)
    before, accounts = untouched(site), count(site, "accounts")

    def demote() -> None:
        with site.db() as db:
            write(db, change, boss.id)

    on_first_hash(monkeypatch, demote)
    answer = (
        create(site, admin, rt.fresh_email())
        if route == "create"
        else reset(site, admin, target.id)
    )
    assert (answer.status, answer.json) == refused
    assert count(site, "accounts") == accounts and count(site, "invites") == 0
    assert untouched(site) == before
    assert rt.rows(
        site, "SELECT passcode_hash IS NOT NULL FROM accounts WHERE id=?", target.id
    ) == [(1,)]
