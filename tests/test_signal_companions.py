"""Tests for Signal companion CP-8 run-changes feed, portfolio filters, and auth."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import threading
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from urllib.parse import urlsplit

import pytest
from account_fixtures import legacy_account
from rv_book_workbook import build_rv_book

from deploy_workflow import reference_portfolios as portfolios
from deploy_workflow.accounts import sessions, store
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.credit_os import library_store
from deploy_workflow.credit_os.source import sections_of
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.run_start import reference_portfolio
from react_frontend import Server, admission, make_server, market, signal_companions
from react_frontend.coverage_engine.authz import AuthzDenied, Principal
from react_frontend.signal_companions import CompanionDeps, build_signal_companions

NOW = datetime.fromisoformat("2026-12-06T09:00:00+00:00")
LOCAL = Principal(None, "local_user")
PAGE = (
    '<html><head><meta http-equiv="Content-Security-Policy"'
    " content=\"connect-src 'none'\"></head></html>"
)
_A8 = (
    "## Findings\n### Bottom line\nLeverage down.\n\n### Key findings\n"
    "EBITDA vs CP-10 and CP-BACKSTOP.\n\n"
    "### Contrary evidence\nCapex rose.\n\n### Limitations\nPrior used lite_credit_assessment.\n\n"
    "### What changed: the issuer\n| Measure or fact | Cause | Effect on the credit view |\n"
    "|---|---|---|\n| Net leverage | Method change | Same definition change in leases |\n"
    "| Gross debt (Source: 10k.pdf, p. 3) | `correction` | **Not comparable**; Basis: Run |\n"
)
_B8 = (
    "## Findings\n### Bottom line\nLiquidity narrowed.\n\n### What changed: the analysis\n"
    "| Module | Status | Cause | Why |\n|---|---|---|---|\n"
    "| CP-4A | Updated | Correction | Fixed RCF |\n\n### Cross-run trajectory & summary\n"
    "Basis: Cross-run trajectory (2026-05-15, lite_credit_assessment)\nMargin widened.\n"
)
_CH = (
    "| Test | Direction | Threshold | Current | Headroom | Unit | Test date"
    " | Waiver status | Applies |\n|---|---|---|---|---|---|---|---|---|\n"
)
_CP4 = (
    f"## Findings\n### Chart data: covenant headroom\n{_CH}"
    "| Lev | max | 5 | 5.2 | -2.0 | % | 2026-06-30 | Waiver active | Yes |\n"
)
_CP4A = (
    f"## Findings\n### Chart data: covenant headroom\n{_CH}"
    "| Int | min | 2 | 2.1 | 4.0 | pp | 2026-05-15 | None required | Yes |\n"
    "| FCF | min | 1 | 1.4 | 0.4 | × | 2026-05-15 | No waiver | Yes |\n"
)
_CP4G = (
    f"## Findings\n### Chart data: covenant headroom\n{_CH}"
    "| Int | min | 2 | 4.0 | 2.0 | × | 2026-05-10 | No waiver | Yes |\n"
)


def _pf(key: str, name: str, kind: portfolios.Kind, borrower: str) -> portfolios.Portfolio:
    pos = (portfolios.Position(2, borrower=borrower),)
    return portfolios.Portfolio(key, name, kind, NOW.date(), NOW.astimezone(UTC), (), pos)


def _seed(layout: Layout, *, cp8: bool = True, owner_a: int = 10, owner_b: int = 20) -> None:
    handoffs: dict[str, Any] = {}
    outputs: dict[str, Any] = {}
    runs_map: dict[str, Any] = {}
    real: list[dict[str, Any]] = []

    def out(mod: str, run: str, text: str) -> dict[str, Any]:
        dg, oid = hashlib.sha256(text.encode()).hexdigest(), f"{run}:{mod}"
        handoffs[dg] = sections_of(text)
        outputs[oid] = {"id": oid, "module": mod, "run": run, "sha256": dg}
        return {"default": oid, "outputs": [oid]}

    def add(
        rf: str, ik: str, nm: str, pw_dt: tuple[str, str], mods: dict[str, Any], **kw: Any
    ) -> None:
        ok, (pw, dt) = kw.get("ok", True), pw_dt
        real.append({"id": rf, "name": nm, "date": dt})
        r: dict[str, Any] = {"folder": rf, "issuerKey": ik, "pathway": pw}
        r["asOf"], r["modules"] = dt, mods
        r["publicationVerified"], r["assessmentScope"] = ok, "standard" if ok else "unverified"
        if kw.get("changes") is not None:
            r["changes"] = kw["changes"]
        runs_map[rf] = r

    pr = {"run": "run-acme-1", "as_of": "2026-03-31", "pathway": "lite_credit_assessment"}
    pr.update(
        format="earlier",
        selection="explicit",
        methods_changed=["Restated EBITDA (CP-2) for CP-10."],
    )
    cur = {"pathway": "credit_snapshot", "as_of": "2026-06-30", "selection": "standard"}
    m1 = {"label": "Net Lev", "comparable": "no", "reason": "Scope shift", "same_period": True}
    msr = [
        m1 | {"difference": "-0.4"},
        {"label": "Zero Diff", "same_period": True, "difference": "0"},
    ]
    scr = {
        "run": "r0",
        "as_of": "2026-01-31",
        "pathway": "credit_screening",
        "bottom_line": "CP-L10 ok.",
    }
    pack = {"schema": "cpos-changes/4", "overflow_count": 3, "prior": pr, "current": cur}
    pack["measures"], pack["run_history"] = msr, [pr | {"bottom_line": "Stable CP-2."}, scr]
    ma, mb = {"CP-4": out("CP-4", "run-acme-2", _CP4)}, {"CP-4A": out("CP-4A", "run-beta-1", _CP4A)}
    mg = {"CP-4": out("CP-4", "run-gamma-1", _CP4G)}
    if cp8:
        ma["CP-8"], mb["CP-8"] = out("CP-8", "run-acme-2", _A8), out("CP-8", "run-beta-1", _B8)
        mg["CP-8"] = out("CP-8", "run-gamma-1", _B8)
    chg = {"pack": pack} if cp8 else {}
    add("run-acme-2", "acme", "Acme (ACME US)", ("credit_snapshot", "2026-06-30"), ma, changes=chg)
    add("run-beta-1", "beta", "Beta Corp (BETA US)", ("lite_credit_assessment", "2026-05-15"), mb)
    gr: dict[str, Any] = {"folder": "run-gamma-1", "issuerKey": "gamma", "asOf": "2026-05-10"}
    gr.update(issuerName="Gamma Corp (GAM US)", pathway="credit_snapshot", modules=mg)
    runs_map["run-gamma-1"] = gr | {"publicationVerified": True, "assessmentScope": "standard"}
    for rf, ik, nm, dt, ch, ok in (
        ("run-unver", "unver", "Unver", "2026-06-01", None, False),
        ("run-prob", "prob", "Prob", "2026-06-01", {"problem": "bad"}, True),
    ):
        add(rf, ik, nm, ("credit_snapshot", dt), {"CP-8": out("CP-8", rf, _B8)}, changes=ch, ok=ok)
    ws = {"runs": runs_map, "outputs": outputs, "handoffs": handoffs}
    snap = {"catalogue": {"real": real}, "workspace": ws, "activity": {}, "chips": {}}
    p = layout.engine / "library" / "data.js"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(("window.CREDIT_OS_DATA=" + json.dumps(snap) + ";\n").encode())
    layout.state.mkdir(parents=True, exist_ok=True)
    ts, fk = NOW.isoformat(), reference_portfolio.KEY
    for rec in (
        runs.Record("run-acme-2", "credit_snapshot", "acme", "finished", ts, account_id=owner_a),
        runs.Record(
            "run-beta-1", "lite_credit_assessment", "beta", "finished", ts, account_id=owner_b
        ),
    ):
        runs.save(layout, rec)
    portfolios.Store(reference_portfolio.standing_root(layout)).save(
        _pf("clo", "CLO", "clo", "Acme")
    )
    for rf, nm, brw in (("run-acme-2", "Fund A", "Acme"), ("run-beta-1", "Fund B", "Beta Corp")):
        reference_portfolio.run_store(layout, rf).save(_pf(fk, nm, "custom", brw))


def test_empty_cp8_and_cp8_qualifiers_and_filters() -> None:
    with TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as root_name:
        layout = Layout(Path(root_name).resolve())
        deps = CompanionDeps(layout)
        _seed(layout, cp8=False)
        empty = build_signal_companions(LOCAL, deps)
        assert empty["runChanges"] == [] and empty["covenantFlaggedIssuers"] == ["acme", "beta"]
        st_keys = {p["key"] for p in empty["portfolios"] if p["portfolioScope"] == "standing"}
        assert st_keys == {"clo", "lvln", "jnk"}
        _seed(layout, cp8=True)
        payload = build_signal_companions(LOCAL, deps)
        assert [r["issuerKey"] for r in payload["runChanges"]] == ["acme", "beta", "gamma"]
        acme, beta, gamma = payload["runChanges"]
        kf = " ".join(acme["keyFindings"])
        assert "CP-10" in kf and "CP-BACKSTOP" in kf
        assert "CP-2" not in json.dumps(payload) and "10k.pdf" not in json.dumps(payload)
        assert gamma["issuerName"] == "Gamma Corp"
        quals = "\n".join(acme["qualifiers"])
        assert "Restated EBITDA for CP-10." in quals
        assert acme["overflowCount"] == 3 and "Explicit module subset selection" in quals
        assert "Cross-pathway comparison: Lite credit assessment (2026-03-31)" in quals
        assert "Earlier run in earlier format" in quals
        assert "3 older eligible runs are outside" in quals
        assert "Net Lev: Not comparable" in quals
        assert "Net Lev: Same-period analysis change" in quals
        assert "Zero Diff: Same-period analysis change" not in quals
        assert "Gross debt: Not comparable" in quals and "Basis:" not in quals
        assert acme["trajectory"][1]["bottomLine"] == "Credit screening ok."
        assert beta["trajectory"][0]["pathwayLabel"] == "Lite credit assessment"
        by_f = {f["id"]: f["issuerKeys"] for f in payload["covenantQuickFilters"]}
        assert list(by_f) == ["all_flagged", "breached", "tight_headroom", "waiver"]
        assert (by_f["tight_headroom"], by_f["waiver"]) == (["beta"], ["acme"])
        only_b = build_signal_companions(
            LOCAL, deps, params={"issuerKey": "beta", "covenantFlagged": "true"}
        )
        unflagged = build_signal_companions(LOCAL, deps, params={"covenantFlagged": "false"})
        assert [r["issuerKey"] for r in only_b["runChanges"]] == ["beta"]
        assert [r["issuerKey"] for r in unflagged["runChanges"]] == ["gamma"]
        clo = build_signal_companions(
            LOCAL, deps, params={"portfolioScope": "standing", "portfolioKey": "clo"}
        )
        assert [r["issuerKey"] for r in clo["runChanges"]] == ["acme"]


@contextmanager
def _serving(root: Path, web: Path, accts: Path, *, read_only: bool = False) -> Iterator[Server]:
    acct = accts if not read_only else None
    with make_server(
        root, web=web, environ={}, sign_in=not read_only, accounts_dir=acct, read_only=read_only
    ) as srv:
        t = threading.Thread(target=srv.serve_forever)
        t.start()
        try:
            yield srv
        finally:
            srv.shutdown()
            t.join()


def _http(
    srv: Server,
    req: tuple[str, str],
    *,
    token: str | None = None,
    origin: str | None = None,
    body: bytes | None = None,
) -> tuple[int, dict[str, str], Any]:
    method, path = req
    host = f"127.0.0.1:{srv.server_address[1]}"
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
    try:
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", host)
        conn.putheader("Origin", origin or f"http://{host}")
        if body is not None:
            conn.putheader("Content-Length", str(len(body)))
        if token is not None:
            conn.putheader("Cookie", f"credit_os_session={token}")
        conn.endheaders(body)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", errors="replace")
        hdrs = {k.casefold(): v for k, v in resp.getheaders()}
        return resp.status, hdrs, json.loads(raw) if "json" in hdrs.get("content-type", "") else raw
    finally:
        conn.close()


def _account(
    accts: Path, name: str, role: str = "reader", *, disabled: bool = False
) -> tuple[store.Account, str]:
    db, now = store.open_db(accts), datetime.now(UTC)
    try:
        kw: dict[str, Any] = {"given_name": None, "family_name": None, "now": now}
        tid = "00000000-0000-4000-8000-000000000001"
        acc = legacy_account(
            db, tenant_id=tid, object_id=name, name=name, email=f"{name}@example.org", **kw
        )
        if role != "reader":
            store.set_profile_type(db, acc.id, role)
        tok = sessions.mint_session(db, acc.id, now=now)
        if disabled:
            store.disable_account(db, acc.id)
        fresh = store.account_by_id(db, acc.id)
        assert fresh is not None
        return fresh, tok
    finally:
        db.close()


def test_http_auth_watchlist_and_private_portfolio_isolation(tmp_path: Path) -> None:
    web, accts = tmp_path / "web", tmp_path / "accounts"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text(PAGE, encoding="utf-8")
    user_a, tok_a = _account(accts, "user-a")
    user_b, tok_b = _account(accts, "user-b")
    _, tok_adm = _account(accts, "admin", "admin")
    dis_acc, tok_dis = _account(accts, "disabled", disabled=True)
    wl = WatchlistStore(accts).create(
        user_a, {"name": "A", "kind": "issuers", "items": ["acme"], "shared": False}, now=NOW
    )
    with TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as root_name:
        root = Path(root_name).resolve()
        try:
            build_signal_companions(Principal(dis_acc, "account"), CompanionDeps(Layout(root)))
        except AuthzDenied as exc:
            assert exc.status == 403
        with _serving(root, web, accts, read_only=True) as prev_srv:
            assert _http(prev_srv, ("GET", "/connected/signal/run-changes"))[0] == 404
        with _serving(root, web, accts) as srv:
            _seed(srv.scheduler.layout, owner_a=user_a.id, owner_b=user_b.id)
            ep = "/connected/signal/run-changes"
            assert _http(srv, ("GET", ep))[0] == 401
            assert _http(srv, ("GET", ep), token=tok_dis)[0] in {401, 403}
            assert _http(srv, ("GET", ep), token=tok_a, origin="https://evil.example")[0] == 403
            assert _http(srv, ("GET", "/connected/signal/other"), token=tok_a)[0] == 404
            for meth in ("POST", "DELETE"):
                st, hdrs, _ = _http(srv, (meth, ep), token=tok_a, body=b"{}")
                assert (st, hdrs.get("allow")) == (405, "GET")
            assert _http(srv, ("PUT", ep), token=tok_a, body=b"{}")[0] == 501
            bads = (
                f"?watchlistId={wl['id']}&portfolioScope=standing",
                "?bogus=1",
                "?covenantFlagged=maybe",
                "?issuerKey=%ZZ",
                "?issuerKey=%FF",
                "#frag",
                "?portfolioKey=clo",
                "?runFolder=run-acme-2",
                "?portfolioScope=standing&portfolioKey=clo&runFolder=run-acme-2",
                "?portfolioScope=run&portfolioKey=custom",
            )
            assert all(_http(srv, ("GET", ep + b), token=tok_a)[0] == 400 for b in bads)
            assert _http(srv, ("GET", ep), token=tok_a, body=b"x")[0] == 400
            st, _, data_a = _http(srv, ("GET", ep), token=tok_a)
            run_pfs = {p["runFolder"] for p in data_a["portfolios"] if p["portfolioScope"] == "run"}
            assert st == 200 and run_pfs == {"run-acme-2"}
            st_wl, _, d_wl = _http(srv, ("GET", f"{ep}?watchlistId={wl['id']}"), token=tok_a)
            assert st_wl == 200 and [r["issuerKey"] for r in d_wl["runChanges"]] == ["acme"]
            assert _http(srv, ("GET", f"{ep}?watchlistId={wl['id']}"), token=tok_b)[0] == 404
            rk = reference_portfolio.KEY
            fq = f"{ep}?portfolioScope=run&portfolioKey={rk}&runFolder=run-acme-2"
            assert _http(srv, ("GET", fq), token=tok_a)[0] == 200
            assert _http(srv, ("GET", fq), token=tok_b)[0] == 404
            assert _http(srv, ("GET", fq), token=tok_adm)[0] == 404


def test_pinned_rv_tranche_portfolio_and_instrument_watchlist(tmp_path: Path) -> None:
    layout, accts = Layout(tmp_path / "app"), tmp_path / "accounts"
    _seed(layout, cp8=True, owner_a=1)
    user_a, _ = _account(accts, "user-a")
    wls = WatchlistStore(accts)
    wl_cfg = {"name": "RV", "kind": "instruments", "items": ["SYN01SXS88NT"], "shared": False}
    iwl = wls.create(user_a, wl_cfg, now=NOW)
    pos = (portfolios.Position(2, figi="SYN01SXS88NT"),)
    pf = portfolios.Portfolio("clo", "CLO", "clo", NOW.date(), NOW.astimezone(UTC), (), pos)
    portfolios.Store(reference_portfolio.standing_root(layout)).save(pf)
    desk = market.Desk(tmp_path / "desk", lambda: NOW)
    with closing(desk):
        desk.configure(market.Options(str(build_rv_book(tmp_path / "rv.xlsx")), enabled=True))
        desk.refresh_due()
        pin = MarketIssuer("acme", "Amber Field Lux Sarl", "")
        desk.update_pinned_signal_identities((pin,), generation=1)
        deps = CompanionDeps(layout, watchlists=wls, market_desk=desk)
        pr = Principal(user_a, "account")
        for p in (
            {"portfolioScope": "standing", "portfolioKey": "clo"},
            {"watchlistId": iwl["id"]},
        ):
            reply = build_signal_companions(pr, deps, params=p)
            assert reply["scopeIssuerKeys"] == ["acme"]
            assert [r["issuerKey"] for r in reply["runChanges"]] == ["acme"]


def test_signal_companions_uses_sqlite_and_cached_owner_lookup_and_fails_closed_when_blocked(
    tmp_path: Path, monkeypatch: Any
) -> None:
    layout = Layout(tmp_path / "app")
    _seed(layout, cp8=True, owner_a=10, owner_b=20)
    data_path = layout.engine / "library" / "data.js"
    snap = json.loads(data_path.read_text(encoding="utf-8").split("=", 1)[1].rstrip(";\n"))
    ws = snap["workspace"]
    writes: list[library_store.RunWrite] = []
    for entry in snap["catalogue"]["real"]:
        folder = entry["id"]
        rec = ws["runs"][folder]
        outs = {k: v for k, v in ws["outputs"].items() if v.get("run") == folder}
        hashes = {v["sha256"] for v in outs.values()}
        hoffs = {k: v for k, v in ws["handoffs"].items() if k in hashes}
        row: library_store.RunRow = {
            "folder": folder,
            "run_key": folder,
            "run_id": folder,
            "issuer_key": rec["issuerKey"],
            "issuer_name": entry["name"],
            "as_of": entry["date"],
            "pathway": rec["pathway"],
            "publication_verified": int(bool(rec["publicationVerified"])),
            "latest": 1,
            "delivery_sha256": "1" * 64,
            "workflow_sha256": "2" * 64,
            "completion_sha256": "3" * 64,
            "run_fingerprint_sha256": "4" * 64,
            "catalogue_json": json.dumps(entry),
            "run_summary_json": json.dumps(
                {k: v for k, v in rec.items() if k not in {"modules", "evidence"}}
            ),
            "not_assessable_json": "[]",
            "delivered_with_gaps_json": "[]",
            "updated_at": "0",
        }
        writes.append(
            library_store.RunWrite(
                row,
                {"run": rec, "outputs": outs, "handoffs": hoffs, "inputs": {}, "chips": {}},
            )
        )
    with closing(library_store.open_db(layout.engine / "library", create=True)) as db:
        library_store.rebuild_atomic(db, runs=writes, meta_updates={})

    deps = CompanionDeps(layout)
    expected = build_signal_companions(LOCAL, deps)
    data_path.unlink()

    def forbid_data_js(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("data.js path should not be opened when library.db exists")

    monkeypatch.setattr(admission, "published", forbid_data_js)
    warm = build_signal_companions(LOCAL, deps)
    assert warm == expected

    def forbid_reparse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("warm request should use stat-validated admission cache")

    monkeypatch.setattr(runs, "_load", forbid_reparse)
    monkeypatch.setattr(admission, "_decode_record", forbid_reparse)
    assert build_signal_companions(LOCAL, deps) == expected

    # Blocked scheduler state must fail closed with empty runs and publicationLoaded=False.
    layout.state.rename(layout.engine / "moved-state")
    layout.state.write_text("not a dir", encoding="utf-8")
    blocked_pub = signal_companions._publication(layout)
    assert blocked_pub["publicationLoaded"] is False
    assert blocked_pub["workspace"]["runs"] == {}
    blocked = build_signal_companions(LOCAL, deps)
    assert blocked["runChanges"] == []
    assert blocked["covenantFlaggedIssuers"] == []


def test_symlinked_library_db_raises_library_store_error_not_400(tmp_path: Path) -> None:
    web, accts = tmp_path / "web", tmp_path / "accounts"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text(PAGE, encoding="utf-8")
    user_a, tok_a = _account(accts, "user-a")
    with TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as root_name:
        root = Path(root_name).resolve()
        layout = Layout(root)
        lib = layout.engine / "library"
        lib.mkdir(parents=True)
        (tmp_path / "outside.db").write_bytes(b"outside")
        library_store.db_path(lib).symlink_to(tmp_path / "outside.db")

        class _Headers:
            def get_all(self, _name: str) -> None:
                return None

        class _DummyHandler:
            command = "GET"
            headers = _Headers()

        with pytest.raises(library_store.LibraryStoreError):
            signal_companions.reply(
                _DummyHandler(),  # type: ignore[arg-type]
                urlsplit("/connected/signal/run-changes"),
                Principal(user_a, "account"),
                CompanionDeps(layout),
            )
        with _serving(root, web, accts) as srv:
            status, _, body = _http(srv, ("GET", "/connected/signal/run-changes"), token=tok_a)
            assert status == 500
            assert str(root) not in json.dumps(body)
            assert "library.db" not in json.dumps(body)
