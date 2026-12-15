"""Unit rows of the front page routes (mutation survivors)."""

import email.message
import urllib.parse
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from deploy_workflow.accounts import store
from react_frontend import passcode_routes
from react_frontend.passcode_routes import PasscodeRoutes

SESSION = "credit_os_session=" + "t" * 43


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
    (tmp_path / "plain.js").write_bytes(b"x = 1;")
    routes = PasscodeRoutes(tmp_path, None, {"plain.js": tmp_path / "plain.js"})
    outside = "/" + "a" * (len(passcode_routes.PREFIX) - 1) + "plain.js"  # the name at its offset
    assert routes.get(handler(), url("/front-assets/nope.js")) is None
    assert routes.get(handler(), url(outside)) is None
    served = routes.get(handler(), url("/front-assets/plain.js"))
    assert served is not None
    assert served.body == b"x = 1;"


def test_sign_out_creates_no_store_and_answers_204_with_no_body(tmp_path: Path) -> None:
    with pytest.raises(store.StoreError):
        PasscodeRoutes(tmp_path / "none", None).post(handler(SESSION), url("/auth/sign-out"), None)
    assert not (tmp_path / "none").exists()
    store.open_db(tmp_path / "accounts").close()
    reply = PasscodeRoutes(tmp_path / "accounts", None).post(
        handler(SESSION), url("/auth/sign-out"), None
    )
    assert reply is not None
    assert (reply.status, reply.body, len(reply.cookies)) == (204, b"", 1)
