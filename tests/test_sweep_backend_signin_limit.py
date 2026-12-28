"""BACKEND-Q-018: the 30-a-minute limit also binds a sign-in that carries a forged device cookie.

Oracle: docs/rulings/2026-12-14-front-page-and-invite-passcodes.md (thirty attempts a minute from
unrecognised browsers; a known browser is still served).
"""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest
import test_passcode_routes as rt
from test_invites import prepared
from test_passcode_limits import BUSY, hold_clock
from test_passcode_routes import Site
from test_session_renewal import running


@pytest.fixture
def site(tmp_path: Path) -> Iterator[Site]:
    with running(tmp_path / "accounts", tmp_path, {}) as server:
        yield Site(server, tmp_path / "accounts")


def test_a_forged_device_cookie_does_not_escape_the_thirty_a_minute_limit(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    hold_clock(monkeypatch)
    known = rt.make_user(site)
    device = rt.device_for(site, known)
    forged = secrets.token_urlsafe(32)  # well formed (43 characters), registered to nobody
    assert len(forged) == 43 and forged != device
    browser = rt.Browser(None, forged)
    for _ in range(30):  # distinct emails: the per-email lock is not what answers
        assert rt.sign_in(site, rt.fresh_email(), rt.new_passcode(), browser).status == 401
    busy = rt.sign_in(site, rt.fresh_email(), rt.new_passcode(), browser)
    assert (busy.status, busy.json) == (429, BUSY) and busy.cookies == []
    served = rt.sign_in(site, known.email, prepared()[0], rt.Browser(None, device))
    assert served.status == 200  # a known browser is still served while the limit is full


def test_the_forged_cookie_places_are_free_again_after_sixty_one_seconds(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    move = hold_clock(monkeypatch)
    browser = rt.Browser(None, secrets.token_urlsafe(32))
    for _ in range(30):
        rt.sign_in(site, rt.fresh_email(), rt.new_passcode(), browser)
    assert rt.sign_in(site, rt.fresh_email(), rt.new_passcode(), browser).json == BUSY
    move(timedelta(seconds=61))
    assert rt.sign_in(site, rt.fresh_email(), rt.new_passcode(), browser).status == 401
