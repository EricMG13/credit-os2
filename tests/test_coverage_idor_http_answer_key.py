"""Independent answer key for PR 2E-2b: Coverage v2 two-account IDOR & HTTP security."""

from __future__ import annotations

import csv
import hashlib
import io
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

from deploy_workflow import reference_portfolios as portfolios
from deploy_workflow.accounts import sessions, store
from deploy_workflow.accounts.store import Account
from deploy_workflow.credit_os.source import sections_of
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.run_start import reference_portfolio
from react_frontend import Server, make_server
from react_frontend.coverage_engine import csv_export

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
COV = "/connected/coverage"
PRIV_PF = {"kind": "portfolio", "portfolioScope": "run", "key": "custom", "runFolder": "run-a-priv"}
PRIV_REF = {"kind": "run", "key": "custom", "runFolder": "run-a-priv"}
UNOWNED_PF = {
    "kind": "portfolio",
    "portfolioScope": "run",
    "key": "custom",
    "runFolder": "run-unowned",
}
SER_OPTS = {"entities": ["id:alpha"], "metrics": ["net_leverage"]}
CMP_OPTS = {"ids": ["id:alpha"]}
EXP_OPTS = {"columns": ["issuer.name"]}


@contextmanager
def _serving(root: Path, web: Path, **options: Any) -> Iterator[Server]:
    with make_server(root, web=web, environ={}, **options) as server:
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
        self, method: str, path: str, body: bytes | None = None, **headers: str
    ) -> tuple[int, bytes, dict[str, str]]:
        conn = HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            conn.putheader("Host", self.host)
            conn.putheader("Origin", headers.get("origin", f"http://{self.host}"))
            if "sec_fetch_site" in headers:
                conn.putheader("Sec-Fetch-Site", headers["sec_fetch_site"])
            raw_bytes = body or b""
            if body is not None or method not in ("GET", "HEAD"):
                conn.putheader("Content-Type", "application/json")
                conn.putheader("Content-Length", str(len(raw_bytes)))
            if self.token is not None:
                conn.putheader("Cookie", f"credit_os_session={self.token}")
            conn.endheaders(raw_bytes if raw_bytes else None)
            reply = conn.getresponse()
            return reply.status, reply.read(), {k.lower(): v for k, v in reply.getheaders()}
        finally:
            conn.close()

    def send(
        self, method: str, path: str, body: Any = None, **headers: str
    ) -> tuple[int, dict[str, Any], dict[str, str]]:
        raw_in = None if body is None else json.dumps(body).encode("utf-8")
        st, data, hdrs = self.raw(method, path, raw_in, **headers)
        return st, (json.loads(data.decode("utf-8")) if data else {}), hdrs

    def post(self, endpoint: str, body: Any = None, **headers: str) -> tuple[int, dict[str, Any]]:
        st, parsed, _ = self.send("POST", f"{COV}/{endpoint}", body, **headers)
        return st, parsed

    def get(self, endpoint: str) -> tuple[int, dict[str, Any]]:
        st, parsed, _ = self.send("GET", f"{COV}/{endpoint}")
        return st, parsed

    def export(self, body: Any) -> tuple[int, bytes, dict[str, str]]:
        return self.raw("POST", f"{COV}/export", json.dumps(body).encode("utf-8"))


def _mint_accounts(accounts_dir: Path) -> dict[str, tuple[Account, str]]:
    now = datetime.now(UTC)
    db = store.open_db(accounts_dir)
    specs = (
        ("a", "o-a", "Analyst A", "analyst"),
        ("b", "o-b", "Analyst B", "analyst"),
        ("reader", "o-r", "Desk Reader", "reader"),
        ("admin", "o-adm", "Desk Admin", "admin"),
    )
    try:
        out: dict[str, tuple[Account, str]] = {}
        for label, oid, name, role in specs:
            first, last = name.split()
            acct = store.register_reader(
                db,
                tenant_id="t-1",
                object_id=oid,
                name=name,
                email=f"{oid}@example.org",
                given_name=first,
                family_name=last,
                now=now,
            )
            store.set_profile_type(db, acct.id, role)
            out[label] = (acct, sessions.mint_session(db, acct.id, now=now))
        return out
    finally:
        db.close()


def _seed_workspace(root: Path, *, analyst_a_id: int | None) -> None:
    layout = Layout(root)
    (layout.engine / "library").mkdir(parents=True, exist_ok=True)
    layout.state.mkdir(parents=True, exist_ok=True)
    cp2_md = "## Findings\n### Bottom line\nStable credit.\n\n### Key findings\nAdequate cash.\n"
    rows = "\n".join(f"| Metric {i:02d} | FY25 | {100 + i} | US$m |" for i in range(51))
    cp1_md = (
        "### Period table\n| Period | Start | End |\n| --- | --- | --- |\n"
        "| FY25 | 2025-01-01 | 2025-12-31 |\n\n"
        "### Coverage data\n| Field | Period | Value | Unit |\n| --- | --- | --- | --- |\n"
        f"{rows}\n"
    )
    cp2_sha, cp1_sha = (hashlib.sha256(m.encode()).hexdigest() for m in (cp2_md, cp1_md))
    handoffs = {cp2_sha: sections_of(cp2_md), cp1_sha: sections_of(cp1_md)}
    specs = (
        ("run-a-priv", "id:alpha", "Alpha Corp", "Communications", analyst_a_id, False),
        ("run-unowned", "id:beta", "Beta Corp", "Healthcare", None, False),
        ("run-obrien", "name:O'Brien", "O'Brien", "Communications", analyst_a_id, True),
        ("run-cmd-1", "id:cmd1", "=CMD()", "  =CMD()", None, False),
        ("run-cmd-2", "id:cmd2", "+1+1", "\t=SUM(A1)", None, False),
        ("run-cmd-3", "id:cmd3", "-2+3", "\r+1", None, False),
        ("run-cmd-4", "id:cmd4", "@SUM(A1)", "  -2+3", None, False),
    )
    real, run_map, outputs = [], {}, {}
    for folder, key, name, sector, owner_id, has_cp1 in specs:
        out2 = f"out-{folder}-2"
        outputs[out2] = {"id": out2, "module": "CP-2", "run": folder, "sha256": cp2_sha}
        mods = {"CP-2": {"default": out2, "outputs": [out2]}}
        if has_cp1:
            out1 = f"out-{folder}-1"
            outputs[out1] = {"id": out1, "module": "CP-1", "run": folder, "sha256": cp1_sha}
            mods["CP-1"] = {"default": out1, "outputs": [out1]}
        real.append({"id": folder, "name": name, "date": "2026-06-30"})
        run_map[folder] = {
            "folder": folder,
            "issuerKey": key,
            "pathway": "credit_snapshot",
            "sector": sector,
            "publicationVerified": True,
            "assessmentScope": "standard",
            "modules": mods,
        }
        rec = runs.Record(
            folder,
            "credit_snapshot",
            folder,
            "finished",
            NOW.isoformat(),
            issuer_id=key,
            issuer_name=name,
            account_id=owner_id,
        )
        runs.save(layout, rec)
    pub = {
        "catalogue": {"real": real},
        "workspace": {"runs": run_map, "outputs": outputs, "handoffs": handoffs},
        "activity": {},
        "chips": {},
    }
    (layout.engine / "library" / "data.js").write_text(
        f"window.CREDIT_OS_DATA={json.dumps(pub)};\n", encoding="utf-8"
    )
    for folder, label, borrower in (
        ("run-a-priv", "Analyst A Fund", "Alpha Corp"),
        ("run-unowned", "Legacy Fund", "Beta Corp"),
    ):
        pos = (portfolios.Position(2, borrower=borrower),)
        pf = portfolios.Portfolio("custom", label, "custom", NOW.date(), NOW, (), pos)
        reference_portfolio.run_store(layout, folder).save(pf)
    clo_pos = (portfolios.Position(2, borrower="Alpha Corp"),)
    clo = portfolios.Portfolio("clo", "CLO", "clo", NOW.date(), NOW, (), clo_pos)
    portfolios.Store(reference_portfolio.standing_root(layout)).save(clo)


def _assert_watchlist_404(cli: _Client, wl_id: str) -> None:
    wl = {"kind": "watchlist", "watchlistId": wl_id}
    for key in ("scope", "recommendationReference"):
        for ep, extra in (
            ("query", {}),
            ("series", SER_OPTS),
            ("compare", CMP_OPTS),
            ("export", EXP_OPTS),
        ):
            st, body = cli.post(ep, {key: wl, **extra})
            assert st == 404 and "totalCount" not in body and "Alpha" not in json.dumps(body)
    for q in (
        f"scopeKind=watchlist&watchlistId={wl_id}",
        f"recRefKind=watchlist&recRefWatchlistId={wl_id}",
    ):
        st, body = cli.get(f"issuer/id%3Aalpha?{q}")
        assert st == 404 and "Alpha" not in json.dumps(body)


def test_watchlist_idor_two_account_and_sharing(env: tuple[Path, Path, Path]) -> None:
    root, web, accounts = env
    with _serving(root, web, sign_in=True, accounts_dir=accounts) as server:
        users = _mint_accounts(accounts)
        _seed_workspace(root, analyst_a_id=users["a"][0].id)
        a_cli, b_cli, r_cli, adm_cli = (
            _Client(server, users[k][1]) for k in ("a", "b", "reader", "admin")
        )
        wl_body = {
            "name": "A Priv",
            "kind": "issuers",
            "items": ["id:alpha", "name:O'Brien"],
            "shared": False,
        }
        st, created, _ = a_cli.send("POST", "/connected/watchlists", wl_body)
        assert st == 201
        wl_id = created["id"]
        for intruder in (b_cli, adm_cli):
            _assert_watchlist_404(intruder, wl_id)

        wl = {"kind": "watchlist", "watchlistId": wl_id}
        st_q, q_a = a_cli.post("query", {"scope": wl})
        assert st_q == 200 and q_a["data"]["totalCount"] == 2
        for ep, extra in (("series", SER_OPTS), ("compare", CMP_OPTS)):
            assert a_cli.post(ep, {"scope": wl, **extra})[0] == 200
        assert a_cli.export({"scope": wl, **EXP_OPTS})[0] == 200
        for q in (
            f"scopeKind=watchlist&watchlistId={wl_id}",
            f"recRefKind=watchlist&recRefWatchlistId={wl_id}",
        ):
            assert a_cli.get(f"issuer/id%3Aalpha?{q}")[0] == 200

        put_body = {**wl_body, "shared": True, "revision": 1}
        assert a_cli.send("PUT", f"/connected/watchlists/{wl_id}", put_body)[0] == 200
        for peer in (b_cli, r_cli, adm_cli):
            st_p, q_p = peer.post("query", {"scope": wl})
            assert st_p == 200 and q_p["data"]["totalCount"] == 2
            assert peer.get(f"issuer/id%3Aalpha?scopeKind=watchlist&watchlistId={wl_id}")[0] == 200


def test_run_portfolio_idor_standing_and_local_user_vs_unauth(env: tuple[Path, Path, Path]) -> None:
    root, web, accounts = env
    priv_qs = "scopeKind=portfolio&portfolioScope=run&scopeKey=custom&runFolder=run-a-priv"
    ref_qs = "recRefKind=run&recRefKey=custom&recRefRunFolder=run-a-priv"
    clo_qs = (
        "scopeKind=portfolio&portfolioScope=standing&scopeKey=clo&recRefKind=standing&recRefKey=clo"
    )
    with _serving(root, web, sign_in=True, accounts_dir=accounts) as server:
        users = _mint_accounts(accounts)
        _seed_workspace(root, analyst_a_id=users["a"][0].id)
        a_cli, b_cli, adm_cli = (_Client(server, users[k][1]) for k in ("a", "b", "admin"))
        for intruder in (b_cli, adm_cli):
            for body in ({"scope": PRIV_PF}, {"recommendationReference": PRIV_REF}):
                assert intruder.post("query", body)[0] == 404
                assert intruder.post("export", {**body, **EXP_OPTS})[0] == 404
            for q in (priv_qs, ref_qs):
                assert intruder.get(f"issuer/id%3Aalpha?{q}")[0] == 404

        assert a_cli.post("query", {"scope": UNOWNED_PF})[0] == 404
        st_a, q_a = a_cli.post("query", {"scope": PRIV_PF, "recommendationReference": PRIV_REF})
        assert st_a == 200 and q_a["data"]["totalCount"] == 1
        assert a_cli.export({"scope": PRIV_PF, **EXP_OPTS})[0] == 200
        assert a_cli.get(f"issuer/id%3Aalpha?{priv_qs}&{ref_qs}")[0] == 200

        clo_scope = {"kind": "portfolio", "portfolioScope": "standing", "key": "clo"}
        clo_ref = {"kind": "standing", "key": "clo"}
        st_s, q_s = adm_cli.post("query", {"scope": clo_scope, "recommendationReference": clo_ref})
        assert st_s == 200 and q_s["data"]["totalCount"] == 1
        assert adm_cli.get(f"issuer/id%3Aalpha?{clo_qs}")[0] == 200

    with _serving(root, web, accounts_dir=accounts, local_user="local-admin") as local_srv:
        _seed_workspace(root, analyst_a_id=users["a"][0].id)
        l_cli = _Client(local_srv)
        st_lu, q_lu = l_cli.post("query", {"scope": UNOWNED_PF})
        assert st_lu == 200 and q_lu["data"]["rows"][0]["key"] == "id:beta"
        unowned_qs = "scopeKind=portfolio&portfolioScope=run&scopeKey=custom&runFolder=run-unowned"
        assert l_cli.get(f"issuer/id%3Abeta?{unowned_qs}")[0] == 200
        assert l_cli.post("query", {"scope": PRIV_PF})[0] == 404

    with _serving(root, web, sign_in=False, local_user=None, read_only=False) as no_auth_srv:
        na_cli = _Client(no_auth_srv)
        assert na_cli.get("meta")[0] == 401 and na_cli.post("query", {})[0] == 401


def test_preview_csrf_csv_safety_encoded_keys_and_trace(
    env: tuple[Path, Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    root, web, accounts = env
    with _serving(root, web, read_only=True) as prev_srv:
        _seed_workspace(root, analyst_a_id=1)
        p_cli = _Client(prev_srv)
        for bad_scope in ({"kind": "watchlist", "watchlistId": "w1"}, PRIV_PF):
            assert p_cli.post("query", {"scope": bad_scope})[0] == 404
        for ep, extra in (("query", {}), ("series", SER_OPTS), ("compare", CMP_OPTS)):
            assert p_cli.post(ep, {"scope": {"kind": "all"}, **extra})[0] == 200
        st_csv, _, hdr_csv = p_cli.export({"scope": {"kind": "all"}, **EXP_OPTS})
        assert st_csv == 200 and "text/csv" in hdr_csv.get("content-type", "")

    with _serving(root, web, sign_in=True, accounts_dir=accounts) as live_srv:
        users = _mint_accounts(accounts)
        _seed_workspace(root, analyst_a_id=users["a"][0].id)
        a_cli = _Client(live_srv, users["a"][1])
        assert a_cli.post("query", {}, sec_fetch_site="cross-site")[0] == 403
        assert a_cli.post("export", EXP_OPTS, sec_fetch_site="cross-site")[0] == 403

        exp_body = {"columns": ["issuer.name", "run.sector"]}
        st_csv, raw_csv, _ = a_cli.export(exp_body)
        assert st_csv == 200
        rows = list(csv.reader(io.StringIO(raw_csv.decode("utf-8"), newline="")))
        expected_pairs = (
            ["'=CMD()", "'  =CMD()"],
            ["'+1+1", "'\t=SUM(A1)"],
            ["'-2+3", "'\r+1"],
            ["'@SUM(A1)", "'  -2+3"],
        )
        for pair in expected_pairs:
            assert pair in rows

        monkeypatch.setattr(csv_export, "MAX_EXPORT_BYTES", 64)
        st_413, raw_413, hdr_413 = a_cli.export(exp_body)
        assert st_413 == 413 and json.loads(raw_413)["error"] == "export_too_large"
        assert "content-disposition" not in hdr_413

        st_ob, ob_body = a_cli.get("issuer/name%3AO'Brien")
        assert st_ob == 200 and ob_body["data"]["key"] == "name:O'Brien"
        for bad in ("..", "%2F", "%5C", "%00", "%C2%85", "id%2Falpha", "id%C2%85alpha"):
            assert a_cli.get(f"issuer/{bad}")[0] == 400

        rev = a_cli.get("meta")[1]["snapshotRevision"]
        trace_path = f"trace/issuer-name%3AO'Brien?snapshotRevision={rev}"
        st_p1, p1 = a_cli.get(f"{trace_path}&offset=0&limit=50")
        st_p2, p2 = a_cli.get(f"{trace_path}&offset=50&limit=50")
        assert st_p1 == 200 and st_p2 == 200
        total = p1["data"]["totalOperands"]
        assert total >= 51 and len(p1["data"]["operands"]) == 50
        assert len(p2["data"]["operands"]) == total - 50
