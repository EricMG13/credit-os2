"""Causal tests for S1.3a-2a CP-OS live Signal authority and unified leak guard."""

import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from test_weblookup import FakeNet

from deploy_vii.contracts import Run
from deploy_workflow import handoff_contract, run_events
from deploy_workflow.model import adapter, configs, handoff, turn
from deploy_workflow.model.record import CallRecord
from deploy_workflow.owners import cpos
from deploy_workflow.research import plan, weblookup, websearch
from deploy_workflow.signal import store

hc, hm, tr, wl = handoff_contract, handoff, turn, weblookup
CUTOFF, Turn = date(2025, 6, 30), tr.Turn
PUB, FETCH, _V = "2025-05-10T12:00:00Z", "2025-05-10T12:05:00Z", "vendor-email://csmail.com"
_M = configs.CONFIGS["copilot-sol-medium"].model
_MD = "## Request\nS.\n\n## Sources\n| N | D |\n|---|---|\n| A | 2025-05-10 |\n\n"
_MD += "## Findings\nB.\n\n## Calculations\nN.\n\n## Gaps\nN.\n\n## Next module\nGo.\n"


class _Ad:
    config_id, ruling = "copilot-sol-medium", Path("synthetic")

    def __init__(self, fn: Any) -> None:
        self.fn, self.calls = fn, []

    def complete(self, r: tr.TurnRequest, **kw: Any) -> adapter.AdapterReply:
        self.calls.append(kw["call_index"])
        return self.fn(r, kw["call_index"], kw["reservation_id"])


def _ok(*calls: tr.ToolCall, text: str = "", raw: bytes | None = None) -> Any:
    u, m = tr.Usage(input_tokens=100, output_tokens=50), Decimal("0.05")
    t = Turn(text, calls, u, "tool_use" if calls else "end", _M, "r1", 200, m)
    return adapter.AdapterReply("ok", t, raw, 200, None, 1.0, 1.0, 2.0, usage=u, billed_usd=m)


def _task() -> hc.HandoffTask:
    kw: dict[str, Any] = {"issuer_name": "N", "as_of": CUTOFF, "case_kind": "public"}
    r = Run(run_id="r1", issuer_id="NBH", pathway="credit_snapshot", **kw)
    return hc.HandoffTask(
        r, "CP-DR", b"I\n<!-- METHOD_MARK -->\nTDR.6", {"d.txt": b"B."}, {}, 1, ()
    )


def _rt(root: Path, env: dict[str, str] | None = None) -> tuple[FakeNet, wl.Runtime]:
    n, e = FakeNet(), env or {"SEC_EDGAR_USER_AGENT": "a@b.c"}
    ss = cpos.make_signal_story_search(root)
    return n, wl.Runtime(n.resolver, n.connect, env=e, signal_search=ss)


def _seed(root: Path) -> tuple[Path, dict[str, int], str]:
    km = {"ve": "vendor_email", "nw": "news", "rg": "regulator", "fl": "filing", "mk": "market"}
    sp = "v_ok|ve|1|1|Desk cov|ok 412.5m;v_noex|ve|1|0|NoEx|secret_v_tok;v_noai|ve|0|1|NoAI|no;"
    sp += "n_ok|nw|1|1|News|open summary;r_ok|rg|1|1|Reg|reg;f_ok|fl|0|1|8-K|secret_f_tok;"
    sp += "m_bad|mk|0|1|Market|market;p_bad|nw|1|1|Paused|paused"
    us = {"v_ok": _V, "n_ok": "https://ft.com/rss", "f_ok": "https://sec.gov/edgar/1"}
    with closing(store.open_db(root)) as db:
        ids, srcs, sts = {}, [], []
        for i, ln in enumerate(sp.split(";"), 1):
            k, ks, ai, ex, ti, sm = ln.split("|")
            ids[k], ve, st = i, ks == "ve", ("paused" if k == "p_bad" else "approved")
            dp = f"https://www.creditsights.com/{k}" if ve else None
            lk = f"https://{'p' if ve else 'e'}.org/{k}"
            srcs.append((i, k, km[ks], us.get(k, f"https://{k}.ex"), st, PUB, int(ex), int(ai)))
            sts.append((i, f"Alpha {ti}", lk, k, k, PUB, FETCH, sm, dp, int(not ve)))
        c1 = "id,name,kind,url,state,proposed_by,created_at,shared_excerpt_permitted,ai_permitted"
        c2 = "source_id,title,link,link_key,title_key,published_at,fetched_at,summary,"
        q2 = f"INSERT INTO stories({c2}display_only_url,fetch_eligible) VALUES(?,?,?,?,?,?,?,?,?,?)"
        with db:
            db.executemany(f"INSERT INTO sources({c1}) VALUES(?,?,?,?,?,'o',?,?,?)", srcs)
            db.executemany(q2, sts)
        sid = str(db.execute("SELECT value FROM meta WHERE key='store_id'").fetchone()[0])
    return root / "signal" / "signal.db", ids, sid


def _upd(db: Path, sql: str, *args: Any) -> Path:
    with closing(sqlite3.connect(db)) as c, c:
        c.execute(sql, args) if args else c.executescript(sql)
    return db


def _rev_err(pat: str | None, fn: Any, *args: Any) -> None:
    with pytest.raises(hc.SignalAuthorityRevoked, match=pat):
        fn(*args)


def test_signal_rows_from_db_filtering_legacy_and_story_guards(tmp_path: Path) -> None:
    db, ids, sid = _seed(tmp_path)
    rf = cpos._signal_rows_from_db
    by = {r["source_id"]: r for r in rf(db, "Alpha", CUTOFF, 20)}
    assert set(by) == {ids[k] for k in ("v_ok", "v_noex", "n_ok", "r_ok", "f_ok")}
    vo, vn, fo = by[ids["v_ok"]], by[ids["v_noex"]], by[ids["f_ok"]]
    assert vo["link"] == "" == vn["summary"] == fo["summary"] and vo["fetch_eligible"] == 0
    assert vo["used_excerpt"] and vo["signal_store_id"] == sid
    assert by[ids["n_ok"]]["fetch_eligible"] == 1 and not (vn["used_excerpt"] or fo["used_excerpt"])
    assert not (rf(db, "secret_v_tok", CUTOFF, 10) or rf(db, "secret_f_tok", CUTOFF, 10))
    _upd(db, "UPDATE stories SET fetch_eligible=0 WHERE source_id=?", ids["n_ok"])
    _upd(db, "UPDATE stories SET display_only_url='https://x' WHERE source_id=?", ids["r_ok"])
    b2 = {r["source_id"]: r for r in rf(db, "Alpha", CUTOFF, 20)}
    assert not any(b2[ids[k]]["link"] or b2[ids[k]]["fetch_eligible"] for k in ("n_ok", "r_ok"))
    _upd(db, "DROP TABLE stories_fts;")
    assert not (rf(db, "secret_v_tok", CUTOFF, 10) or rf(db, "secret_f_tok", CUTOFF, 10))
    assert {r["source_id"] for r in rf(db, "NoEx", CUTOFF, 10)} == {ids["v_noex"]}
    assert rf(_upd(db, "DELETE FROM meta WHERE key='store_id';"), "Alpha", CUTOFF, 10) == []
    leg = _upd(
        tmp_path / "leg.db",
        "CREATE TABLE sources(id INT,name TEXT,kind TEXT,state TEXT);CREATE TABLE stories(id INT,"
        "source_id INT,title TEXT,link TEXT,published_at TEXT,summary TEXT);INSERT INTO sources "
        "VALUES(1,'F','filing','approved'),(2,'M','market','approved');INSERT INTO stories "
        "VALUES(1,1,'Alpha 8K','','2025-05-01','f_tok'),(2,2,'Alpha M','','2025-05-01','m');",
    )
    assert len(rows := rf(leg, "Alpha", CUTOFF, 10)) == 1 and rows[0]["summary"] == ""
    assert not rf(leg, "f_tok", CUTOFF, 10)
    assert (
        rf(
            _upd(leg, "INSERT INTO sources VALUES(4,'V','VENDOR_EMAIL','approved');"),
            "Alpha",
            CUTOFF,
            10,
        )
        == []
    )


def test_verify_signal_authority_union_epochs_and_null_guards(tmp_path: Path) -> None:
    cpos.verify_signal_authority(tmp_path / "absent.db", hc.AdmittedSignalSet())
    db, ids, sid = _seed(tmp_path)
    it, aset = hc.AdmittedSignalItem, hc.AdmittedSignalSet
    v = it(ids["v_ok"], "vendor_email", _V, True, 1, 1)
    n = it(ids["n_ok"], "news", "https://ft.com/rss", True, 1, 1)
    f_it = it(ids["f_ok"], "filing", "https://sec.gov/edgar/1", False, 1, 1)
    cpos.verify_signal_authority(db, adm := aset(sid, (v, n, f_it)))
    for s1, s2 in ((sid, None), (None, sid), (sid, "x")):
        _rev_err("signal_store_id_mismatch", aset(s1, (v,)).union, aset(s2, (n,)))
    for b_set, pat in (
        (aset(None, (v,)), "signal_store_id_missing"),
        (aset("0" * 16, (v,)), "signal_store_mismatch"),
        (aset(sid, (replace(f_it, used_excerpt=True),)), "filing"),
        (aset(sid, (replace(n, source_url="https://other.com/rss"),)), "revoked"),
        (aset(sid, (replace(n, source_id=999999),)), "source_missing"),
    ):
        _rev_err(pat, cpos.verify_signal_authority, db, b_set)
    sp = "ai_permitted=0|n_ok|ai_revoked;ai_permitted=1,ai_epoch=2|n_ok|ai_revoked;"
    sp += "shared_excerpt_permitted=0|v_ok|excerpt_revoked;shared_excerpt_permitted=1,"
    sp += "excerpt_epoch=2|v_ok|excerpt_revoked;state='paused'|v_ok|source_revoked"
    for upd, k, m in (x.split("|") for x in sp.split(";")):
        _upd(db, f"UPDATE sources SET {upd} WHERE id=?", ids[k])
        _rev_err(m, cpos.verify_signal_authority, db, adm)
    ns = (
        "CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT);CREATE TABLE sources(id INT,state TEXT,"
        "kind TEXT,url TEXT,ai_permitted INT,shared_excerpt_permitted INT,ai_epoch INT,"
        "excerpt_epoch INT);INSERT INTO meta VALUES('store_id','s');"
        "INSERT INTO sources VALUES(1,'approved','news','https://x',NULL,1,1,1);"
    )
    nd, n1 = _upd(tmp_path / "null.db", ns), replace(n, source_id=1, source_url="https://x")
    _rev_err("signal_ai_revoked", cpos.verify_signal_authority, nd, aset("s", (n1,)))


def test_weblookup_and_module_tools_leak_guard(tmp_path: Path) -> None:
    _seed(tmp_path)
    net, rt = _rt(tmp_path, {websearch.SEARCH_API_KEY_ENV: "k", "SEC_EDGAR_USER_AGENT": "a@b.c"})
    lk = wl.WebLookup(wl.RunScope(tmp_path / "web", CUTOFF, "CP-DR"), rt)
    r0 = lk.signal_search("Alpha", limit=10)
    assert not isinstance(r0, wl.Refused) and "https://p.org/v_ok" not in r0.urls
    assert "creditsights.com" not in r0.summary and not lk.is_discovered("https://p.org/v_ok")
    row = {"title": "T", "source": "S", "published_at": "2025-05-01", "source_kind": "vendor_email"}
    assert "HID" not in wl._signal_rows([row | {"summary": "HID", "link": ""}], CUTOFF, 10)[0][0]
    ver, sc = cpos.make_signal_authority_verifier(tmp_path), websearch.WebSearchClient(rt, CUTOFF)
    kw: dict[str, Any] = {"lookup": lk, "lookup_dir": tmp_path / "web", "search_client": sc}
    mt_args = (_task(), tmp_path, lambda _t, _r: ())
    tools = hm.ModuleTools(*mt_args, **kw, signal_authority_verifier=ver)
    assert "Alpha Desk" in tools.signal_search("Desk") and tools.admitted_signal.items
    cs = "https://www.creditsights.com/doc"
    for bad in ("BL1234567", "a@b.com", cs, "MNPI note", "Alpha Desk cov", "412.5"):
        for fn in (tools.web_search, tools.sec_efts_search, tools.sec_company_search):
            assert fn(bad).startswith("ERROR: QUERY_BLOCKED_LEAK:")
        assert tools.fetch_page(f"https://news.example.org/q?v={bad}").startswith("ERROR: QUERY_")
    assert net.requests == []
    nv = hm.ModuleTools(*mt_args, **kw)
    nv.signal_search("Desk")
    _rev_err("signal_authority_verifier_missing", nv.write_handoff, _MD)


def _chk_site(s: str, root: Path, ex: hm.HandoffExecutor, fails: list[Any], sp: list[int]) -> None:
    md = next((root / "live" / "modules").iterdir())
    evs = run_events.read_events(root / "events" / run_events.EVENTS)
    calls: Any = getattr(ex.adapter, "calls", [])
    if s in ("site_a", "site_b"):
        assert [
            e["turn"] for e in evs if e["event"] == ("turn" if s == "site_a" else "turn_not_sent")
        ] == [1]
        assert calls == ([0] if s == "site_a" else [])
        assert (not (md / "1.request.json").exists()) if s == "site_a" else not ex.budget.reserved
        return
    r = json.loads((md / "1.response.json").read_text("utf-8"))
    if s == "t_draft":
        assert sp == [1, 0] and "turn" in r
        assert not ((md / "depth_pushback.draft.md").exists() or (md / "1.draft.md").exists())
        return
    assert set(r) == {"kind", "reservation_id", "error_class"}
    ct = (root / "live" / "calls.jsonl").read_text("utf-8")
    assert ex.budget.spent > 0 and not list((root / "live" / "raw").glob("*"))
    assert "SECRET" not in ct and "revoked_after_dispatch" in ct and "turn" not in r
    assert r["kind"] == "revoked_after_dispatch" and (s != "t_reply" or len(fails) == 1)
    assert r["error_class"] == "signal_authority_revoked"


@pytest.mark.parametrize("site", ["site_a", "site_b", "t_reply", "t_draft", "t_reply_keyref"])
def test_runtime_authority_sites(tmp_path: Path, site: str, monkeypatch: Any) -> None:
    root, db, ids, sid = tmp_path / site, *_seed(tmp_path / site)
    _, rt = _rt(root)
    fails: list[BaseException] = []
    ev, tk, spies = root / "events", replace(_task(), failed=fails.append), [0, 0]
    w1 = tr.ToolCall("w1", "write_handoff", {"markdown": _MD})

    def _rev() -> None:
        _upd(db, "UPDATE sources SET ai_permitted=0 WHERE id=?", ids["v_ok"])

    def handler(_r: tr.TurnRequest, idx: int, _rid: str) -> adapter.AdapterReply:
        if site == "site_b" or (site == "t_draft" and idx == 1):
            return _ok(w1)
        if site in ("t_reply", "t_reply_keyref") and idx == 1:
            _rev()
            if site == "t_reply":
                return _ok(w1, text="SECRET", raw=b"RAW")
            kr = {"message": "SECRET_REFLECTED"}
            return adapter.AdapterReply(
                "sent_known", None, b"RAW", 400, "KeyReflected", 1, 1, 2, **kr
            )
        return _ok(tr.ToolCall("s1", "signal_search", {"query": "Desk"}))

    ver = cpos.make_signal_authority_verifier(root)
    kw: dict[str, Any] = {"adapter": _Ad(handler), "cap_usd": Decimal(10), "events": ev}
    kw |= {"web_lookup": "on", "host_web_search": True, "lookup_cutoff": CUTOFF}
    kw |= {"check": lambda _t, _r: (), "lookup_runtime": rt, "signal_authority_verifier": ver}
    ex = hm.HandoffExecutor(root / "live", **kw)
    orig_i, orig_d, orig_e = ex._init_module_tools, ex._dispatch_look, ex._execute_turn_tools
    if site == "site_a":
        monkeypatch.setattr(ex, "_execute_turn_tools", lambda *a: (orig_e(*a), _rev())[0])
    elif site == "site_b":
        adm = hc.AdmittedSignalSet(
            sid, (hc.AdmittedSignalItem(ids["v_ok"], "vendor_email", _V, True, 1, 1),)
        )

        def init_b(t: hc.HandoffTask, f: Path) -> hm.ModuleTools:
            ex.admitted_signal_set = adm
            return orig_i(t, f)

        monkeypatch.setattr(ex, "_init_module_tools", init_b)
        monkeypatch.setattr(ex, "_dispatch_look", lambda *a: (_rev(), orig_d(*a))[1])
    elif site == "t_draft":
        orig_wh = hm.ModuleTools.write_handoff

        def init_d(t: hc.HandoffTask, f: Path) -> hm.ModuleTools:
            mt = orig_i(t, f)
            mt.depth_tracker = plan.DepthTracker.load(f, require_peers=False)
            monkeypatch.setattr(mt, "_depth_pushback", lambda _m: spies.__setitem__(1, 1) or None)
            return mt

        def wh_d(mt: Any, markdown: str) -> str:
            spies[0] = 1
            _rev()
            return orig_wh(mt, markdown)

        monkeypatch.setattr(ex, "_init_module_tools", init_d)
        monkeypatch.setattr(hm.ModuleTools, "write_handoff", wh_d)
    _rev_err(None, ex, tk)
    _chk_site(site, root, ex, fails, spies)


def test_parallel_width_two_signal_authority_revoked_is_primary_failure(tmp_path: Path) -> None:
    (tmp_path / "i.md").write_bytes(b"Do.")
    (tmp_path / "s.txt").write_bytes(b"Src.")
    ih, sh = hashlib.sha256(b"Do.").hexdigest(), hashlib.sha256(b"Src.").hexdigest()
    rd: dict[str, Any] = {
        "run_id": "r1",
        "issuer_id": "ACME",
        "issuer_name": "Acme",
        "as_of": "2025-06-30",
        "case_kind": "public",
        "pathway": "credit_snapshot",
        "requested_modules": list(cpos.PUBLIC_S1A_MODULES),
    }
    p = {
        "execution": "retained-response-replay",
        "run": rd,
        "instructions": {
            k: {"path": "i.md", "sha256": ih} for k in ("CP-0", "CP-1", "CP-1A", "CP-2")
        },
        "sources": {"s.txt": {"path": "s.txt", "sha256": sh}},
        "provider_cap_usd": "0",
        "max_attempts": 1,
    }
    (m := tmp_path / "m.json").write_text(json.dumps(p), encoding="utf-8")

    def ex_fn(t: hc.HandoffTask) -> bytes:
        if t.module_id == "CP-1":
            raise hc.SignalAuthorityRevoked("signal_ai_revoked")
        return _MD.encode()

    with pytest.raises(hc.SignalAuthorityRevoked) as raised:
        cpos.run_handoffs(m, tmp_path / "run", execute=ex_fn, check=lambda _t, _r: (), width=2)
    assert run_events.stop_reason(raised.value) == "signal_authority_revoked"


def test_post_settlement_authority_read_error_keeps_non_content_call_record(
    tmp_path: Path,
) -> None:
    calls = 0

    def verify(_admitted: hc.AdmittedSignalSet) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("authority database read failed")

    source = hc.AdmittedSignalItem(1, "news", "https://example.test/story", False, 1, 1)
    ex = hm.HandoffExecutor(
        tmp_path / "live",
        adapter=_Ad(
            lambda _request, _index, _reservation: _ok(text="SECRET_REPLY", raw=b"RAW_REPLY")
        ),
        cap_usd=Decimal(10),
        check=lambda _task, _response: (),
        signal_authority_verifier=verify,
    )
    ex.admitted_signal_set = hc.AdmittedSignalSet("synthetic-store", (source,))
    folder = tmp_path / "live" / "module"
    folder.mkdir()
    request = tr.TurnRequest((tr.Message("user", "Proceed."),), (), 100, "medium")

    with pytest.raises(OSError, match="authority database read failed"):
        ex._turn(_task(), folder, "0" * 64, 0, request)

    [record] = [
        json.loads(line) for line in (tmp_path / "live" / "calls.jsonl").read_text().splitlines()
    ]
    assert record["error_class"] == "OSError"
    assert record["error"] == "signal_authority_verification_failed: OSError"
    assert record["tool_calls"] == []
    assert record["settled_usd"] == "0.05"
    assert not (folder / "0.response.json").exists()
    assert not (tmp_path / "live" / "raw").exists()
    assert "SECRET_REPLY" not in json.dumps(record) and "RAW_REPLY" not in json.dumps(record)


def test_revocation_stub_write_error_keeps_revocation_and_call_record(
    tmp_path: Path, monkeypatch: Any
) -> None:
    calls = 0
    notified: list[Exception] = []

    def verify(_admitted: hc.AdmittedSignalSet) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise hc.SignalAuthorityRevoked("signal_ai_revoked")

    source = hc.AdmittedSignalItem(1, "news", "https://example.test/story", False, 1, 1)

    def completed_reply(_request: tr.TurnRequest, _index: int, _reservation: str) -> Any:
        compact = tr.Compaction(
            "complete",
            attempt_id="UNSAFE_COMPACTION_ID",
            tokens_before=12,
            tokens_after=6,
            token_limit=32,
            success=True,
            usd=Decimal("0.01"),
            usage_reported=True,
            request_count=1,
        )
        return replace(_ok(text="SECRET_REPLY", raw=b"RAW_REPLY"), compactions=(compact,))

    ex = hm.HandoffExecutor(
        tmp_path / "live",
        adapter=_Ad(completed_reply),
        cap_usd=Decimal(10),
        check=lambda _task, _response: (),
        signal_authority_verifier=verify,
    )
    ex.admitted_signal_set = hc.AdmittedSignalSet("synthetic-store", (source,))
    folder = tmp_path / "live" / "module"
    folder.mkdir()
    request = tr.TurnRequest((tr.Message("user", "Proceed."),), (), 100, "medium")
    real_put = hm._put

    def report(error: Exception) -> None:
        notified.append(error)
        raise OSError("private notification diagnostic")

    def fail_response_write(path: Path, content: bytes) -> None:
        if path.name == "0.response.json":
            assert len(notified) == 1 and isinstance(notified[0], hc.SignalAuthorityRevoked)
            raise OSError("response storage unavailable")
        real_put(path, content)

    monkeypatch.setattr(hm, "_put", fail_response_write)
    with pytest.raises(hc.SignalAuthorityRevoked, match="signal_ai_revoked") as raised:
        ex._turn(replace(_task(), failed=report), folder, "0" * 64, 0, request)

    [record] = [
        json.loads(line) for line in (tmp_path / "live" / "calls.jsonl").read_text().splitlines()
    ]
    assert record["error_class"] == "signal_authority_revoked"
    assert record["error"] == "revoked_after_dispatch"
    assert record["tool_calls"] == []
    call = CallRecord.model_validate_json(json.dumps(record))
    assert call.settled_usd == Decimal("0.06") and call.own_usd == Decimal("0.05")
    assert record["compactions"][0]["usd"] == "0.01"
    assert record["compactions"][0]["attempt_id"] is None
    assert any(
        "revoked response stub was not written: OSError" in note for note in raised.value.__notes__
    )
    assert notified == [raised.value]
    assert any("notification" in note and "OSError" in note for note in raised.value.__notes__)
    assert all("private notification" not in note for note in raised.value.__notes__)
    assert not (folder / "0.response.json").exists()
    assert not (tmp_path / "live" / "raw").exists()
    assert "SECRET_REPLY" not in json.dumps(record) and "RAW_REPLY" not in json.dumps(record)
    assert "UNSAFE_COMPACTION_ID" not in json.dumps(record)
