"""The front page routes: a linked folder, no-referrer, sign-out, asset names and exact bodies."""

import logging
import os
import urllib.parse
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any, cast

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
from react_frontend import Server, passcode_routes
from react_frontend.passcode_routes import PasscodeRoutes

NO_REFERRER = "no-referrer"
SESSION = "credit_os_session=" + "t" * 43
QUERY = b'{"error": "a query is not accepted here"}'
SIGN_OUT = b'{"error": "invalid sign-out request"}'
CLEARED = "credit_os_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"


def short_root() -> TemporaryDirectory[str]:
    return TemporaryDirectory(dir=None if os.name == "nt" else "/tmp")


@contextmanager
def live(web: Path, accounts: Path) -> Iterator[Server]:
    with (
        short_root() as root,
        serving(Path(root), web, sign_in=True, accounts_dir=accounts, passcode_routes=True) as s,
    ):
        yield s


def stub(cookie: str | None = None) -> Any:
    """A handler with just what the routes read: ``get_all`` of the headers and the server."""
    found = {"Host": ["localhost:8000"], "Cookie": [cookie] if cookie else []}
    return SimpleNamespace(
        headers=SimpleNamespace(get_all=lambda name: found.get(name)),
        command="GET",
        server=SimpleNamespace(origin_scheme="http", advertised_port=8000),
        connection=None,
    )


def url(path: str) -> urllib.parse.SplitResult:
    return urllib.parse.urlsplit(path)


@pytest.mark.skipif(os.name == "nt", reason="needs symbolic links")
def test_a_front_assets_folder_that_is_a_link_is_not_served(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    web = write_web(tmp_path / "web")
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "plain.js").write_bytes(b"x")
    (web / "front-assets").symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    caplog.set_level(logging.INFO)
    assert front_assets(web) == {}
    assert [r.getMessage() for r in caplog.records if "front-assets" in r.getMessage()] == [
        "front-assets is a link and is not served"
    ]


def test_every_reply_of_the_routes_says_no_referrer(tmp_path: Path) -> None:
    web = write_web(tmp_path / "web", front=False)  # no front page: GET /sign-in is 404
    with live(web, tmp_path / "a") as server:
        client = Client(server, None, host_name="localhost")
        rows = [
            (client.send("/sign-in", "GET"), 404, b'{"error": "not found"}'),
            (client.send("/sign-in?x=1", "GET"), 400, QUERY),
            (client.send("/auth/sign-out?x=1", "POST"), 400, SIGN_OUT),
            (client.send("/auth/sign-out", "POST"), 204, b""),
            (Client(server, None).send("/sign-in", "GET"), 302, b""),  # Host 127.0.0.1
        ]
        for (status, body, headers), wanted, text in rows:
            assert (status, body) == (wanted, text)
            assert headers.get("Referrer-Policy") == NO_REFERRER, wanted


def test_sign_out_ends_the_session_and_an_asset_comes_from_the_list(tmp_path: Path) -> None:
    web, accounts = front_folder(tmp_path / "web"), tmp_path / "accounts"
    with live(web, accounts) as server:
        client = Client(server, mint(accounts), host_name="localhost")
        status, body, headers = client.send("/front-assets/plain.js", "GET")
        assert (status, body) == (200, SERVED["plain.js"])
        assert headers["Cache-Control"] == "no-store"  # a name with no hash is never immutable
        (web / "front-assets" / "plain.js").unlink()  # gone after the start
        status, body, headers = client.send("/front-assets/plain.js", "GET")
        assert (status, body) == (404, b'{"error": "not found"}')
        assert headers["Referrer-Policy"] == NO_REFERRER
        status, body, headers = client.send("/auth/sign-out", "POST")
        assert (status, body, headers["Set-Cookie"]) == (204, b"", CLEARED)
        assert client.send("/connected/reports", "GET")[0] == 401  # the session is over


def test_the_switch_refuses_a_local_user_or_an_entra_provider() -> None:
    for local_user, factory in (("x", None), (None, object()), ("x", object())):
        with pytest.raises(ValueError, match="cannot be combined with local-user mode or Entra"):
            passcode_routes.check_switch(local_user, factory)
    passcode_routes.check_switch(None, None)


def test_the_move_to_the_workspace_has_an_empty_body(tmp_path: Path) -> None:
    reply = PasscodeRoutes(tmp_path, b"page").get(stub(), url("/sign-in"), cast(Any, object()))
    assert reply is not None
    assert (reply.status, reply.body) == (303, b"")


def test_only_a_listed_name_under_the_prefix_is_an_asset(tmp_path: Path) -> None:
    (tmp_path / "plain.js").write_bytes(b"x = 1;")
    routes = PasscodeRoutes(tmp_path, None, {"plain.js": tmp_path / "plain.js"})
    outside = "/" + "a" * (len(passcode_routes.PREFIX) - 1) + "plain.js"  # the name at its offset
    assert routes.get(stub(), url("/front-assets/nope.js")) is None
    assert routes.get(stub(), url(outside)) is None
    served = routes.get(stub(), url("/front-assets/plain.js"))
    assert served is not None
    assert served.body == b"x = 1;"


def test_sign_out_creates_no_store_and_answers_204_with_no_body(tmp_path: Path) -> None:
    with pytest.raises(store.StoreError):
        PasscodeRoutes(tmp_path / "none", None).post(stub(SESSION), url("/auth/sign-out"), None)
    assert not (tmp_path / "none").exists()
    store.open_db(tmp_path / "accounts").close()
    reply = PasscodeRoutes(tmp_path / "accounts", None).post(
        stub(SESSION), url("/auth/sign-out"), None
    )
    assert reply is not None
    assert (reply.status, reply.body, len(reply.cookies)) == (204, b"", 1)
