"""Independent frozen answer key for PR 2E-2a: Watchlists HTTP API & IDOR Enforcement."""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest

from deploy_workflow.accounts import sessions, store
from react_frontend import Server, make_server


@contextmanager
def _serving(
    root: Path,
    web: Path,
    *,
    sign_in: bool = False,
    accounts_dir: Path | None = None,
    read_only: bool = False,
) -> Iterator[Server]:
    with make_server(
        root,
        web=web,
        environ={},
        sign_in=sign_in,
        accounts_dir=accounts_dir,
        read_only=read_only,
    ) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def env(tmp_path: Path) -> Iterator[tuple[Path, Path, Path]]:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text(
        '<html><head><meta http-equiv="Content-Security-Policy" content="connect-src \'none\'">'
        "</head><body></body></html>",
        encoding="utf-8",
    )
    with TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as root_name:
        yield Path(root_name), web, tmp_path / "accounts"


class _Client:
    def __init__(self, server: Server, token: str | None = None) -> None:
        self.port = server.server_address[1]
        self.host = f"127.0.0.1:{self.port}"
        self.token = token

    def send(
        self, method: str, path: str, body: Any = None, *, origin: str | None = None
    ) -> tuple[int, dict[str, Any], dict[str, str]]:
        raw = b"" if body is None else json.dumps(body).encode("utf-8")
        conn = HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            conn.putheader("Host", self.host)
            conn.putheader("Origin", origin or f"http://{self.host}")
            if body is not None or method not in ("GET", "HEAD"):
                conn.putheader("Content-Type", "application/json")
                conn.putheader("Content-Length", str(len(raw)))
            if self.token is not None:
                conn.putheader("Cookie", f"credit_os_session={self.token}")
            conn.endheaders(raw if raw else None)
            reply = conn.getresponse()
            data = reply.read()
            parsed = json.loads(data.decode("utf-8")) if data else {}
            return reply.status, parsed, {k.lower(): v for k, v in reply.getheaders()}
        finally:
            conn.close()


def _mint_accounts(accounts_dir: Path) -> tuple[str, str, str]:
    now = datetime.now(UTC)
    db = store.open_db(accounts_dir)
    try:
        tokens: list[str] = []
        for oid, name, role in (
            ("o-a", "Analyst A", "analyst"),
            ("o-b", "Analyst B", "analyst"),
            ("o-admin", "Desk Admin", "admin"),
        ):
            acct = store.register_reader(
                db,
                tenant_id="t-1",
                object_id=oid,
                name=name,
                email=f"{oid}@example.org",
                given_name=name.split()[0],
                family_name=name.split()[1],
                now=now,
            )
            store.set_profile_type(db, acct.id, role)
            tokens.append(sessions.mint_session(db, acct.id, now=now))
        return tokens[0], tokens[1], tokens[2]
    finally:
        db.close()


def _wl(name: str, items: list[str], *, shared: bool = False, **extra: Any) -> dict[str, Any]:
    return {"name": name, "kind": "issuers", "items": items, "shared": shared, **extra}


def test_watchlists_crud_idor_cas_and_roles(env: tuple[Path, Path, Path]) -> None:
    root, web, accounts = env
    with _serving(root, web, sign_in=True, accounts_dir=accounts) as server:
        tok_a, tok_b, tok_admin = _mint_accounts(accounts)
        a_cli, b_cli, adm_cli = (
            _Client(server, tok_a),
            _Client(server, tok_b),
            _Client(server, tok_admin),
        )

        st, created, _ = a_cli.send(
            "POST", "/connected/watchlists", _wl("Alpha Private", ["iss-1"])
        )
        assert st == 201 and created["revision"] == 1 and created["shared"] is False
        wl_id = created["id"]

        for peer in (b_cli, adm_cli):
            st_list, listed, _ = peer.send("GET", "/connected/watchlists")
            assert st_list == 200 and listed["watchlists"] == []
            assert peer.send("GET", f"/connected/watchlists/{wl_id}")[0] == 404
            assert (
                peer.send(
                    "PUT", f"/connected/watchlists/{wl_id}", _wl("Hijack", ["iss-1"], revision=1)
                )[0]
                == 404
            )
            assert peer.send("DELETE", f"/connected/watchlists/{wl_id}")[0] == 404

        assert (
            a_cli.send(
                "POST",
                "/connected/watchlists",
                _wl("Bad", ["iss-1"], shared=True, deskDefault=True),
            )[0]
            == 403
        )

        st_upd, updated, _ = a_cli.send(
            "PUT",
            f"/connected/watchlists/{wl_id}",
            _wl("Alpha Shared", ["iss-1", "iss-2"], shared=True, revision=1),
        )
        assert st_upd == 200 and updated["revision"] == 2 and updated["shared"] is True
        assert (
            a_cli.send(
                "PUT",
                f"/connected/watchlists/{wl_id}",
                _wl("Stale", ["iss-1"], shared=True, revision=1),
            )[0]
            == 409
        )

        st_b, seen_b, _ = b_cli.send("GET", f"/connected/watchlists/{wl_id}")
        assert st_b == 200 and seen_b["name"] == "Alpha Shared"
        assert b_cli.send("DELETE", f"/connected/watchlists/{wl_id}")[0] == 403
        assert adm_cli.send("DELETE", f"/connected/watchlists/{wl_id}")[0] == 403

        st_adm, adm_upd, _ = adm_cli.send(
            "PUT",
            f"/connected/watchlists/{wl_id}",
            _wl("Alpha Shared", ["iss-1", "iss-2"], shared=True, deskDefault=True, revision=2),
        )
        assert st_adm == 200 and adm_upd["deskDefault"] is True and adm_upd["revision"] == 3
        assert a_cli.send("DELETE", f"/connected/watchlists/{wl_id}")[0] == 200


def test_watchlists_auth_origin_405_limits_and_preview(env: tuple[Path, Path, Path]) -> None:
    root, web, accounts = env
    with _serving(root, web, sign_in=True, accounts_dir=accounts) as server:
        tok_a, _, _ = _mint_accounts(accounts)
        anon, a_cli = _Client(server), _Client(server, tok_a)
        for method in ("GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"):
            assert anon.send(method, "/connected/watchlists")[0] == 401

        assert (
            a_cli.send(
                "POST",
                "/connected/watchlists",
                _wl("Bad Origin", ["iss-1"]),
                origin="http://evil.example",
            )[0]
            == 403
        )
        _, created, _ = a_cli.send("POST", "/connected/watchlists", _wl("Check 405", ["iss-1"]))
        wl_id = created["id"]
        for method in ("PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"):
            st405, _, hdrs = a_cli.send(method, "/connected/watchlists")
            assert (
                st405 == 405 and "GET" in hdrs.get("allow", "") and "POST" in hdrs.get("allow", "")
            )
        for method in ("POST", "PATCH", "HEAD", "OPTIONS"):
            st405, _, hdrs = a_cli.send(method, f"/connected/watchlists/{wl_id}")
            assert st405 == 405 and "PUT" in hdrs.get("allow", "")
        assert a_cli.send("POST", "/connected/watchlists", _wl("Big", ["x" * 100] * 700))[0] == 413

    with _serving(root, web, read_only=True) as preview_server:
        cli = _Client(preview_server)
        assert cli.send("GET", "/connected/watchlists")[0] == 404
        assert cli.send("POST", "/connected/watchlists", _wl("Preview", []))[0] == 404
