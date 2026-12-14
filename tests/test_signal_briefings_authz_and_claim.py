"""BriefingClaim ledger binding, daily quotas, v11->v12 upgrade, and full briefings authz."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from account_fixtures import account as value_account

from deploy_workflow import reference_portfolios as rp
from deploy_workflow.accounts import store as account_store
from deploy_workflow.accounts.store import Account
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.http_base import Reply
from deploy_workflow.signal import ai_call, ai_ledger, briefings, service, store
from deploy_workflow.signal.routing import Incoming
from react_frontend.signal_host import SignalHost

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
STAMP, CAP, USD, CFG = NOW.isoformat(), Decimal(25), Decimal("0.20"), "copilot-luna-xhigh"
VURL = "vendor-email://spglobal.com"
type _Env = tuple[Path, WatchlistStore, SignalHost]
type _D = dict[str, Any]


def _acct(aid: int, role: str, name: str) -> Account:
    return value_account(
        aid, name, f"{name}@x.com", role, tenant_id="t1", given_name=name, created_at=NOW
    )


def _api(h: SignalHost, a: Account, m: str, p: str, d: _D | None = None) -> Reply:
    fn = partial(dict, d or {})
    req = Incoming(m, p, "", a, body=fn, optional_body=fn, scope_provider=h.scope_provider)
    try:
        return service.answer(h.loop.root, h.loop, req)
    except Reply as reply:
        return reply


def _mk(h: SignalHost, a: Account, k: str = "desk_all", r: str = "", v: str = "private") -> str:
    d = {"name": f"B-{k}", "mode": "pulse", "visibility": v, "scope_kind": k, "scope_ref": r}
    return str(_api(h, a, "POST", "/api/briefings", d).body["id"])


def _env(tp: Path, owners: dict[str, int | None] | None = None) -> _Env:
    sig, accts, pfs = tp / "sig", tp / "accts", tp / "pf"
    [p.mkdir() for p in (sig, accts, pfs)]
    accts.chmod(0o700)
    ws, pf = WatchlistStore(accts), rp.Store(pfs)
    pf.save(rp.Portfolio("clo", "CLO", "clo", NOW.date(), NOW, (), (rp.Position(1, "Acme"),)))
    lk = (owners or {}).get
    h = SignalHost(sig, environ={}, watchlist_store=ws, portfolio_store=pf, run_owner_lookup=lk)
    return sig, ws, h


def test_briefing_claim_one_time_rollback_and_daily_quotas(tmp_path: Path) -> None:
    def rsv(db: sqlite3.Connection, owner: str, c: ai_ledger.BriefingClaim | None = None) -> int:
        return ai_ledger.reserve(db, "briefing", CFG, USD, NOW, ruled_cap=CAP, owner=owner, claim=c)

    (tmp_path / "signal").mkdir()
    h11 = store.scripts_hash(11)
    with closing(sqlite3.connect(tmp_path / "signal" / "signal.db")) as raw:
        raw.executescript(
            "CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);"
            + "".join(store.MIGRATIONS[:11])
            + f"INSERT INTO meta VALUES('schema_version','11'),('schema_hash','{h11}');"
            f"INSERT INTO settings VALUES('ai_cap_usd','25','{STAMP}');INSERT INTO ai_usage VALUES"
            f"(1,'stories',NULL,'{CFG}','2026-12','1.00',NULL,'open','wip','{STAMP}',NULL),"
            f"(2,'digest','Alice','{CFG}','2026-12','1.00','0.50','settled','ok','{STAMP}','{STAMP}'),"
            f"(3,'stories',NULL,'{CFG}','2026-12','0.50',NULL,'unknown','lost','{STAMP}',NULL);"
        )
    with closing(store.open_db(tmp_path)) as db:
        m = ai_ledger.totals(db, "2026-12")
        assert (m.spent, m.held) == (Decimal("1.00"), Decimal("1.00"))
        db.executescript(
            f"INSERT INTO briefings VALUES(7,'Alice','P','pulse','private','desk_all','','1M',"
            f"NULL,NULL,'','[]',0,'{STAMP}','{STAMP}');INSERT INTO briefing_runs VALUES"
            f"(11,7,'Alice','claimed','w','{STAMP}',NULL,NULL,NULL,'{STAMP}',NULL);"
        )
        claim = ai_ledger.BriefingClaim(11, "Alice", STAMP)
        db.execute(
            "INSERT INTO digests(id,owner,name,cadence,minute,weekday,month_day,covers_all,"
            "subject,length,points,upcoming,look_ahead_days,period_from,next_run_at,created_at,"
            f"claimed_by,claimed_at) VALUES(1,'Alice','D','daily',0,NULL,NULL,1,'sub','short',"
            f"3,'',0,'{STAMP}','{STAMP}','{STAMP}','manual','{STAMP}')"
        )
        db.commit()
        for p, o, c in (
            ("briefing", "Bob", claim),
            ("digest", "Alice", claim),
            ("briefing", "Alice", ai_ledger.DigestClaim(1, STAMP)),
            ("briefing", "Alice", None),
            ("briefing", "", claim),
            ("briefing", "   ", claim),
            ("digest", "", None),
        ):
            with pytest.raises(store.StoreError):
                ai_ledger.reserve(db, p, CFG, USD, NOW, ruled_cap=CAP, owner=o, claim=c)
        uid = rsv(db, "Alice", claim)
        assert db.execute("SELECT ai_usage_id FROM briefing_runs WHERE id=11").fetchone()[0] == uid
        for c in (claim, ai_ledger.BriefingClaim(9999, "Alice", STAMP)):
            with pytest.raises(ai_ledger.ClaimLost):
                rsv(db, "Alice", c)
        assert db.execute("SELECT COUNT(*) FROM ai_usage").fetchone()[0] == 4
        assert (ai_ledger.briefings_per_day(db), ai_ledger.briefings_per_name(db)) == (50, 5)

        def q_claim(rid: int, owner: str) -> ai_ledger.BriefingClaim:
            with store._write_transaction(db):
                db.execute(
                    "INSERT INTO briefing_runs(id,briefing_id,triggered_by,status,claimed_by,"
                    "claimed_at,created_at) VALUES(?,7,?,'claimed','w',?,?)",
                    (rid, owner, STAMP, STAMP),
                )
            return ai_ledger.BriefingClaim(rid, owner, STAMP)

        for rid in range(20, 24):
            rsv(db, "Alice", q_claim(rid, "Alice"))
        with pytest.raises(ai_ledger.NameFull):
            rsv(db, "Alice", q_claim(24, "Alice"))
        ai_ledger.set_briefings_per_name(db, 60, NOW)
        for idx in range(45):
            rsv(db, f"U{idx // 5}", q_claim(30 + idx, f"U{idx // 5}"))
        with pytest.raises(ai_ledger.Refused, match="most a day allows"):
            rsv(db, "Zed", q_claim(99, "Zed"))
        assert ai_ledger.briefing_calls_on(db, NOW) == 50 and callable(ai_call.call)


def test_full_authz_matrix_real_coverage_authorizer_and_worker_cancel(tmp_path: Path) -> None:
    a, b, adm = _acct(1, "analyst", "Alice"), _acct(2, "reader", "Bob"), _acct(3, "admin", "Admin")
    sig_root, ws, h = _env(tmp_path, {"run-a": a.id})
    base = {"kind": "issuers", "items": ["TDG"]}
    pwl = ws.create(a, {**base, "name": "P", "shared": False}, now=NOW)
    swl = ws.create(a, {**base, "name": "S", "shared": True}, now=NOW)
    pf_id = _mk(h, a, "private_fund", "run-a:custom")
    pw_id = _mk(h, a, "private_watchlist", pwl["id"])
    assert _api(h, adm, "GET", "/api/briefings").body["briefings"] == []
    dk_id = _mk(h, a, "desk_all", "", "shared")
    sw_id = _mk(h, a, "shared_watchlist", swl["id"], "shared")
    pf_d = {"name": "X", "mode": "pulse", "scope_kind": "private_fund", "scope_ref": "run-a:custom"}
    pw_d = {"name": "Y", "mode": "pulse", "scope_kind": "private_watchlist", "scope_ref": pwl["id"]}
    for u, m, p, d, st in (
        (adm, "GET", f"/api/briefings/{pf_id}", None, 404),
        (adm, "POST", f"/api/briefings/{pf_id}/share", {"shared": False}, 404),
        (adm, "POST", f"/api/briefings/{pf_id}/run", None, 404),
        (adm, "POST", "/api/briefings", pf_d, 404),
        (adm, "POST", "/api/briefings", pw_d, 404),
        (a, "POST", "/api/briefings", {**pw_d, "visibility": "shared"}, 400),
        (a, "POST", f"/api/briefings/{pw_id}/share", {"shared": True}, 400),
        (b, "POST", f"/api/briefings/{dk_id}/share", {"shared": False}, 403),
        (adm, "POST", f"/api/briefings/{dk_id}/share", {"shared": True}, 403),
        (adm, "POST", f"/api/briefings/{sw_id}/share", {"shared": False}, 403),
    ):
        assert _api(h, u, m, p, d).status == st
    rep = _api(h, adm, "POST", f"/api/briefings/{dk_id}/share", {"shared": False})
    assert rep.status == 200 and rep.body["visibility"] == "private"
    bob_p = briefings.ScopePrincipal(b.display_name, "reader", account=b)
    assert h.scope_provider.resolve_issuers(bob_p, "shared_watchlist", swl["id"]) == ("TDG",)
    run_id = int(_api(h, b, "POST", f"/api/briefings/{sw_id}/run").body["id"])
    ws.update(a, swl["id"], {**base, "name": "S", "shared": False}, expected_revision=1, now=NOW)
    with closing(store.open_db(sig_root)) as db:
        assert not briefings.authorize_queued_run(db, run_id, bob_p, h.scope_provider, now=NOW)
        row = db.execute("SELECT status,ai_usage_id FROM briefing_runs WHERE id=?", (run_id,))
        assert row.fetchone()[:] == ("cancelled_auth_revoked", None)
        assert db.execute("SELECT COUNT(*) FROM ai_usage").fetchone()[0] == 0
        with pytest.raises(briefings.Missing):
            pa = briefings.ScopePrincipal(a.display_name, "writer", account=a)
            briefings.get_briefing(db, pa, int(sw_id))
    assert _api(h, b, "GET", f"/api/briefings/{sw_id}").status == 404


def test_stored_briefing_vendor_withdrawal_transitions(tmp_path: Path) -> None:
    a, narrative = _acct(1, "analyst", "Alice"), "CONFIDENTIAL_VENDOR_NARRATIVE_XYZ"
    sig_root, _, h = _env(tmp_path)
    bv, bp = _mk(h, a, "shared_portfolio", "clo"), _mk(h, a)
    with closing(store.open_db(sig_root)) as db:
        sid, store_id = store.fresh_id(db, "sources"), str(store.get_meta(db, "store_id"))
        db.executescript(
            "INSERT INTO sources(id,name,kind,url,state,proposed_by,created_at,"
            f"shared_excerpt_permitted,ai_permitted) VALUES('{sid}','V','vendor_email','{VURL}',"
            f"'approved','Alice','{STAMP}',1,1);INSERT INTO briefing_runs(id,briefing_id,"
            "triggered_by,status,result_json,created_at,finished_at) VALUES"
            f"(21,{bv},'Alice','completed','{{\"summary\":\"{narrative}\"}}','{STAMP}','{STAMP}'),"
            f"(22,{bp},'Alice','completed','{{\"summary\":\"PUBLIC_OK\"}}','{STAMP}','{STAMP}'),"
            f"(23,{bv},'Alice','completed','{{\"summary\":\"EXTRA\"}}','{STAMP}','{STAMP}');"
            f"INSERT INTO briefing_run_vendor_refs VALUES(21,'{store_id}','{sid}','{VURL}',1,1,1),"
            f"(23,'{store_id}','{sid}','{VURL}',1,1,1);"
        )
        assert narrative in json.dumps(_api(h, a, "GET", f"/api/briefings/{bv}").body)
        with store._write_transaction(db):
            db.execute("UPDATE briefing_runs SET result_json='{not-json' WHERE id=23")

        for fn in (
            lambda: store.set_source_policy(db, sid, ai_permitted=False),
            lambda: store.set_source_policy(db, sid, ai_permitted=True),
            lambda: store.set_source_policy(db, sid, shared_excerpt_permitted=False),
            lambda: store.set_source_policy(db, sid, shared_excerpt_permitted=True),
            lambda: store.set_source_state(db, sid, "paused"),
            lambda: (db.execute("DELETE FROM sources"), db.commit()),
            lambda: (db.execute("UPDATE meta SET value='x' WHERE key='store_id'"), db.commit()),
        ):
            fn()
            res = _api(h, a, "GET", f"/api/briefings/{bv}").body
            assert narrative not in json.dumps(res) and res["runs"][0]["result"]["withheld"]
            assert narrative not in json.dumps(_api(h, a, "GET", "/api/briefings").body)
        assert "PUBLIC_OK" in json.dumps(_api(h, a, "GET", f"/api/briefings/{bp}").body)


def test_get_briefing_single_read_snapshot_prevents_torn_wal_reads(tmp_path: Path) -> None:
    alice, bob = _acct(1, "analyst", "Alice"), _acct(2, "reader", "Bob")
    sig_root, _, h = _env(tmp_path)
    bid = int(_mk(h, alice, "desk_all", "", "shared"))
    bob_p = briefings.ScopePrincipal("Bob", "reader", account=bob)
    alice_p = briefings.ScopePrincipal("Alice", "writer", account=alice)

    class InterleavingScopeProvider:
        def __init__(self, inner: briefings.ScopeProvider) -> None:
            self._inner, self._done = inner, False

        def can_read(self, p: briefings.ScopePrincipal, kind: str, ref: str) -> bool:
            ok = self._inner.can_read(p, kind, ref)
            if ok and not self._done and p.name == "Bob":
                self._done = True
                with closing(store.open_db(sig_root)) as db2, store._write_transaction(db2):
                    db2.execute("UPDATE briefings SET visibility='private' WHERE id=?", (bid,))
                    db2.execute(
                        "INSERT INTO briefing_runs(id,briefing_id,triggered_by,status,"
                        "result_json,created_at,finished_at) VALUES(99,?,'Alice','completed',"
                        '\'{"secret":"POST_UNSHARE_PRIVATE_RUN"}\',?,?)',
                        (bid, STAMP, STAMP),
                    )
            return ok

        def resolve_issuers(
            self, p: briefings.ScopePrincipal, kind: str, ref: str
        ) -> tuple[str, ...] | None:
            return self._inner.resolve_issuers(p, kind, ref)

    with closing(store.open_db(sig_root)) as db1:
        res_bob = briefings.get_briefing(
            db1, bob_p, bid, InterleavingScopeProvider(h.scope_provider)
        )
        assert "POST_UNSHARE_PRIVATE_RUN" not in json.dumps(res_bob)

        store_a = str(store.get_meta(db1, "store_id"))
        sid = store.fresh_id(db1, "sources")
        with store._write_transaction(db1):
            db1.execute("DELETE FROM briefing_runs")
            db1.execute(
                "INSERT INTO sources(id,name,kind,url,state,proposed_by,created_at,"
                "shared_excerpt_permitted,ai_permitted) VALUES(?,'V','vendor_email',?,"
                "'approved','Alice',?,0,0)",
                (sid, VURL, STAMP),
            )
            db1.execute(
                "INSERT INTO briefing_runs(id,briefing_id,triggered_by,status,result_json,"
                "created_at,finished_at) VALUES(10,?,'Alice','completed',"
                '\'{"summary":"REVOKED_STORE_A_PROSE"}\',?,?)',
                (bid, STAMP, STAMP),
            )
            db1.execute(
                "INSERT INTO briefing_run_vendor_refs VALUES(10,?,?,?,1,1,1)",
                (store_a, sid, VURL),
            )
        swapped = False

        def on_sql(sql: str) -> None:
            nonlocal swapped
            if not swapped and "FROM sources WHERE id=" in sql:
                swapped = True
                with closing(store.open_db(sig_root)) as db2, store._write_transaction(db2):
                    db2.execute("UPDATE meta SET value='bbbbbbbbbbbbbbbb' WHERE key='store_id'")
                    db2.execute(
                        "UPDATE sources SET shared_excerpt_permitted=1,ai_permitted=1,"
                        "ai_epoch=1,excerpt_epoch=1 WHERE id=?",
                        (sid,),
                    )

        db1.set_trace_callback(on_sql)
        res_vendor = briefings.get_briefing(db1, alice_p, bid)
        db1.set_trace_callback(None)
        assert swapped and "REVOKED_STORE_A_PROSE" not in json.dumps(res_vendor)
        assert res_vendor["runs"][0]["withheld"] is True


def test_window_presets_custom_pairing_and_principal_checks(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    alice, bob = _acct(1, "analyst", "Alice"), _acct(2, "reader", "Bob")
    sig_root, _, h = _env(tmp_path)
    ok_custom = _api(
        h,
        alice,
        "POST",
        "/api/briefings",
        {
            "name": "Custom",
            "mode": "pulse",
            "scope_kind": "desk_all",
            "window_preset": "custom",
            "date_from": "2026-10-01",
            "date_to": "2026-12-01",
        },
    )
    assert ok_custom.status == 200 and ok_custom.body["window_preset"] == "custom"
    bad_windows = (
        {"window_preset": "custom"},
        {"window_preset": "custom", "date_from": "2026-10-01"},
        {"window_preset": "custom", "date_to": "2026-12-01"},
        {"window_preset": "custom", "date_from": "2026-12-02", "date_to": "2026-12-01"},
        {"window_preset": "custom", "date_from": "2026-02-30", "date_to": "2026-12-01"},
        {"window_preset": "1M", "date_from": "2026-10-01"},
        {"window_preset": "1M", "date_to": "2026-12-01"},
        {"window_preset": "1M", "date_from": "2026-10-01", "date_to": "2026-12-01"},
    )
    for w in bad_windows:
        r = _api(
            h,
            alice,
            "POST",
            "/api/briefings",
            {"name": "W", "mode": "pulse", "scope_kind": "desk_all", **w},
        )
        assert r.status == 400
    assert not briefings.principal_active(
        briefings.ScopePrincipal("Preview", "reader", None, "preview")
    )
    assert not briefings.principal_active(
        briefings.ScopePrincipal("Alice", "owner", bob, "account")
    )
    assert not briefings.principal_active(
        briefings.ScopePrincipal("Alice", "owner", alice, "account")
    )
    assert not briefings.principal_active(
        briefings.ScopePrincipal("Attacker", "owner", None, "account")
    )

    class FailingPF(rp.Store):
        def load(self, key: str) -> rp.Portfolio:
            raise rp.StoreError("corrupt portfolio file")

    caplog.set_level(logging.WARNING, logger="react_frontend.signal_host")
    broken_sp = h.scope_provider
    broken_sp._pf = FailingPF(tmp_path / "pf")
    assert (
        broken_sp.resolve_issuers(
            briefings.ScopePrincipal("Alice", "writer", alice), "shared_portfolio", "clo"
        )
        == ()
    )
    assert any("portfolio read failed" in m for m in caplog.messages)

    class FailingWL(WatchlistStore):
        def get(self, account: Account, watchlist_id: str) -> dict[str, Any]:
            raise account_store.StoreError("accounts locked")

    broken_sp._wl = FailingWL(tmp_path / "accts")
    assert broken_sp._get_wl(briefings.ScopePrincipal("Alice", "writer", alice), "wl-1") is None
    assert any("watchlist read failed" in m for m in caplog.messages)

    with closing(store.open_db(sig_root)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        bid = int(ok_custom.body["id"])
        with store._write_transaction(db):
            for rid in range(1, 7):
                db.execute(
                    "INSERT INTO briefing_runs(id,briefing_id,triggered_by,status,claimed_by,"
                    "claimed_at,created_at) VALUES(?,?,'Alice','claimed','w',?,?)",
                    (rid, bid, STAMP, STAMP),
                )
        for rid in range(1, 5):
            ai_ledger.reserve(
                db,
                "briefing",
                CFG,
                USD,
                NOW,
                ruled_cap=CAP,
                owner="Alice",
                claim=ai_ledger.BriefingClaim(rid, "Alice", STAMP),
            )
    barrier, out, lock = threading.Barrier(2), [], threading.Lock()

    def race(rid: int) -> None:
        with closing(store.open_db(sig_root)) as conn:
            barrier.wait(timeout=5)
            try:
                ai_ledger.reserve(
                    conn,
                    "briefing",
                    CFG,
                    USD,
                    NOW,
                    ruled_cap=CAP,
                    owner="Alice",
                    claim=ai_ledger.BriefingClaim(rid, "Alice", STAMP),
                )
                with lock:
                    out.append("ok")
            except ai_ledger.NameFull:
                with lock:
                    out.append("full")

    t1, t2 = threading.Thread(target=race, args=(5,)), threading.Thread(target=race, args=(6,))
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)
    assert sorted(out) == ["full", "ok"]
