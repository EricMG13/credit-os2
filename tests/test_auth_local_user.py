"""Loopback-only --local-user mode tests (H-10 / D-01)."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest
from signal_app import PAGE, short_folder, start_serving

import react_frontend
from deploy_workflow.accounts import store as acct_store
from react_frontend import __main__ as cli
from react_frontend import make_server, serve


@pytest.fixture
def dirs() -> Iterator[tuple[Path, Path, Path]]:
    with short_folder() as name:
        r, w, a = (Path(name) / d for d in ("root", "web", "accounts"))
        r.mkdir(), w.mkdir(), (w / "index.html").write_text(PAGE, encoding="utf-8")
        yield r, w, a


@contextmanager
def _served(r: Path, w: Path, **kw: Any) -> Iterator[Any]:
    with make_server(r, web=w, environ=kw.pop("environ", {}), **kw) as s:
        t = start_serving(s, daemon=False)
        try:
            yield s
        finally:
            s.shutdown(), t.join()


def _req(srv: Any, path: str, method: str = "GET", body: Any = None) -> tuple[int, Any]:
    p = srv.server_address[1]
    hdrs = {"Host": f"127.0.0.1:{p}"}
    if method != "GET":
        hdrs["Origin"] = f"http://127.0.0.1:{p}"
    raw = None if body is None else json.dumps(body).encode()
    if raw is not None:
        hdrs["Content-Type"] = "application/json"
    with closing(HTTPConnection("127.0.0.1", p, timeout=10)) as conn:
        conn.request(method, path, body=raw, headers=hdrs)
        data = (res := conn.getresponse()).read()
        return res.status, json.loads(data) if "json" in (
            res.getheader("Content-Type") or ""
        ) else data


def test_local_user_happy_path_and_ai_gated_off(dirs: Any) -> None:
    r, w, a = dirs
    with _served(r, w, local_user="Eric Green", accounts_dir=a) as s:
        assert _req(s, "/")[0] == 200 and _req(s, "/signal")[0] == 200
        me = {"id": 1, "display_name": "Eric Green", "profile_type": "admin", "local": True}
        assert _req(s, "/auth/me") == (200, {"account": me})
        assert _req(s, "/signal/api/me") == (200, {"name": "Eric Green", "role": "owner"})
        st, snap = _req(s, "/signal/api/snapshot")
        assert st == 200 and snap["scenes"][0]["snapshot"]["viewer"]["name"] == "Eric Green"
        assert _req(s, "/signal/api/status")[1]["ai_state"] == "off"
        src = {"name": "News", "kind": "news", "url": "https://a.example/rss"}
        assert _req(s, "/signal/api/sources", "POST", src) == (200, {"id": "1"})
        assert _req(s, "/signal/api/admin/sources/1/approve", "POST")[0] == 200
        acc = {"can_prepare": True, "analyst_name": "Eric G"}
        assert _req(s, "/connected/context")[1]["run_access"] == acc
        body = {"email": "a@example.org", "passcode": "x"}
        assert _req(s, "/auth/sign-in", "POST", body)[0] == 404


def test_local_user_refusals_and_preview_404(dirs: Any) -> None:
    r, w, a = dirs
    for msg, kw in (
        ("inside", {"accounts_dir": r / "a"}),
        ("sign-in", {"accounts_dir": a, "sign_in": True}),
        ("no longer used", {"accounts_dir": a, "environ": {"CREDIT_OS_ENTRA_TENANT": "t"}}),
        ("live", {"accounts_dir": a, "read_only": True}),
        ("live", {"accounts_dir": a, "synthetic": True, "launcher": ("x",)}),
    ):
        with pytest.raises(ValueError, match=msg):
            make_server(r, web=w, local_user="E G", environ=kw.pop("environ", {}), **kw).__enter__()
    for kw in ({"read_only": True}, {"synthetic": True, "launcher": ("x",)}):
        with _served(r, w, **kw) as s:
            assert _req(s, "/signal/api/me")[0] == 404


def test_local_user_disabled_serve_and_cli(dirs: Any, monkeypatch: Any, capsys: Any) -> None:
    r, w, a = dirs
    with _served(r, w, local_user="Eric Green", accounts_dir=a) as s:
        with closing(acct_store.open_db(a)) as db:
            acct_store.disable_account(db, 1)
        assert _req(s, "/signal/api/me")[0] == 401
    with closing(acct_store.open_db(a)) as db:
        acct_store.enable_account(db, 1)
    with _served(r, w, local_user="Eric Green", accounts_dir=a) as s:
        s.origin_scheme = "https"
        assert _req(s, "/auth/me")[0] == 403
    with pytest.raises(ValueError, match="no longer used"):
        serve(r, web=w, local_user="E G", accounts_dir=a, environ={"CREDIT_OS_ENTRA_TENANT": "t"})
    monkeypatch.setattr(react_frontend.service, "_loop", lambda _s: None)
    serve(r, web=w, local_user="Eric Green", accounts_dir=a, environ={})
    assert "sign-in is off" not in capsys.readouterr().err
    monkeypatch.setenv("CREDIT_OS_ENTRA_TENANT", "t")
    argv = ["react_frontend", "--root", str(r), "--local-user", "E G", "--accounts-dir", str(a)]
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit) as err:
        cli.main()
    assert err.value.code == 2
    missing = a.parent / "never_created"
    for name in ("", "   ", "before accounts", "A" * 61):
        with pytest.raises(ValueError):
            make_server(r, web=w, local_user=name, accounts_dir=missing, environ={}).__enter__()
        assert not missing.exists()
