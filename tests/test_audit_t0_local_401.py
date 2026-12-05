"""E-SH-11: the 401 a disabled local account gets says it is local mode; other modes' 401s do not.

The web card needs this to choose Reload over a sign-in link that has no route in local mode.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest
from signal_app import PAGE, short_folder, start_serving

from deploy_workflow.accounts import store as acct_store
from react_frontend import make_server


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


def _get(srv: Any, path: str) -> tuple[int, Any]:
    p = srv.server_address[1]
    with closing(HTTPConnection("127.0.0.1", p, timeout=10)) as conn:
        conn.request("GET", path, headers={"Host": f"127.0.0.1:{p}"})
        res = conn.getresponse()
        return res.status, json.loads(res.read())


def test_disabled_local_account_401_names_local_mode(dirs: Any) -> None:
    r, w, a = dirs
    with _served(r, w, local_user="Eric Green", accounts_dir=a) as s:
        with closing(acct_store.open_db(a)) as db:
            acct_store.disable_account(db, 1)
        for path in ("/connected/activity", "/auth/me"):
            assert _get(s, path) == (401, {"error": "sign in first", "mode": "local"}), path


def test_other_modes_401_has_no_mode(dirs: Any) -> None:
    r, w, a = dirs
    with _served(r, w, sign_in=True, accounts_dir=a) as s:
        status, body = _get(s, "/connected/activity")
        assert status == 401 and "mode" not in body and body["error"] == "sign in first"
