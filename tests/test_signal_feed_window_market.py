"""EX-2 tests for server-side feed filtering (`window`, `from`, `to`, `market`)."""

from __future__ import annotations

import json
import sqlite3
import urllib.parse
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from signal_ai_fakes import environ, write_ruling

from deploy_workflow.accounts.store import Account
from deploy_workflow.http_base import Reply
from deploy_workflow.signal import ai_ledger, ai_run, feedview, issuers, market, service, store
from deploy_workflow.signal.routing import Incoming
from deploy_workflow.signal.store import MARKET, VENDOR_EMAIL, open_db, set_source_state

READER = Account(
    id=1,
    tenant_id="00000000-0000-4000-8000-000000000001",
    object_id="00000000-0000-4000-8000-000000000002",
    display_name="Reader",
    email="reader@example.org",
    given_name=None,
    family_name=None,
    profile_type="reader",
    created_at=datetime(2026, 11, 26),
    disabled=False,
)


def _ask(root: Path, target: str, loop: service.Loop | None = None) -> Reply:
    path, _, query = target.partition("?")

    def _no_body() -> dict[str, Any]:
        raise AssertionError("GET request body should not be read")

    request = Incoming("GET", path, query, READER, body=_no_body, optional_body=dict)
    try:
        return service.answer(root, loop, request)
    except Reply as refusal:
        return refusal


def _seed_source(
    db: sqlite3.Connection,
    name: str,
    kind: str,
    url: str,
    *,
    policy: tuple[int, int] = (1, 1),
) -> int:
    cur = db.execute(
        "INSERT INTO sources(name, kind, url, state, proposed_by, created_at,"
        " shared_excerpt_permitted, ai_permitted)"
        " VALUES(?, ?, ?, 'approved', 'owner', '2026-01-01T00:00:00+00:00', ?, ?)",
        (name, kind, url, policy[0], policy[1]),
    )
    assert cur.lastrowid is not None
    return int(cur.lastrowid)


def _insert_story(
    db: sqlite3.Connection,
    source_id: int,
    title: str,
    published_at: str,
    **meta: Any,
) -> int:
    link = str(meta.get("link", ""))
    summary = str(meta.get("summary", "Summary prose"))
    display_only_url = meta.get("display_only_url")
    markets = tuple(meta.get("markets", ()))
    key = f"key-{source_id}-{title}-{published_at}"
    cur = db.execute(
        "INSERT INTO stories(source_id, title, link, link_key, title_key, published_at,"
        " fetched_at, summary, display_only_url)"
        " VALUES(?, ?, ?, ?, ?, ?, '2026-12-01T00:00:00+00:00', ?, ?)",
        (source_id, title, link, key, title.lower(), published_at, summary, display_only_url),
    )
    assert cur.lastrowid is not None
    story_id = int(cur.lastrowid)
    for name in markets:
        db.execute("INSERT INTO story_markets(story_id, market) VALUES(?, ?)", (story_id, name))
    return story_id


def test_unfiltered_feed_keeps_exact_legacy_keys_and_missing_view_is_400(tmp_path: Path) -> None:
    db = open_db(tmp_path)
    with db:
        src = _seed_source(db, "Wire", "news", "https://wire.example/rss")
        _insert_story(db, src, "Legacy item", "2026-11-01T12:00:00+00:00", link="https://w.org/1")
    db.close()

    missing_view = _ask(tmp_path, "/api/feed")
    assert missing_view.status == 400

    plain = _ask(tmp_path, "/api/feed?view=latest")
    assert plain.status == 200
    assert set(plain.body) == {"cards", "next_before", "newest"}

    blank_filters = _ask(tmp_path, "/api/feed?view=latest&window=&from=&to=&market=")
    assert blank_filters.status == 200
    assert set(blank_filters.body) == {"cards", "next_before", "newest"}


def test_window_1y_and_market_clos_surfaces_old_and_fractional_cutoff_behind_250_newer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    anchor = datetime(2026, 12, 1, 23, 59, 50, tzinfo=UTC)

    class _FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:
            return anchor if tz is not None else anchor.replace(tzinfo=None)

    monkeypatch.setattr(feedview, "datetime", _FrozenDatetime)
    today = anchor.date()
    cutoff_z = "2026-12-01T23:59:59.750000Z"
    post_cutoff_z = "2026-12-02T00:00:00Z"
    old_clo_ts = "2026-03-01T12:00:00+00:00"

    db = open_db(tmp_path)
    with db:
        wire_id = _seed_source(db, "Wire", "news", "https://wire.example/rss")
        for idx in range(250):
            ts = (
                datetime.combine(today, datetime.min.time(), tzinfo=UTC) + timedelta(seconds=idx)
            ).isoformat()
            _insert_story(
                db,
                wire_id,
                f"Newer HY {idx}",
                ts,
                link=f"https://wire.example/hy/{idx}",
                markets=("High Yield Bonds",),
            )
        _insert_story(
            db,
            wire_id,
            "Eligible 9M CLO",
            old_clo_ts,
            link="https://wire.example/clo-9m",
            markets=("CLOs",),
        )
        _insert_story(
            db,
            wire_id,
            "Eligible fractional cutoff CLO",
            cutoff_z,
            link="https://wire.example/clo-cutoff",
            markets=("CLOs",),
        )
        _insert_story(
            db,
            wire_id,
            "Post-cutoff CLO excluded",
            post_cutoff_z,
            link="https://wire.example/clo-post",
            markets=("CLOs",),
        )
    db.close()

    reply = _ask(tmp_path, "/api/feed?view=latest&window=1Y&market=CLOs")
    assert reply.status == 200
    assert set(reply.body) == {
        "cards",
        "next_before",
        "newest",
        "total_matching",
        "truncated",
        "lanes_status",
    }
    titles = [card["title"] for card in reply.body["cards"]]
    assert titles == ["Eligible fractional cutoff CLO", "Eligible 9M CLO"]
    assert reply.body["total_matching"] == 2
    assert reply.body["truncated"] is False
    assert reply.body["lanes_status"] == {"archive": "searched", "vendor_email": "empty"}


def test_custom_window_cursor_pagination_preserves_total_matching(tmp_path: Path) -> None:
    db = open_db(tmp_path)
    with db:
        wire_id = _seed_source(db, "Wire", "news", "https://wire.example/rss")
        for idx in range(35):
            ts = (datetime(2026, 11, 1, 10, 0, tzinfo=UTC) + timedelta(minutes=idx)).isoformat()
            _insert_story(
                db,
                wire_id,
                f"Nov CLO {idx:02d}",
                ts,
                link=f"https://wire.example/nov/{idx}",
                markets=("CLOs",),
            )
        _insert_story(
            db,
            wire_id,
            "Before window CLO",
            "2026-10-31T23:59:59.999999+00:00",
            link="https://wire.example/oct",
            markets=("CLOs",),
        )
        _insert_story(
            db,
            wire_id,
            "After window CLO",
            "2026-11-02T00:00:00Z",
            link="https://wire.example/after",
            markets=("CLOs",),
        )
    db.close()

    page1 = _ask(tmp_path, "/api/feed?view=latest&from=2026-11-01&to=2026-11-01&market=CLOs")
    assert page1.status == 200
    assert len(page1.body["cards"]) == 30
    assert page1.body["total_matching"] == 35
    assert page1.body["truncated"] is True
    assert page1.body["next_before"] is not None

    before = urllib.parse.quote(str(page1.body["next_before"]))
    page2 = _ask(
        tmp_path,
        f"/api/feed?view=latest&from=2026-11-01&to=2026-11-01&market=CLOs&before={before}",
    )
    assert page2.status == 200
    assert len(page2.body["cards"]) == 5
    assert page2.body["total_matching"] == 35
    assert page2.body["truncated"] is False
    assert page2.body["next_before"] is None


@pytest.mark.parametrize(
    "query",
    [
        "view=latest&window=2Y",
        "view=latest&window=custom",
        "view=latest&window=bogus",
        "view=latest&market=Equities",
        "view=latest&from=2026-11-01",
        "view=latest&to=2026-11-10",
        "view=latest&from=2026-11-10&to=2026-11-01",
        "view=latest&window=1M&from=2026-11-01&to=2026-11-10",
        "view=latest&from=2026-1-1&to=2026-11-10",
        "view=latest&from=2026-02-29&to=2026-11-10",
        "view=latest&from=2026-01-01&to=2099-01-01",
    ],
)
def test_invalid_filter_queries_return_400(tmp_path: Path, query: str) -> None:
    open_db(tmp_path).close()
    reply = _ask(tmp_path, f"/api/feed?{query}")
    assert reply.status == 400


def test_vendor_excerpt_off_and_lanes_status_under_filtered_feed(tmp_path: Path) -> None:
    today = datetime.now(UTC).date()
    portal_url = "https://www.spglobal.com/ratings/en/research/articles/261118"
    db = open_db(tmp_path)
    with db:
        vendor_id = _seed_source(
            db,
            "S&P Alerts",
            VENDOR_EMAIL,
            "vendor-email://spglobal.com",
            policy=(0, 0),
        )
        _insert_story(
            db,
            vendor_id,
            "CLO Tranche Downgrade Alert",
            f"{today.isoformat()}T08:00:00+00:00",
            link="https://should-be-blanked.example/raw",
            summary="Restricted vendor excerpt prose",
            display_only_url=portal_url,
            markets=("CLOs",),
        )
    db.close()

    reply = _ask(tmp_path, "/api/feed?view=latest&window=1Y&market=CLOs")
    assert reply.status == 200
    assert reply.body["total_matching"] == 1
    assert reply.body["lanes_status"] == {"archive": "searched", "vendor_email": "active"}
    (card,) = reply.body["cards"]
    assert card["title"] == "CLO Tranche Downgrade Alert"
    assert card["summary"] == ""
    assert card["link"] == ""
    assert card["display_only_url"] == portal_url


def test_feedview_deterministic_anchor_month_end_clamp_and_fractional_z(tmp_path: Path) -> None:
    anchor = datetime(2026, 3, 31, 15, 0, tzinfo=UTC)
    db = open_db(tmp_path)
    with db:
        src = _seed_source(db, "Wire", "news", "https://wire.example/rss")
        _insert_story(db, src, "Before 1M", "2026-02-27T23:59:59.999999Z", markets=("CLOs",))
        _insert_story(db, src, "On 1M start", "2026-02-28T00:00:00+00:00", markets=("CLOs",))
        _insert_story(db, src, "On cutoff Z", "2026-03-31T23:59:59.750000Z", markets=("CLOs",))
        _insert_story(db, src, "After cutoff", "2026-04-01T00:00:00Z", markets=("CLOs",))

    page = feedview.feed(db, "ak", "latest", window="1M", market="CLOs", now=anchor)
    db.close()
    assert [c.title for c in page.cards] == ["On cutoff Z", "On 1M start"]
    assert page.total_matching == 2
    assert page.truncated is False

    # Verify naive `now` is rejected as ViewError.
    db2 = open_db(tmp_path)
    try:
        with pytest.raises(feedview.ViewError):
            feedview.feed(db2, "ak", "latest", window="1M", now=datetime(2026, 3, 31, 15, 0))
    finally:
        db2.close()


def test_unapproved_and_paused_sources_never_leak_into_feed_or_counts(tmp_path: Path) -> None:
    anchor = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    ts = "2026-12-01T09:00:00+00:00"
    db = open_db(tmp_path)
    with db:
        approved_v = _seed_source(
            db, "Approved Vendor", VENDOR_EMAIL, "vendor-email://spglobal.com", policy=(1, 1)
        )
        paused_v = _seed_source(
            db, "Paused Vendor", VENDOR_EMAIL, "vendor-email://rbccm.com", policy=(1, 1)
        )
        cur = db.execute(
            "INSERT INTO sources(name, kind, url, state, proposed_by, created_at,"
            " shared_excerpt_permitted, ai_permitted)"
            " VALUES('Proposed Vendor', ?, 'vendor-email://ubs.com', 'proposed', 'owner',"
            " '2026-01-01T00:00:00+00:00', 1, 1)",
            (VENDOR_EMAIL,),
        )
        assert cur.lastrowid is not None
        proposed_v = int(cur.lastrowid)
        cur2 = db.execute(
            "INSERT INTO sources(name, kind, url, state, proposed_by, created_at,"
            " shared_excerpt_permitted, ai_permitted)"
            " VALUES('Proposed News', 'news', 'https://prop.example/rss', 'proposed', 'owner',"
            " '2026-01-01T00:00:00+00:00', 1, 1)"
        )
        assert cur2.lastrowid is not None
        proposed_n = int(cur2.lastrowid)

        _insert_story(db, approved_v, "Active Vendor CLO", ts, markets=("CLOs",))
        _insert_story(db, paused_v, "Paused Vendor CLO", ts, markets=("CLOs",))
        _insert_story(db, proposed_v, "Proposed Vendor CLO", ts, markets=("CLOs",))
        _insert_story(db, proposed_n, "Proposed News CLO", ts, markets=("CLOs",))
    set_source_state(db, paused_v, "paused")

    unfiltered = feedview.feed(db, "ak", "latest")
    assert [c.title for c in unfiltered.cards] == ["Active Vendor CLO"]

    filtered = feedview.feed(db, "ak", "latest", window="1Y", market="CLOs", now=anchor)
    assert [c.title for c in filtered.cards] == ["Active Vendor CLO"]
    assert filtered.total_matching == 1
    assert filtered.lanes_status == {"archive": "searched", "vendor_email": "active"}

    set_source_state(db, approved_v, "paused")
    after_pause = feedview.feed(db, "ak", "latest", window="1Y", market="CLOs", now=anchor)
    db.close()
    assert after_pause.cards == ()
    assert after_pause.total_matching == 0
    assert after_pause.lanes_status == {"archive": "searched", "vendor_email": "empty"}


def test_mixed_z_and_fractional_plus_ordering_and_cursor_pagination(tmp_path: Path) -> None:
    anchor = datetime(2026, 11, 2, tzinfo=UTC)
    (tmp_path / "signal").mkdir()
    with closing(sqlite3.connect(tmp_path / "signal" / "signal.db")) as old, old:
        old.executescript(
            "CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);"
            + "".join(store.MIGRATIONS[:13])
        )
        old.executemany(
            "INSERT INTO meta VALUES (?, ?)",
            [("schema_version", "13"), ("schema_hash", store.scripts_hash(13))],
        )
        src = _seed_source(old, "Wire", "news", "https://wire.example/rss")
        for idx in range(30):
            zone = "Z" if idx % 2 else "+00:00"
            _insert_story(
                old, src, f"Same second {idx:02d}", f"2026-11-01T10:00:00{zone}", markets=("CLOs",)
            )
        _insert_story(
            old, src, "NewerFracPlus", "2026-11-01T10:00:00.500000+00:00", markets=("CLOs",)
        )
        _insert_story(old, src, "Before window", "2026-10-31T23:59:59Z", markets=("CLOs",))
        _insert_story(old, src, "After window", "2026-11-02T00:00:00+00:00", markets=("CLOs",))

    db = open_db(tmp_path)
    p1 = feedview.feed(
        db, "ak", "latest", date_from="2026-11-01", date_to="2026-11-01", market="CLOs", now=anchor
    )
    p2 = feedview.feed(
        db,
        "ak",
        "latest",
        date_from="2026-11-01",
        date_to="2026-11-01",
        market="CLOs",
        before=p1.next_before,
        now=anchor,
    )
    assert [c.title for c in (*p1.cards, *p2.cards)] == [
        "NewerFracPlus",
        *(f"Same second {idx:02d}" for idx in reversed(range(30))),
    ]
    assert p1.total_matching == 31 and p2.total_matching == 31

    with closing(db):
        statements: list[str] = []
        db.set_trace_callback(statements.append)
        first = feedview.feed(db, "ak", "latest")
        feedview.feed(db, "ak", "latest", before=first.next_before)
        db.set_trace_callback(None)
        queries = [sql for sql in statements if "FROM stories s JOIN sources src" in sql]
        assert len(queries) == 2
        for query in queries:
            plan = [row[3] for row in db.execute("EXPLAIN QUERY PLAN " + query)]
            assert any("idx_stories_published_at_id" in step for step in plan), plan
            assert not any("TEMP B-TREE FOR ORDER BY" in step for step in plan), plan


def test_non_ascii_digits_in_dates_are_rejected(tmp_path: Path) -> None:
    open_db(tmp_path).close()
    reply = _ask(tmp_path, "/api/feed?view=latest&from=٢٠٢٦-١١-٠١&to=٢٠٢٦-١١-٠١")
    assert reply.status == 400


_CHANGE_LABELS = ["Previous", "1W", "1M", "3M", "6M", "YTD", "1Y"]


def _live_cards(root: Path, loop: service.Loop | None = None) -> dict[int, Any]:
    reply = _ask(root, "/api/feed?view=latest&window=1Y", loop)
    assert reply.status == 200
    return {card["id"]: card for card in reply.body["cards"]}


def test_filtered_feed_returns_market_rows_and_issuers(tmp_path: Path) -> None:
    past = datetime.now(UTC).date() - timedelta(days=60)
    ts = f"{past.isoformat()}T09:00:00+00:00"
    db = open_db(tmp_path)
    with db:
        source = _seed_source(db, "Market", MARKET, "https://fred.example/m", policy=(1, 0))
        post = _insert_story(db, source, "Market backdrop", ts, link=market.POST_LINK)
        row = {
            "id": "BAMLH0A0HYM2",
            "title": "ICE BofA US High Yield Index OAS",
            "short": "US HY OAS",
            "unit": "Percent",
            "source": "FRED / ICE",
            "value": "3.15",
            "date": past.isoformat(),
            "problem": None,
            "note": None,
            "changes": [
                {"label": label, "since": "2025-11-01", "change": "-0.40"}
                for label in _CHANGE_LABELS
            ],
        }
        db.execute(
            "INSERT INTO market_posts VALUES(?, ?, ?)", (post, past.isoformat(), json.dumps([row]))
        )
        wire = _seed_source(db, "Wire", "news", "https://wire.example/rss")
        story = _insert_story(db, wire, "Acme Corp launches refinancing", ts)
        issuer_id = issuers.add_issuer(db, issuers.Form("Acme Corp"), "owner")
    db.close()

    cards = _live_cards(tmp_path)
    table = cards[post]["market"]
    assert table["asOf"] == f"{past.day} {past:%B %Y}"
    assert [row["short"] for row in table["rows"]] == ["US HY OAS"]
    assert table["rows"][0]["value"] == "3.15"
    assert [change["label"] for change in table["rows"][0]["changes"]] == _CHANGE_LABELS
    assert cards[story]["issuers"] == [{"id": str(issuer_id), "name": "Acme Corp"}]


def _seed_vendor_story(
    tmp_path: Path, request: pytest.FixtureRequest
) -> tuple[sqlite3.Connection, service.Loop, int, int]:
    now = datetime.now(UTC)
    db = open_db(tmp_path)
    request.addfinalizer(db.close)
    ai_ledger.set_cap(db, Decimal(15), now)
    with db:
        source = _seed_source(db, "CreditSights", VENDOR_EMAIL, "vendor-email://creditsights.com")
        story = _insert_story(
            db,
            source,
            "Vendor note on Acme Corp",
            now.isoformat(),
            summary="Authorized excerpt.",
            display_only_url="https://app.creditsights.com/doc/9",
        )
        db.execute(
            "INSERT INTO story_ai VALUES(?, 'written', 'Vendor AI insight.', 3, ?,"
            " 'rating action', 'opened', ?, 'c', ?, ?, 1)",
            (
                story,
                '["High Yield"]',
                '[{"start":"B+","end":"B"}]',
                now.isoformat(),
                now.strftime("%Y-%m"),
            ),
        )
        issuer = issuers.add_issuer(db, issuers.Form("Acme Corp"), "owner")
        db.execute(
            "INSERT INTO issuer_story_ai VALUES(?,?,0,'c',?)", (issuer, story, now.isoformat())
        )
    folder = tmp_path / "rulings"
    ruling = write_ruling(folder)
    with ruling.open("a") as handle:
        handle.write('issuer_check_public: {"Acme Corp":["Acme Corp"]}\n')
    env = environ(tmp_path, CREDIT_OS_SIGNAL_ISSUER_CHECK="1")
    loop = service.Loop(tmp_path, ai=ai_run.Setup(env, folder))

    return db, loop, source, story


@pytest.mark.parametrize("flag", ["ai_permitted", "shared_excerpt_permitted"])
def test_filtered_feed_gates_retained_vendor_ai(
    tmp_path: Path, request: pytest.FixtureRequest, flag: str
) -> None:
    db, loop, source, story = _seed_vendor_story(tmp_path, request)
    card = _live_cards(loop.root, loop)[story]
    assert card["source_id"] == source
    assert card["issuers"][0]["doubt"] is True
    assert card["kind"] == VENDOR_EMAIL
    assert card["display_only_url"] == "https://app.creditsights.com/doc/9"
    assert card["ai"] == {"line": "Vendor AI insight.", "kind": False, "tags": ["High Yield"]}
    assert card["strength"] == {"marks": 3, "word": "Strong"}
    assert card["stage"]["current"] == "Opened"
    assert card["ratingMoves"] == [{"from": "B+", "to": "B", "word": "Downgrade, one notch"}]

    # Keep an old row to exercise the read-side gate independently of write-side scrubbing.
    with db:
        db.execute(
            "UPDATE sources SET ai_permitted=?, shared_excerpt_permitted=? WHERE id=?",
            (int(flag != "ai_permitted"), int(flag != "shared_excerpt_permitted"), source),
        )
    denied = _live_cards(loop.root, loop)[story]
    assert {"ai", "strength", "stage", "ratingMoves", "tags"}.isdisjoint(denied)
    assert denied["issuers"] == [{"id": card["issuers"][0]["id"], "name": "Acme Corp"}]
    snapshot = _ask(tmp_path, "/api/snapshot?format=2", loop).body["scenes"][0]["snapshot"]
    assert "doubt" not in snapshot["feed"]["stories"][0]["issuers"][0]
    if flag == "shared_excerpt_permitted":
        assert denied["summary"] == ""
        with db:
            db.execute("UPDATE story_ai SET used_vendor_excerpt=0 WHERE story_id=?", (story,))
        assert _live_cards(loop.root, loop)[story]["ai"]["line"] == "Vendor AI insight."


def test_snapshot_policy_epoch_tracks_admin_revocation(tmp_path: Path) -> None:
    with open_db(tmp_path) as db:
        source = _seed_source(db, "Vendor", VENDOR_EMAIL, "vendor-email://creditsights.com")
    db.close()
    before = _ask(tmp_path, "/api/snapshot?format=2").body["scenes"][0]["snapshot"]
    request = Incoming(
        "POST",
        f"/api/sources/{source}/policy",
        "",
        replace(READER, profile_type="admin"),
        body=lambda: {"ai_permitted": False},
        optional_body=dict,
    )
    assert service.answer(tmp_path, None, request).status == 200
    after = _ask(tmp_path, "/api/snapshot?format=2").body["scenes"][0]["snapshot"]
    assert (before["policyEpoch"], after["policyEpoch"]) == (0, 1)
