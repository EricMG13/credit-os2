"""EX-3 tests for Signal ai_briefing runner, 4-boundary capture, T_auth barriers, and Loop."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any

import pytest
import signal_ai_fakes as fakes
from account_fixtures import account as value_account
from signal_briefing_api import _api
from test_cpdr_websearch import TAVILY_KEY, FakePostNet
from test_weblookup import Answer, FakeTime
from test_weblookup import ok as net_ok

from deploy_workflow import reference_portfolios as rp
from deploy_workflow.accounts.store import Account
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.intel import fusion, leak_guard
from deploy_workflow.model.adapter import AdapterReply
from deploy_workflow.model.turn import TurnRequest
from deploy_workflow.owners import cpos
from deploy_workflow.research.weblookup import STATUS_LATER, STATUS_USABLE, Refused, Runtime
from deploy_workflow.research.websearch import (
    SEARCH_API_KEY_ENV,
    TAVILY_API_KEY_ENV,
    SearchHit,
    WebSearchClient,
)
from deploy_workflow.signal import (
    ai_briefing,
    ai_call,
    ai_digest,
    ai_ledger,
    ai_pass,
    ai_run,
    briefings,
    digests,
    service,
    store,
)
from deploy_workflow.signal.feeds import Entry
from react_frontend import signal_host
from react_frontend.signal_host import SignalHost

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
STAMP = NOW.isoformat()
CAP, CFG = Decimal(25), fakes.CONFIG
_ORACLE_T = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)


def _acct(aid: int, role: str, name: str) -> Account:
    return value_account(
        aid, name, f"{name}@x.com", role, tenant_id="t1", given_name=name, created_at=NOW
    )


def _principal(acct: Account) -> briefings.ScopePrincipal:
    role = {"reader": "reader", "analyst": "writer", "admin": "owner"}[acct.profile_type]
    return briefings.ScopePrincipal(acct.display_name, role, account=acct)


def _host(tmp_path: Path) -> tuple[Path, WatchlistStore, SignalHost]:
    sig, accts, pfs = tmp_path / "sig", tmp_path / "accts", tmp_path / "pf"
    for p in (sig, accts, pfs):
        p.mkdir(parents=True, exist_ok=True)
    accts.chmod(0o700)
    ws, pf = WatchlistStore(accts), rp.Store(pfs)
    return sig, ws, SignalHost(sig, environ={}, watchlist_store=ws, portfolio_store=pf)


def _write_ruling(folder: Path, day: str = "2026-12-05", *, briefing: bool = True) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    purposes = "stories, digest, briefing" if briefing else "stories, digest"
    p = folder / f"{day}-signal-ai-pass.md"
    text = (
        f"# Ruling\n\nlifts: live-provider-pause\nby: user\ndate: {day}\n"
        f"configs: {CFG}\ncap_usd: 25\n" + (f"purposes: {purposes}\n" if briefing else "")
    )
    p.write_text(text, encoding="utf-8")
    return p


def _guard(tmp_path: Path, tag: str = "g") -> ai_call.Guard:
    rulings = tmp_path / f"rulings-{tag}"
    _write_ruling(rulings, briefing=True)
    return ai_call.Guard(fakes.environ(tmp_path), rulings, lambda: NOW)


def _pub(db: sqlite3.Connection, name: str, url: str, title: str, summary: str) -> tuple[int, int]:
    sid = store.propose_source(db, name, "news", url, "Alice")
    store.set_source_state(db, sid, "approved")
    store.add_story(db, sid, Entry(title, f"{url}/1", NOW, summary), NOW)
    return sid, int(db.execute("SELECT MAX(id) FROM stories").fetchone()[0])


def _ven_src(db: sqlite3.Connection, dom: str, *, ai: int, ex: int) -> int:
    sid = store.fresh_id(db, "sources")
    with store._write_transaction(db):
        db.execute(
            "INSERT INTO sources(id,name,kind,url,state,proposed_by,created_at,"
            "shared_excerpt_permitted,ai_permitted)"
            " VALUES(?,?,'vendor_email',?,'approved','Alice',?,?,?)",
            (sid, dom, f"vendor-email://{dom}", STAMP, ex, ai),
        )
    return sid


def _ven_story(db: sqlite3.Connection, sid: int, title: str, summary: str, mins: int = 2) -> int:
    st_id, ts = store.fresh_id(db, "stories"), (NOW - timedelta(minutes=mins)).isoformat()
    with store._write_transaction(db):
        db.execute(
            "INSERT INTO stories(id,source_id,title,link,link_key,title_key,published_at,"
            "fetched_at,summary,display_only_url,fetch_eligible)"
            " VALUES(?,?,?,'',?,?,?,?,?,?,0)",
            (
                st_id,
                sid,
                title,
                f"urn:v:{sid}:{st_id}",
                title.lower(),
                ts,
                ts,
                summary,
                f"https://app.creditsights.com/doc/{st_id}",
            ),
        )
    return st_id


def _b_json(headline: str, summary: str, cited_ids: list[str]) -> str:
    return json.dumps(
        {
            "nothing_material": False,
            "headline": headline,
            "summary": summary,
            "themes": [{"title": "Credit Focus", "summary": summary, "cited_ids": cited_ids}],
        }
    )


def _queue(h: SignalHost, acct: Account, form: dict[str, Any]) -> tuple[int, int]:
    bid = int(_api(h, acct, "POST", "/api/briefings", form).body["id"])
    rid = int(_api(h, acct, "POST", f"/api/briefings/{bid}/run").body["id"])
    return bid, rid


def _run_q(
    db: sqlite3.Connection,
    mdl: fakes.FakeModel,
    guard: ai_call.Guard,
    h: SignalHost,
    acct: Account,
    **kw: Any,
) -> list[ai_briefing.RunResult]:
    return ai_briefing.run_queued(
        db,
        mdl,
        guard,
        NOW,
        principal_lookup=lambda _n: _principal(acct),
        scope_provider=h.scope_provider,
        **kw,
    )


@pytest.mark.parametrize("quota_race", [False, True], ids=["already-full", "fills-after-search"])
def test_web_search_budget_survives_quota_deferral(tmp_path: Path, quota_race: bool) -> None:
    root, _, host = _host(tmp_path)
    alice = _acct(1, "analyst", "Alice")
    principal = _principal(alice)
    with (
        closing(host),
        closing(store.open_db(root)) as db,
        closing(store.open_db(root)) as worker,
    ):
        ai_ledger.set_cap(db, CAP, NOW)
        ai_ledger.set_briefings_per_name(db, 2 if quota_race else 1, NOW)
        bid, _ = _queue(
            host,
            alice,
            {"name": "Pulse", "mode": "pulse", "scope_kind": "desk_all", "allow_web_search": True},
        )
        prior = ai_briefing.claim_next_run(worker, NOW, {principal.key: principal}.get)
        assert isinstance(prior, ai_ledger.BriefingClaim)
        usage = ai_ledger.reserve(
            worker,
            "briefing",
            CFG,
            Decimal("0.35"),
            NOW,
            ruled_cap=CAP,
            owner=principal.key,
            claim=prior,
        )
        ai_ledger.settle(worker, usage, Decimal("0.004"), "ok", NOW)
        rid = int(briefings.queue_run(db, principal, bid, NOW, host.scope_provider)["id"])

        def respond(_host: str, _path: str) -> Answer:
            if len(net.post_requests) == 1 and quota_race:
                ai_ledger.set_briefings_per_name(db, 1, NOW)
            return net_ok(
                b'{"results":[{"url":"https://public.example/news",'
                b'"title":"Public credit update","content":"A public report."}]}',
                "application/json",
            )

        net = FakePostNet(handler=respond)
        runtime = Runtime(
            env={SEARCH_API_KEY_ENV: TAVILY_KEY},
            resolver=net.resolver,
            post_connect=net.post_connect,
        )
        model = fakes.FakeModel([fakes.ok(_b_json("Public update", "Public report.", ["web:1"]))])
        guard = _guard(tmp_path)
        factory = partial(WebSearchClient, runtime, max_searches=8)
        (first,) = _run_q(worker, model, guard, host, alice, web_search_factory=factory)
        assert first.run_id == rid and first.error_code == "NAME_FULL"
        assert not model.requests
        expected = 8 if quota_race else 0
        if quota_race:
            ai_ledger.set_briefings_per_name(db, 2, NOW)
        (second,) = _run_q(db, model, guard, host, alice, web_search_factory=factory)
        assert second.run_id == rid
        assert len(net.post_requests) == expected
        assert second.status == ("completed" if quota_race else "deferred")


def test_web_retry_rechecks_source_and_portal_permissions(tmp_path: Path) -> None:
    root, _, host = _host(tmp_path)
    alice = _acct(1, "analyst", "Alice")
    with closing(host), closing(store.open_db(root)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        revoked_src, _ = _pub(
            db,
            "Revocable wire",
            "https://revoked.example/feed",
            "Archived news",
            "Archive control.",
        )
        shared_title = "Issuer announces another senior notes tender"
        _pub(db, "Public wire", "https://wire.example/feed", shared_title, "")
        folded = "https://revoked.example/folded"
        assert (
            store.add_story(db, revoked_src, Entry(shared_title, folded, NOW, ""), NOW)
            == "duplicate"
        )
        vendor = _ven_src(db, "vendor.example", ai=0, ex=0)
        vendor_story = _ven_story(db, vendor, "Subscriber update", "")
        bid, rid = _queue(
            host,
            alice,
            {
                "name": "Focused",
                "mode": "focused",
                "scope_kind": "desk_all",
                "allow_web_search": True,
            },
        )
        urls = ("https://public.example/update", "https://revoked.example/feed/1")
        portal = "https://other.example/new-portal"
        requests: list[str] = []

        def search(query: str, **_dates: object) -> tuple[SearchHit, ...]:
            requests.append(query)
            ai_ledger.set_cap(db, Decimal("0.10"), NOW)
            return (
                SearchHit("Public", urls[0], "", None, "public.example", "undated"),
                SearchHit("Revoked", urls[1], "", None, "revoked.example", "undated"),
                SearchHit("Folded", folded, "", None, "revoked.example", "undated"),
                SearchHit(
                    "Mirror",
                    "https://mirror.example/update",
                    portal,
                    None,
                    "mirror.example",
                    "undated",
                ),
            )

        model = fakes.FakeModel([fakes.ok(_b_json("Update", "Public update.", ["web:1"]))])
        guard = _guard(tmp_path)
        (first,) = _run_q(db, model, guard, host, alice, web_search=search)
        assert (first.status, first.error_code) == ("deferred", "REFUSED")
        assert not model.requests
        cached, _ = json.loads(
            db.execute(
                "SELECT result_json FROM briefing_run_web_search_budget WHERE run_id = ?", (rid,)
            ).fetchone()[0]
        )
        assert [hit["title"] for hit in cached] == ["Public", "Revoked", "Folded", "Mirror"]
        store.set_source_policy(db, revoked_src, ai_permitted=False)
        with db:
            db.execute(
                "UPDATE stories SET display_only_url = ? WHERE id = ?", (portal, vendor_story)
            )
        ai_ledger.set_cap(db, CAP, NOW)

        (second,) = _run_q(db, model, guard, host, alice, web_search=search)
        assert second.status == "completed" and len(requests) == 1
        items = [json.loads(line) for line in model.requests[0].messages[1].text.splitlines()[2:-1]]
        assert [item["title"] for item in items if item["kind"] == "web_search"] == ["Public"]
        result = _api(host, alice, "GET", f"/api/briefings/{bid}").body["runs"][0]["result"]
        assert result["lanes_status"]["web_search"] == "searched"
        assert [cite["link"] for cite in result["citations"]] == [urls[0]]
        with db:
            db.execute("DELETE FROM briefing_runs WHERE id = ?", (rid,))
        assert (
            db.execute(
                "SELECT 1 FROM briefing_run_web_search_budget WHERE run_id = ?", (rid,)
            ).fetchone()
            is None
        )


def test_queue_limit_is_per_account_and_releases_a_claimed_slot(tmp_path: Path) -> None:
    root, _, host = _host(tmp_path)
    alice, bob = _acct(1, "analyst", "Alice"), _acct(2, "analyst", "Bob")
    principal = _principal(alice)
    form = {"name": "Desk", "mode": "focused", "scope_kind": "desk_all", "visibility": "shared"}
    with closing(host), closing(store.open_db(root)) as db:
        bid, _ = _queue(host, alice, form)
        for _ in range(49):
            briefings.queue_run(db, principal, bid, NOW, host.scope_provider)
        assert _api(host, alice, "POST", f"/api/briefings/{bid}/run").status == 400
        assert _api(host, bob, "POST", f"/api/briefings/{bid}/run").status == 200
        claim = ai_briefing.claim_next_run(db, NOW, {principal.key: principal}.get)
        assert isinstance(claim, ai_ledger.BriefingClaim)
        assert _api(host, alice, "POST", f"/api/briefings/{bid}/run").status == 200


def test_tavily_redirect_cannot_spend_a_second_briefing_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = "/redirected-search"
    json_body = b'{"results":[]}'

    def respond(_host: str, target: str) -> Answer:
        if target == path:
            return net_ok(json_body, "application/json")
        return 302, {"Location": path}, b""

    net = FakePostNet(handler=respond)
    monkeypatch.setattr(
        signal_host.weblookup,
        "Runtime",
        partial(Runtime, resolver=net.resolver, post_connect=net.post_connect),
    )
    env = signal_host.ai_environ({"CREDIT_OS_SIGNAL_AI": "1", TAVILY_API_KEY_ENV: TAVILY_KEY})
    client = signal_host._default_web_search_factory(env)(NOW.date())
    result = client.search("Public credit update")
    ((host, method, target, _body, headers),) = net.post_requests
    assert (host, method, target) == ("api.tavily.com", "POST", "/search")
    assert headers["Authorization"] == f"Bearer {TAVILY_KEY}"
    assert isinstance(result, Refused)
    assert "redirects are refused on POST" in result.reason


@pytest.mark.parametrize(
    "portal_host",
    [
        pytest.param("blinks.bloomberg.com", id="plain-host"),
        pytest.param("blinks&amp;#46;bloomberg&#x2e;com", id="html-encoded-host"),
    ],
)
def test_search_discards_vendor_urls_and_snippets_before_synthesis(
    tmp_path: Path, portal_host: str
) -> None:
    root, _, host = _host(tmp_path)
    alice = _acct(1, "analyst", "Alice")
    public = "https://public.example/news"
    historical = "https://old.example/subscriber/retained"
    with closing(host), closing(store.open_db(root)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        sid = _ven_src(db, "creditsightsmail.com", ai=0, ex=1)
        story = _ven_story(db, sid, "Subscriber bulletin", "Private vendor notice")
        with db:
            db.execute("UPDATE stories SET display_only_url = ? WHERE id = ?", (historical, story))
        hits = [
            {"url": "https://app.creditsights.com/doc/2", "title": "Approved portal"},
            {"url": historical, "title": "Historical portal"},
            {
                "url": "https://public.example/mirror",
                "title": "Snippet with approved host",
                "content": f"See {portal_host} for the reference.",
            },
            {
                "url": "https://public.example/retained",
                "title": "Snippet with historical URL",
                "content": f"See {historical} for the reference.",
            },
            {"url": public, "title": "Public update", "content": "Public report"},
        ]
        body = json.dumps({"results": hits}).encode()
        net = FakePostNet(handler=lambda _host, _path: net_ok(body, "application/json"))
        runtime = Runtime(
            env={SEARCH_API_KEY_ENV: TAVILY_KEY},
            resolver=net.resolver,
            post_connect=net.post_connect,
        )
        bid, rid = _queue(
            host,
            alice,
            {
                "name": "Focused",
                "mode": "focused",
                "scope_kind": "desk_all",
                "topic_query": "credit news",
                "allow_web_search": True,
            },
        )

        def respond(request: TurnRequest) -> AdapterReply:
            items = [json.loads(line) for line in request.messages[1].text.splitlines()[2:-1]]
            return fakes.ok(_b_json("Update", "Credit news.", [item["id"] for item in items]))

        model = fakes.FakeModel(answer=respond)
        (result,) = _run_q(
            db,
            model,
            _guard(tmp_path),
            host,
            alice,
            web_search=WebSearchClient(runtime, NOW.date()),
        )
        assert result.status == "completed"
        items = [json.loads(line) for line in model.requests[0].messages[1].text.splitlines()[2:-1]]
        assert [item["title"] for item in items] == ["Public update"]
        stored = json.loads(
            db.execute("SELECT result_json FROM briefing_runs WHERE id=?", (rid,)).fetchone()[0]
        )
        detail = _api(host, alice, "GET", f"/api/briefings/{bid}").body["runs"][0]["result"]
        assert [citation["link"] for citation in stored["citations"]] == [public]
        assert detail == stored


def test_search_excludes_later_hits_from_model_request(tmp_path: Path) -> None:
    root, _, host = _host(tmp_path)
    alice = _acct(1, "analyst", "Alice")
    with closing(host), closing(store.open_db(root)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        _queue(
            host,
            alice,
            {
                "name": "Focused",
                "mode": "focused",
                "scope_kind": "desk_all",
                "allow_web_search": True,
            },
        )

        def search(_query: str, **_dates: object) -> tuple[SearchHit, ...]:
            return (
                SearchHit(
                    "Later event",
                    "https://public.example/later",
                    "Later report.",
                    "2026-12-06",
                    "public.example",
                    STATUS_LATER,
                ),
                SearchHit(
                    "In-window event",
                    "https://public.example/current",
                    "Current report.",
                    "2026-12-04",
                    "public.example",
                    STATUS_USABLE,
                ),
            )

        model = fakes.FakeModel([fakes.ok(_b_json("Update", "Current report.", ["web:1"]))])
        _run_q(db, model, _guard(tmp_path), host, alice, web_search=search)
        items = [json.loads(line) for line in model.requests[0].messages[1].text.splitlines()[2:-1]]
        assert [item["title"] for item in items] == ["In-window event"]


def test_web_retry_after_busy_reservation_keeps_only_window_hits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, _, host = _host(tmp_path)
    alice = _acct(1, "analyst", "Alice")
    with closing(host), closing(store.open_db(root)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        bid, rid = _queue(
            host,
            alice,
            {
                "name": "Weekly credit",
                "mode": "focused",
                "scope_kind": "desk_all",
                "window_preset": "1W",
                "allow_web_search": True,
            },
        )
        dates = (
            ("too-old", "2026-11-27", STATUS_USABLE),
            ("first-day", "2026-11-28", STATUS_USABLE),
            ("last-day", "2026-12-05", STATUS_USABLE),
            ("too-new", "2026-12-06", STATUS_USABLE),
            ("malformed", "2026-11-31", STATUS_USABLE),
            ("later", "2026-12-04", STATUS_LATER),
            ("undated", None, "undated"),
        )
        searches = []

        def search(_query: str, *, date_from: date, date_to: date) -> tuple[SearchHit, ...]:
            searches.append((date_from, date_to))
            return tuple(
                SearchHit(name, f"https://wire.example/{name}", "", day, "wire.example", status)
                for name, day, status in dates
            )

        def busy(*_args: Any, **_kwargs: Any) -> int:
            error = sqlite3.OperationalError("database is locked")
            error.sqlite_errorcode = sqlite3.SQLITE_BUSY
            raise error

        model = fakes.FakeModel(
            [fakes.ok(_b_json("Credit update", "News.", ["web:1", "web:2", "web:3"]))]
        )
        guard = _guard(tmp_path)
        with monkeypatch.context() as patch:
            patch.setattr(ai_ledger, "reserve", busy)
            (first,) = _run_q(db, model, guard, host, alice, web_search=search)
        assert (first.run_id, first.status, first.error_code) == (rid, "deferred", "REFUSED")
        assert db.execute("SELECT COUNT(*) FROM ai_usage").fetchone()[0] == 0
        assert not model.requests
        assert searches == [(date(2026, 11, 28), date(2026, 12, 5))]
        cached, lane = json.loads(
            db.execute(
                "SELECT result_json FROM briefing_run_web_search_budget WHERE run_id = ?", (rid,)
            ).fetchone()[0]
        )
        assert lane == "searched"
        assert [item["published_date"] for item in cached] == ["2026-11-28", "2026-12-05", None]

        (second,) = _run_q(db, model, guard, host, alice, web_search=search)
        assert (second.run_id, second.status) == (rid, "completed")
        assert searches == [(date(2026, 11, 28), date(2026, 12, 5))]
        (req,) = model.requests
        items = [json.loads(line) for line in req.messages[1].text.splitlines()[2:-1]]
        assert [item["published"] for item in items] == ["2026-11-28", "2026-12-05", None]
        result = _api(host, alice, "GET", f"/api/briefings/{bid}").body["runs"][0]["result"]
        assert [citation["link"] for citation in result["citations"]] == [
            "https://wire.example/first-day",
            "https://wire.example/last-day",
            "https://wire.example/undated",
        ]


def test_fresh_web_revocation_in_flight_settles_without_publishing(tmp_path: Path) -> None:
    root, _, host = _host(tmp_path)
    alice = _acct(1, "analyst", "Alice")
    with closing(host), closing(store.open_db(root)) as writer, closing(store.open_db(root)) as db:
        ai_ledger.set_cap(writer, CAP, NOW)
        url = "https://wire.example/update"
        source = store.propose_source(writer, "Wire", "news", url, "Alice")
        store.set_source_state(writer, source, "approved")
        store.set_source_policy(writer, source, ai_permitted=True)
        bid, rid = _queue(
            host,
            alice,
            {
                "name": "Credit",
                "mode": "focused",
                "scope_kind": "desk_all",
                "allow_web_search": True,
            },
        )

        def search(_query: str, **_dates: object) -> tuple[SearchHit, ...]:
            return (
                SearchHit("Public update", url, "", "2026-12-05", "wire.example", STATUS_USABLE),
            )

        def revoke(_request: TurnRequest) -> AdapterReply:
            store.set_source_policy(writer, source, ai_permitted=False)
            return fakes.ok(_b_json("Credit update", "News.", ["web:1"]), usd="0.004")

        model = fakes.FakeModel(answer=revoke)
        (outcome,) = _run_q(db, model, _guard(tmp_path), host, alice, web_search=search)
        (req,) = model.requests
        items = [json.loads(line) for line in req.messages[1].text.splitlines()[2:-1]]
        assert [(item["kind"], item["title"]) for item in items] == [
            ("web_search", "Public update")
        ]
        usage = writer.execute("SELECT id, status, settled_usd FROM ai_usage").fetchall()
        assert [tuple(row) for row in usage] == [(outcome.usage_id, "settled", "0.004")]
        assert (outcome.run_id, outcome.status, outcome.error_code) == (
            rid,
            "failed_source_revoked",
            "SOURCE_REVOKED_IN_FLIGHT",
        )
        assert (
            writer.execute("SELECT result_json FROM briefing_runs WHERE id = ?", (rid,)).fetchone()[
                0
            ]
            is None
        )
        assert _api(host, alice, "GET", f"/api/briefings/{bid}").body["runs"][0]["result"] is None


def test_revoked_vendor_excerpt_is_omitted_from_focused_topic(tmp_path: Path) -> None:
    root, _, host = _host(tmp_path)
    alice = _acct(1, "analyst", "Alice")
    excerpt = "Quietly waived reporting until March"
    with closing(host), closing(store.open_db(root)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        sid = _ven_src(db, "creditsightsmail.com", ai=1, ex=1)
        _ven_story(db, sid, "Subscriber bulletin", excerpt)
        store.set_source_policy(db, sid, ai_permitted=False)
        _, public_id = _pub(
            db,
            "Public feed",
            "https://public.example/rss",
            "March reporting update",
            "The loan reporting rule stayed in force until August. "
            "The old rule was quietly waived.",
        )
        _queue(
            host,
            alice,
            {
                "name": "Focused",
                "mode": "focused",
                "scope_kind": "desk_all",
                "topic_query": excerpt,
            },
        )
        reply = _b_json("Update", "Public report.", [f"story:{public_id}"])
        model = fakes.FakeModel([fakes.ok(reply)])
        (result,) = _run_q(db, model, _guard(tmp_path), host, alice)
        assert result.status == "completed"
        payload = model.requests[0].messages[1].text
        assert "March reporting update" in payload
        assert excerpt not in payload


def _seed_four_boundary(db: sqlite3.Connection) -> int:
    ai_ledger.set_cap(db, CAP, NOW)
    _pub(db, "PubFeed", "https://pub.ex/rss", "Northbridge Open News", "NEWS_LONG_" + "x" * 490)
    p_no, _ = _pub(
        db, "DeniedFeed", "https://den.ex/rss", "Northbridge News Denied", "NEWS_DENIED_PROSE"
    )
    store.set_source_policy(db, p_no, ai_permitted=False)
    _ven_story(
        db,
        _ven_src(db, "denied.example", ai=0, ex=0),
        "Northbridge Vendor Denied",
        "VENDOR_DENIED_PROSE",
        1,
    )
    v_ok_st = _ven_story(
        db,
        _ven_src(db, "creditsightsmail.com", ai=1, ex=1),
        "Northbridge Vendor Allowed",
        "VENDOR_ALLOWED_" + "y" * 485,
        2,
    )
    with store._write_transaction(db):
        fl = store.insert_source(
            db, "Northbridge SEC", "filing", "https://www.sec.gov/edgar/nb", "Alice"
        )
        mk = store.insert_source(
            db, "ICE Market", "market", "https://fred.stlouisfed.org/ice", "Alice"
        )
    store.set_source_state(db, fl, "approved")
    store.set_source_state(db, mk, "approved")
    store.add_story(
        db,
        fl,
        Entry(
            "Northbridge: 8-K, Current report",
            "https://www.sec.gov/8k",
            NOW,
            "SECRET_FILING_SUMMARY_PROSE",
            category="8-K",
        ),
        NOW,
    )
    store.add_story(
        db,
        mk,
        Entry(
            "Northbridge Market Backdrop",
            "https://fred.stlouisfed.org/1",
            NOW,
            "ICE BofA spread 342 bps",
        ),
        NOW,
    )
    return v_ok_st


def test_ex3_four_boundary_payload_capture(tmp_path: Path) -> None:
    alice = _acct(1, "analyst", "Alice")
    sig_root, ws, h = _host(tmp_path)
    wl = ws.create(
        alice,
        {
            "name": "SecretPrivateWatchlist",
            "kind": "issuers",
            "items": ["Northbridge"],
            "shared": False,
        },
        now=NOW,
    )
    guard = _guard(tmp_path)
    with closing(store.open_db(sig_root)) as db:
        v_ok_st = _seed_four_boundary(db)
        pass_mdl = fakes.FakeModel(
            answer=lambda req: fakes.ok(
                fakes.labels_reply(
                    [
                        fakes.label(int(json.loads(ln)["id"]))
                        for ln in req.messages[1].text.splitlines()[2:-1]
                    ]
                )
            )
        )
        ai_pass.run(db, pass_mdl, guard, NOW)
        pass_dump = json.dumps([r.messages[1].text for r in pass_mdl.requests])
        form = digests.Form("NB Digest", ["All stories"], "Daily, 07:00 UTC", "Up to 3 points", "")
        did = digests.create(
            db, "Alice", digests.spec_from_form(db, "Alice", form), NOW - timedelta(days=1)
        )
        dig_mdl = fakes.FakeModel(
            [
                fakes.ok(
                    json.dumps({"points": [{"lead": "L", "body": "B", "stories": [str(v_ok_st)]}]})
                )
            ]
        )
        digests.run_now(db, "Alice", did, NOW, ai_digest.Writer(db, dig_mdl, guard, NOW))
        dig_dump = dig_mdl.requests[0].messages[1].text
        _queue(
            h,
            alice,
            {
                "name": "PW",
                "mode": "focused",
                "scope_kind": "private_watchlist",
                "scope_ref": wl["id"],
            },
        )
        br_mdl = fakes.FakeModel(
            [fakes.ok(_b_json("Credit Update", "Permitted update.", [f"story:{v_ok_st}"]))]
        )
        _run_q(db, br_mdl, guard, h, alice)
        br_dump = br_mdl.requests[0].messages[1].text
        fts_rows = cpos._query_signal_fts(db, ["Northbridge"], "2026-12-06", 20)
        like_rows = cpos._query_signal_like(db, ["Northbridge"], "2026-12-06", 20)
        cpdr_dump = json.dumps([[tuple(r) for r in fts_rows], [tuple(r) for r in like_rows]])

    for lbl, dump in (
        ("ai_pass", pass_dump),
        ("ai_digest", dig_dump),
        ("ai_briefing", br_dump),
        ("CP-DR", cpdr_dump),
    ):
        assert "342 bps" not in dump and "Market Backdrop" not in dump, lbl
        assert "Northbridge Vendor Denied" not in dump and "VENDOR_DENIED_PROSE" not in dump, lbl
        assert "Northbridge News Denied" not in dump and "NEWS_DENIED_PROSE" not in dump, lbl
        assert "app.creditsights.com" not in dump, lbl
        assert "x" * 350 not in dump and "y" * 350 not in dump, lbl
    assert "8-K, Current report" not in pass_dump and "8-K, Current report" not in dig_dump
    assert "8-K, Current report" in br_dump and "SECRET_FILING_SUMMARY_PROSE" not in br_dump
    assert "8-K, Current report" in cpdr_dump and "SECRET_FILING_SUMMARY_PROSE" not in cpdr_dump
    assert "SecretPrivateWatchlist" not in br_dump
    for item in [json.loads(line) for line in br_dump.splitlines()[2:-1]]:
        if item["kind"] == "vendor_email":
            assert item["link"] == ""
        if item["kind"] == "filing":
            assert item["summary"] == ""
    assert all(r[3] == "" for r in fts_rows if r[7] == "vendor_email")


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

    t = threading.Thread(target=worker)
    t.start()
    try:
        yield bar
        t.join(timeout=5.0)
    finally:
        bar.abort()
        t.join(timeout=5.0)
    assert err == []


@pytest.mark.parametrize("case", ["o1_ai", "o1_excerpt", "o2_ai", "o2_excerpt"])
def test_ex3_briefing_t_auth_barriers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    order, kind = case.split("_")
    alice = _acct(1, "analyst", "Alice")
    sig_root, _, h = _host(tmp_path)
    bid, _ = _queue(h, alice, {"name": "V", "mode": "focused", "scope_kind": "desk_all"})
    with closing(store.open_db(sig_root)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        sid = _ven_src(db, "cs.com", ai=1, ex=1)
        st_id = _ven_story(db, sid, "Vendor Event", "CONFIDENTIAL_EXCERPT_BODY")
        tripped, real_reserve = False, ai_ledger.reserve
        with _barrier(sig_root, sid, kind) as bar:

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
                return fakes.ok(
                    _b_json("SECRET_REVOKED_HEADLINE", "SECRET_REVOKED_BODY", [f"story:{st_id}"])
                )

            if order == "o1":
                monkeypatch.setattr(ai_ledger, "reserve", gated)
                mdl = fakes.FakeModel([fakes.ok(_b_json("H", "B", [f"story:{st_id}"]))])
            else:
                mdl = fakes.FakeModel(answer=in_flight)
            res = _run_q(db, mdl, _guard(tmp_path), h, alice)
        assert (
            len(res) == 1
            and res[0].status == "failed_source_revoked"
            and ai_ledger.switched_off(db) is None
        )
        row = db.execute("SELECT status, result_json, error_code FROM briefing_runs").fetchone()
        if order == "o1":
            assert (
                len(mdl.requests) == 0
                and db.execute("SELECT COUNT(*) FROM ai_usage").fetchone()[0] == 0
            )
            assert tuple(row) == ("failed_source_revoked", None, "SOURCE_REVOKED")
        else:
            assert len(mdl.requests) == 1 and [
                r[0] for r in db.execute("SELECT status FROM ai_usage")
            ] == ["settled"]
            assert tuple(row) == ("failed_source_revoked", None, "SOURCE_REVOKED_IN_FLIGHT")
        api_dump = json.dumps(_api(h, alice, "GET", f"/api/briefings/{bid}").body)
        assert "SECRET_REVOKED_HEADLINE" not in api_dump and "SECRET_REVOKED_BODY" not in api_dump


def test_ex3_stored_briefing_withdrawal_and_non_resurrection(tmp_path: Path) -> None:
    alice = _acct(1, "analyst", "Alice")
    sig_root, _, h = _host(tmp_path)
    bid_v, _ = _queue(h, alice, {"name": "Ven", "mode": "focused", "scope_kind": "desk_all"})
    bid_p, _ = _queue(
        h,
        alice,
        {"name": "Pub", "mode": "focused", "scope_kind": "public_issuer", "scope_ref": "AlphaCo"},
    )
    with closing(store.open_db(sig_root)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        sid = _ven_src(db, "cs.com", ai=1, ex=1)
        st_v = _ven_story(db, sid, "Vendor Debt Deal", "VENDOR_SECRET_NARRATIVE")
        _, st_p = _pub(db, "Pub", "https://p.ex/rss", "AlphaCo Bond Sale", "PUBLIC_SAFE_NARRATIVE")
        mdl = fakes.FakeModel(
            [
                fakes.ok(_b_json("Ven Head", "VENDOR_SECRET_NARRATIVE", [f"story:{st_v}"])),
                fakes.ok(_b_json("Pub Head", "PUBLIC_SAFE_NARRATIVE", [f"story:{st_p}"])),
            ]
        )
        _run_q(db, mdl, _guard(tmp_path), h, alice)
        got_v = _api(h, alice, "GET", f"/api/briefings/{bid_v}").body
        assert "VENDOR_SECRET_NARRATIVE" in json.dumps(got_v)
        portal = f"https://app.creditsights.com/doc/{st_v}"
        assert "display_only_url" not in json.dumps(got_v)
        assert portal not in json.dumps(got_v)
        for request in mdl.requests:
            assert "display_only_url" not in request.messages[1].text
            assert portal not in request.messages[1].text
        saved = db.execute(
            "SELECT result_json FROM briefing_runs WHERE briefing_id = ?", (bid_v,)
        ).fetchone()[0]
        assert "display_only_url" not in saved and portal not in saved
        stale = json.loads(saved)
        stale["citations"][0]["display_only_url"] = portal
        db.execute(
            "UPDATE briefing_runs SET result_json = ? WHERE briefing_id = ?",
            (json.dumps(stale), bid_v),
        )
        db.commit()
        retained = _api(h, alice, "GET", f"/api/briefings/{bid_v}").body
        assert retained == got_v
        for field in ("ai_permitted", "shared_excerpt_permitted"):
            store.set_source_policy(db, sid, **{field: False})
            res = _api(h, alice, "GET", f"/api/briefings/{bid_v}").body
            assert res["runs"][0][
                "withheld"
            ] is True and "VENDOR_SECRET_NARRATIVE" not in json.dumps(res)
            store.set_source_policy(db, sid, **{field: True})
            res2 = _api(h, alice, "GET", f"/api/briefings/{bid_v}").body
            assert res2["runs"][0][
                "withheld"
            ] is True and "VENDOR_SECRET_NARRATIVE" not in json.dumps(res2)
        assert "PUBLIC_SAFE_NARRATIVE" in json.dumps(
            _api(h, alice, "GET", f"/api/briefings/{bid_p}").body
        )


def test_ex3_prompt_injection_and_leak_guarded_web_search(tmp_path: Path) -> None:
    alice = _acct(1, "analyst", "Alice")
    sig_root, ws, h = _host(tmp_path)
    wl = ws.create(
        alice,
        {
            "name": "SecretWatchlistAlpha",
            "kind": "issuers",
            "items": ["Northbridge"],
            "shared": False,
        },
        now=NOW,
    )
    net = FakePostNet(handler=lambda _h, _p: net_ok(b'{"results":[]}', "application/json"))
    clk = FakeTime()
    ws_client = WebSearchClient(
        Runtime(
            net.resolver,
            net.connect,
            clk.clock,
            clk.sleep,
            lambda: NOW,
            {SEARCH_API_KEY_ENV: TAVILY_KEY},
            post_connect=net.post_connect,
        ),
        NOW.date(),
    )
    guard = _guard(tmp_path)
    with closing(store.open_db(sig_root)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        st_v = _ven_story(
            db,
            _ven_src(db, "cs.com", ai=1, ex=1),
            "Northbridge confidential call",
            "SECRET_VENDOR_TERM_XYZ",
        )
        _queue(h, alice, {"name": "Inj", "mode": "focused", "scope_kind": "desk_all"})
        mdl = fakes.FakeModel(
            [
                fakes.ok(
                    _b_json(
                        "Title",
                        "Update see https://evil.example now.",
                        ["story:999999", f"story:{st_v}"],
                    )
                )
            ]
        )
        _run_q(db, mdl, guard, h, alice)
        stored = _api(h, alice, "GET", "/api/briefings/1").body["runs"][0]["result"]
        assert "evil.example" not in json.dumps(stored) and "999999" not in json.dumps(stored)
        assert [c["id"] for c in stored["citations"]] == [f"story:{st_v}"]

        for bad_topic in (
            "SecretWatchlistAlpha",
            "BL1234567",
            "MNPI update",
            "SECRET_VENDOR_TERM_XYZ",
        ):
            bid, _ = _queue(
                h,
                alice,
                {
                    "name": "Leak",
                    "mode": "focused",
                    "scope_kind": "private_watchlist",
                    "scope_ref": wl["id"],
                    "topic_query": bad_topic,
                    "allow_web_search": True,
                },
            )
            mdl.replies.append(fakes.ok(_b_json("H", "S", [f"story:{st_v}"])))
            _run_q(db, mdl, guard, h, alice, web_search=ws_client)
            assert (
                _api(h, alice, "GET", f"/api/briefings/{bid}").body["runs"][0]["result"][
                    "lanes_status"
                ]["web_search"]
                == "blocked_leak_guard"
            )
            assert net.post_requests == []

        _queue(
            h,
            alice,
            {"name": "Pulse", "mode": "pulse", "scope_kind": "desk_all", "allow_web_search": True},
        )
        mdl.replies.append(fakes.ok(_b_json("Pulse", "Market ok.", [f"story:{st_v}"])))
        _run_q(db, mdl, guard, h, alice, web_search=ws_client)
        assert 1 <= len(net.post_requests) <= 8
        for _, _, _, body, _ in net.post_requests:
            assert body is not None
            request = json.loads(body)
            assert request["start_date"] < request["end_date"] == NOW.date().isoformat()
            assert any(label in request["query"] for label in leak_guard.PULSE_ALLOWED_LABELS)


def test_ex3_worked_rrf_oracle_and_syndicated_nothing_solid(tmp_path: Path) -> None:
    items = (
        fusion.FusionItem(
            "B",
            "Deal B",
            "m_and_a",
            "creditsights",
            _ORACLE_T,
            (fusion.LaneHit("vendor_email", 1), fusion.LaneHit("news", 1)),
            (fusion.Corroborator("B2", "reuters", "Deal B wire report"),),
        ),
        fusion.FusionItem(
            "D",
            "Action D",
            "rating_action",
            "sp_global",
            _ORACLE_T,
            (fusion.LaneHit("ratings", 1),),
        ),
        fusion.FusionItem(
            "A", "Filing A", "official_filing", "sec", _ORACLE_T, (fusion.LaneHit("filing", 1),)
        ),
        fusion.FusionItem(
            "C",
            "Note C",
            "commentary",
            "bloomberg",
            _ORACLE_T,
            (fusion.LaneHit("news", 2), fusion.LaneHit("web_search", 1)),
            (fusion.Corroborator("C2", "ft", "Note C"),),
        ),
    )
    out = fusion.fuse_items(items)
    assert [(s.item_key, s.score, s.confidence) for s in out.items] == [
        ("B", Decimal("0.041311"), "solid"),
        ("D", Decimal("0.031967"), "solid"),
        ("A", Decimal("0.028689"), "solid"),
        ("C", Decimal("0.023406"), "not_solid"),
    ]
    alice = _acct(1, "analyst", "Alice")
    sig_root, _, h = _host(tmp_path)
    bid, _ = _queue(h, alice, {"name": "EmptyPulse", "mode": "pulse", "scope_kind": "desk_all"})
    with closing(store.open_db(sig_root)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        _, st1 = _pub(db, "Wire1", "https://w1.ex/rss", "Generic Market Chatter", "Weak commentary")
        s2 = store.propose_source(db, "Wire2", "news", "https://w2.ex/rss", "Alice")
        store.set_source_state(db, s2, "approved")
        with store._write_transaction(db):
            db.execute(
                "INSERT INTO story_duplicates(story_id, duplicate_source_id, link, link_key,"
                " published_at, seen_at) VALUES(?, ?, 'https://w2.ex/1', 'k1', ?, ?)",
                (st1, s2, STAMP, STAMP),
            )
        mdl = fakes.FakeModel([fakes.ok(_b_json("Should not call", "Nope", []))])
        res = _run_q(db, mdl, _guard(tmp_path), h, alice)
        assert (
            res[0].status == "completed" and res[0].nothing_material is True and mdl.requests == []
        )
        assert db.execute("SELECT COUNT(*) FROM ai_usage").fetchone()[0] == 0
        body = _api(h, alice, "GET", f"/api/briefings/{bid}").body["runs"][0]["result"]
        assert body["nothing_material"] is True and body["headline"] == ai_briefing.NOTHING_HEADLINE


def test_ex3_triggered_by_revocation_and_legacy_gate_isolation(tmp_path: Path) -> None:
    alice, bob = _acct(1, "analyst", "Alice"), _acct(2, "reader", "Bob")
    sig_root, ws, h = _host(tmp_path)
    swl = ws.create(
        alice, {"name": "SharedWL", "kind": "issuers", "items": ["Acme"], "shared": True}, now=NOW
    )
    bid = int(
        _api(
            h,
            alice,
            "POST",
            "/api/briefings",
            {
                "name": "SW",
                "mode": "pulse",
                "visibility": "shared",
                "scope_kind": "shared_watchlist",
                "scope_ref": swl["id"],
            },
        ).body["id"]
    )
    _api(h, bob, "POST", f"/api/briefings/{bid}/run")
    ws.update(
        alice,
        swl["id"],
        {"name": "SharedWL", "kind": "issuers", "items": ["Acme"], "shared": False},
        expected_revision=1,
        now=NOW,
    )
    guard = _guard(tmp_path)
    with closing(store.open_db(sig_root)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        mdl = fakes.FakeModel()
        lk = lambda n: _principal(bob) if n == "Bob" else _principal(alice)
        res = ai_briefing.run_queued(
            db, mdl, guard, NOW, principal_lookup=lk, scope_provider=h.scope_provider
        )
        assert res[0].status == "cancelled_auth_revoked" and mdl.requests == []
        assert db.execute("SELECT COUNT(*) FROM ai_usage").fetchone()[0] == 0

        _queue(h, alice, {"name": "NoAcct", "mode": "pulse", "scope_kind": "desk_all"})
        res_none = ai_briefing.run_queued(
            db, mdl, guard, NOW, principal_lookup=lambda _n: None, scope_provider=h.scope_provider
        )
        assert res_none[0].status == "cancelled_auth_revoked" and mdl.requests == []

        swl2 = ws.create(
            alice,
            {"name": "SharedWL2", "kind": "issuers", "items": ["Acme"], "shared": True},
            now=NOW,
        )
        _, st_id = _pub(db, "Pub2", "https://p2.ex/rss", "Acme Rating Upgrade", "Acme up")
        b_sw2 = int(
            _api(
                h,
                alice,
                "POST",
                "/api/briefings",
                {
                    "name": "SW2",
                    "mode": "focused",
                    "visibility": "shared",
                    "scope_kind": "shared_watchlist",
                    "scope_ref": swl2["id"],
                },
            ).body["id"]
        )
        _api(h, bob, "POST", f"/api/briefings/{b_sw2}/run")

        def unshare_in_flight(_req: Any) -> Any:
            ws.update(
                alice,
                swl2["id"],
                {"name": "SharedWL2", "kind": "issuers", "items": ["Acme"], "shared": False},
                expected_revision=1,
                now=NOW,
            )
            return fakes.ok(_b_json("LEAK_IF_STORED", "LEAK_BODY", [f"story:{st_id}"]))

        res_tx2 = ai_briefing.run_queued(
            db,
            fakes.FakeModel(answer=unshare_in_flight),
            guard,
            NOW,
            principal_lookup=lk,
            scope_provider=h.scope_provider,
        )
        assert res_tx2[0].status == "cancelled_auth_revoked"
        assert (
            db.execute(
                "SELECT result_json FROM briefing_runs WHERE id=?", (res_tx2[0].run_id,)
            ).fetchone()[0]
            is None
        )

    rulings = tmp_path / "rulings-gate"
    _write_ruling(rulings, day="2026-11-25", briefing=False)
    env = fakes.environ(tmp_path)
    bid2, _ = _queue(h, alice, {"name": "Desk", "mode": "pulse", "scope_kind": "desk_all"})
    with closing(store.open_db(sig_root)) as db:
        off_setup = ai_run.Setup(env, rulings, fakes.refusing_factory, lambda: NOW)
        assert (
            ai_run.briefing_pass(
                db,
                NOW,
                off_setup,
                principal_lookup=lambda _n: _principal(alice),
                scope_provider=h.scope_provider,
            )
            == []
        )
        g = ai_run.status(db, NOW, off_setup)
        assert (
            g.gate.allows("stories") and g.gate.allows("digest") and not g.gate.allows("briefing")
        )

    _write_ruling(rulings, day="2026-12-05", briefing=True)
    hosted_off = service.Loop(
        sig_root,
        fetch_fn=lambda *_a: (_ for _ in ()).throw(AssertionError("no fetch")),
        ai=ai_run.Setup(signal_host.ai_environ(env), rulings, fakes.refusing_factory, lambda: NOW),
        principal_lookup=lambda _n: _principal(alice),
        scope_provider=h.scope_provider,
    )
    with closing(store.open_db(sig_root)) as db:
        assert (
            ai_run.briefing_pass(
                db, NOW, hosted_off.ai, principal_lookup=lambda _n: _principal(alice)
            )
            == []
        )

    def multi_answer(req: Any) -> Any:
        if "Label these stories" in req.messages[0].text:
            return fakes.ok(
                fakes.labels_reply(
                    [
                        fakes.label(int(json.loads(ln)["id"]))
                        for ln in req.messages[1].text.splitlines()[2:-1]
                    ]
                )
            )
        return fakes.ok(_b_json("Loop Brief", "Completed in loop.", [f"story:{st_id}"]))

    hosted_on = service.Loop(
        sig_root,
        fetch_fn=lambda *_a: service.fetch.Fetched(b"<rss/>", None, None),
        ai=ai_run.Setup(
            signal_host.ai_environ({**env, "CREDIT_OS_SIGNAL_AI": "1"}),
            rulings,
            lambda _c, _p: fakes.FakeModel(answer=multi_answer),
            lambda: NOW,
        ),
        principal_lookup=lambda _n: _principal(alice),
        scope_provider=h.scope_provider,
    )
    hosted_on.run_once(NOW)
    assert hosted_on.briefing_error is None
    assert _api(h, alice, "GET", f"/api/briefings/{bid2}").body["runs"][0]["status"] == "completed"
