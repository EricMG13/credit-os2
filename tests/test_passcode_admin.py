"""B3b answer key, part 4 (lands last): the Admin routes. K3.10 (create, reset and list: fields,
who may, the code shown once), K3.13 (reset yourself), a name that has run out, an Admin changed
between the gate and the store, create errors, email in use, the reset order and body, a query,
a cross-site post, and the four states at the routes' clock. The headers of these routes are
checked in ``test_passcode_secrets.py``.

The server, requests and accounts come from ``test_passcode_routes``, the hooks from
``test_passcode_limits``. Expected replies are written by hand, from the spec's route table.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import test_passcode_routes as rt
from test_invites import PRINTED, store_bytes, watch_scrypt, write
from test_passcode_limits import hold_clock, on_first_hash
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


def create(
    site: Site, who: rt.Browser, email: str, name: str = "Dana New", profile: str = "analyst"
) -> rt.Answer:
    body = {"name": name, "email": email, "profile_type": profile}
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
    target = rt.make_user(site)
    codes = [create(site, admin, rt.fresh_email()).json["invite"]["code"]]
    codes.append(reset(site, admin, target.id).json["invite"]["code"])
    listed = rt.get(site, "/auth/accounts", admin)
    seen = [listed.body.decode(), caplog.text, store_bytes(site.accounts).decode("latin-1")]
    for code in codes:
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
    shown = answer.json["account"]
    assert (shown["id"], shown["display_name"], shown["email"]) == (
        target.id,
        target.display_name,
        target.email,
    )
    assert shown["state"] == "invited"
    expires = datetime.fromisoformat(answer.json["invite"]["expires_at"])
    assert datetime.fromisoformat(shown["invite_expires_at"]) == expires
    assert abs(expires - (datetime.now(UTC) + invites.VALID_FOR)) < timedelta(minutes=2)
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


@pytest.mark.parametrize("profile", ["admin", "analyst", "reader"])
def test_every_profile_type_can_be_created_and_is_what_was_asked(site: Site, profile: str) -> None:
    _, admin = actor(site, "admin")
    answer = create(site, admin, rt.fresh_email(), profile=profile)
    assert answer.status == 201 and answer.json["account"]["profile_type"] == profile
    assert rt.rows(
        site, "SELECT profile_type FROM accounts WHERE id=?", answer.json["account"]["id"]
    ) == [(profile,)]


@pytest.mark.parametrize("route", ["list", "reset"])
def test_a_query_is_400_on_the_list_and_the_reset(site: Site, route: str) -> None:
    _, admin = actor(site, "admin")
    target = rt.make_user(site)
    before = rt.snapshot(site, 4)
    if route == "list":
        answer = rt.get(site, "/auth/accounts?x=1", admin)
    else:
        answer = rt.post(site, f"/auth/accounts/{target.id}/reset?x=1", None, admin)
    assert answer.status == 400 and rt.snapshot(site, 4) == before


@pytest.mark.parametrize("route", ["create", "reset"])
def test_a_cross_site_admin_post_is_403_and_makes_nothing(site: Site, route: str) -> None:
    _, admin = actor(site, "admin")
    target = rt.make_user(site)
    before, extra = rt.snapshot(site, 4), {"Sec-Fetch-Site": "cross-site"}
    if route == "create":
        body = {"name": "Dana", "email": rt.fresh_email(), "profile_type": "reader"}
        answer = rt.post(site, "/auth/accounts", body, admin, extra)
    else:
        answer = rt.post(site, f"/auth/accounts/{target.id}/reset", None, admin, extra)
    assert answer.status == 403 and rt.snapshot(site, 4) == before


def test_the_list_shows_all_four_states_at_the_routes_clock(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, admin = actor(site, "admin")
    off, (invited, _), (stale, _) = rt.make_user(site), rt.make_invited(site), rt.make_invited(site)
    with site.db() as db:
        write(db, "UPDATE accounts SET disabled=1 WHERE id=?", off.id)
        write(db, "UPDATE invites SET expires_at=? WHERE account_id=?", rt.PAST, stale.id)

    def states() -> dict[str, str]:
        accounts = rt.get(site, "/auth/accounts", admin).json["accounts"]
        return {a["email"]: a["state"] for a in accounts}

    now = states()
    assert (now[off.email], now[invited.email], now[stale.email]) == (
        "disabled",
        "invited",
        "needs_invite",
    )
    assert "active" in now.values()
    hold_clock(monkeypatch)(invites.VALID_FOR + timedelta(hours=1))  # the routes' clock, not ours
    assert states()[invited.email] == "needs_invite"


BASE = {"name": "Dana New", "email": "dana@example.org", "profile_type": "analyst"}
BAD = [
    ("invalid name", BASE | {"name": ""}),
    ("invalid name", BASE | {"name": "n" * 61}),
    ("invalid email", BASE | {"email": "nope"}),
    ("invalid email", BASE | {"email": "caf\u00e9@example.org"}),
    ("invalid account request", {k: v for k, v in BASE.items() if k != "name"}),
    ("invalid account request", BASE | {"extra": "x"}),
    ("invalid account request", BASE | {"name": 5}),
    ("invalid account request", BASE | {"profile_type": "boss"}),
]


@pytest.mark.parametrize(("error", "body"), BAD)
def test_a_bad_create_request_is_400_with_its_own_error_and_makes_nothing(
    site: Site, monkeypatch: pytest.MonkeyPatch, error: str, body: dict[str, Any]
) -> None:
    _, admin = actor(site, "admin")
    before, calls = rt.snapshot(site, 4), watch_scrypt(monkeypatch)
    answer = rt.post(site, "/auth/accounts", body, admin)
    assert (answer.status, answer.json) == (400, {"error": error})
    assert rt.snapshot(site, 4) == before and calls == []
    query = rt.post(site, "/auth/accounts?x=1", BASE, admin)
    assert (query.status, query.json) == (400, {"error": "invalid account request"})


@pytest.mark.parametrize("how", ["same", "other-case", "disabled"])
def test_creating_for_an_email_in_use_is_409_and_makes_nothing(site: Site, how: str) -> None:
    _, admin = actor(site, "admin")
    held = rt.make_user(site)
    if how == "disabled":
        with site.db() as db:
            write(db, "UPDATE accounts SET disabled=1 WHERE id=?", held.id)
    before = rt.snapshot(site, 4)
    answer = create(site, admin, held.email.upper() if how == "other-case" else held.email)
    assert (answer.status, answer.json) == (409, {"error": "email in use"})
    assert rt.snapshot(site, 4) == before


def test_a_reset_checks_yourself_then_disabled_then_unusable_email_and_takes_no_body(
    site: Site,
) -> None:
    me, admin = actor(site, "admin")
    both, nameless = rt.make_user(site), rt.make_user(site)
    with site.db() as db:
        write(
            db,
            "UPDATE accounts SET email_key=NULL WHERE id IN (?, ?, ?)",
            me.id,
            both.id,
            nameless.id,
        )
        write(db, "UPDATE accounts SET disabled=1 WHERE id=?", both.id)
    before = rt.snapshot(site, 4)
    wanted = [
        (me.id, "reset yourself"),
        (both.id, "account disabled"),
        (nameless.id, "email unusable"),
    ]
    for account_id, error in wanted:
        answer = reset(site, admin, account_id)
        assert (answer.status, answer.json) == (409, {"error": error}), error
    with_body = rt.post(site, f"/auth/accounts/{nameless.id}/reset", {"x": 1}, admin)
    assert (with_body.status, with_body.json) == (400, {"error": "invalid account request"})
    assert rt.snapshot(site, 4) == before  # today's Admin posts refuse a body (auth_routes.py)
