"""B3b hardening (three Lows): the list rechecks its viewer, the service-wide limit comes before
the store, and a chunked request is never an empty body. Reuses the key's helpers; edits none."""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterator
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest
import test_passcode_routes as rt
from test_invites import prepared, write
from test_passcode_limits import hold_clock
from test_passcode_routes import Site
from test_passcode_secrets import BUSY, SIGN_IN_FIRST, fill
from test_session_renewal import running

from deploy_workflow.accounts import store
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

    def refused_here(*args: Any, **kwargs: Any) -> Any:
        if str(sys._getframe(1).f_globals.get("__name__", "")).endswith("passcode_routes"):
            raise AssertionError("the route opened the store before the service-wide limit")
        return real(*args, **kwargs)

    monkeypatch.setattr(store, "open_db", refused_here)
    typed = prepared()[0]
    for answer in (
        rt.sign_in(site, ann.email, typed),
        rt.use_invite(site, ann.email, rt.other_code(), typed),
    ):
        assert (answer.status, answer.json) == (429, BUSY)


def test_a_chunked_reset_is_refused_before_the_route_and_resets_nothing(site: Site) -> None:
    boss = rt.make_user(site, "admin")
    target, _ = rt.make_invited(site)
    before = rt.snapshot(site)
    headers = rt._headers(site, rt.Browser(rt.session_for(site, boss)), None)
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
