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
from urllib.parse import quote

import pytest

from deploy_workflow import reference_portfolios as portfolios
from deploy_workflow.accounts import sessions, store
from deploy_workflow.accounts.store import Account
from deploy_workflow.accounts.watchlists import WatchlistStore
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
UNOWNED_PF = {**PRIV_PF, "runFolder": "run-unowned"}
ABS_PF = {"kind": "portfolio", "portfolioScope": "run", "key": "c", "runFolder": "x"}
ABS_REF = {"kind": "run", "key": "c", "runFolder": "x"}
CLO_PF = {"kind": "portfolio", "portfolioScope": "standing", "key": "clo"}
CLO_REF = {"kind": "standing", "key": "clo"}
SER_OPTS = {"entities": ["id:alpha"], "metrics": ["net_debt_to_ebitda"]}
CMP_OPTS = {"ids": ["id:alpha"]}
EXP_OPTS = {"columns": ["issuer.name"]}
POST_EPS = (("query", {}), ("series", SER_OPTS), ("compare", CMP_OPTS), ("export", EXP_OPTS))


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
    ) -> tuple[int, dict[str, Any], str]:
        raw_in = None if body is None else json.dumps(body).encode("utf-8")
        st, data, _ = self.raw(method, path, raw_in, **headers)
        text = data.decode("utf-8")
        return st, (json.loads(text) if text else {}), text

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


def _cp1_doc(rows: str) -> str:
    return (
        "### Period table\n| Period | Start | End |\n| --- | --- | --- |\n"
        "| FY25 | 2025-01-01 | 2025-12-31 |\n\n"
        "### Coverage data\n| Field | Period | Value | Unit |\n| --- | --- | --- | --- |\n"
        f"{rows}\n"
    )


def _seed_workspace(root: Path, *, analyst_a_id: int | None) -> tuple[str, str]:
    layout = Layout(root)
    (layout.engine / "library").mkdir(parents=True, exist_ok=True)
    layout.state.mkdir(parents=True, exist_ok=True)
    cp2_md = "## Findings\n### Bottom line\nStable credit.\n\n### Key findings\nAdequate cash.\n"
    cp1_ob_md = _cp1_doc(
        "\n".join(f"| Metric {i:02d} | FY25 | {100 + i} | US$m |" for i in range(51))
    )
    cp1_priv_md = _cp1_doc("| net debt / ebitda | FY25 | 2.5 | x |")
    cp2_sha, cp1_ob_sha, cp1_priv_sha = (
        hashlib.sha256(m.encode()).hexdigest() for m in (cp2_md, cp1_ob_md, cp1_priv_md)
    )
    handoffs = {
        cp2_sha: sections_of(cp2_md),
        cp1_ob_sha: sections_of(cp1_ob_md),
        cp1_priv_sha: sections_of(cp1_priv_md),
    }
    specs = (
        ("run-a-priv", "id:alpha", "Alpha Corp", "Communications", analyst_a_id, cp1_priv_sha),
        ("run-beta", "id:beta", "Beta Corp", "Healthcare", None, None),
        ("run-unowned", "id:gamma", "Gamma Corp", "Healthcare", None, None),
        ("run-obrien", "name:O'Brien", "O'Brien", "Communications", analyst_a_id, cp1_ob_sha),
        ("run-cmd-1", "id:cmd1", "=CMD()", "  =CMD()", None, None),
        ("run-cmd-2", "id:cmd2", "+1+1", "\t=SUM(A1)", None, None),
        ("run-cmd-3", "id:cmd3", "-2+3", "\r+1", None, None),
        ("run-cmd-4", "id:cmd4", "@SUM(A1)", "  -2+3", None, None),
        ("run-cmd-5", "id:cmd5", "Cmd5", "\tfoo", None, None),
        ("run-cmd-6", "id:cmd6", "Cmd6", "\rfoo", None, None),
    )
    real, run_map, outputs = [], {}, {}
    for folder, key, name, sector, owner_id, cp1_sha in specs:
        out2 = f"out-{folder}-2"
        outputs[out2] = {"id": out2, "module": "CP-2", "run": folder, "sha256": cp2_sha}
        mods = {"CP-2": {"default": out2, "outputs": [out2]}}
        if cp1_sha is not None:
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
    for suffix in ("", "-wal", "-shm"):
        (layout.engine / "library" / f"library.db{suffix}").unlink(missing_ok=True)
    (layout.engine / "library" / "data.js").write_text(
        f"window.CREDIT_OS_DATA={json.dumps(pub)};\n", encoding="utf-8"
    )
    for folder, label, borrower in (
        ("run-a-priv", "Analyst A Fund", "Alpha Corp"),
        ("run-unowned", "Legacy Fund", "Gamma Corp"),
    ):
        pos = (portfolios.Position(2, borrower=borrower),)
        pf = portfolios.Portfolio("custom", label, "custom", NOW.date(), NOW, (), pos)
        reference_portfolio.run_store(layout, folder).save(pf)
    clo_pos = (portfolios.Position(2, borrower="Beta Corp"),)
    clo = portfolios.Portfolio("clo", "CLO", "clo", NOW.date(), NOW, (), clo_pos)
    portfolios.Store(reference_portfolio.standing_root(layout)).save(clo)
    return cp2_sha, cp1_ob_sha


def _assert_404_parity(
    cli: _Client, method: str, endpoint: str, absent_env: dict[str, Any], body: Any = None
) -> None:
    st, parsed, text = cli.send(method, f"{COV}/{endpoint}", body)
    assert st == 404 and parsed == absent_env and parsed["error"] == "not_found"
    for secret in ("totalCount", "id:alpha", "Alpha"):
        assert secret not in text


def _absent_run_controls(
    cli: _Client, run_folder: str | None = "x"
) -> tuple[dict[str, Any], dict[str, Any]]:
    extra = {} if run_folder is None else {"runFolder": run_folder}
    st_pf, abs_pf = cli.post(
        "query", {"scope": {"kind": "portfolio", "portfolioScope": "run", "key": "c", **extra}}
    )
    st_ref, abs_ref = cli.post(
        "query", {"recommendationReference": {"kind": "run", "key": "c", **extra}}
    )
    assert st_pf == 404 and st_ref == 404
    assert abs_pf["error"] == "not_found" and abs_ref["error"] == "not_found"
    return abs_pf, abs_ref


def _assert_meta_privacy(cli: _Client, *, shared_wl_id: str, priv_wl_id: str) -> None:
    st, body = cli.get("meta")
    assert st == 200
    data = body["data"]
    assert {w["id"] for w in data["watchlists"]} == {shared_wl_id}
    assert priv_wl_id not in json.dumps(data) and "A Priv" not in json.dumps(data)
    assert all(
        p.get("portfolioScope") == "standing" and p.get("runFolder") is None
        for p in data["portfolios"]
    )
    assert all(
        r.get("kind") == "standing" and r.get("runFolder") is None for r in data["recReferences"]
    )
    assert "clo" in {p["key"] for p in data["portfolios"]} and "clo" in {
        r["key"] for r in data["recReferences"]
    }
    assert "run-a-priv" not in json.dumps(data)


def _assert_watchlist_denied(
    cli: _Client, wl_id: str, shared_id: str, absent_env: dict[str, Any]
) -> None:
    wl = {"kind": "watchlist", "watchlistId": wl_id}
    shared = {"kind": "watchlist", "watchlistId": shared_id}
    combos = (
        {"scope": wl},
        {"recommendationReference": wl},
        {"scope": {"kind": "all"}, "recommendationReference": wl},
        {"scope": wl, "recommendationReference": CLO_REF},
        {"scope": shared, "recommendationReference": wl},
    )
    for combo in combos:
        for ep, extra in POST_EPS:
            _assert_404_parity(cli, "POST", ep, absent_env, {**combo, **extra})
    for q in (
        f"scopeKind=watchlist&watchlistId={wl_id}",
        f"recRefKind=watchlist&recRefWatchlistId={wl_id}",
        f"scopeKind=watchlist&watchlistId={shared_id}&recRefKind=watchlist&recRefWatchlistId={wl_id}",
        f"scopeKind=watchlist&watchlistId={wl_id}&recRefKind=standing&recRefKey=clo",
    ):
        _assert_404_parity(cli, "GET", f"issuer/id%3Aalpha?{q}", absent_env)


def _assert_run_pf_denied(
    cli: _Client, shared_id: str, absent_pf: dict[str, Any], absent_ref: dict[str, Any]
) -> None:
    shared = {"kind": "watchlist", "watchlistId": shared_id}
    cases = (
        ({"scope": PRIV_PF}, absent_pf),
        ({"recommendationReference": PRIV_REF}, absent_ref),
        ({"scope": {"kind": "all"}, "recommendationReference": PRIV_REF}, absent_ref),
        ({"scope": PRIV_PF, "recommendationReference": CLO_REF}, absent_pf),
        ({"scope": shared, "recommendationReference": PRIV_REF}, absent_ref),
    )
    for combo, env_ref in cases:
        for ep, extra in POST_EPS:
            _assert_404_parity(cli, "POST", ep, env_ref, {**combo, **extra})
    priv_qs = "scopeKind=portfolio&portfolioScope=run&scopeKey=custom&runFolder=run-a-priv"
    ref_qs = "recRefKind=run&recRefKey=custom&recRefRunFolder=run-a-priv"
    get_cases = (
        (priv_qs, absent_pf),
        (ref_qs, absent_ref),
        (f"scopeKind=all&{ref_qs}", absent_ref),
        (f"{priv_qs}&recRefKind=standing&recRefKey=clo", absent_pf),
        (f"scopeKind=watchlist&watchlistId={shared_id}&{ref_qs}", absent_ref),
    )
    for q, env_ref in get_cases:
        _assert_404_parity(cli, "GET", f"issuer/id%3Aalpha?{q}", env_ref)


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
        sh_body = {"name": "A Shared", "kind": "issuers", "items": ["id:alpha"], "shared": True}
        st1, priv_created, _ = a_cli.send("POST", "/connected/watchlists", wl_body)
        st2, shared_created, _ = a_cli.send("POST", "/connected/watchlists", sh_body)
        assert st1 == 201 and st2 == 201
        wl_id, shared_id = priv_created["id"], shared_created["id"]

        st_m_a, m_a = a_cli.get("meta")
        assert st_m_a == 200 and {w["id"] for w in m_a["data"]["watchlists"]} == {wl_id, shared_id}
        assert "run-a-priv" in {p.get("runFolder") for p in m_a["data"]["portfolios"]}
        for peer in (b_cli, r_cli, adm_cli):
            _assert_meta_privacy(peer, shared_wl_id=shared_id, priv_wl_id=wl_id)

        st_ab, abs_env, _ = b_cli.send(
            "POST", f"{COV}/query", {"scope": {"kind": "watchlist", "watchlistId": "wl-absent"}}
        )
        assert st_ab == 404 and abs_env["error"] == "not_found"
        for intruder in (b_cli, r_cli, adm_cli):
            _assert_watchlist_denied(intruder, wl_id, shared_id, abs_env)

        wl = {"kind": "watchlist", "watchlistId": wl_id}
        assert a_cli.post("query", {"scope": wl})[1]["data"]["totalCount"] == 2
        for ref_scope in ({"scope": wl}, {"scope": {"kind": "all"}, "recommendationReference": wl}):
            for ep, extra in (("query", {}), ("series", SER_OPTS), ("compare", CMP_OPTS)):
                assert a_cli.post(ep, {**ref_scope, **extra})[0] == 200
            assert a_cli.export({**ref_scope, **EXP_OPTS})[0] == 200
        for q in (
            f"scopeKind=watchlist&watchlistId={wl_id}",
            f"recRefKind=watchlist&recRefWatchlistId={wl_id}",
        ):
            assert a_cli.get(f"issuer/id%3Aalpha?{q}")[0] == 200

        put_body = {**wl_body, "shared": True, "revision": 1}
        assert a_cli.send("PUT", f"/connected/watchlists/{wl_id}", put_body)[0] == 200
        for peer in (b_cli, r_cli, adm_cli):
            assert {w["id"] for w in peer.get("meta")[1]["data"]["watchlists"]} == {
                wl_id,
                shared_id,
            }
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
        a_cli, b_cli, r_cli, adm_cli = (
            _Client(server, users[k][1]) for k in ("a", "b", "reader", "admin")
        )
        sh_body = {"name": "Shared", "kind": "issuers", "items": ["id:alpha"], "shared": True}
        shared_id = a_cli.send("POST", "/connected/watchlists", sh_body)[1]["id"]
        abs_pf, abs_ref = _absent_run_controls(b_cli)
        for intruder in (b_cli, r_cli, adm_cli):
            _assert_run_pf_denied(intruder, shared_id, abs_pf, abs_ref)

        assert a_cli.post("query", {"scope": UNOWNED_PF})[0] == 404
        st_a, q_a = a_cli.post("query", {"scope": PRIV_PF, "recommendationReference": PRIV_REF})
        assert st_a == 200 and [r["key"] for r in q_a["data"]["rows"]] == ["id:alpha"]
        for ep, extra in POST_EPS[1:3]:
            assert (
                a_cli.post(ep, {"scope": PRIV_PF, "recommendationReference": PRIV_REF, **extra})[0]
                == 200
            )
        assert (
            a_cli.export({"scope": PRIV_PF, "recommendationReference": PRIV_REF, **EXP_OPTS})[0]
            == 200
        )
        assert a_cli.get(f"issuer/id%3Aalpha?{priv_qs}&{ref_qs}")[0] == 200

        for peer in (adm_cli, b_cli):
            st_s, q_s = peer.post("query", {"scope": CLO_PF, "recommendationReference": CLO_REF})
            assert st_s == 200 and [r["key"] for r in q_s["data"]["rows"]] == ["id:beta"]
            assert peer.get(f"issuer/id%3Abeta?{clo_qs}")[0] == 200
            assert peer.get(f"issuer/id%3Aalpha?{clo_qs}")[0] == 404

    with _serving(root, web, accounts_dir=accounts, local_user="local-admin") as local_srv:
        _seed_workspace(root, analyst_a_id=users["a"][0].id)
        l_cli = _Client(local_srv)
        st_lu, q_lu = l_cli.post("query", {"scope": UNOWNED_PF})
        assert st_lu == 200 and [r["key"] for r in q_lu["data"]["rows"]] == ["id:gamma"]
        unowned_qs = "scopeKind=portfolio&portfolioScope=run&scopeKey=custom&runFolder=run-unowned"
        assert l_cli.get(f"issuer/id%3Agamma?{unowned_qs}")[0] == 200
        l_abs_pf, l_abs_ref = _absent_run_controls(l_cli, run_folder=None)
        _assert_404_parity(l_cli, "POST", "query", l_abs_pf, {"scope": PRIV_PF})
        _assert_404_parity(l_cli, "POST", "query", l_abs_ref, {"recommendationReference": PRIV_REF})
        st_lget, l_abs_get = l_cli.get("issuer/id%3Aalpha?recRefKind=run&recRefKey=custom")
        assert st_lget == 404
        _assert_404_parity(l_cli, "GET", f"issuer/id%3Aalpha?{ref_qs}", l_abs_get)

    with _serving(root, web, sign_in=False, local_user=None, read_only=False) as no_auth_srv:
        na_cli = _Client(no_auth_srv)
        assert na_cli.get("meta")[0] == 401 and na_cli.post("query", {})[0] == 401


def test_cross_principal_trace_and_obrien_pagination(env: tuple[Path, Path, Path]) -> None:
    root, web, accounts = env
    with _serving(root, web, sign_in=True, accounts_dir=accounts) as server:
        users = _mint_accounts(accounts)
        cp2_sha, cp1_ob_sha = _seed_workspace(root, analyst_a_id=users["a"][0].id)
        a_cli, b_cli, r_cli, adm_cli = (
            _Client(server, users[k][1]) for k in ("a", "b", "reader", "admin")
        )
        rev_a = a_cli.get("meta")[1]["snapshotRevision"]
        rev_b = b_cli.get("meta")[1]["snapshotRevision"]
        rev_r = r_cli.get("meta")[1]["snapshotRevision"]
        rev_adm = adm_cli.get("meta")[1]["snapshotRevision"]

        st_ob, ob_body = a_cli.get("issuer/name%3AO'Brien")
        assert st_ob == 200 and ob_body["data"]["key"] == "name:O'Brien"
        ob_tid = ob_body["data"]["traceId"]
        for bad in ("..", "%2F", "%5C", "%00", "%C2%85", "id%2Falpha", "id%C2%85alpha"):
            assert a_cli.get(f"issuer/{bad}")[0] == 400

        trace_path = f"trace/{quote(ob_tid, safe='')}?snapshotRevision={rev_a}"
        st_p1, p1 = a_cli.get(f"{trace_path}&offset=0&limit=50")
        st_p2, p2 = a_cli.get(f"{trace_path}&offset=50&limit=50")
        assert st_p1 == 200 and st_p2 == 200
        assert p1["data"]["totalOperands"] == 53 and p1["data"]["offset"] == 0
        assert p2["data"]["totalOperands"] == 53 and p2["data"]["offset"] == 50
        ops1, ops2 = p1["data"]["operands"], p2["data"]["operands"]
        assert len(ops1) == 50 and len(ops2) == 3
        joined = ops1 + ops2
        srcs = [(o["module"], o["output"], o["sha256"]) for o in joined if "module" in o]
        cells = [
            (o["written_heading"], o["value_decimal"]) for o in joined if "written_heading" in o
        ]
        assert len(srcs) == 2 and set(srcs) == {
            ("CP-2", "out-run-obrien-2", cp2_sha),
            ("CP-1", "out-run-obrien-1", cp1_ob_sha),
        }
        assert len(cells) == 51 and set(cells) == {
            (f"Metric {i:02d}", str(100 + i)) for i in range(51)
        }

        priv_ser = a_cli.post("series", {"scope": PRIV_PF, **SER_OPTS, "transform": "indexed_100"})
        assert priv_ser[0] == 200
        priv_tid = priv_ser[1]["data"]["series"][0]["traceId"]
        assert a_cli.get(f"trace/{quote(priv_tid, safe='')}?snapshotRevision={rev_a}")[0] == 200
        for intruder, rev_own in ((b_cli, rev_b), (r_cli, rev_r), (adm_cli, rev_adm)):
            for tid in (ob_tid, priv_tid):
                st_x, body_x, raw_x = intruder.send(
                    "GET", f"{COV}/trace/{quote(tid, safe='')}?snapshotRevision={rev_a}"
                )
                assert st_x == 410 and body_x["error"] == "snapshot_expired"
                assert "operands" not in raw_x and "Metric" not in raw_x and "Alpha" not in raw_x
            st_p, body_p, raw_p = intruder.send(
                "GET", f"{COV}/trace/{quote(priv_tid, safe='')}?snapshotRevision={rev_own}"
            )
            assert st_p == 404 and body_p["error"] == "not_found"
            assert "operands" not in raw_p and "Alpha" not in raw_p and "id:alpha" not in raw_p


def test_preview_csrf_and_csv_safety(
    env: tuple[Path, Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    root, web, accounts = env
    users = _mint_accounts(accounts)
    _seed_workspace(root, analyst_a_id=users["a"][0].id)
    prev_wl = WatchlistStore(accounts).create(
        users["a"][0], {"name": "Prev WL", "kind": "issuers", "items": ["id:alpha"]}, now=NOW
    )
    prev_wl_id = prev_wl["id"]
    with _serving(root, web, read_only=True) as prev_srv:
        _seed_workspace(root, analyst_a_id=users["a"][0].id)
        p_cli = _Client(prev_srv)
        meta_p = p_cli.get("meta")[1]["data"]
        assert meta_p["watchlists"] == [] and meta_p["portfolios"] == []
        assert meta_p["recReferences"] == []
        abs_wl = {"kind": "watchlist", "watchlistId": "wl-absent"}
        prev_wl_sel = {"kind": "watchlist", "watchlistId": prev_wl_id}
        abs_stand_ref = {**CLO_REF, "key": "absent"}
        for bad, ctrl in (
            ({"scope": prev_wl_sel}, {"scope": abs_wl}),
            ({"scope": PRIV_PF}, {"scope": ABS_PF}),
            ({"scope": CLO_PF}, {"scope": {**CLO_PF, "key": "absent"}}),
            ({"recommendationReference": prev_wl_sel}, {"recommendationReference": abs_wl}),
            ({"recommendationReference": PRIV_REF}, {"recommendationReference": ABS_REF}),
            ({"recommendationReference": CLO_REF}, {"recommendationReference": abs_stand_ref}),
        ):
            st_c, abs_c = p_cli.post("query", ctrl)
            assert st_c == 404
            _assert_404_parity(p_cli, "POST", "query", abs_c, bad)
        stand_qs = "scopeKind=portfolio&portfolioScope=standing&scopeKey="
        for bad_q, ctrl_q in (
            (f"scopeKind=watchlist&watchlistId={prev_wl_id}", "scopeKind=watchlist&watchlistId=x"),
            (f"{stand_qs}clo", f"{stand_qs}absent"),
            ("recRefKind=standing&recRefKey=clo", "recRefKind=standing&recRefKey=absent"),
        ):
            st_c, abs_c = p_cli.get(f"issuer/id%3Aalpha?{ctrl_q}")
            assert st_c == 404
            _assert_404_parity(p_cli, "GET", f"issuer/id%3Aalpha?{bad_q}", abs_c)
        for ep, extra in (("query", {}), ("series", SER_OPTS), ("compare", CMP_OPTS)):
            assert p_cli.post(ep, {"scope": {"kind": "all"}, **extra})[0] == 200
        st_csv, _, hdr_csv = p_cli.export({"scope": {"kind": "all"}, **EXP_OPTS})
        assert st_csv == 200 and "text/csv" in hdr_csv.get("content-type", "")

    with _serving(root, web, sign_in=True, accounts_dir=accounts) as live_srv:
        _seed_workspace(root, analyst_a_id=users["a"][0].id)
        a_cli = _Client(live_srv, users["a"][1])
        for ep, body in POST_EPS:
            assert a_cli.post(ep, body, sec_fetch_site="cross-site")[0] == 403

        assert csv_export.MAX_EXPORT_BYTES == 8 * 1024 * 1024
        assert csv_export.MAX_EXPORT_ROWS == 10_000
        assert csv_export.neutralize_csv_cell("\tfoo") == "'\tfoo"
        assert csv_export.neutralize_csv_cell("\rfoo") == "'\rfoo"
        exp_body = {"columns": ["issuer.name", "run.sector"]}
        st_csv, raw_csv, hdr_200 = a_cli.export(exp_body)
        assert st_csv == 200 and "content-disposition" in hdr_200
        rows = list(csv.reader(io.StringIO(raw_csv.decode("utf-8"), newline="")))
        expected_pairs = (
            ["'=CMD()", "'  =CMD()"],
            ["'+1+1", "'\t=SUM(A1)"],
            ["'-2+3", "'\r+1"],
            ["'@SUM(A1)", "'  -2+3"],
            ["Cmd5", "'\tfoo"],
            ["Cmd6", "'\rfoo"],
        )
        for pair in expected_pairs:
            assert pair in rows

        monkeypatch.setattr(csv_export, "MAX_EXPORT_BYTES", 64)
        st_413, raw_413, hdr_413 = a_cli.export(exp_body)
        assert st_413 == 413 and json.loads(raw_413)["error"] == "export_too_large"
        assert "content-disposition" not in hdr_413
