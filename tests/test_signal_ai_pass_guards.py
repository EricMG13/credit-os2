"""Data-use guards for Signal AI pass: batch isolation, T_auth barriers, and briefing ledger."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import signal_ai_fakes as fakes

from deploy_workflow.signal import ai_ledger, ai_pass, store
from deploy_workflow.signal.feeds import Entry
from deploy_workflow.signal.issuers import Form, add_issuer
from deploy_workflow.signal.topics import match_story

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def _db(root: Path) -> sqlite3.Connection:
    conn = store.open_db(root)
    ai_ledger.set_cap(conn, Decimal(15), NOW)
    return conn


def _pub(db: sqlite3.Connection, title: str, mins: int = 1) -> tuple[int, int]:
    sid = store.propose_source(db, f"Pub-{title}", "news", f"https://p.org/{title}", "o")
    store.set_source_state(db, sid, "approved")
    when = NOW - timedelta(minutes=mins)
    store.add_story(db, sid, Entry(title, f"https://p.org/{title}/1", when, "Pub."), when)
    return sid, int(db.execute("SELECT MAX(id) FROM stories").fetchone()[0])


def _ven_story(db: sqlite3.Connection, sid: int, title: str, body: str, mins: int = 2) -> int:
    st_id, ts = store.fresh_id(db, "stories"), (NOW - timedelta(minutes=mins)).isoformat()
    with store._write_transaction(db):
        db.execute(
            "INSERT INTO stories(id,source_id,title,link,link_key,title_key,published_at,"
            "fetched_at,summary,display_only_url,fetch_eligible)"
            " VALUES(?,?,?,'',?,?,?,?,?,'https://cs.com/1',0)",
            (st_id, sid, title, f"urn:v:{sid}:{st_id}", title.lower(), ts, ts, body),
        )
    return st_id


def _ven(db: sqlite3.Connection, dom: str, title: str, body: str, mins: int = 2) -> tuple[int, int]:
    sid, ts = store.fresh_id(db, "sources"), (NOW - timedelta(minutes=mins)).isoformat()
    with store._write_transaction(db):
        db.execute(
            "INSERT INTO sources(id,name,kind,url,state,proposed_by,created_at,"
            "shared_excerpt_permitted,ai_permitted)"
            " VALUES(?,?,'vendor_email',?,'approved','o',?,1,1)",
            (sid, dom, f"vendor-email://{dom}", ts),
        )
    return sid, _ven_story(db, sid, title, body, mins)


def _items(req: Any, skip: int = 2) -> list[dict[str, Any]]:
    return [json.loads(line) for line in req.messages[1].text.splitlines()[skip:-1]]


def _ans(req: Any) -> Any:
    return fakes.ok(fakes.labels_reply([fakes.label(int(item["id"])) for item in _items(req)]))


def _cnt(db: sqlite3.Connection, tbl: str) -> int:
    return int(db.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])


def _pass(db: sqlite3.Connection, mdl: Any, tmp: Path, tag: str = "g") -> ai_pass.Report:
    return ai_pass.run(db, mdl, fakes.guard(tmp / tag, NOW), NOW)


def _admission(db: sqlite3.Connection, story_id: int) -> ai_ledger.AdmittedSource:
    story = next(story for story in ai_pass.pending(db, NOW) if story.id == story_id)
    return story.as_admitted()


@contextmanager
def _barrier(root: Path, sid: int, kind: str) -> Iterator[threading.Barrier]:
    bar, err = threading.Barrier(2, timeout=5.0), []
    field = "ai_permitted" if kind == "ai" else "shared_excerpt_permitted"

    def worker() -> None:
        try:
            bar.wait()
            with closing(store.open_db(root)) as conn:
                store.set_source_policy(conn, sid, **{field: False})
            bar.wait()
        except (threading.BrokenBarrierError, sqlite3.Error, store.StoreError) as exc:
            err.append(exc)

    thread = threading.Thread(target=worker)
    thread.start()
    try:
        yield bar
        thread.join(timeout=5.0)
    finally:
        bar.abort()
        thread.join(timeout=5.0)
    assert err == []


def test_batches_bounds_and_mid_pass_revocation(tmp_path: Path) -> None:
    with closing(_db(tmp_path / "a")) as db:
        _, pub_id = _pub(db, "PublicBond", 1)
        _, va_ex = _ven(db, "a.com", "VendorA Ex", "A" * 450, 2)
        sid_no, va_no = _ven(db, "a2.com", "VendorA NoEx", "SECRET-EX", 3)
        store.set_source_policy(db, sid_no, shared_excerpt_permitted=False)
        _, vb_ex = _ven(db, "b.com", "VendorB Ex", "B-prose", 4)
        got = [[st.id for st in grp] for grp in ai_pass.batches(ai_pass.pending(db, NOW))]
        assert got == [[pub_id], [va_ex], [va_no], [vb_ex]]
        rep = _pass(db, mdl := fakes.FakeModel(answer=_ans), tmp_path, "ga")
        assert (rep.calls, rep.written, rep.stopped) == (4, 4, None)
        by_id = {int(item["id"]): item for req in mdl.requests for item in _items(req)}
        assert len(by_id[va_ex]["summary"]) == 300 and by_id[va_no]["summary"] == ""
    for kind in ("ai_permitted", "shared_excerpt_permitted"):
        with closing(_db(tmp_path / kind)) as db:
            _pub(db, "Batch1", 1)
            sid_b2, st_b2 = _ven(db, "b2.com", "Batch2", "Secret vendor prose", 2)
            mdl = fakes.FakeModel()

            def flip(
                req: Any,
                sid: int = sid_b2,
                field: str = kind,
                conn: sqlite3.Connection = db,
                model: fakes.FakeModel = mdl,
            ) -> Any:
                if len(model.requests) == 1:
                    store.set_source_policy(conn, sid, **{field: False})
                return _ans(req)

            mdl.answer = flip
            rep = _pass(db, mdl, tmp_path, f"g-{kind}")
            if kind == "ai_permitted":
                assert (rep.calls, rep.written, _cnt(db, "ai_usage")) == (1, 1, 1)
            else:
                assert (rep.calls, rep.written, _items(mdl.requests[1])[0]["summary"]) == (2, 2, "")
                sql = "SELECT used_vendor_excerpt FROM story_ai WHERE story_id=?"
                assert db.execute(sql, (st_b2,)).fetchone()[0] == 0


def test_source_admission_requires_the_same_ai_epoch_after_regrant(tmp_path: Path) -> None:
    with closing(_db(tmp_path)) as db:
        source_id, story_id = _ven(db, "ai-epoch.com", "AI epoch", "Approved prose")
        admitted = _admission(db, story_id)
        store_id = ai_ledger.store_id(db)
        ai_ledger.verify_sources(db, store_id, (admitted,))

        store.set_source_policy(db, source_id, ai_permitted=False)
        restored = store.set_source_policy(db, source_id, ai_permitted=True)

        assert (restored["ai_permitted"], restored["ai_epoch"]) == (1, admitted.ai_epoch + 1)
        with pytest.raises(ai_ledger.SourceRevoked):
            ai_ledger.verify_sources(db, store_id, (admitted,))


def test_excerpt_epoch_is_required_only_when_the_admitted_call_used_it(tmp_path: Path) -> None:
    with closing(_db(tmp_path)) as db:
        used_id, used_story = _ven(db, "used-excerpt.com", "Used", "Approved excerpt")
        blank_id, blank_story = _ven(db, "no-excerpt.com", "Blank", "")
        used = _admission(db, used_story)
        blank = _admission(db, blank_story)
        store_id = ai_ledger.store_id(db)
        assert used.used_excerpt and not blank.used_excerpt
        ai_ledger.verify_sources(db, store_id, (used, blank))

        store.set_source_policy(db, used_id, shared_excerpt_permitted=False)
        used_restored = store.set_source_policy(db, used_id, shared_excerpt_permitted=True)
        store.set_source_policy(db, blank_id, shared_excerpt_permitted=False)
        blank_restored = store.set_source_policy(db, blank_id, shared_excerpt_permitted=True)

        assert used_restored["excerpt_epoch"] == used.excerpt_epoch + 1
        assert blank_restored["excerpt_epoch"] == blank.excerpt_epoch + 1
        with pytest.raises(ai_ledger.SourceRevoked):
            ai_ledger.verify_sources(db, store_id, (used,))
        ai_ledger.verify_sources(db, store_id, (blank,))


def test_source_admission_is_bound_to_its_store_identity(tmp_path: Path) -> None:
    with (
        closing(_db(tmp_path / "admitted")) as admitted_db,
        closing(_db(tmp_path / "other")) as other_db,
    ):
        source_id, story_id = _ven(admitted_db, "same-source.com", "Same", "Same excerpt")
        other_source_id, _ = _ven(other_db, "same-source.com", "Same", "Same excerpt")
        assert source_id == other_source_id
        admitted = _admission(admitted_db, story_id)
        expected = ai_ledger.store_id(admitted_db)
        assert expected != ai_ledger.store_id(other_db)

        with pytest.raises(ai_ledger.SourceRevoked):
            ai_ledger.verify_sources(other_db, expected, (admitted,))


@pytest.mark.parametrize("case", ["o1_ai", "o1_excerpt", "o2_ai", "o2_excerpt"])
def test_stories_t_auth_barriers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    order, kind = case.split("_")
    with closing(_db(tmp_path)) as db1:
        if order == "o1":
            sid_v, st_v = _ven(db1, "cs.com", "VendorTitle", "VendorExcerpt", 1)
            _pub(db1, "PubSafe", 2)
        else:
            sid_v, st_v = _ven(db1, "ord2.com", "VenOrd2", "VenBody", 1)
            add_issuer(db1, Form("VenOrd2"), "Mara L")
            match_story(db1, st_v)
        tripped, real_reserve = False, ai_ledger.reserve
        with _barrier(tmp_path, sid_v, kind) as bar:

            def gated(*args: Any, **kwargs: Any) -> int:
                nonlocal tripped
                if not tripped and kwargs.get("verify_entitlements") is not None:
                    tripped = True
                    bar.wait()
                    bar.wait()
                return real_reserve(*args, **kwargs)

            def in_flight(req: Any) -> Any:
                bar.wait()
                bar.wait()
                return _ans(req)

            if order == "o1":
                monkeypatch.setattr(ai_ledger, "reserve", gated)
                mdl = fakes.FakeModel(answer=_ans)
            else:
                mdl = fakes.FakeModel(answer=in_flight)
            rep = _pass(db1, mdl, tmp_path)
            want = (1, 1) if order == "o1" else (0, 0)
            assert (rep.written, _cnt(db1, "story_ai") + _cnt(db1, "issuer_story_ai")) == want
            assert len(mdl.requests) == 1 and ai_ledger.switched_off(db1) is None
            assert [row[0] for row in db1.execute("SELECT status FROM ai_usage")] == ["settled"]


def test_mixed_vendor_excerpt_and_blank_batches_and_briefing_prune(tmp_path: Path) -> None:
    with closing(_db(tmp_path / "o2")) as db:
        sid, st_ex = _ven(db, "cs.com", "ExTitle", "SECRET_EX", mins=1)
        st_blank = _ven_story(db, sid, "BlankTitle", "", mins=2)
        got = [[st.id for st in grp] for grp in ai_pass.batches(ai_pass.pending(db, NOW))]
        assert got == [[st_ex], [st_blank]]

        def o2_ans(req: Any, src_id: int = sid, conn: sqlite3.Connection = db) -> Any:
            if "SECRET_EX" in req.messages[1].text:
                store.set_source_policy(conn, src_id, shared_excerpt_permitted=False)
            return _ans(req)

        rep = _pass(db, mdl := fakes.FakeModel(answer=o2_ans), tmp_path, "go2")
        assert (len(mdl.requests), rep.written) == (2, 1)
        rows = db.execute("SELECT story_id, used_vendor_excerpt FROM story_ai").fetchall()
        assert [tuple(row) for row in rows] == [(st_blank, 0)]
    with closing(_db(tmp_path / "brief")) as db:
        cfg, amt, stamp = "copilot-luna-xhigh", Decimal("0.1"), NOW.isoformat()
        with store._write_transaction(db):
            db.execute(
                "INSERT INTO briefings(id,owner,name,mode,visibility,scope_kind,scope_ref,"
                "window_preset,created_at,updated_at) VALUES(1,'Mara L','B','pulse','private',"
                "'desk_all','','1M',?,?)",
                (stamp, stamp),
            )
            for rid in (1, 2, 3):
                db.execute(
                    "INSERT INTO briefing_runs(id,briefing_id,triggered_by,status,claimed_by,"
                    "claimed_at,created_at) VALUES(?,1,'Mara L','claimed','w',?,?)",
                    (rid, stamp, stamp),
                )
        kw: dict[str, Any] = {"ruled_cap": Decimal(15), "owner": "Mara L"}
        with pytest.raises(store.StoreError, match="owner"):
            ai_ledger.reserve(db, "briefing", cfg, amt, NOW, ruled_cap=Decimal(15))
        paid = ai_ledger.reserve(
            db, "briefing", cfg, amt, NOW, claim=ai_ledger.BriefingClaim(1, "Mara L", stamp), **kw
        )
        ai_ledger.settle(db, paid, Decimal("0.01"), "ok", NOW)
        unsent = ai_ledger.reserve(
            db, "briefing", cfg, amt, NOW, claim=ai_ledger.BriefingClaim(2, "Mara L", stamp), **kw
        )
        ai_ledger.settle(db, unsent, Decimal(0), "not_sent: KeyMissing", NOW)
        kept = ai_ledger.reserve(
            db,
            "briefing",
            cfg,
            amt,
            NOW + timedelta(days=2),
            claim=ai_ledger.BriefingClaim(3, "Mara L", stamp),
            **kw,
        )
        assert [row[0] for row in db.execute("SELECT id FROM ai_usage ORDER BY id")] == [paid, kept]
