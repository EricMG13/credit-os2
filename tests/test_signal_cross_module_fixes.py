"""Causal regression tests for S1.3a-1 cross-module audit fixes."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

import pytest
import signal_ai_fakes as fakes
from signal_reader_check import react_refusal

from deploy_workflow.signal import (
    ai_digest,
    ai_labels,
    ai_ledger,
    ai_pass,
    digests,
    digestview,
    issuer_view,
    issuers,
    snapshot,
    store,
)
from deploy_workflow.signal.feeds import Entry
from deploy_workflow.signal.identity import User
from react_frontend import signal_host
from react_frontend.signal_host import SignalHost

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
STAMP = NOW.isoformat()


def _seed_vendor(
    db: sqlite3.Connection,
    *,
    title: str = "Vendor headline",
    summary: str = "Vendor secret",
    ai_permitted: int = 1,
    excerpt_permitted: int = 1,
) -> tuple[int, int]:
    sid, st_id = store.fresh_id(db, "sources"), store.fresh_id(db, "stories")
    with store._write_transaction(db):
        db.execute(
            "INSERT INTO sources(id,name,kind,url,state,proposed_by,created_at,"
            "shared_excerpt_permitted,ai_permitted)"
            " VALUES(?,'Vend','vendor_email',?,'approved','o',?,?,?)",
            (sid, f"vendor-email://v{sid}.example", STAMP, excerpt_permitted, ai_permitted),
        )
        _add_vendor_story(db, sid, st_id, title, summary)
    return sid, st_id


def _add_vendor_story(
    db: sqlite3.Connection, sid: int, st_id: int, title: str, summary: str
) -> None:
    db.execute(
        "INSERT INTO stories(id,source_id,title,link,link_key,title_key,published_at,"
        "fetched_at,summary,display_only_url,fetch_eligible)"
        " VALUES(?,?,?,'',?,?,?,?,?,'https://www.bloomberg.com/news/1',0)",
        (st_id, sid, title, f"urn:v:{st_id}", title.lower(), STAMP, STAMP, summary),
    )


def _add_pub_story(db: sqlite3.Connection, name: str, title: str) -> tuple[int, int]:
    sid = store.propose_source(db, name, "news", f"https://{name.lower()}.example/rss", "alice")
    store.set_source_state(db, sid, "approved")
    store.add_story(db, sid, Entry(title, f"https://{name.lower()}.example/1", NOW, "Pub"), NOW)
    st_id = int(db.execute("SELECT id FROM stories WHERE source_id=?", (sid,)).fetchone()[0])
    return sid, st_id


def test_issuer_view_excludes_vendor_paused_and_disabled_ai(tmp_path: Path) -> None:
    """High #1: _story_rows filters vendor_email/paused and gates AI kind on ai_permitted."""
    with closing(store.open_db(tmp_path)) as db:
        iss_id = issuers.add_issuer(db, issuers.Form("Acme", ("Acme",)), "alice")
        pub_sid, pub_st = _add_pub_story(db, "Pub", "Acme public")
        paused_sid, paused_st = _add_pub_story(db, "Old", "Acme paused")
        _, ven_st = _seed_vendor(db, title="Acme vendor", ai_permitted=1, excerpt_permitted=1)
        for st_id in (pub_st, paused_st, ven_st):
            issuers.link_story(db, st_id)
        assert {r["id"] for r in issuer_view._story_rows(db, iss_id, STAMP)} == {
            pub_st,
            paused_st,
        }
        store.set_source_state(db, paused_sid, "paused")
        with store._write_transaction(db):
            db.execute(
                "INSERT INTO story_ai(story_id,outcome,why,signal,tags,kind,moves,"
                "config_id,written_at,month,used_vendor_excerpt)"
                " VALUES(?,'written','W',2,'[]','rating action','[]','m',?,'2026-12',0)",
                (pub_st, STAMP),
            )
            db.execute("UPDATE sources SET ai_permitted=0 WHERE id=?", (pub_sid,))
        assert [(r["id"], r["kind"]) for r in issuer_view._story_rows(db, iss_id, STAMP)] == [
            (pub_st, "news")
        ]


def test_fmt2_vendor_email_snapshot_accepted_by_react_reader(tmp_path: Path) -> None:
    """High #2: slice.ts accepts fmt=2 snapshot with vendor_email & displayOnlyUrl."""
    with closing(store.open_db(tmp_path)) as db:
        _seed_vendor(db, title="Vendor story", ai_permitted=0, excerpt_permitted=0)
        doc = snapshot.build(db, User("alice", "writer"), NOW, fmt=2)
    assert doc["scenes"][0]["snapshot"]["feed"]["stories"][0]["kind"] == "vendor_email"
    assert react_refusal(doc) is None


def test_generation_bumps_and_exact_signal_generation_check(tmp_path: Path) -> None:
    """High #3: ai_pass.store and issuers bump signal_generation; SignalHost requires ==."""
    with closing(store.open_db(tmp_path)) as db:
        _, pub_st = _add_pub_story(db, "Pub", "Pub item")
        gen0 = int(store.get_meta(db, "signal_generation") or 0)
        iss_id = issuers.add_issuer(db, issuers.Form("Acme", cik="0000320193"), "alice")
        gen1 = int(store.get_meta(db, "signal_generation") or 0)
        issuers.edit_issuer(db, iss_id, issuers.Form("Acme Updated"))
        gen2 = int(store.get_meta(db, "signal_generation") or 0)
        assert gen1 > gen0 and gen2 > gen1 and int(store.get_meta(db, "policy_epoch") or 0) >= 1
        lbl = ai_labels.Label(id=str(pub_st), why="AI why.", signal=2, tags=[], kind="news")
        ai_pass.store(db, {pub_st: lbl}, "copilot-luna-xhigh", NOW)
        gen3 = int(store.get_meta(db, "signal_generation") or 0)
        issuers.remove_issuer(db, iss_id)
        assert gen3 > gen2 and int(store.get_meta(db, "signal_generation") or 0) > gen3

    proj_path = tmp_path / "cov.json"
    host = SignalHost(tmp_path, environ={}, projection_path=proj_path)
    try:
        pub = host.publish_coverage_projection()
        assert pub is not None
        spoof = {**pub, "signalGeneration": int(pub["signalGeneration"]) + 999}
        spoof["stories"] = [dict(pub["stories"][0], summary="CORRUPT")]
        proj_path.write_text(json.dumps(spoof), encoding="utf-8")
        republished = host.publish_coverage_projection()
        assert republished is not None and republished["stories"][0]["summary"] == "Pub"
    finally:
        host.close()


def test_reconcile_rejects_bogus_higher_signal_generation(tmp_path: Path) -> None:
    """High #3: reconcile_projection rejects or republishes bogus higher signalGeneration."""
    with closing(store.open_db(tmp_path)) as db:
        _seed_vendor(db, title="Vend", summary="Vend body", ai_permitted=1, excerpt_permitted=1)
    proj_path = tmp_path / "cov.json"
    host = SignalHost(
        tmp_path, environ={}, projection_path=proj_path, publish_vendor_to_coverage=True
    )
    ro_host = SignalHost(tmp_path, environ={}, publish_vendor_to_coverage=True)
    try:
        pub = host.publish_coverage_projection()
        assert pub is not None
        spoof = {**pub, "signalGeneration": int(pub["signalGeneration"]) + 999}
        spoof["stories"] = [dict(pub["stories"][0], summary="CORRUPT")]
        assert ro_host.reconcile_projection(spoof).signal_state == "stale"
        res = host.reconcile_projection(spoof)
        assert res.signal_state == "ok" and res.refreshed is True
        assert res.projection["stories"][0]["summary"] == "Vend body"
    finally:
        host.close()
        ro_host.close()


def test_excerpt_revoke_preserves_title_only_issuer_doubt(tmp_path: Path) -> None:
    """Medium #4: _clear_story_ai(excerpt_only=True) preserves used_vendor_excerpt=0 doubts."""
    with closing(store.open_db(tmp_path)) as db:
        iss_id = issuers.add_issuer(db, issuers.Form("Acme", ("Acme",)), "alice")
        sid, st_title = _seed_vendor(db, title="Acme title-only", summary="")
        st_ex = store.fresh_id(db, "stories")
        with store._write_transaction(db):
            _add_vendor_story(db, sid, st_ex, "Acme ex", "Secret")
            for st_id, used in ((st_title, 0), (st_ex, 1)):
                db.execute(
                    "INSERT INTO story_ai(story_id,outcome,why,signal,tags,kind,moves,"
                    "config_id,written_at,month,used_vendor_excerpt)"
                    " VALUES(?,'written','W',2,'[]','news','[]','m',?,'2026-12',?)",
                    (st_id, STAMP, used),
                )
                db.execute(
                    "INSERT INTO issuer_story_ai VALUES(?,?,0,'m',?)", (iss_id, st_id, STAMP)
                )
        store.set_source_policy(db, sid, shared_excerpt_permitted=False)
        assert [r[0] for r in db.execute("SELECT story_id FROM issuer_story_ai")] == [st_title]


def test_project_story_blanks_vendor_summary_when_ai_disabled(tmp_path: Path) -> None:
    """Medium #5: _project_story blanks vendor summary when excerpt=1 and ai_permitted=0."""
    with closing(store.open_db(tmp_path)) as db:
        _seed_vendor(db, title="Vend", summary="Vend prose", ai_permitted=0, excerpt_permitted=1)
    host = SignalHost(
        tmp_path, environ={}, projection_path=tmp_path / "cov.json", publish_vendor_to_coverage=True
    )
    proj = host.publish_coverage_projection()
    assert proj is not None
    assert proj["stories"][0]["summary"] == "" and proj["stories"][0]["why"] is None


def test_open_readonly_db_closes_on_pragma_error_and_running_closes_pool(tmp_path: Path) -> None:
    """Low #6: _open_readonly_db closes connection on PRAGMA failure; running() closes pool."""
    db_file = tmp_path / "signal" / "signal.db"
    with closing(store.open_db(tmp_path)):
        pass
    real_conn, closed = sqlite3.connect(db_file), False

    class _FailPragmaConn:
        def execute(self, sql: str, *args: object) -> object:
            if "PRAGMA query_only" in sql:
                raise sqlite3.OperationalError("boom")
            return real_conn.execute(sql, *args)

        def close(self) -> None:
            nonlocal closed
            closed = True
            real_conn.close()

    with (
        mock.patch("react_frontend.signal_host.sqlite3.connect", return_value=_FailPragmaConn()),
        pytest.raises(sqlite3.OperationalError),
    ):
        signal_host._open_readonly_db(db_file)
    assert closed is True
    host = SignalHost(tmp_path, environ={})
    with signal_host.running(host, tick=60.0):
        assert host.verify_projection_freshness("missing", 0).fresh is False
        assert host._freshness_executor is not None
    assert host._freshness_executor is None


def test_fmt1_entitled_vendor_digest_uses_fmt1_vendor_note(tmp_path: Path) -> None:
    """Low #7: fmt=1 entitled vendor digest uses FMT1_VENDOR_NOTE, revoked uses WITHHELD."""
    with closing(store.open_db(tmp_path)) as db:
        ai_ledger.set_cap(db, fakes.Decimal(15), NOW)
        sid, st_v = _seed_vendor(db, title="Vend item", summary="Vend body", ai_permitted=1)
        form = digests.Form(
            "VenD", ["All stories"], "Weekly, Friday 07:00 UTC", "Up to 5 points", ""
        )
        digests.create(
            db, "Mara L", digests.spec_from_form(db, "Mara L", form), NOW - timedelta(days=7)
        )
        mdl = fakes.FakeModel(
            [fakes.ok(json.dumps({"points": [{"lead": "L", "body": "B", "stories": [str(st_v)]}]}))]
        )
        digests.run_due(db, NOW, ai_digest.Writer(db, mdl, fakes.guard(tmp_path / "g", NOW), NOW))
        svc = snapshot.Service(ai=fakes.status_on())
        snap_ok = snapshot.build(db, User("Mara L", "writer"), NOW, fmt=1, service=svc)
        assert (
            snap_ok["scenes"][0]["snapshot"]["digests"][0]["issues"][0]["nothing"]
            == digestview.FMT1_VENDOR_NOTE
        )
        store.set_source_policy(db, sid, ai_permitted=False)
        snap_rev = snapshot.build(db, User("Mara L", "writer"), NOW, fmt=1, service=svc)
        assert (
            snap_rev["scenes"][0]["snapshot"]["digests"][0]["issues"][0]["nothing"]
            == digestview.WITHHELD
        )
