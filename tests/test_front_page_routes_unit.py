"""The front page's routes: a linked folder is not served, every reply says no-referrer, sign-out
ends the session, and the replies' bodies and start-time checks are exact (fix round 1, items 1 and
2, and the mutation survivors). Localhost only."""

import hashlib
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

from deploy_workflow.accounts import store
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
        db = store.open_db(accounts)
        try:
            gone = db.execute(
                "SELECT COUNT(*) FROM sessions WHERE token_hash=?",
                (hashlib.sha256(token.encode()).hexdigest(),),
            ).fetchone()[0]
        finally:
            db.close()
        assert gone == 0
        assert client.send("/connected/reports", "GET")[0] == 401  # the session is over


def test_the_page_moves_a_session_to_the_workspace_with_no_body(tmp_path: Path) -> None:
    web = front_folder(tmp_path / "web")
    accounts = tmp_path / "accounts"
    with (
        short_root() as root,
        serving(
            Path(root), web, sign_in=True, accounts_dir=accounts, passcode_routes=True
        ) as server,
    ):
        status, body, headers = Client(server, mint(accounts), host_name="localhost").send(
            "/sign-in", "GET"
        )
        assert (status, body, headers["Location"]) == (303, b"", "/workspace")
        assert headers["Cache-Control"] == "no-store"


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
        # a path that only ends like a listed name is not that name
        status, body, _ = client.send("/aaaaaaaaaaaaaaplain.js", "GET")
        assert body != SERVED["plain.js"]
        (web / "front-assets" / "plain.js").unlink()  # gone after the start
        status, body, headers = client.send("/front-assets/plain.js", "GET")
        assert (status, body) == (404, b'{"error": "not found"}')
        assert headers["Referrer-Policy"] == REFERRER


def test_the_start_checks_say_what_they_refuse(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    for local_user, factory in (("x", None), (None, object()), ("x", object())):
        with pytest.raises(ValueError, match="cannot be combined with local-user mode or Entra"):
            passcode_routes.check_switch(local_user, factory)
    passcode_routes.check_switch(None, None)
    web = write_web(tmp_path / "web", assets={"a-Ab12Cd34.js": b"x"})
    (web / "front-assets" / ".x.js").write_bytes(b"x")
    (web / "front-assets" / "d.js").mkdir()
    caplog.set_level(logging.INFO)
    passcode_routes.front_assets(web)
    messages = sorted(r.getMessage() for r in caplog.records)
    assert messages == [
        "front asset .x.js not served: its name is not allowed",
        "front asset d.js not served: it is not a regular file",
    ]
    many = write_web(tmp_path / "many", assets={f"c-{i:08d}.js": b"x" for i in range(17)})
    with pytest.raises(ValueError, match="more than 16 files"):
        passcode_routes.front_assets(many)
    assert passcode_routes.read_front_page(web) == (web / "front.html").read_bytes()
    assert passcode_routes.read_front_page(tmp_path / "nowhere") is None
