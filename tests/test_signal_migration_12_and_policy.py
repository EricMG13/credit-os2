"""Migration v12, vendor_email policy gates, link pruning, and snapshot filtering tests."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from signal_ai_fakes import status_on

from deploy_workflow.signal import feedview, issuers, notif, service, snapshot, store, topics
from deploy_workflow.signal.feeds import Entry
from deploy_workflow.signal.identity import User

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
STAMP = NOW.isoformat()
DISPLAY_URL = "https://creditsights.com/d/1"


def _add_news(db: sqlite3.Connection, title: str, at: datetime = NOW) -> None:
    sid = store.propose_source(db, "Wire", "news", "https://wire.org/rss", "owner")
    store.set_source_state(db, sid, "approved")
    store.add_story(db, sid, Entry(title, "https://wire.org/1", at, "Pub"), at)


def _add_vendor(
    db: sqlite3.Connection,
    spec: tuple[str, str, str],
    policy: tuple[int, int] = (0, 0),
    used_excerpt: int | None = None,
) -> tuple[int, int]:
    domain, title, summary = spec
    sid, st = store.fresh_id(db, "sources"), store.fresh_id(db, "stories")
    with store._write_transaction(db):
        db.execute(
            "INSERT INTO sources(id,name,kind,url,state,proposed_by,created_at,"
            "shared_excerpt_permitted,ai_permitted)"
            " VALUES(?,?,'vendor_email',?,'approved','o',?,?,?)",
            (sid, domain, f"vendor-email://{domain}", STAMP, *policy),
        )
        params = (st, sid, title, f"urn:{domain}:{st}", title.lower(), STAMP, STAMP, summary)
        db.execute(
            "INSERT INTO stories(id,source_id,title,link,link_key,title_key,published_at,"
            "fetched_at,summary,display_only_url,fetch_eligible)"
            f" VALUES(?,?,?,'https://secret.vendor/item',?,?,?,?,?,'{DISPLAY_URL}',0)",
            params,
        )
        if used_excerpt is not None:
            _insert_ai(db, st, used_excerpt)
    return sid, st


def _insert_ai(db: sqlite3.Connection, story_id: int, used_excerpt: int) -> None:
    sql = (
        "INSERT INTO story_ai VALUES(?,'written','Why',3,'[\"HY\"]','news',"
        "NULL,'[]','c',?,'2026-12',?)"
    )
    db.execute(sql, (story_id, STAMP, used_excerpt))


def _scalar(db: sqlite3.Connection, sql: str, *params: object) -> object:
    return db.execute(sql, params).fetchone()[0]


def _view_ids(db: sqlite3.Connection, view: str, *, query: str = "") -> list[int]:
    return [card.id for card in feedview.feed(db, "Mara L", view, query=query).cards]


def _snap(db: sqlite3.Connection, user: User, fmt: int, *, ai_on: bool = False) -> dict[str, Any]:
    svc = snapshot.Service(ai=status_on()) if ai_on else snapshot.Service()
    return snapshot.build(db, user, NOW, service=svc, fmt=fmt)["scenes"][0]["snapshot"]


def test_v11_upgrade_source_policies_and_nested_transactions(tmp_path: Path) -> None:
    (tmp_path / "signal").mkdir()
    with closing(sqlite3.connect(tmp_path / "signal" / "signal.db")) as raw:
        raw.executescript(
            "CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);"
            + "".join(store.MIGRATIONS[:11])
            + f"INSERT INTO meta VALUES('schema_version','11'),"
            f"('schema_hash','{store.scripts_hash(11)}');"
            "INSERT INTO sources(id,name,kind,url,state,proposed_by,created_at) VALUES"
            f"(1,'m_news','news','https://n.org','approved','x','{STAMP}'),"
            f"(2,'m_filing','filing','https://f.org','approved','x','{STAMP}'),"
            f"(3,'m_market','market','https://m.org','approved','x','{STAMP}');"
            "INSERT INTO ai_usage VALUES"
            f"(1,'stories',NULL,'c','2026-12','0.25',NULL,'open','wip','{STAMP}',NULL),"
            f"(2,'digest','Mara L','c','2026-12','0.5','0.12','settled','ok','{STAMP}','{STAMP}'),"
            f"(3,'stories',NULL,'c','2026-12','0.3',NULL,'unknown','lost','{STAMP}',NULL);"
            "DELETE FROM sqlite_sequence WHERE name='ai_usage';"
            "INSERT INTO sqlite_sequence VALUES('ai_usage', 10);"
            f"INSERT INTO settings VALUES('ai_cap_usd','25','{STAMP}'),"
            f"('ai_switched_off','0','{STAMP}');"
        )
    with closing(store.open_db(tmp_path)) as db:
        assert store.get_meta(db, "schema_version") == "14"
        assert store.get_meta(db, "schema_hash") == store.scripts_hash(14)
        assert store.get_meta(db, "policy_epoch") == "0"
        assert store.get_meta(db, "signal_generation") == "0"
        assert dict(db.execute("SELECT key, value FROM settings").fetchall()) == {
            "ai_cap_usd": "25",
            "ai_switched_off": "0",
        }
        sql_u = "SELECT id,purpose,status,settled_usd FROM ai_usage ORDER BY id"
        exp_u = [(1, "stories", "open", None), (2, "digest", "settled", "0.12")]
        assert [tuple(r) for r in db.execute(sql_u)] == [*exp_u, (3, "stories", "unknown", None)]
        assert _scalar(db, "SELECT seq FROM sqlite_sequence WHERE name='ai_usage'") == 10
        with db:
            ins_u = (
                "INSERT INTO ai_usage(purpose,owner,config_id,month,reserved_usd,settled_usd,"
                "status,outcome,reserved_at) "
                "VALUES('briefing','Mara L','c','2026-12','0.1','0.1','settled','ok',?)"
            )
            assert db.execute(ins_u, (STAMP,)).lastrowid == 11
            db.execute("INSERT INTO settings VALUES('ai_briefings_per_day','50',?)", (STAMP,))
        assert _scalar(db, "SELECT value FROM settings WHERE key='ai_briefings_per_day'") == "50"

        new_news = store.propose_source(db, "n_news", "news", "https://new.org/rss", "Mara L")
        with store._write_transaction(db):
            new_filing = store.insert_source(db, "n_filing", "filing", "https://sec.gov/f", "o")
            new_market = store.insert_source(db, "n_market", "market", "https://fred.org/m", "o")
        sql_pol = "SELECT name,shared_excerpt_permitted,ai_permitted FROM sources"
        pol = {r[0]: (r[1], r[2]) for r in db.execute(sql_pol)}
        exp_names = ("m_news", "m_filing", "m_market", "n_news", "n_filing", "n_market")
        exp_flags = ((1, 1), (1, 0), (1, 0), (1, 1), (1, 0), (1, 0))
        assert pol == dict(zip(exp_names, exp_flags, strict=True))
        bad_mkt = (
            "INSERT INTO sources(name,kind,url,state,proposed_by,created_at,ai_permitted)"
            " VALUES('b','market','https://m2.org','proposed','x',?,1)"
        )
        for sql, params in (
            ("UPDATE sources SET ai_permitted=1 WHERE id=?", (new_market,)),
            (bad_mkt, (STAMP,)),
        ):
            with pytest.raises(sqlite3.IntegrityError, match="market sources"):
                db.execute(sql, params)
            db.rollback()
        invalid_flag: Any = 1
        with pytest.raises(store.StoreError, match="must be a bool"):
            store.set_source_policy(db, new_filing, ai_permitted=invalid_flag)
        for target_id in (new_filing, new_market):
            with pytest.raises(store.StoreError):
                store.set_source_policy(db, target_id, ai_permitted=True)

        rev = str(_scalar(db, "SELECT review_revision FROM sources WHERE id=?", new_news))
        for fn in (
            lambda: store.set_source_state(db, new_news, "approved"),
            lambda: store.decide_proposal(db, new_news, rev, "approved"),
        ):
            with pytest.raises(RuntimeError, match="abort"), store._write_transaction(db):
                fn()
                raise RuntimeError("abort")
            assert _scalar(db, "SELECT state FROM sources WHERE id=?", new_news) == "proposed"
        vendor_sid, _ = _add_vendor(db, ("nest.com", "Nested", "Text"), (1, 1))
        with pytest.raises(RuntimeError, match="abort"), store._write_transaction(db):
            store.set_source_policy(db, vendor_sid, shared_excerpt_permitted=False)
            raise RuntimeError("abort")
        assert store.sources(db)[-1]["shared_excerpt_permitted"] == 1


def test_excerpt_scrub_link_pruning_and_title_only_fts(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path)) as db:
        _, off_story = _add_vendor(db, ("spglobal.com", "Off headline", "Hidden off summary"))
        _add_news(db, "Public headline")
        cards = {card.kind: card for card in feedview.feed(db, "Mara L", "latest").cards}
        vendor_card, news_card = cards[store.VENDOR_EMAIL], cards["news"]
        assert (vendor_card.summary, vendor_card.link) == ("", "")
        news_row = service._feed_card(news_card)
        assert len(news_row) == 11 and not (
            {"source_id", "display_only_url", "shared_excerpt_permitted", "ai_permitted"}
            & news_row.keys()
        )
        assert service._feed_card(vendor_card)["display_only_url"] == DISPLAY_URL

        user = User("Mara L", "writer")
        assert [story["kind"] for story in _snap(db, user, 1)["feed"]["stories"]] == ["news"]
        snap2 = _snap(db, user, 2)["feed"]["stories"]
        v_snap = next(story for story in snap2 if story["kind"] == store.VENDOR_EMAIL)
        assert v_snap["summary"] is None and v_snap["url"] is None
        assert v_snap["displayOnlyUrl"] == DISPLAY_URL

        sid_ex, st_ex = _add_vendor(db, ("cs.com", "Northbridge", "Has zeb-waiver"), (1, 1), 1)
        t_title = topics.add_topic(db, "Northbridge", ["Northbridge"], [], "Mara L")
        t_excerpt = topics.add_topic(db, "Waiver", ["zeb-waiver"], [], "Mara L")
        i_title = issuers.add_issuer(db, issuers.Form("Northbridge"), "Mara L")
        i_excerpt = issuers.add_issuer(db, issuers.Form("ZebCo", ["zeb-waiver"]), "Mara L")
        with store._write_transaction(db):
            db.execute("INSERT INTO issuer_story_ai VALUES(?,?,1,'c',?)", (i_excerpt, st_ex, STAMP))
        ep0 = int(store.get_meta(db, "policy_epoch") or 0)
        upd = store.set_source_policy(db, sid_ex, shared_excerpt_permitted=False)
        assert (upd["excerpt_epoch"], upd["ai_epoch"]) == (2, 1)
        assert int(store.get_meta(db, "policy_epoch") or 0) > ep0
        assert _scalar(db, "SELECT summary FROM stories WHERE id=?", st_ex) == ""
        assert not _scalar(db, "SELECT COUNT(*) FROM story_ai WHERE story_id=?", st_ex)
        assert not _scalar(db, "SELECT COUNT(*) FROM issuer_story_ai WHERE story_id=?", st_ex)
        assert not _view_ids(db, "latest", query="zeb-waiver")
        assert _view_ids(db, "latest", query="Northbridge") == [st_ex]
        assert not _view_ids(db, f"topic:{t_excerpt}") and not _view_ids(db, f"issuer:{i_excerpt}")
        assert _view_ids(db, f"topic:{t_title}") == [st_ex]
        assert _view_ids(db, f"issuer:{i_title}") == [st_ex]

        with store._write_transaction(db):
            filing_sid = store.insert_source(db, "SEC", "filing", "https://sec.gov/cik", "owner")
        store.set_source_state(db, filing_sid, "approved")
        store.add_story(db, filing_sid, Entry("File", "https://sec.gov/a", NOW, "secret-tok"), NOW)
        with db:
            db.execute("UPDATE stories SET summary='secret-tok' WHERE id=?", (off_story,))
        late_t = topics.add_topic(db, "LateSecret", ["secret-tok"], [], "Mara L")
        late_i = issuers.add_issuer(db, issuers.Form("Secret Corp", ["secret-tok"]), "Mara L")
        assert _view_ids(db, "latest", query="secret-tok") == []
        assert _view_ids(db, f"topic:{late_t}") == [] and _view_ids(db, f"issuer:{late_i}") == []


def test_ai_revocation_vendor_refs_and_snapshot_strong_counts(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path)) as db:
        _add_news(db, "Alpha old", NOW - timedelta(days=3))
        sid_ex, _ = _add_vendor(db, ("moodys.com", "Alpha v", "Prose"), (1, 1), 1)
        _, story_title = _add_vendor(db, ("fitch.com", "Alpha t", ""), (0, 1), 0)
        topics.follow(db, "Mara L", topics.add_topic(db, "Alpha", ["Alpha"], [], "Mara L"))
        notif.set_switch(db, "Mara L", "signal", "inSignal", True)
        user = User("Mara L", "writer")

        assert _snap(db, user, 1, ai_on=True)["channels"]["topics"][0]["count"] == "1"
        store.set_source_policy(db, sid_ex, shared_excerpt_permitted=False)
        snap2 = _snap(db, user, 2, ai_on=True)
        assert snap2["channels"]["topics"][0]["count"] == "1 strong"
        by_id = {s["id"]: s for s in snap2["feed"]["stories"]}
        assert by_id[str(story_title)]["ai"]["line"] == "Why"
        with store._write_transaction(db):
            db.execute("UPDATE story_ai SET used_vendor_excerpt=1 WHERE story_id=?", (story_title,))
        snap_sup = _snap(db, user, 2, ai_on=True)["feed"]["stories"]
        assert {s["id"]: s for s in snap_sup}[str(story_title)]["ai"] is None

        sid_ai, st_ai = _add_vendor(db, ("sp.com", "SP action", "Vendor prose"), (1, 1), 0)
        ep0 = int(store.get_meta(db, "policy_epoch") or 0)
        upd = store.set_source_policy(db, sid_ai, ai_permitted=False)
        assert (upd["ai_epoch"], upd["excerpt_epoch"]) == (2, 1)
        assert int(store.get_meta(db, "policy_epoch") or 0) > ep0
        assert _scalar(db, "SELECT summary FROM stories WHERE id=?", st_ai) == "Vendor prose"
        assert _view_ids(db, "latest", query="prose") == [st_ai]

        store.set_source_policy(db, sid_ai, ai_permitted=True)
        with store._write_transaction(db):
            _insert_ai(db, st_ai, 0)
        store_id = str(store.get_meta(db, "store_id"))
        ref1 = store.VendorRef(store_id, sid_ai, "vendor-email://sp.com", True, 1, 1)
        ref2 = store.VendorRef(store_id, sid_ai, "vendor-email://sp.com", True, 2, 1)
        assert not store.vendor_refs_valid(db, [ref1]) and store.vendor_refs_valid(db, [ref2])
        store.set_source_policy(db, sid_ai, shared_excerpt_permitted=False)
        store.set_source_policy(db, sid_ai, shared_excerpt_permitted=True)
        assert not store.vendor_refs_valid(db, [ref2])
        ep_before = int(store.get_meta(db, "policy_epoch") or 0)
        store.set_source_state(db, sid_ai, "paused")
        ep_paused = int(store.get_meta(db, "policy_epoch") or 0)
        store.remove_source(db, sid_ai, with_stories=True)
        assert ep_paused > ep_before and int(store.get_meta(db, "policy_epoch") or 0) > ep_paused
