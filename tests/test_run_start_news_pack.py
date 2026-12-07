"""Tests for free sealed News Pack builder and live-store authority filter."""

from __future__ import annotations

import base64
import io
import json
import sqlite3
import zipfile
from contextlib import closing
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.intel.grounding import IssuerEntity
from deploy_workflow.intel.sanitize import OLE2_MAGIC, QuarantineError
from deploy_workflow.run_start import news_pack as np
from deploy_workflow.signal import store

AS_OF = date(2026, 12, 1)
ENT = IssuerEntity("nbh", "Northbridge Holdings Ltd", aliases=("Northbridge",), tickers=("NBH",))
P_IN, P_FRAC = "2026-11-18T14:00:00Z", "2026-12-01T23:59:59.750000+00:00"
P_AFTER, P_OLD = "2026-12-02T00:00:00Z", "2025-05-01T10:00:00Z"
PORTAL, VE = "https://www.spglobal.com/ratings/en/research/articles/261118", "vendor_email"


def _seed(root: Path, rows: list[str]) -> tuple[dict[str, int], str]:
    q1 = (
        "INSERT INTO sources(id,name,kind,url,state,proposed_by,created_at,"
        "shared_excerpt_permitted,ai_permitted) VALUES(?,?,?,?,?,'o',?,?,?)"
    )
    q2 = (
        "INSERT INTO stories(source_id,title,link,link_key,title_key,published_at,"
        "fetched_at,summary,display_only_url,fetch_eligible) VALUES(?,?,?,?,?,?,?,?,?,?)"
    )
    with closing(store.open_db(root)) as db:
        ids: dict[str, int] = {}
        with db:
            for i, spec in enumerate(rows, 1):
                tag, kd, url, st, ai, ex, pub, tit, sm, dp = spec.split("|")
                ids[tag] = i
                db.execute(q1, (i, f"Src-{tag}", kd, url, st, P_IN, int(ex), int(ai)))
                lk = f"https://ex.org/{tag}"
                db.execute(q2, (i, tit, lk, tag, tag, pub, P_IN, sm, dp or None, int(kd != VE)))
        sid = str(db.execute("SELECT value FROM meta WHERE key='store_id'").fetchone()[0])
    return ids, sid


def _eml(fa: str = "a@client.local", subj: str = "NBH Update", body: str = "Private.") -> bytes:
    return (
        f"From: {fa}\r\nSubject: {subj}\r\nDate: Tue, 01 Dec 2026 10:00:00 +0000\r\n\r\n{body}"
    ).encode()


def _env(eml: bytes, folder: str = "S&P") -> bytes:
    d = {
        "schema": "import_envelope/1",
        "exporter_version": "1",
        "exported_at_utc": "2026-12-01T12:00:00Z",
    }
    return json.dumps(
        {**d, "mailbox_folder": folder, "raw_eml_b64": base64.b64encode(eml).decode("ascii")}
    ).encode()


def test_preview_matching_windows_and_missing_db(tmp_path: Path) -> None:
    assert not (p0 := np.preview_news_pack(None, ENT, AS_OF)).signal_db_available
    assert p0.warning == np.SIGNAL_DB_UNAVAILABLE_WARNING and p0.items == ()
    assert not np.preview_news_pack(tmp_path / "missing", ENT, AS_OF).signal_db_available
    (tmp_path / "bad" / "signal").mkdir(parents=True)
    (tmp_path / "bad" / "signal" / "signal.db").write_bytes(b"corrupt")
    assert not np.preview_news_pack(tmp_path / "bad", ENT, AS_OF).signal_db_available
    rows = [
        f"v1|{VE}|vendor-email://spglobal.com|approved|1|1|{P_IN}|Alert|Northbridge cut|{PORTAL}",
        f"v2|{VE}|vendor-email://moodys.com|approved|1|0|{P_IN}|Generic|Northbridge hide|{PORTAL}",
        f"v3|{VE}|vendor-email://fitchratings.com|approved|1|0|{P_IN}|Northbridge note|H|{PORTAL}",
        f"v4|{VE}|vendor-email://rbccm.com|approved|0|1|{P_IN}|Northbridge off|Body|{PORTAL}",
        f"v5|{VE}|vendor-email://ubs.com|approved|0|1|{P_IN}|Generic|Northbridge body|{PORTAL}",
        f"f1|filing|https://sec.gov/1|approved|0|1|{P_IN}|Form 8-K|Northbridge only sum|",
        f"f2|filing|https://sec.gov/2|approved|0|1|{P_IN}|Northbridge 8-K|Filing prose|",
        f"n1|news|https://ft.com/rss|approved|1|1|{P_FRAC}|Northbridge fractional|Sum|",
        f"n2|news|https://ft.com/after|approved|1|1|{P_AFTER}|Northbridge future|Late|",
        f"n3|news|https://ft.com/old|approved|1|1|{P_OLD}|Northbridge old|Old|",
        f"n4|news|https://ft.com/paused|paused|1|1|{P_IN}|Northbridge paused|Paused|",
        f"m1|market|https://fred.org/1|approved|0|1|{P_IN}|Northbridge market|Market|",
    ]
    _, sid = _seed(tmp_path / "sig", rows)
    pv = np.preview_news_pack(tmp_path / "sig", ENT, AS_OF)
    assert pv.signal_db_available and pv.warning is None and pv.signal_store_id == sid
    bt = {it.title: it for it in pv.items}
    exp = {
        "Alert",
        "Northbridge note",
        "Northbridge off",
        "Northbridge 8-K",
        "Northbridge fractional",
    }
    assert set(bt) == exp
    assert (
        bt["Alert"].used_excerpt
        and bt["Alert"].ai_permitted
        and bt["Alert"].display_only_url == PORTAL
    )
    assert not bt["Northbridge off"].used_excerpt and not bt["Northbridge off"].ai_permitted
    assert bt["Northbridge off"].summary == ""
    s_v4 = np.build_sealed_news_pack(
        pv, deselected_item_ids=[it.id for it in pv.items if it.title != "Northbridge off"]
    )
    assert np.load_sealed_news_pack(s_v4)["selected_items"] == []
    assert bt["Northbridge note"].summary == "" and not bt["Northbridge note"].used_excerpt
    assert bt["Northbridge 8-K"].summary == "" and not bt["Northbridge 8-K"].display_only_url
    assert "Northbridge old" in {
        i.title for i in np.preview_news_pack(tmp_path / "sig", ENT, AS_OF, "2Y").items
    }
    p_fb = np.preview_news_pack(tmp_path / "sig", ENT, AS_OF, "since_prior_run")
    p_pr = np.preview_news_pack(tmp_path / "sig", ENT, AS_OF, "since_prior_run", date(2026, 11, 20))
    assert p_fb.window.disclosure and {i.title for i in p_pr.items} == {"Northbridge fractional"}
    with pytest.raises(ValueError):
        np.preview_news_pack(tmp_path / "sig", ENT, AS_OF, "1W")


def test_run_local_email_sanitization_and_rejections() -> None:
    a1 = np.parse_run_local_email(
        _eml(body="Project Falcon amendment draft"), filename="falcon.eml"
    )
    a2 = np.parse_run_local_email(
        _env(_eml(fa="a@spglobal.com", body="A" * 400)), filename="s.json"
    )
    a3 = np.parse_run_local_email(_eml(subj=f"Read {PORTAL}"), filename="url.eml")
    assert a1.id.startswith("rl-") and "Project Falcon" in a1.protected_prose
    assert a1.item_kind == "run_local_email" and len(a2.summary) == 300 and PORTAL not in a3.subject
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("a.txt", b"zip")
    nest = (
        b"From: a@c.com\r\nMIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary=x\r\n\r\n"
        b"--x\r\nContent-Type: message/rfc822\r\n\r\nhi\r\n--x--\r\n"
    )
    deep_mime = (
        b"From: a@c.com\r\nSubject: Deep\r\nMIME-Version: 1.0\r\n"
        + b"".join(
            f"Content-Type: multipart/mixed; boundary=b{i}\r\n\r\n--b{i}\r\n".encode()
            for i in range(51)
        )
        + b"Content-Type: text/plain\r\n\r\nhi\r\n"
    )
    bad = [
        (OLE2_MAGIC + b"msg", "a.msg", "REJECT_BINARY_MSG"),
        (b"plain", "a.msg", "REJECT_BINARY_MSG"),
        (b"%PDF-1.7", "a.pdf", "REJECT_MALFORMED_ENVELOPE"),
        (b"%PDF-1.7\n1 0 obj", "doc.eml", "REJECT_MALFORMED_ENVELOPE"),
        (buf.getvalue(), "arc.eml", "REJECT_MALFORMED_ENVELOPE"),
        (b"\x00\x01\x02\x03", "bin.eml", "REJECT_MALFORMED_ENVELOPE"),
        (b"headerless plain body", "raw.eml", "REJECT_MALFORMED_ENVELOPE"),
        (
            _env(_eml(fa="a@spglobal.com", subj="", body="[EXTERNAL CONTENT]")),
            "empty.json",
            "REJECT_MALFORMED_ENVELOPE",
        ),
        (deep_mime, "deep.eml", "REJECT_NESTING_DEPTH"),
        (_eml(), "../a.eml", "REJECT_MALFORMED_ENVELOPE"),
        (_eml(), "C:a.eml", "REJECT_MALFORMED_ENVELOPE"),
        (_eml(), "a.eml:ads", "REJECT_MALFORMED_ENVELOPE"),
        (_eml(), ".eml", "REJECT_MALFORMED_ENVELOPE"),
        (_eml(), "a.EML ", "REJECT_MALFORMED_ENVELOPE"),
        (_eml(body="Secret MNPI"), "mnpi.eml", "QUARANTINE_PRIVATE_MARKER"),
        (nest, "nest.eml", "QUARANTINE_NESTED_RFC822"),
        (
            b"From: a@c.com\r\n\r\n" + (b"X" * (np.MAX_RUN_LOCAL_EMAIL_BYTES + 1)),
            "b.eml",
            "REJECT_OVERSIZE_EML",
        ),
        (b"{}" + (b" " * np.MAX_RUN_LOCAL_ENVELOPE_BYTES), "b.json", "REJECT_OVERSIZE_ENVELOPE"),
    ]
    for raw, fn, code in bad:
        with pytest.raises(QuarantineError, match=code):
            np.parse_run_local_email(raw, filename=fn)


def _setup(
    tmp_path: Path,
) -> tuple[dict[str, int], str, dict[str, np.SignalPreviewItem], np.RunLocalEmailItem, bytes]:
    rows = [
        f"v1|{VE}|vendor-email://spglobal.com|approved|1|1|{P_IN}|NBH cut|Vendor 4.85x|{PORTAL}",
        f"vd|{VE}|vendor-email://moodys.com|approved|1|1|{P_IN}|NBH drop|Drop body|{PORTAL}",
        f"n1|news|https://ft.com/rss|approved|1|1|{P_IN}|NBH RSS|Open summary|",
        f"f1|filing|https://sec.gov/1|approved|0|1|{P_IN}|NBH 8-K|Ignored|",
    ]
    ids, sid = _seed(tmp_path / "storeA", rows)
    pv = np.preview_news_pack(tmp_path / "storeA", ENT, AS_OF)
    bt = {it.title: it for it in pv.items}
    loc = np.parse_run_local_email(
        _eml(body="Project Falcon bilateral amendment draft"), filename="f.eml"
    )
    sealed = np.build_sealed_news_pack(
        pv, deselected_item_ids=[bt["NBH drop"].id], run_local_attachments=[loc]
    )
    assert sealed == np.build_sealed_news_pack(
        pv, deselected_item_ids=[bt["NBH drop"].id], run_local_attachments=[loc]
    )
    all_off = np.build_sealed_news_pack(
        pv, deselected_item_ids=[it.id for it in pv.items], run_local_attachments=[loc]
    )
    assert (
        np.load_sealed_news_pack(sealed)["signal_store_id"] == sid
        and np.load_sealed_news_pack(all_off)["signal_store_id"] is None
    )
    return ids, sid, bt, loc, sealed


def test_sealed_pack_store_failures_and_revocation_matrix(tmp_path: Path) -> None:
    _, sid, bt, _, sealed = _setup(tmp_path)
    mv = lambda sub="storeA": np.build_news_pack_model_view(sealed, signal_root=tmp_path / sub)
    res = mv()
    assert {i["title"] for i in res.view["items"]} == {
        "NBH cut",
        "NBH RSS",
        "NBH 8-K",
        "NBH Update",
    }
    assert all(i["id"].startswith("news_pack:") for i in res.view["items"])
    assert (
        PORTAL.encode() not in res.view_bytes and bt["NBH drop"].id.encode() not in res.view_bytes
    )
    bad_ks = (b"ai_epoch", b"excerpt_epoch", b"source_id", b"display_only_url")
    assert not any(k in res.view_bytes for k in bad_ks)
    assert res.admitted_signal.signal_store_id == sid and len(res.admitted_signal.items) == 3
    assert res.run_local_filenames == ("f.eml",)
    pp = "\n".join(res.protected_prose)
    assert "Vendor 4.85x" in pp and "Project Falcon" in pp
    assert mv("no_db").omitted_counts == {"vendor_db_unavailable": 1, "signal_db_unavailable": 2}
    assert [i["title"] for i in mv("no_db").view["items"]] == ["NBH Update"]
    _seed(
        tmp_path / "storeB",
        [f"v1|{VE}|vendor-email://spglobal.com|approved|1|1|{P_IN}|NBH cut|V|{PORTAL}"],
    )
    assert mv("storeB").omitted_counts == {"vendor_store_mismatch": 1, "signal_store_mismatch": 2}
    assert [i["title"] for i in mv("storeB").view["items"]] == ["NBH Update"]


@pytest.mark.parametrize("advance_excerpt_epoch", [False, True])
def test_vendor_story_sealed_without_excerpt_reports_no_redaction(
    tmp_path: Path, advance_excerpt_epoch: bool
) -> None:
    ids, _ = _seed(
        tmp_path,
        [f"v1|{VE}|vendor-email://spglobal.com|approved|1|0|{P_IN}|NBH cut|Vendor body|{PORTAL}"],
    )
    sealed = np.build_sealed_news_pack(np.preview_news_pack(tmp_path, ENT, AS_OF))
    [item] = np.load_sealed_news_pack(sealed)["selected_items"]
    assert item["used_excerpt"] is False
    if advance_excerpt_epoch:
        with closing(store.open_db(tmp_path)) as db:
            store.set_source_policy(db, ids["v1"], shared_excerpt_permitted=True)
            store.set_source_policy(db, ids["v1"], shared_excerpt_permitted=False)
            updated = store.set_source_policy(db, ids["v1"], shared_excerpt_permitted=True)
        assert updated["excerpt_epoch"] != item["excerpt_epoch"]

    result = np.build_news_pack_model_view(sealed, signal_root=tmp_path)
    assert result.redacted_excerpt_counts == result.view["redacted_excerpt_counts"] == {}
    assert result.revocation_events == ()
    assert [(row["title"], row["summary"]) for row in result.view["items"]] == [("NBH cut", "")]


def test_live_revocation_toggles_and_delivery_url(tmp_path: Path) -> None:
    ids, _, bt, loc, sealed = _setup(tmp_path)
    mv = lambda: np.build_news_pack_model_view(sealed, signal_root=tmp_path / "storeA")
    v_sum = lambda: next(i for i in mv().view["items"] if i["title"] == "NBH cut")["summary"]
    with closing(store.open_db(tmp_path / "storeA")) as c:
        store.set_source_policy(c, ids["v1"], shared_excerpt_permitted=False)
        assert mv().redacted_excerpt_counts == {"vendor_excerpt_disabled": 1} and v_sum() == ""
        store.set_source_policy(c, ids["v1"], shared_excerpt_permitted=True)
        assert v_sum() == ""
        store.set_source_policy(c, ids["v1"], ai_permitted=False)
        assert mv().omitted_counts == {"vendor_ai_disabled": 1}
        store.set_source_policy(c, ids["v1"], ai_permitted=True)
        assert mv().omitted_counts == {"vendor_ai_disabled": 1}
        with c:
            c.execute("UPDATE sources SET state='paused' WHERE id=?", (ids["v1"],))
        assert mv().omitted_counts == {"vendor_source_revoked": 1}
        store.set_source_policy(c, ids["n1"], ai_permitted=False)
        r_n0 = mv()
        assert r_n0.omitted_counts == {"vendor_source_revoked": 1, "signal_ai_disabled": 1}
        assert "NBH 8-K" in {i["title"] for i in r_n0.view["items"]}
        with c:
            c.execute("UPDATE sources SET state='paused' WHERE id=?", (ids["n1"],))
        assert mv().omitted_counts == {"vendor_source_revoked": 1, "signal_source_revoked": 1}
    ru = np.resolve_delivery_display_url
    assert ru(sealed, f"news_pack:{bt['NBH cut'].id}") == PORTAL
    assert not any(
        ru(sealed, f"news_pack:{x}") for x in (bt["NBH drop"].id, loc.id, bt["NBH RSS"].id)
    )
    bad_url = sealed.decode().replace(PORTAL, "http://www.spglobal.com/doc").encode()
    assert ru(bad_url, f"news_pack:{bt['NBH cut'].id}") is None
    with pytest.raises(ValueError):
        np.load_sealed_news_pack(b'{"schema":"bad/1"}')


def test_symlinks_stories_tampering_url_scrub_and_null_cols(tmp_path: Path) -> None:
    ids, _, bt, _, sealed = _setup(tmp_path)
    # 1. Symlinked signal.db and signal/ fail closed
    (sym_db := tmp_path / "sym_db" / "signal").mkdir(parents=True)
    (sym_db / "signal.db").symlink_to(tmp_path / "storeA" / "signal" / "signal.db")
    (sym_dir := tmp_path / "sym_dir").mkdir()
    (sym_dir / "signal").symlink_to(tmp_path / "storeA" / "signal")
    for sub in ("sym_db", "sym_dir"):
        assert not np.preview_news_pack(tmp_path / sub, ENT, AS_OF).signal_db_available
        assert np.build_news_pack_model_view(sealed, signal_root=tmp_path / sub).omitted_counts == {
            "vendor_db_unavailable": 1,
            "signal_db_unavailable": 2,
        }
    # 2. Tampered sealed payloads (cross-kind, market, ids, filenames, duplicates, desel ws, deep)
    base: dict[str, Any] = json.loads(sealed.decode())

    def mut(fn: Any) -> bytes:
        d = json.loads(json.dumps(base))
        fn(d)
        return json.dumps(d).encode()

    v_i = next(i for i, x in enumerate(base["selected_items"]) if x["source_kind"] == VE)
    n_i = next(i for i, x in enumerate(base["selected_items"]) if x["source_kind"] == "news")
    bad_packs = [
        mut(lambda d: d["selected_items"][n_i].__setitem__("item_kind", "signal_vendor_email")),
        mut(lambda d: d["selected_items"][v_i].__setitem__("item_kind", "signal_public")),
        mut(lambda d: d["selected_items"][n_i].__setitem__("source_kind", "market")),
        mut(lambda d: d["selected_items"][v_i].__setitem__("source_url", "")),
        mut(lambda d: d["selected_items"][v_i].__setitem__("story_id", 0)),
        mut(lambda d: d["selected_items"][v_i].__setitem__("source_id", 0)),
        mut(lambda d: d["selected_items"][v_i].__setitem__("id", f"news_pack:{bt['NBH cut'].id}")),
        mut(lambda d: d["run_local_attachments"][0].__setitem__("filename", "../../etc/passwd")),
        mut(lambda d: d["run_local_attachments"][0].__setitem__("filename", "C:a.eml")),
        mut(lambda d: d.__setitem__("deselected_item_ids", [f" {bt['NBH cut'].id} "])),
        mut(lambda d: d.__setitem__("excluded_counts", [])),
        mut(lambda d: d.__setitem__("excluded_counts", {"vendor_ai_disabled": True})),
        mut(lambda d: d.__setitem__("excluded_counts", {"vendor_ai_disabled": -1})),
        mut(lambda d: d.__setitem__("excluded_counts", {"vendor_ai_disabled": 1.5})),
        mut(lambda d: d["selected_items"].append(dict(d["selected_items"][0]))),
        (b"[" * 2500) + (b"]" * 2500),
    ]
    for payload in bad_packs:
        with pytest.raises((ValueError, TypeError)):
            np.load_sealed_news_pack(payload)
    assert (
        np.resolve_delivery_display_url(
            mut(lambda d: d["selected_items"][n_i].__setitem__("display_only_url", PORTAL)),
            f"news_pack:{base['selected_items'][n_i]['id']}",
        )
        is None
    )
    # 3. Smuggled URLs in DB/view fields are scrubbed in news_pack_view.json
    smug_url = "https://www.moodys.com/research/abc"
    smug_raw = mut(
        lambda d: (
            d["selected_items"][v_i].__setitem__("title", f"NBH cut {PORTAL}"),
            d["selected_items"][v_i].__setitem__("summary", f"Vendor 4.85x {smug_url}"),
            d["selected_items"][v_i].__setitem__("source_name", f"S&P {PORTAL}"),
        )
    )
    # Seed matching altered story in separate copy or test stories verification + URL scrub
    scrub_row = (
        f"v1|{VE}|vendor-email://spglobal.com|approved|1|1|{P_IN}"
        f"|NBH {PORTAL}|Vendor {smug_url}|{PORTAL}"
    )
    _seed(tmp_path / "scrub", [scrub_row])
    pv_s = np.preview_news_pack(tmp_path / "scrub", ENT, AS_OF)
    mv_s = np.build_news_pack_model_view(
        np.build_sealed_news_pack(pv_s), signal_root=tmp_path / "scrub"
    )
    assert PORTAL.encode() not in mv_s.view_bytes and smug_url.encode() not in mv_s.view_bytes
    assert mv_s.view["items"][0]["title"] == "NBH" and mv_s.view["items"][0]["summary"] == "Vendor"
    # Summary-only tampering omits item cleanly as source_revoked
    with closing(sqlite3.connect(tmp_path / "scrub" / "signal" / "signal.db")) as c, c:
        c.execute("UPDATE stories SET summary='Altered' WHERE source_id=1")
    mv_s2 = np.build_news_pack_model_view(
        np.build_sealed_news_pack(pv_s), signal_root=tmp_path / "scrub"
    )
    assert mv_s2.omitted_counts == {"vendor_source_revoked": 1}
    del smug_raw
    # 4. Story deletion/reassignment/summary tampering in live DB fails closed + NULL ai_epoch safe
    with closing(sqlite3.connect(tmp_path / "storeA" / "signal" / "signal.db")) as c, c:
        c.execute("DELETE FROM stories WHERE source_id=?", (ids["v1"],))
        c.execute("UPDATE stories SET summary='', title='TAMPERED' WHERE source_id=?", (ids["n1"],))
    mv_st = np.build_news_pack_model_view(sealed, signal_root=tmp_path / "storeA")
    assert mv_st.omitted_counts == {"vendor_source_revoked": 1, "signal_source_revoked": 1}
    assert {i["title"] for i in mv_st.view["items"]} == {"NBH 8-K", "NBH Update"}
    with closing(sqlite3.connect(tmp_path / "storeA" / "signal" / "signal.db")) as c, c:
        c.executescript(
            "ALTER TABLE sources RENAME TO sources_old;"
            "CREATE TABLE sources(id INTEGER PRIMARY KEY,name TEXT,kind TEXT,url TEXT,state TEXT,"
            "shared_excerpt_permitted INT,ai_permitted INT,ai_epoch INT,excerpt_epoch INT);"
            "INSERT INTO sources SELECT id,name,kind,url,state,shared_excerpt_permitted,"
            "ai_permitted,NULL,excerpt_epoch FROM sources_old;"
        )
    assert np.preview_news_pack(tmp_path / "storeA", ENT, AS_OF).items == ()


def _preview_without_vendor_ai(root: Path) -> tuple[int, np.NewsPackPreview]:
    ids, _ = _seed(
        root,
        [f"v|{VE}|vendor-email://spglobal.com|approved|0|1|{P_IN}|NBH update|Private|{PORTAL}"],
    )
    preview = np.preview_news_pack(root, ENT, AS_OF)
    assert len(preview.items) == 1 and preview.items[0].ai_permitted is False
    return ids["v"], preview


def test_seal_excludes_vendor_previewed_without_ai_consent(tmp_path: Path) -> None:
    source_id, preview = _preview_without_vendor_ai(tmp_path)
    raw = np.build_sealed_news_pack(preview)
    sealed = np.load_sealed_news_pack(raw)
    assert sealed["selected_items"] == []
    assert sealed["deselected_item_ids"] == [preview.items[0].id]
    before = np.build_news_pack_model_view(raw, signal_root=tmp_path)
    with closing(sqlite3.connect(tmp_path / "signal" / "signal.db")) as db, db:
        db.execute("UPDATE sources SET ai_permitted=1 WHERE id=?", (source_id,))
        assert db.execute("SELECT ai_permitted FROM sources").fetchone() == (1,)
    after = np.build_news_pack_model_view(raw, signal_root=tmp_path)
    assert sealed["excluded_counts"] == {"vendor_ai_disabled": 1}
    for result in (before, after):
        assert result.view["items"] == []
        assert result.omitted_counts == {"vendor_ai_disabled": 1}


def test_legacy_disabled_vendor_stays_out_after_same_epoch_ai_enable(tmp_path: Path) -> None:
    source_id, preview = _preview_without_vendor_ai(tmp_path)
    item = preview.items[0]
    assert item.ai_epoch == 1
    legacy = json.loads(np.build_sealed_news_pack(preview))
    legacy.pop("excluded_counts", None)
    legacy.update(
        selected_items=[asdict(item)],
        deselected_item_ids=[],
        signal_store_id=preview.signal_store_id,
    )
    with closing(sqlite3.connect(tmp_path / "signal" / "signal.db")) as db, db:
        db.execute("UPDATE sources SET ai_permitted=1 WHERE id=? AND ai_epoch=1", (source_id,))
        assert db.execute("SELECT ai_permitted, ai_epoch FROM sources").fetchone() == (1, 1)
    legacy_raw = json.dumps(legacy).encode()
    assert np.load_sealed_news_pack(legacy_raw)["excluded_counts"] == {}
    result = np.build_news_pack_model_view(legacy_raw, signal_root=tmp_path)
    assert result.view["items"] == []
    assert result.omitted_counts == {"vendor_ai_disabled": 1}


def test_run_local_email_respects_utc_as_of_and_keeps_leak_protection() -> None:
    def email(subject: str, header_date: bytes) -> np.RunLocalEmailItem:
        raw = _eml(subj=subject, body="Confidential amendment discussion").replace(
            b"Tue, 01 Dec 2026 10:00:00 +0000", header_date
        )
        return np.parse_run_local_email(raw, filename=f"{subject}.eml")

    included = email("same-day", b"Wed, 02 Dec 2026 00:59:59 +0100")
    excluded = email("future", b"Wed, 02 Dec 2026 10:00:00 +0000")
    preview = np.preview_news_pack(None, ENT, AS_OF)
    sealed = np.build_sealed_news_pack(preview, run_local_attachments=[included, excluded])
    result = np.build_news_pack_model_view(sealed, signal_root=None)
    view = json.loads(result.view_bytes)
    assert [item["title"] for item in view["items"]] == ["same-day"]
    assert view["omitted_counts"] == {"run_local_after_as_of": 1}
    assert excluded.protected_prose in result.protected_prose
    assert excluded.filename in result.run_local_filenames
    attachments = {
        item["id"]: item for item in np.load_sealed_news_pack(sealed)["run_local_attachments"]
    }
    assert attachments[excluded.id]["excluded_reason"] == "run_local_after_as_of"
    assert "excluded_reason" not in attachments[included.id]


@pytest.mark.parametrize("date_header", [b"", b"Date: not-a-real-date\r\n"])
def test_undated_run_local_email_is_omitted_and_keeps_leak_protection(date_header: bytes) -> None:
    raw = _eml(body="Private amendment discussion").replace(
        b"Date: Tue, 01 Dec 2026 10:00:00 +0000\r\n", date_header
    )
    email = np.parse_run_local_email(raw, filename="undated.eml")
    preview = np.preview_news_pack(None, ENT, AS_OF)
    sealed = np.build_sealed_news_pack(preview, run_local_attachments=[email])
    (attachment,) = np.load_sealed_news_pack(sealed)["run_local_attachments"]
    result = np.build_news_pack_model_view(sealed, signal_root=None)
    assert attachment["excluded_reason"] == "run_local_undated"
    assert result.view["items"] == []
    assert result.omitted_counts == {"run_local_undated": 1}
    assert {email.subject, email.summary, email.protected_prose} <= set(result.protected_prose)
    assert result.run_local_filenames == (email.filename,)
