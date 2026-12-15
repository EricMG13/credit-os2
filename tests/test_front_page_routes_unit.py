"""The front page routes: a linked folder, no-referrer, sign-out and exact bodies (fix round 1)."""

import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from test_front_page_gate import (
    SERVED,
    Client,
    front_assets,
    front_folder,
    mint,
    serving,
    write_web,
)

from react_frontend import passcode_routes

REFERRER = "no-referrer"
CLEARED = "credit_os_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"


def short_root() -> TemporaryDirectory[str]:
    return TemporaryDirectory(dir=None if os.name == "nt" else "/tmp")


@pytest.mark.skipif(os.name == "nt", reason="needs symbolic links")
def test_a_front_assets_folder_that_is_a_link_is_not_served(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    web = write_web(tmp_path / "web")
    real = tmp_path / "elsewhere"
    real.mkdir()
    (real / "plain.js").write_bytes(b"export const plain = 1;")
    (web / "front-assets").symlink_to(real, target_is_directory=True)
    caplog.set_level(logging.INFO)
    assert front_assets(web) == {}
    messages = [r.getMessage() for r in caplog.records if "front-assets" in r.getMessage()]
    assert messages == ["front-assets is a link and is not served"]


def test_every_reply_of_the_routes_says_no_referrer(tmp_path: Path) -> None:
    web = write_web(tmp_path / "web", front=False)  # no front page: GET /sign-in is 404
    with (
        short_root() as root,
        serving(
            Path(root), web, sign_in=True, accounts_dir=tmp_path / "a", passcode_routes=True
        ) as server,
    ):
        client = Client(server, None, host_name="localhost")
        loopback = Client(server, None)  # Host: 127.0.0.1, moved to localhost first
        rows = [
            (client.send("/sign-in", "GET"), 404, b'{"error": "not found"}'),
            (client.send("/sign-in?x=1", "GET"), 400, b'{"error": "a query is not accepted here"}'),
            (
                client.send("/auth/sign-out?x=1", "POST"),
                400,
                b'{"error": "invalid sign-out request"}',
            ),
            (client.send("/auth/sign-out", "POST"), 204, b""),
            (loopback.send("/sign-in", "GET"), 302, b""),
            (client.send("/auth/accounts", "GET"), 401, b'{"error": "sign in first"}'),
            (client.send("/library", "GET"), 303, b""),
        ]
        for (status, body, headers), wanted, text in rows:
            assert status == wanted
            assert body == text
            assert headers.get("Referrer-Policy") == REFERRER, wanted


def test_sign_out_ends_the_session_and_clears_the_cookie(tmp_path: Path) -> None:
    web = front_folder(tmp_path / "web")
    accounts = tmp_path / "accounts"
    with (
        short_root() as root,
        serving(
            Path(root), web, sign_in=True, accounts_dir=accounts, passcode_routes=True
        ) as server,
    ):
        token = mint(accounts)
        client = Client(server, token, host_name="localhost")
        status, body, headers = client.send("/auth/sign-out", "POST")
        assert (status, body) == (204, b"")
        assert headers["Set-Cookie"] == CLEARED
        assert headers["Cache-Control"] == "no-store"
        assert headers["Referrer-Policy"] == REFERRER
        assert client.send("/auth/me", "GET")[1] == b'{"account": null}'
        assert client.send("/connected/reports", "GET")[0] == 401  # the session is over


def test_an_asset_is_read_from_the_start_time_list_only(tmp_path: Path) -> None:
    web = front_folder(tmp_path / "web")
    accounts = tmp_path / "accounts"
    with (
        short_root() as root,
        serving(
            Path(root), web, sign_in=True, accounts_dir=accounts, passcode_routes=True
        ) as server,
    ):
        client = Client(server, mint(accounts), host_name="localhost")
        status, body, headers = client.send("/front-assets/plain.js", "GET")
        assert (status, body) == (200, SERVED["plain.js"])
        assert headers["Cache-Control"] == "no-store"  # a name with no hash is never immutable
        assert headers["Referrer-Policy"] == REFERRER
        status, body, _ = client.send("/aaaaaaaaaaaaplain.js", "GET")
        assert body != SERVED["plain.js"]
        (web / "front-assets" / "plain.js").unlink()  # gone after the start
        status, body, headers = client.send("/front-assets/plain.js", "GET")
        assert (status, body) == (404, b'{"error": "not found"}')
        assert headers["Referrer-Policy"] == REFERRER


def test_the_switch_refuses_a_local_user_or_an_entra_provider() -> None:
    for local_user, factory in (("x", None), (None, object()), ("x", object())):
        with pytest.raises(ValueError, match="cannot be combined with local-user mode or Entra"):
            passcode_routes.check_switch(local_user, factory)
    passcode_routes.check_switch(None, None)
