"""Independent frozen answer key for PR 3A-2a: Screens v2 HTTP (?schema=2) & Authz."""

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
from react_frontend.coverage_engine.authz import SHARE_POLICY_MESSAGE


@contextmanager
def _serving(root: Path, web: Path, accounts_dir: Path) -> Iterator[Server]:
    with make_server(root, web=web, environ={}, sign_in=True, accounts_dir=accounts_dir) as server:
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
        self,
        method: str,
        path: str,
        body: Any = None,
        *,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        conn = HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            conn.putheader("Host", self.host)
            conn.putheader("Origin", f"http://{self.host}")
            for k, v in (headers or {}).items():
                conn.putheader(k, v)
            raw = b"" if body is None else json.dumps(body).encode("utf-8")
            if body is not None or method not in ("GET", "HEAD"):
                conn.putheader("Content-Type", "application/json")
                conn.putheader("Content-Length", str(len(raw)))
            if self.token is not None:
                conn.putheader("Cookie", f"credit_os_session={self.token}")
            conn.endheaders(raw if raw else None)
            rep = conn.getresponse()
            data = rep.read()
            return rep.status, (json.loads(data.decode("utf-8")) if data else {})
        finally:
            conn.close()


def _mint_accounts(accounts_dir: Path) -> tuple[str, str, str]:
    now = datetime.now(UTC)
    db = store.open_db(accounts_dir)
    try:
        tokens: list[str] = []
        for oid, name, role in (
            ("oid-a", "Analyst A", "analyst"),
            ("oid-b", "Analyst B", "analyst"),
            ("oid-adm", "Desk Admin", "admin"),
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


def _v2_screen(scope: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "schemaVersion": 2,
        "name": "WL Screen",
        "shared": False,
        "deskDefault": False,
        "lens": "screener",
        "subView": "issuers",
        "scope": scope,
        "recommendationReference": {"kind": "none"},
        "period": {"mode": "latest"},
        "columns": ["cp1.ratio.net_lev"],
        "sort": [{"field": "issuer.key", "dir": "asc"}],
        "filter": {
            "op": "and",
            "children": [{"field": "run.state", "op": "in", "values": ["Delivered"]}],
        },
        "instrumentMatchMode": "same_tranche",
        "notify": {"membership": False, "levels": [], "news": False},
    }
    return {**base, **overrides}


def test_http_screens_v2_negotiation_authz_desk_default_and_revocation(
    env: tuple[Path, Path, Path],
) -> None:
    root, web, accounts = env
    with _serving(root, web, accounts) as server:
        tok_a, tok_b, tok_adm = _mint_accounts(accounts)
        a, b, adm = _Client(server, tok_a), _Client(server, tok_b), _Client(server, tok_adm)

        # Empty v1 listing stays exact {"screens": []} (no omittedV2Only when 0)
        assert a.send("GET", "/connected/screens") == (200, {"screens": []})

        st_wl, priv_wl = a.send(
            "POST",
            "/connected/watchlists",
            {"name": "Private List", "kind": "issuers", "shared": False, "items": ["id:acme"]},
        )
        assert st_wl in (200, 201)
        priv_id = priv_wl["id"]

        st_swl, shared_wl = a.send(
            "POST",
            "/connected/watchlists",
            {"name": "Shared List", "kind": "issuers", "shared": True, "items": ["id:acme"]},
        )
        assert st_swl in (200, 201)
        shared_id = shared_wl["id"]

        # Sharing private scope or private recRef is refused 400 SHARE_POLICY_MESSAGE
        st_sh, err_sh = a.send(
            "POST",
            "/connected/screens?schema=2",
            _v2_screen(scope={"kind": "watchlist", "watchlistId": priv_id}, shared=True),
        )
        assert st_sh == 400 and SHARE_POLICY_MESSAGE in str(err_sh)
        st_sh2, err_sh2 = a.send(
            "POST",
            "/connected/screens?schema=2",
            _v2_screen(
                {"kind": "all"},
                recommendationReference={"kind": "watchlist", "watchlistId": priv_id},
                shared=True,
            ),
        )
        assert st_sh2 == 400 and SHARE_POLICY_MESSAGE in str(err_sh2)

        # Analyst B IDOR on Analyst A's private watchlist -> 404
        assert (
            b.send(
                "POST",
                "/connected/screens?schema=2",
                _v2_screen(scope={"kind": "watchlist", "watchlistId": priv_id}),
            )[0]
            == 404
        )

        # Analyst A creates personal v2-only screen via ?schema=2
        st_c, made = a.send(
            "POST",
            "/connected/screens?schema=2",
            _v2_screen(
                name="Private WL",
                scope={"kind": "watchlist", "watchlistId": priv_id},
                notify={"membership": True, "levels": [], "news": False},
            ),
        )
        assert st_c == 200 and made["schemaVersion"] == 2 and made["revision"] == 1
        sid = made["id"]

        # Default v1 GET omits v2-only screen with omittedV2Only: 1; v2 GET returns it
        assert a.send("GET", "/connected/screens") == (200, {"screens": [], "omittedV2Only": 1})
        st_v2q, list_v2q = a.send("GET", "/connected/screens?schema=2")
        assert st_v2q == 200 and [s["id"] for s in list_v2q["screens"]] == [sid]
        st_v2h, list_v2h = a.send("GET", "/connected/screens", headers={"X-Coverage-Schema": "2"})
        assert st_v2h == 200 and [s["id"] for s in list_v2h["screens"]] == [sid]
        st_one, one = a.send("GET", f"/connected/screens/{sid}?schema=2")
        assert st_one == 200 and one["id"] == sid and one["revision"] == 1

        # Legacy v1 GET & PUT on v2-only screen return exact 409 error envelope
        assert a.send("GET", f"/connected/screens/{sid}") == (
            409,
            {"error": "v2_screen_requires_schema_2"},
        )
        assert a.send(
            "PUT",
            f"/connected/screens/{sid}",
            {
                "name": "Clobber",
                "shared": False,
                "deskDefault": False,
                "view": "grid",
                "periodGroup": None,
                "columns": [],
                "sort": None,
                "filters": {
                    "rating": {"basis": "composite", "values": []},
                    "sector": [],
                    "sectorL1": [],
                    "sectorL2": [],
                    "tenor": [],
                    "ranges": {},
                    "trend": None,
                    "pathway": [],
                    "state": [],
                    "news7d": False,
                },
                "notify": {"membership": False, "levels": [], "news": False},
            },
        ) == (409, {"error": "v2_screen_requires_schema_2"})

        # v2 PUT CAS 409 on stale revision, 200 on matching revision
        shared_body = _v2_screen(
            name="Shared WL",
            scope={"kind": "watchlist", "watchlistId": shared_id},
            shared=True,
            notify={"membership": True, "levels": [], "news": False},
        )
        assert (
            a.send("PUT", f"/connected/screens/{sid}?schema=2", {**shared_body, "revision": 99})[0]
            == 409
        )
        st_ok, updated = a.send(
            "PUT", f"/connected/screens/{sid}?schema=2", {**shared_body, "revision": 1}
        )
        assert st_ok == 200 and updated["revision"] == 2 and updated["shared"] is True

        # Admin marks shared screen as deskDefault=True (no notify); non-owner redacts notify
        admin_put = {k: v for k, v in shared_body.items() if k != "notify"}
        st_adm, adm_up = adm.send(
            "PUT",
            f"/connected/screens/{sid}?schema=2",
            {**admin_put, "deskDefault": True, "revision": 2},
        )
        assert st_adm == 200 and adm_up["deskDefault"] is True and adm_up["revision"] == 3
        assert "notify" not in adm_up

        # The Admin's desk-default update makes the owner's revision 2 stale.
        st_stale, stale = a.send(
            "PUT",
            f"/connected/screens/{sid}?schema=2",
            {**shared_body, "name": "Renamed Shared WL", "deskDefault": True, "revision": 2},
        )
        assert st_stale == 409
        assert stale["error"] == "revision_conflict" and stale["currentRevision"] == 3

        # The owner retries from revision 3 and retains the Admin's desk default.
        st_own_edit, own_up = a.send(
            "PUT",
            f"/connected/screens/{sid}?schema=2",
            {**shared_body, "name": "Renamed Shared WL", "deskDefault": True, "revision": 3},
        )
        assert st_own_edit == 200 and own_up["name"] == "Renamed Shared WL"
        assert own_up["deskDefault"] is True and own_up["revision"] == 4

        # Analyst B sees shared v2 screen with notify redacted
        st_b, b_list = b.send("GET", "/connected/screens?schema=2")
        assert st_b == 200 and [s["id"] for s in b_list["screens"]] == [sid]
        assert "notify" not in b_list["screens"][0]

        # Once Analyst A makes shared_wl private again, Analyst B no longer sees the screen on GET!
        st_unshare, _ = a.send(
            "PUT",
            f"/connected/watchlists/{shared_id}",
            {
                "name": "Shared List",
                "kind": "issuers",
                "shared": False,
                "items": ["id:acme"],
                "revision": shared_wl["revision"],
            },
        )
        assert st_unshare == 200
        st_b2, b_list2 = b.send("GET", "/connected/screens?schema=2")
        assert st_b2 == 200 and b_list2["screens"] == []
        assert b.send("GET", f"/connected/screens/{sid}?schema=2")[0] == 404
