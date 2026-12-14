"""The front page's routes: a linked folder is not served, and every reply says no-referrer
(fix round 1, items 1 and 2). Localhost only."""

import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from test_front_page_gate import Client, front_assets, serving, write_web

REFERRER = "no-referrer"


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
    assert len(messages) == 1


def test_every_reply_of_the_routes_says_no_referrer(tmp_path: Path) -> None:
    web = write_web(tmp_path / "web", front=False)  # no front page: GET /sign-in is 404
    with (
        TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as root,
        serving(
            Path(root), web, sign_in=True, accounts_dir=tmp_path / "a", passcode_routes=True
        ) as server,
    ):
        client = Client(server, None, host_name="localhost")
        loopback = Client(server, None)  # Host: 127.0.0.1, moved to localhost first
        rows = [
            (client.send("/sign-in", "GET"), 404),
            (client.send("/sign-in?x=1", "GET"), 400),
            (client.send("/auth/sign-out?x=1", "POST"), 400),
            (client.send("/auth/sign-out", "POST"), 204),
            (loopback.send("/sign-in", "GET"), 302),
        ]
        for (status, _, headers), wanted in rows:
            assert status == wanted
            assert headers.get("Referrer-Policy") == REFERRER, wanted
