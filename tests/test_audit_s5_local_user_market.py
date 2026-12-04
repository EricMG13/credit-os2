"""Audit S5.3: the local-user start-up line (E-ST-04) and the market route's own 405 (E-CV-06).

Expectations are the SPEC targets' literal texts, not read from the code under test."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest
from signal_app import PAGE, short_folder, start_serving

import react_frontend
from react_frontend import make_server, serve


@pytest.fixture
def dirs() -> Iterator[tuple[Path, Path, Path]]:
    with short_folder() as name:
        r, w, a = (Path(name) / d for d in ("root", "web", "accounts"))
        r.mkdir(), w.mkdir(), (w / "index.html").write_text(PAGE, encoding="utf-8")
        yield r, w, a


def _serve_once(dirs: tuple[Path, Path, Path], name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    r, w, a = dirs
    monkeypatch.setattr(react_frontend.service, "_loop", lambda _s: None)
    serve(r, web=w, local_user=name, accounts_dir=a, environ={})


@pytest.mark.parametrize("name", ["Tester", "Solo"])
def test_one_word_local_user_prints_the_startup_line_and_still_starts(
    dirs: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    _serve_once(dirs, name, monkeypatch)  # returns: the server started and stopped
    lines = [line for line in capsys.readouterr().err.splitlines() if line]
    expected = f"Local user {name} has no analyst name: runs cannot be prepared. "
    assert lines == [expected + "Use a first and last name."]


def test_two_word_local_user_prints_nothing(
    dirs: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _serve_once(dirs, "Eric Green", monkeypatch)
    assert capsys.readouterr().err == ""


def _call(server: Any, method: str) -> tuple[int, bytes, dict[str, str]]:
    port = server.server_address[1]
    headers = {"Host": f"127.0.0.1:{port}", "Origin": f"http://127.0.0.1:{port}"}
    with closing(HTTPConnection("127.0.0.1", port, timeout=10)) as conn:
        conn.request(method, "/connected/admin/market", headers=headers)
        reply = conn.getresponse()
        return reply.status, reply.read(), {k.lower(): v for k, v in reply.getheaders()}


@pytest.mark.parametrize("method", ["PATCH", "PUT", "OPTIONS", "HEAD"])
def test_market_route_other_methods_are_405_json_with_allow(dirs: Any, method: str) -> None:
    r, w, a = dirs
    with make_server(r, web=w, local_user="Eric Green", accounts_dir=a, environ={}) as server:
        thread = start_serving(server, daemon=False)
        try:
            status, body, headers = _call(server, method)
        finally:
            server.shutdown()
            thread.join()
    assert status == 405
    assert headers["allow"] == "GET, POST"
    assert "json" in headers["content-type"]
    if method != "HEAD":
        assert json.loads(body) == {"error": "Method not allowed."}


def test_other_paths_keep_the_501_for_unlisted_methods(dirs: Any) -> None:
    r, w, a = dirs
    with make_server(r, web=w, local_user="Eric Green", accounts_dir=a, environ={}) as server:
        thread = start_serving(server, daemon=False)
        try:
            port = server.server_address[1]
            with closing(HTTPConnection("127.0.0.1", port, timeout=10)) as conn:
                conn.request(
                    "PATCH",
                    "/connected/sector-rv/status",
                    headers={"Host": f"127.0.0.1:{port}", "Origin": f"http://127.0.0.1:{port}"},
                )
                assert conn.getresponse().status == 501
        finally:
            server.shutdown()
            thread.join()
