"""Audit S5.4: the market route answers a caller who may not use it the same for every method
(401 with no session, 403 for an Analyst or Reader), bodies equal to GET's. E-CV-06 neighbours."""

from __future__ import annotations

from pathlib import Path

import pytest
from signal_app import Live
from test_react_frontend_signal import call

from react_frontend.market import ADMIN_PATH

_METHODS = ("PATCH", "PUT", "HEAD", "OPTIONS")


def _answer(app: Live, method: str, cookie: str | None) -> tuple[int, bytes]:
    headers = {"Cookie": cookie} if cookie else {}
    status, body, _ = call(app.server, ADMIN_PATH, method, headers=headers)
    return status, body


@pytest.mark.parametrize(
    ("kind", "status", "error"),
    [
        (None, 401, "sign in first"),
        ("analyst", 403, "Only an Admin can manage the market file."),
        ("reader", 403, "Only an Admin can manage the market file."),
    ],
)
def test_market_route_refuses_every_method_like_get(
    tmp_path: Path, kind: str | None, status: int, error: str
) -> None:
    with Live(tmp_path, signed_in=True) as app:
        cookie = None
        if kind:
            cookie = f"credit_os_session={app.create_account_session(f'M {kind}', kind)[1]}"
        get_status, get_body = _answer(app, "GET", cookie)
        assert get_status == status
        assert get_body == f'{{"error": "{error}"}}'.encode()
        for method in _METHODS:
            got_status, got_body = _answer(app, method, cookie)
            assert got_status == status, method
            assert got_body == (b"" if method == "HEAD" else get_body), method
