"""Unit rows of the front page routes and of the gate's own replies (mutation survivors)."""

import email.message
import urllib.parse
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any, cast

import pytest
from test_front_page_gate import Client, serving, write_web

from deploy_workflow.accounts import store
from react_frontend import passcode_routes
from react_frontend.passcode_routes import PasscodeRoutes

TOKEN = "t" * 43


def handler(cookie: str | None = None) -> Any:
    headers = email.message.Message()
    headers["Host"] = "localhost:8000"
    if cookie is not None:
        headers["Cookie"] = cookie
    server = SimpleNamespace(origin_scheme="http", advertised_port=8000)
    return SimpleNamespace(headers=headers, command="GET", server=server, connection=None)


def url(path: str) -> urllib.parse.SplitResult:
    return urllib.parse.urlsplit(path)


def test_the_move_to_the_workspace_has_an_empty_body(tmp_path: Path) -> None:
    reply = PasscodeRoutes(tmp_path, b"page").get(handler(), url("/sign-in"), cast(Any, object()))
    assert reply is not None
    assert (reply.status, reply.body) == (303, b"")


def test_only_a_listed_name_under_the_prefix_is_an_asset(tmp_path: Path) -> None:
    (tmp_path / "plain.js").write_bytes(b"export const plain = 1;")
    routes = PasscodeRoutes(tmp_path, None, {"plain.js": tmp_path / "plain.js"})
    outside = "/" + "a" * (len(passcode_routes.PREFIX) - 1) + "plain.js"  # the name at its offset
    assert routes.get(handler(), url("/front-assets/nope.js")) is None
    assert routes.get(handler(), url(outside)) is None
    served = routes.get(handler(), url("/front-assets/plain.js"))
    assert served is not None
    assert served.body == b"export const plain = 1;"


def test_sign_out_against_a_missing_store_creates_none(tmp_path: Path) -> None:
    routes = PasscodeRoutes(tmp_path / "none", None)
    with pytest.raises(store.StoreError):
        routes.post(handler(f"credit_os_session={TOKEN}"), url("/auth/sign-out"), None)
    assert not (tmp_path / "none").exists()


def test_a_sign_out_reply_is_a_204_with_no_body(tmp_path: Path) -> None:
    store.open_db(tmp_path / "accounts").close()
    routes = PasscodeRoutes(tmp_path / "accounts", None)
    reply = routes.post(handler(f"credit_os_session={TOKEN}"), url("/auth/sign-out"), None)
    assert reply is not None
    assert (reply.status, reply.body, len(reply.cookies)) == (204, b"", 1)


def test_with_the_switch_off_the_gate_replies_carry_no_referrer_policy(tmp_path: Path) -> None:
    web = write_web(tmp_path / "web")
    with (
        TemporaryDirectory(dir="/tmp") as root,
        serving(Path(root), web, sign_in=True, accounts_dir=tmp_path / "a") as server,
    ):
        client = Client(server, None, host_name="localhost")
        page = client.send("/workspace", "GET")
        data = client.send("/connected/reports", "GET")
    assert page[0] == 303
    assert page[2]["Location"] == "/sign-in"
    assert page[2]["Cache-Control"] == "no-store"
    assert data[0] == 401
    for headers in (page[2], data[2]):
        assert "referrer-policy" not in {name.lower() for name in headers}
