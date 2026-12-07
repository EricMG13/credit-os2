"""Independent frozen answer key for PR 2E-1b-2: Coverage v2 HTTP routes & Purge 410 Gone."""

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
from react_frontend.coverage_engine import http_routes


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

    def raw(
        self, method: str, path: str, body: bytes | None = None, *, origin: str | None = None
    ) -> tuple[int, bytes, dict[str, str]]:
        conn = HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            conn.putheader("Host", self.host)
            conn.putheader("Origin", origin or f"http://{self.host}")
            if body is not None or method not in ("GET", "HEAD"):
                raw_bytes = body or b""
                conn.putheader("Content-Type", "application/json")
                conn.putheader("Content-Length", str(len(raw_bytes)))
            else:
                raw_bytes = b""
            if self.token is not None:
                conn.putheader("Cookie", f"credit_os_session={self.token}")
            conn.endheaders(raw_bytes if raw_bytes else None)
            reply = conn.getresponse()
            return reply.status, reply.read(), {k.lower(): v for k, v in reply.getheaders()}
        finally:
            conn.close()

    def send(
        self, method: str, path: str, body: Any = None, *, origin: str | None = None
    ) -> tuple[int, dict[str, Any], dict[str, str]]:
        raw_in = None if body is None else json.dumps(body).encode("utf-8")
        st, data, hdrs = self.raw(method, path, raw_in, origin=origin)
        parsed = json.loads(data.decode("utf-8")) if data else {}
        return st, parsed, hdrs


def _mint_accounts(accounts_dir: Path) -> tuple[str, str]:
    now = datetime.now(UTC)
    db = store.open_db(accounts_dir)
    try:
        tokens: list[str] = []
        for oid, name, role in (("o-an", "Analyst A", "analyst"), ("o-ad", "Desk Admin", "admin")):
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
        return tokens[0], tokens[1]
    finally:
        db.close()


def test_http_purge_eviction_410_origin_methods_and_budgets(env: tuple[Path, Path, Path]) -> None:
    root, web, accounts = env
    with _serving(root, web, sign_in=True, accounts_dir=accounts) as server:
        tok_an, tok_adm = _mint_accounts(accounts)
        anon, analyst, admin = _Client(server), _Client(server, tok_an), _Client(server, tok_adm)

        assert anon.send("GET", "/connected/coverage/meta")[0] == 401
        assert anon.send("POST", "/connected/coverage/query", {})[0] == 401

        st_m, meta, _ = analyst.send("GET", "/connected/coverage/meta")
        assert st_m == 200 and meta["schemaVersion"] == 2
        rev_1 = meta["snapshotRevision"]
        assert isinstance(rev_1, str) and rev_1

        st_q, q_body, _ = analyst.send(
            "POST", "/connected/coverage/query", {"snapshotRevision": rev_1}
        )
        assert st_q == 200 and q_body["snapshotRevision"] == rev_1

        # Cross-origin read POST rejected before service execution
        st_bad_o, _, _ = analyst.send(
            "POST", "/connected/coverage/query", {}, origin="https://evil.example"
        )
        assert st_bad_o == 403

        # 405 Method Not Allowed with Allow header after auth
        st_405a, err_405a, hdr_405a = analyst.send("DELETE", "/connected/coverage/meta")
        assert st_405a == 405 and "GET" in hdr_405a.get("allow", "") and err_405a.get("error")
        st_405b, _, hdr_405b = analyst.send("GET", "/connected/coverage/query")
        assert st_405b == 405 and "POST" in hdr_405b.get("allow", "")

        # End-to-end HTTP Purge -> 410 Gone on stale snapshotRevision (Spec §7 #5)
        st_purge, _, _ = admin.send("POST", "/connected/admin/market", {"action": "purge_history"})
        assert st_purge == 200

        st_q_exp, q_exp, _ = analyst.send(
            "POST", "/connected/coverage/query", {"snapshotRevision": rev_1}
        )
        assert st_q_exp == 410 and q_exp["error"] == "snapshot_expired"
        assert "currentRevision" in q_exp

        st_t_exp, t_exp, _ = analyst.send(
            "GET", f"/connected/coverage/trace/trace-1?snapshotRevision={rev_1}&offset=0&limit=50"
        )
        assert st_t_exp == 410 and t_exp["error"] == "snapshot_expired"

        # Fresh read succeeds on active generation with new revision
        st_m2, meta2, _ = analyst.send("GET", "/connected/coverage/meta")
        assert st_m2 == 200 and meta2["snapshotRevision"] != rev_1

        # Request body > 64 KiB -> 413 JSON
        st_big, big_err, _ = analyst.raw("POST", "/connected/coverage/query", b" " * 66_000)
        assert st_big == 413 and json.loads(big_err)["error"]

        # Over-budget AST depth > 4 -> 400 JSON
        deep: dict[str, Any] = {"field": "run.state", "op": "eq", "value": "Delivered"}
        for _ in range(5):
            deep = {"op": "and", "children": [deep]}
        st_ast, ast_err, _ = analyst.send("POST", "/connected/coverage/query", {"filter": deep})
        assert st_ast == 400 and ast_err["error"]


def test_http_preview_read_post_csv_413_and_admission_503(
    env: tuple[Path, Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    root, web, _ = env
    with _serving(root, web, read_only=True) as server:
        cli = _Client(server)
        # Preview read-only server allows Coverage read POSTs before _require_writable
        st_q, body_q, _ = cli.send("POST", "/connected/coverage/query", {})
        assert st_q == 200 and body_q["schemaVersion"] == 2

        st_csv, raw_csv, hdr_csv = cli.raw(
            "POST",
            "/connected/coverage/export",
            json.dumps({"columns": ["issuer.name"]}).encode("utf-8"),
        )
        assert st_csv == 200 and "text/csv" in hdr_csv.get("content-type", "")
        assert raw_csv.startswith(b"issuer.name\n")

        # Admission saturation returns 503 Retry-After: 1
        gate = http_routes.AdmissionGate(max_active=0, max_queued=0)
        monkeypatch.setattr(http_routes, "_DEFAULT_GATE", gate)
        st_503, body_503, hdr_503 = cli.send("POST", "/connected/coverage/query", {})
        assert st_503 == 503 and hdr_503.get("retry-after") == "1" and body_503["error"]
