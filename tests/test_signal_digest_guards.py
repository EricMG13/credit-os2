"""Data-use guards for Signal digests: T_auth barriers, suppression, withdrawal, fmt=1 isolation."""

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

from deploy_workflow.signal import ai_digest, ai_ledger, ai_pass, digests, snapshot, store
from deploy_workflow.signal.digestview import FMT1_VENDOR_NOTE, WITHHELD
from deploy_workflow.signal.feeds import Entry
from deploy_workflow.signal.identity import User
from deploy_workflow.signal.issuers import Form, add_issuer
from deploy_workflow.signal.topics import add_topic, match_story

NOW, OLD = datetime(2026, 12, 1, 12, 0, tzinfo=UTC), datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
USER = User("Mara L", "writer")
PATHS = (
    *[f"{a}_{b}" for a in ("ai", "excerpt") for b in ("off", "resurrect")],
    *("paused", "deleted", "new_store"),
)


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


def _mk(db: sqlite3.Connection, name: str, covers: list[str]) -> int:
    form = digests.Form(name, covers, "Weekly, Friday 07:00 UTC", "Up to 5 points", "")
    return digests.create(db, "Mara L", digests.spec_from_form(db, "Mara L", form), OLD)


def _ven_pub(db: sqlite3.Connection, vm: int = 1, pm: int = 2) -> tuple[int, int, int, int, int]:
    sid_v, st_v = _ven(db, "cs.com", "VendorTitle", "VendorExcerpt", vm)
    _, st_p = _pub(db, "PubSafe", pm)
    for name, kw, st_id in [("VenT", "VendorTitle", st_v), ("PubT", "PubSafe", st_p)]:
        add_topic(db, name, [kw], [], "Mara L")
        match_story(db, st_id)
    return sid_v, st_v, st_p, _mk(db, "VenD", ["Topic: VenT"]), _mk(db, "PubD", ["Topic: PubT"])


def _pt(lead: str, body: str, sid: int) -> Any:
    return fakes.ok(json.dumps({"points": [{"lead": lead, "body": body, "stories": [str(sid)]}]}))


def _store_excerpt_derived_why(db: sqlite3.Connection, story_id: int) -> None:
    with store._write_transaction(db):
        db.execute(
            "INSERT INTO story_ai(story_id, outcome, why, signal, tags, kind, stage, moves,"
            " config_id, written_at, month, used_vendor_excerpt)"
            " VALUES(?, 'written', 'Payment schedules were delayed.', 3, '[]', 'news', NULL,"
            " '[]', 'fixture', ?, '2026-12', 1)",
            (story_id, store._utc_text(NOW)),
        )


def _wr(db: sqlite3.Connection, mdl: Any, tmp: Path, tag: str = "g") -> ai_digest.Writer:
    return ai_digest.Writer(db, mdl, fakes.guard(tmp / tag, NOW), NOW)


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


def test_vendor_link_and_why_suppression(tmp_path: Path) -> None:
    with closing(_db(tmp_path)) as db:
        _, pub_id = _pub(db, "PublicBond", 1)
        sid, st_ex = _ven(db, "cs.com", "ExTitle", "SECRET_EX", mins=2)
        st_blank = _ven_story(db, sid, "BlankTitle", "", mins=3)
        ai_pass.run(db, fakes.FakeModel(answer=_ans), fakes.guard(tmp_path / "gp", NOW), NOW)
        store.set_source_policy(db, sid, shared_excerpt_permitted=False)
        dm = fakes.FakeModel([_pt("B-LEAD", "B-BODY", pub_id)])
        digests.run_now(db, "Mara L", _mk(db, "Ven", ["All stories"]), NOW, _wr(db, dm, tmp_path))
        by_id = {int(item["id"]): item for item in _items(dm.requests[0], 5)}
        assert by_id[st_ex]["why"] is None and not by_id[st_ex]["link"]
        assert by_id[st_blank]["why"] and not by_id[st_blank]["link"]
        assert by_id[pub_id]["why"] and by_id[pub_id]["link"]


@pytest.mark.parametrize(
    "summary,prior_ai,used_excerpt",
    [
        pytest.param("Operating margin rose to 17%.", False, False, id="unsent-stored-summary"),
        pytest.param("", True, False, id="title-only-ai-line"),
        pytest.param("Operating margin rose to 17%.", True, True, id="excerpt-derived-ai-line"),
    ],
)
def test_digest_binds_actual_prompt_excerpt_dependency(
    tmp_path: Path, summary: str, prior_ai: bool, used_excerpt: bool
) -> None:
    with closing(_db(tmp_path)) as db:
        source_id, story_id = _ven(db, "cs.com", "Synthetic bond update", summary)
        if prior_ai:
            ai_pass.run(db, fakes.FakeModel(answer=_ans), fakes.guard(tmp_path / "story", NOW), NOW)
        model = fakes.FakeModel(
            [_pt("Synthetic bond update", "A scheduled credit update.", story_id)]
        )
        run = digests.run_now(
            db, USER.name, _mk(db, "Daily credit", ["All stories"]), NOW, _wr(db, model, tmp_path)
        )
        assert run.outcome == "written"
        [item] = _items(model.requests[0], 5)
        assert set(item) == {"id", "title", "why", "source", "published", "link"}
        assert item["title"] == "Synthetic bond update"
        assert "summary" not in item
        assert (item["why"] is not None) is prior_ai
        ref = db.execute(
            "SELECT source_id, used_excerpt FROM digest_issue_vendor_refs WHERE issue_id=?",
            (run.issue_id,),
        ).fetchone()
        store.set_source_policy(db, source_id, shared_excerpt_permitted=False)
        view = snapshot.build(db, USER, NOW, fmt=2, service=snapshot.Service(ai=fakes.status_on()))[
            "scenes"
        ][0]["snapshot"]
        issue = next(digest for digest in view["digests"] if digest["name"] == "Daily credit")[
            "issues"
        ][0]
        assert (ref["source_id"], ref["used_excerpt"], issue["ai"], issue["nothing"]) == (
            source_id,
            int(used_excerpt),
            not used_excerpt,
            WITHHELD if used_excerpt else None,
        )
        assert (issue["points"] != []) is not used_excerpt


@pytest.mark.parametrize("ordering", ["before_reserve", "after_reserve"])
def test_excerpt_only_revocation_preserves_digest_without_excerpt_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ordering: str
) -> None:
    with closing(_db(tmp_path)) as db:
        source_id, story_id = _ven(
            db, "cs.com", "Bond refinancing", "An unsent operating margin figure."
        )
        answer = _pt("Refinancing", "A scheduled credit update.", story_id)
        revoked: list[str] = []

        def revoke_excerpt_permission() -> None:
            store.set_source_policy(db, source_id, shared_excerpt_permitted=False)
            revoked.append(ordering)

        if ordering == "before_reserve":
            real_reserve = ai_ledger.reserve

            def revoke_before_reserve(*args: Any, **kwargs: Any) -> int:
                revoke_excerpt_permission()
                return real_reserve(*args, **kwargs)

            monkeypatch.setattr(ai_ledger, "reserve", revoke_before_reserve)
            model = fakes.FakeModel([answer])
        else:

            def revoke_after_reserve(_request: Any) -> Any:
                revoke_excerpt_permission()
                return answer

            model = fakes.FakeModel(answer=revoke_after_reserve)

        run = digests.run_now(
            db, USER.name, _mk(db, "Credit", ["All stories"]), NOW, _wr(db, model, tmp_path)
        )

        assert revoked == [ordering]
        assert run.outcome == "written"
        assert len(model.requests) == 1
        [item] = _items(model.requests[0], 5)
        assert set(item) == {"id", "title", "why", "source", "published", "link"}
        assert item["title"] == "Bond refinancing" and item["why"] is None
        assert "summary" not in item
        assert [
            tuple(row) for row in db.execute("SELECT used_excerpt FROM digest_issue_vendor_refs")
        ] == [(0,)]
        assert [tuple(row) for row in db.execute("SELECT purpose, status FROM ai_usage")] == [
            ("digest", "settled")
        ]


@pytest.mark.parametrize("case", ["o1_ai", "o1_excerpt", "o2_ai", "o2_excerpt"])
def test_digest_t_auth_barriers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    order, kind = case.split("_")
    with closing(_db(tmp_path)) as db1:
        if order == "o1":
            sid_v, st_v, _, d_ven, d_pub = _ven_pub(db1)
        else:
            sid_v, st_v = _ven(db1, "ord2.com", "VenOrd2", "VenBody", 1)
            add_issuer(db1, Form("VenOrd2"), "Mara L")
            match_story(db1, st_v)
            d_ven, d_pub = _mk(db1, "VenDigest", ["All stories"]), 0
        if kind == "excerpt":
            _store_excerpt_derived_why(db1, st_v)
        tripped, real_reserve = False, ai_ledger.reserve
        with _barrier(tmp_path, sid_v, kind) as bar:

            def gated(*args: Any, **kwargs: Any) -> int:
                nonlocal tripped
                if not tripped and kwargs.get("verify_entitlements") is not None:
                    tripped = True
                    bar.wait()
                    bar.wait()
                return real_reserve(*args, **kwargs)

            def in_flight(_req: Any) -> Any:
                bar.wait()
                bar.wait()
                return _pt("SECRET-L", "SECRET-B", st_v)

            if order == "o1":
                monkeypatch.setattr(ai_ledger, "reserve", gated)
                mdl = fakes.FakeModel([_pt("L", "B.", st_v)])
                ran = digests.run_due(db1, NOW, _wr(db1, mdl, tmp_path))
                assert (ran.waiting, [did for did, _ in ran]) == ([d_ven], [d_pub])
            else:
                mdl = fakes.FakeModel(answer=in_flight)
                run = digests.run_now(db1, "Mara L", d_ven, NOW, _wr(db1, mdl, tmp_path))
                assert (run.outcome, run.issue_id) == ("skipped", None)
                assert db1.execute("SELECT COUNT(*) FROM digest_issues").fetchone()[0] == 0
                assert db1.execute("SELECT COUNT(*) FROM digest_points").fetchone()[0] == 0
            assert len(mdl.requests) == 1 and ai_ledger.switched_off(db1) is None
            assert [row[0] for row in db1.execute("SELECT status FROM ai_usage")] == ["settled"]


@pytest.mark.parametrize("path", PATHS)
def test_stored_digest_withdrawal_and_non_resurrection(tmp_path: Path, path: str) -> None:
    with closing(_db(tmp_path)) as db:
        sid_v, st_v, st_p, d_ven, d_pub = _ven_pub(db, vm=2, pm=1)
        _store_excerpt_derived_why(db, st_v)
        pts = [_pt("SEC-LEAD", "SEC-BODY", st_v), _pt("PUB-LEAD", "PUB-BODY", st_p)]
        ran = digests.run_due(db, NOW, _wr(db, fakes.FakeModel(pts), tmp_path))
        assert {did for did, _ in ran} == {d_ven, d_pub}
        svc = snapshot.Service(ai=fakes.status_on())
        before = snapshot.build(db, USER, NOW, fmt=2, service=svc)["scenes"][0]["snapshot"]
        assert "SEC-LEAD" in json.dumps(before["digests"]) + json.dumps(before["feed"]["digests"])
        if path == "deleted":
            store.remove_source(db, sid_v, with_stories=True)
        elif path == "paused":
            store.set_source_state(db, sid_v, "paused")
        elif path == "new_store":
            store.set_meta(db, "store_id", "0" * 16)
        else:
            fld = "ai_permitted" if path.startswith("ai") else "shared_excerpt_permitted"
            store.set_source_policy(db, sid_v, **{fld: False})
            if path.endswith("resurrect"):
                store.set_source_policy(db, sid_v, **{fld: True})
        after = snapshot.build(db, USER, NOW, fmt=2, service=svc)["scenes"][0]["snapshot"]
        rec = next(row for row in after["digests"] if row["name"] == "VenD")["issues"][0]
        card = next(row for row in after["feed"]["digests"] if row["digestName"] == "VenD")
        dump = json.dumps({"issue": rec, "card": card})
        assert "SEC-LEAD" not in dump and "SEC-BODY" not in dump and "1 point" not in dump
        assert rec["nothing"] == WITHHELD == card["nothing"]
        assert rec["summary"] is None and card["summary"] is None and not (rec["ai"] or card["ai"])
        assert rec["points"] == [] == card["points"] and "PUB-LEAD" in json.dumps(after["digests"])


def test_fmt1_withholds_vendor_digest_prose_while_permitted(tmp_path: Path) -> None:
    with closing(_db(tmp_path)) as db:
        _, st_v, st_p, _, _ = _ven_pub(db, vm=2, pm=1)
        pts = [_pt("VEN-PROSE-LEAD", "VEN-PROSE-BODY", st_v), _pt("PUB-LEAD", "PUB-BODY", st_p)]
        digests.run_due(db, NOW, _wr(db, fakes.FakeModel(pts), tmp_path))
        svc = snapshot.Service(ai=fakes.status_on())
        fmt1 = snapshot.build(db, USER, NOW, fmt=1, service=svc)["scenes"][0]["snapshot"]
        dump1 = json.dumps([fmt1["digests"], fmt1["feed"]["digests"]])
        assert (
            "VEN-PROSE-LEAD" not in dump1 and "VEN-PROSE-BODY" not in dump1 and "PUB-LEAD" in dump1
        )
        rec1 = next(row for row in fmt1["digests"] if row["name"] == "VenD")["issues"][0]
        assert rec1["nothing"] == FMT1_VENDOR_NOTE and rec1["points"] == [] and "PUB-BODY" in dump1
        fmt2 = snapshot.build(db, USER, NOW, fmt=2, service=svc)["scenes"][0]["snapshot"]
        dump2 = json.dumps([fmt2["digests"], fmt2["feed"]["digests"]])
        assert "VEN-PROSE-LEAD" in dump2 and "VEN-PROSE-BODY" in dump2
