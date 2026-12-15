"""B3b hardening (three Lows): the list rechecks its viewer, the service-wide limit comes before
the store, and a chunked request is never an empty body. Reuses the key's helpers; edits none."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlsplit

import pytest
import test_passcode_routes as rt
from test_invites import prepared, write
from test_passcode_limits import hold_clock
from test_passcode_routes import Site
from test_passcode_secrets import BUSY, SIGN_IN_FIRST, fill
from test_session_renewal import running

from deploy_workflow.accounts import invites, store
from react_frontend import passcode_routes


@pytest.fixture
def site(tmp_path: Path) -> Iterator[Site]:
    with running(tmp_path / "accounts", tmp_path, {}) as server:
        yield Site(server, tmp_path / "accounts")


def _between_gate_and_list(
    monkeypatch: pytest.MonkeyPatch, change: Callable[[Any], None], site: Site
) -> None:
    real = passcode_routes.PasscodeRoutes._list

    def changed_then_list(self: Any, url: Any, account: Any) -> Any:
        with site.db() as other:  # lands after the gate read the viewer, before the list reads
            change(other)
        return real(self, url, account)

    monkeypatch.setattr(passcode_routes.PasscodeRoutes, "_list", changed_then_list)


def test_an_admin_demoted_after_the_gate_gets_no_email_in_the_list(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    boss = rt.make_user(site, "admin")
    browser = rt.Browser(rt.session_for(site, boss))
    rt.make_user(site)
    sql = "UPDATE accounts SET profile_type='analyst' WHERE id=?"
    _between_gate_and_list(monkeypatch, lambda db: write(db, sql, boss.id), site)
    answer = rt.get(site, "/auth/accounts", browser)
    assert answer.status == 200
    assert all("email" not in a for a in answer.json["accounts"])


def test_an_admin_disabled_after_the_gate_gets_sign_in_first_from_the_list(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    boss = rt.make_user(site, "admin")
    browser = rt.Browser(rt.session_for(site, boss))
    _between_gate_and_list(monkeypatch, lambda db: store.disable_account(db, boss.id), site)
    answer = rt.get(site, "/auth/accounts", browser)
    assert (answer.status, answer.json) == (401, SIGN_IN_FIRST)


def test_a_full_minute_answers_busy_without_opening_the_store(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    hold_clock(monkeypatch)
    ann = rt.make_user(site)
    fill(site, 30)
    real = store.open_db

    opened: list[tuple[Any, ...]] = []

    def recording(*args: Any, **kwargs: Any) -> Any:
        opened.append(args)
        return real(*args, **kwargs)

    monkeypatch.setattr(store, "open_db", recording)
    typed = prepared()[0]
    for answer in (
        rt.sign_in(site, ann.email, typed),
        rt.use_invite(site, ann.email, rt.other_code(), typed),
    ):
        assert (answer.status, answer.json) == (429, BUSY)
    assert opened == []


def test_a_chunked_reset_is_refused_before_the_route_and_resets_nothing(site: Site) -> None:
    boss = rt.make_user(site, "admin")
    target, _ = rt.make_invited(site)
    # session_for mints a session row, so take the snapshot after it (else before != after always).
    headers = rt._headers(site, rt.Browser(rt.session_for(site, boss)), None)
    before = rt.snapshot(site)
    headers["Transfer-Encoding"] = "chunked"
    connection = HTTPConnection("127.0.0.1", site.server.server_address[1], timeout=30)
    try:
        connection.putrequest("POST", f"/auth/accounts/{target.id}/reset", skip_host=True)
        for name, value in headers.items():
            connection.putheader(name, value)
        connection.endheaders()
        reply = connection.getresponse()
        status, body = reply.status, reply.read()
    finally:
        connection.close()
    assert (status, b"a body needs Content-Length" in body) == (411, True)
    assert rt.snapshot(site) == before


def test_admin_create_and_reset_return_single_transaction_summary(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    boss = rt.make_user(site, "admin")
    browser = rt.Browser(rt.session_for(site, boss))
    target = rt.make_user(site)
    real_create = invites.create_account_summary_as_admin
    real_reset = invites.reset_summary_as_admin

    def create_then_disable(*args: Any, **kwargs: Any) -> tuple[dict[str, object], invites.Invite]:
        summary, invite = real_create(*args, **kwargs)
        with site.db() as other:
            store.disable_account(other, int(str(summary["id"])))
        return summary, invite

    def reset_then_disable(*args: Any, **kwargs: Any) -> tuple[dict[str, object], invites.Invite]:
        summary, invite = real_reset(*args, **kwargs)
        with site.db() as other:
            store.disable_account(other, target.id)
        return summary, invite

    monkeypatch.setattr(invites, "create_account_summary_as_admin", create_then_disable)
    monkeypatch.setattr(invites, "reset_summary_as_admin", reset_then_disable)

    created = rt.post(
        site,
        "/auth/accounts",
        {"name": "Dana New", "email": rt.fresh_email(), "profile_type": "analyst"},
        browser,
    )
    assert created.status == 201
    assert created.json["account"]["state"] == "invited"
    assert created.json["account"]["disabled"] is False
    assert created.json["account"]["invite_expires_at"] == created.json["invite"]["expires_at"]

    reset_reply = rt.post(site, f"/auth/accounts/{target.id}/reset", None, browser)
    assert reset_reply.status == 200
    assert reset_reply.json["account"]["state"] == "invited"
    assert reset_reply.json["account"]["disabled"] is False
    assert (
        reset_reply.json["account"]["invite_expires_at"]
        == reset_reply.json["invite"]["expires_at"]
    )


def test_admin_create_and_reset_roll_back_if_summary_read_fails(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    boss = rt.make_user(site, "admin")
    browser = rt.Browser(rt.session_for(site, boss))
    target = rt.make_user(site)
    before = rt.snapshot(site)

    def fail_summary(*_args: Any, **_kwargs: Any) -> dict[str, object] | None:
        raise sqlite3.OperationalError("injected summary failure")

    monkeypatch.setattr(store, "account_summary", fail_summary)
    created = rt.post(
        site,
        "/auth/accounts",
        {"name": "Dana New", "email": rt.fresh_email(), "profile_type": "analyst"},
        browser,
    )
    assert created.status == 500
    assert rt.snapshot(site) == before

    reset_reply = rt.post(site, f"/auth/accounts/{target.id}/reset", None, browser)
    assert reset_reply.status == 500
    assert rt.snapshot(site) == before


def test_list_reads_viewer_and_directory_in_one_snapshot(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    boss = rt.make_user(site, "admin")
    browser = rt.Browser(rt.session_for(site, boss))
    other_user = rt.make_user(site)
    real_directory = store.account_directory

    def demote_before_directory(
        db: sqlite3.Connection, *, states_at: datetime | None = None
    ) -> list[dict[str, object]]:
        with site.db() as other, store.write_transaction(other):
            other.execute("UPDATE accounts SET profile_type='analyst' WHERE id=?", (boss.id,))
            other.execute(
                "UPDATE accounts SET email=? WHERE id=?",
                ("post-demotion@example.org", other_user.id),
            )
        return real_directory(db, states_at=states_at)

    monkeypatch.setattr(store, "account_directory", demote_before_directory)
    answer = rt.get(site, "/auth/accounts", browser)
    assert answer.status == 200
    shown = {a["id"]: a for a in answer.json["accounts"]}
    assert shown[other_user.id]["email"] == other_user.email


def test_empty_body_rejects_transfer_encoding_without_content_length(tmp_path: Path) -> None:
    accounts = tmp_path / "accounts"
    db = store.open_db(accounts)
    try:
        admin = store.ensure_local_admin(db, "Local Admin", now=datetime.now(UTC))
    finally:
        db.close()
    routes = passcode_routes.PasscodeRoutes(accounts, None)

    def make_handler(header_map: dict[str, list[str]]) -> Any:
        headers = SimpleNamespace(get_all=header_map.get)
        server = SimpleNamespace(origin_scheme="http", advertised_port=8000)
        return SimpleNamespace(headers=headers, command="POST", server=server, connection=None)

    chunked = make_handler({"Host": ["localhost:8000"], "Transfer-Encoding": ["chunked"]})
    assert passcode_routes._empty_body(chunked) is False
    sign_out_reply = routes.post(chunked, urlsplit("/auth/sign-out"), None)
    assert sign_out_reply is not None and sign_out_reply.status == 400
    assert sign_out_reply.body == {"error": "invalid sign-out request"}
    reset_reply = routes.post(chunked, urlsplit("/auth/accounts/2/reset"), admin)
    assert reset_reply is not None and reset_reply.status == 400
    assert reset_reply.body == {"error": "invalid account request"}

    chunked_zero = make_handler(
        {"Host": ["localhost:8000"], "Transfer-Encoding": ["chunked"], "Content-Length": ["0"]}
    )
    assert passcode_routes._empty_body(chunked_zero) is False
    plain_empty = make_handler({"Host": ["localhost:8000"]})
    assert passcode_routes._empty_body(plain_empty) is True


def test_sign_out_rejects_non_empty_body_and_keeps_session(site: Site) -> None:
    user = rt.make_user(site)
    token = rt.session_for(site, user)
    for body in ({"unexpected": 1}, b"x"):
        answer = rt.post(site, "/auth/sign-out", body, rt.Browser(token))
        assert (answer.status, answer.json) == (400, {"error": "invalid sign-out request"})
        assert answer.cookies == []
    assert rt.get(site, "/auth/me", rt.Browser(token)).json["account"]["id"] == user.id


def test_actor_refusal_maps_actor_errors_and_reraises_unexpected() -> None:
    disabled = passcode_routes._actor_refusal(store.ActorDisabled("gone"))
    assert (disabled.status, disabled.body) == (401, {"error": "sign in first"})
    not_admin = passcode_routes._actor_refusal(store.NotAdmin("demoted"))
    assert (not_admin.status, not_admin.body) == (403, {"error": "only an Admin can do this"})
    for unexpected in (store.Conflict("x"), store.Missing("x"), store.StoreError("x")):
        with pytest.raises(type(unexpected)):
            passcode_routes._actor_refusal(unexpected)
