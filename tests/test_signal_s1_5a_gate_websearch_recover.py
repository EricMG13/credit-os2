"""S1.5a tests: WebSearch freshness, ai_gate purposes: header, and briefing_runs recovery."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from signal_ai_fakes import CONFIG, LUNA_HOLD, environ, setup
from test_cpdr_websearch import BRAVE_KEY, TAVILY_KEY, FakePostNet
from test_weblookup import CUTOFF, FakeNet, FakeTime, ok

from deploy_workflow.research.weblookup import Refused, Runtime
from deploy_workflow.research.websearch import (
    BRAVE_HOST,
    SEARCH_API_KEY_ENV,
    SEARCH_PROVIDER_ENV,
    TAVILY_HOST,
    WebSearchClient,
)
from deploy_workflow.signal import ai_gate, ai_ledger, ai_run, store
from react_frontend import signal_host

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def _search_runtime(net: FakeNet, env: dict[str, str]) -> Runtime:
    clock = FakeTime()
    post_connect = net.post_connect if isinstance(net, FakePostNet) else None
    return Runtime(
        resolver=net.resolver,
        connect=net.connect,
        clock=clock.clock,
        sleep=clock.sleep,
        now=lambda: NOW,
        env=env,
        post_connect=post_connect,
    )


# 1. WebSearchClient date_from / date_to freshness ------------------------------------------------


def _hit(title: str, slug: str, field: str | None = None, day: str | None = None) -> dict[str, str]:
    row = {
        "title": title,
        "url": f"https://ir.northbridge.com/{slug}",
        "description": "D.",
        "content": "D.",
    }
    if field and day:
        row[field] = day
    return row


def test_websearch_omitting_dates_keeps_brave_url_and_tavily_payload_byte_identical() -> None:
    brave_net = FakeNet(handler=lambda _h, _p: ok(b'{"web":{"results":[]}}', "application/json"))
    brave = WebSearchClient(_search_runtime(brave_net, {SEARCH_API_KEY_ENV: BRAVE_KEY}), CUTOFF)
    assert not isinstance(brave.search("Northbridge Holdings", count=4), Refused)
    assert brave_net.requests[0][1] == "/res/v1/web/search?q=Northbridge+Holdings&count=4"

    tavily_net = FakePostNet(
        pages={(TAVILY_HOST, "/search"): ok(b'{"results":[]}', "application/json")}
    )
    tavily_env = {SEARCH_API_KEY_ENV: TAVILY_KEY, SEARCH_PROVIDER_ENV: "tavily"}
    tavily = WebSearchClient(_search_runtime(tavily_net, tavily_env), CUTOFF)
    assert not isinstance(tavily.search("Northbridge Holdings", count=4), Refused)
    expected_body = json.dumps(
        {
            "query": "Northbridge Holdings",
            "max_results": 4,
            "search_depth": "basic",
            "include_answer": False,
            "include_raw_content": False,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    assert tavily_net.post_requests[0][3] == expected_body


def test_websearch_date_window_encodes_brave_freshness_and_tavily_dates_with_cutoff_clamp() -> None:
    brave_body = {
        "web": {
            "results": [
                _hit("In-window story", "in", "age", "2025-06-15"),
                _hit("Pre-window story", "old", "age", "2025-05-01"),
                _hit("Post-cutoff story", "late", "age", "2025-07-05"),
                _hit("Undated story", "undated"),
            ]
        }
    }
    brave_net = FakeNet(
        handler=lambda _h, _p: ok(json.dumps(brave_body).encode(), "application/json")
    )
    brave = WebSearchClient(_search_runtime(brave_net, {SEARCH_API_KEY_ENV: BRAVE_KEY}), CUTOFF)
    out_brave = brave.search(
        "Northbridge",
        date_from=date(2025, 6, 1),
        date_to=date(2025, 7, 15),  # > CUTOFF (2025-06-30), clamped to CUTOFF
    )
    assert not isinstance(out_brave, Refused)
    assert brave_net.requests[0][0] == BRAVE_HOST
    assert brave_net.requests[0][1].endswith("&freshness=2025-06-01to2025-06-30")
    assert [(h.title, h.status) for h in out_brave.hits] == [
        ("In-window story", "usable"),
        ("Undated story", "undated"),
    ]

    tavily_body = {
        "results": [
            _hit("Tavily in window", "tavily", "published_date", "2025-06-20"),
            _hit("Tavily post-cutoff", "tavily-late", "published_date", "2025-07-02"),
        ]
    }
    tavily_net = FakePostNet(
        pages={(TAVILY_HOST, "/search"): ok(json.dumps(tavily_body).encode(), "application/json")}
    )
    tavily_env = {SEARCH_API_KEY_ENV: TAVILY_KEY, SEARCH_PROVIDER_ENV: "tavily"}
    tavily = WebSearchClient(_search_runtime(tavily_net, tavily_env), CUTOFF)
    out_tavily = tavily.search(
        "Northbridge", count=3, date_from=date(2025, 6, 1), date_to=date(2025, 7, 10)
    )
    assert not isinstance(out_tavily, Refused)
    raw_post = tavily_net.post_requests[0][3]
    assert raw_post is not None
    assert json.loads(raw_post.decode("utf-8")) == {
        "query": "Northbridge",
        "max_results": 3,
        "search_depth": "basic",
        "include_answer": False,
        "include_raw_content": False,
        "start_date": "2025-06-01",
        "end_date": "2025-06-30",
    }
    assert [(h.title, h.status) for h in out_tavily.hits] == [("Tavily in window", "usable")]


@pytest.mark.parametrize(
    ("date_from", "date_to"),
    [
        (date(2025, 7, 1), date(2025, 7, 10)),  # starts after CUTOFF (2025-06-30)
        (date(2025, 6, 15), date(2025, 6, 1)),  # inverted range
        (date(2025, 6, 1), None),  # half-specified
        (None, date(2025, 6, 15)),  # half-specified
        (datetime(2025, 6, 1, tzinfo=UTC), date(2025, 6, 15)),  # datetime rejected
        (date(2025, 6, 1), datetime(2025, 6, 15, tzinfo=UTC)),  # datetime rejected
    ],
)
def test_websearch_invalid_date_bounds_refuse_with_zero_http_and_zero_budget(
    date_from: Any, date_to: Any
) -> None:
    net = FakeNet(handler=lambda _h, _p: (_ for _ in ()).throw(AssertionError("no HTTP call")))
    client = WebSearchClient(_search_runtime(net, {SEARCH_API_KEY_ENV: BRAVE_KEY}), CUTOFF)
    res = client.search("Northbridge", date_from=date_from, date_to=date_to)
    assert isinstance(res, Refused)
    assert net.connections == []
    assert net.requests == []
    assert client.searches_used == 0


# 2. ai_gate 8-case activation suite (EX-3 / R4-W1, strictly inside tmp_path) ---------------------


def _legacy_ruling(day: str = "2026-11-25", cap: str = "25") -> str:
    return (
        "# Standing ruling: Signal AI pass\n\n"
        f"lifts: live-provider-pause\nby: user\ndate: {day}\n"
        f"configs: copilot-luna-xhigh\ncap_usd: {cap}\n\n"
        "The owner approved stories and digest.\n"
    )


def _briefing_ruling(
    day: str = "2026-12-05", cap: str = "25", purposes: str = "stories, digest, briefing"
) -> str:
    return (
        "# Standing ruling amendment: Signal AI pass adds Briefings\n\n"
        f"lifts: live-provider-pause\nby: user\ndate: {day}\n"
        f"configs: copilot-luna-xhigh\ncap_usd: {cap}\npurposes: {purposes}\n\n"
        "The owner approved briefings.\n"
    )


@pytest.fixture
def gate_world(tmp_path: Path) -> Any:
    db = store.open_db(tmp_path / "store")
    ai_ledger.set_cap(db, Decimal(25), NOW)
    rulings = tmp_path / "rulings"
    rulings.mkdir()
    yield db, rulings, environ(tmp_path)
    db.close()


def test_ai_gate_eight_case_activation_suite(gate_world: Any, tmp_path: Path) -> None:
    db, rulings, env = gate_world
    legacy_path = rulings / "2026-11-25-signal-ai-pass.md"
    legacy_path.write_text(_legacy_ruling(), encoding="utf-8")

    # Case 1: Legacy ruling without purposes: -> stories & digest ON, briefing OFF
    g1 = ai_gate.check(db, env, rulings, NOW)
    assert g1.on
    assert g1.allows("stories") and g1.allows("digest") and not g1.allows("briefing")
    assert g1.purposes == ai_gate.LEGACY_PURPOSES

    # Case 2: Draft file outside docs/rulings/ leaves legacy stories/digest unaffected, briefing OFF
    draft_outside = tmp_path / "specs" / "2026-12-05-signal-ai-pass-draft.md"
    draft_outside.parent.mkdir()
    draft_outside.write_text(_briefing_ruling("____-__-__"), encoding="utf-8")
    g2 = ai_gate.check(db, env, rulings, NOW)
    assert g2.on and g2.allows("stories") and g2.allows("digest") and not g2.allows("briefing")

    # Case 3: Stray -draft.md inside rulings/ -> rejected fail-closed (all 3 OFF)
    stray = rulings / "2026-12-05-signal-ai-pass-draft.md"
    stray.write_text(_briefing_ruling(), encoding="utf-8")
    g3 = ai_gate.check(db, env, rulings, NOW)
    assert not g3.on and g3.purposes == frozenset()
    assert not g3.allows("stories") and not g3.allows("digest") and not g3.allows("briefing")
    stray.unlink()

    # Case 4: Mismatched filename date vs date: header -> rejected fail-closed
    amendment = rulings / "2026-12-05-signal-ai-pass.md"
    amendment.write_text(_briefing_ruling(day="2026-12-04"), encoding="utf-8")
    g4 = ai_gate.check(db, env, rulings, NOW)
    assert not g4.on and not g4.allows("stories") and not g4.allows("briefing")

    # Case 5: Valid amendment with matching date: and purposes: directly below cap_usd: -> all 3 ON
    amendment.write_text(_briefing_ruling(), encoding="utf-8")
    g5 = ai_gate.check(db, env, rulings, NOW)
    assert g5.on
    assert g5.allows("stories") and g5.allows("digest") and g5.allows("briefing")
    assert g5.purposes == ai_gate.ALL_PURPOSES

    # Case 6: Hosted loop (CREDIT_OS_SIGNAL_AI absent vs "1") vs owner CLI (direct ai_gate.check)
    assert "CREDIT_OS_SIGNAL_AI" not in env
    assert ai_gate.check(db, env, rulings, NOW).allows("briefing")  # CLI without hosted switch
    hosted_off = ai_gate.check(db, signal_host.ai_environ(env), rulings, NOW)
    assert not hosted_off.on and not hosted_off.allows("briefing")
    hosted_on = ai_gate.check(
        db, signal_host.ai_environ({**env, "CREDIT_OS_SIGNAL_AI": "1"}), rulings, NOW
    )
    assert hosted_on.on and hosted_on.allows("stories") and hosted_on.allows("briefing")

    # Case 7: Removing ONLY the newer briefing amendment restores legacy 2026-11-25
    amendment.unlink()
    g7 = ai_gate.check(db, env, rulings, NOW)
    assert g7.on and g7.ruling == legacy_path
    assert g7.allows("stories") and g7.allows("digest") and not g7.allows("briefing")

    # Case 8: Withdrawing all rulings disables all 3
    legacy_path.unlink()
    g8 = ai_gate.check(db, env, rulings, NOW)
    assert not g8.on and g8.purposes == frozenset()
    assert not g8.allows("stories") and not g8.allows("digest") and not g8.allows("briefing")


@pytest.mark.parametrize(
    "text",
    [
        _legacy_ruling() + "\npurposes: stories, digest, briefing\n",  # body line refused
        _legacy_ruling().replace(
            "cap_usd: 25", "cap_usd: 25\n\npurposes: stories, digest"
        ),  # blank line
        _legacy_ruling().replace(
            "configs: copilot-luna-xhigh\ncap_usd: 25",
            "purposes: stories, digest\nconfigs: copilot-luna-xhigh\ncap_usd: 25",
        ),  # above cap_usd:
        _briefing_ruling(purposes="stories, digest\npurposes: briefing"),  # duplicate header line
        _briefing_ruling(purposes="stories, unknown_mode"),  # unknown purpose
        _briefing_ruling(purposes="stories, stories"),  # duplicate token
        _briefing_ruling(purposes=""),  # empty list
        _briefing_ruling(purposes="stories,"),  # trailing comma empty token
    ],
)
def test_ai_gate_rejects_misplaced_duplicate_or_invalid_purposes_fail_closed(
    gate_world: Any, text: str
) -> None:
    db, rulings, env = gate_world
    (rulings / "2026-12-05-signal-ai-pass.md").write_text(text, encoding="utf-8")
    gate = ai_gate.check(db, env, rulings, NOW)
    assert not gate.on
    assert gate.purposes == frozenset()
    assert not gate.allows("stories") and not gate.allows("digest") and not gate.allows("briefing")


# 3. ai_run.recover() stale briefing_runs crash recovery -----------------------------------------


def _seed_briefing(db: sqlite3.Connection, owner: str = "Mara L") -> int:
    stamp = store._utc_text(NOW - timedelta(hours=2))
    cur = db.execute(
        "INSERT INTO briefings(owner, name, mode, visibility, scope_kind, created_at, updated_at)"
        " VALUES(?, 'Credit Pulse', 'pulse', 'private', 'desk_all', ?, ?)",
        (owner, stamp, stamp),
    )
    assert cur.lastrowid is not None
    return int(cur.lastrowid)


def _insert_briefing_run(
    db: sqlite3.Connection, briefing_id: int, *, claimed_at: datetime, ai_usage_id: int | None
) -> int:
    stamp = store._utc_text(claimed_at)
    cur = db.execute(
        "INSERT INTO briefing_runs(briefing_id, triggered_by, status, claimed_by, claimed_at,"
        " ai_usage_id, created_at) VALUES(?, 'Mara L', 'claimed', 'worker-1', ?, ?, ?)",
        (briefing_id, stamp, ai_usage_id, store._utc_text(claimed_at - timedelta(seconds=5))),
    )
    assert cur.lastrowid is not None
    return int(cur.lastrowid)


def test_recover_stale_briefing_run_settled_marks_failed_unrecorded_and_keeps_usage_id(
    tmp_path: Path,
) -> None:
    db = store.open_db(tmp_path / "store")
    ai_ledger.set_cap(db, Decimal(25), NOW)
    briefing_id = _seed_briefing(db)
    stale_at = NOW - ai_ledger.CALL_BOUND - timedelta(minutes=2)
    usage_id = ai_ledger.reserve(db, "stories", CONFIG, LUNA_HOLD, stale_at, ruled_cap=Decimal(25))
    ai_ledger.settle(db, usage_id, Decimal("0.012"), "ok", stale_at + timedelta(seconds=10))
    run_id = _insert_briefing_run(db, briefing_id, claimed_at=stale_at, ai_usage_id=usage_id)

    assert ai_run.recover(db, setup(tmp_path, clock=NOW)) == (0, 1)
    assert ai_ledger.switched_off(db) is None
    row = db.execute(
        "SELECT status, error_code, ai_usage_id, finished_at FROM briefing_runs WHERE id = ?",
        (run_id,),
    ).fetchone()
    assert tuple(row) == (
        "failed_unrecorded",
        "INTERRUPTED_AFTER_SETTLEMENT",
        usage_id,
        store._utc_text(NOW),
    )
    usage = db.execute(
        "SELECT status, settled_usd FROM ai_usage WHERE id=?", (usage_id,)
    ).fetchone()
    assert tuple(usage) == ("settled", "0.012")
    db.close()


def test_recover_stale_briefing_run_open_or_unlinked_marks_failed_interrupted_and_leaves_fresh(
    tmp_path: Path,
) -> None:
    db = store.open_db(tmp_path / "store")
    ai_ledger.set_cap(db, Decimal(25), NOW)
    briefing_id = _seed_briefing(db)
    stale_at = NOW - ai_ledger.CALL_BOUND - timedelta(minutes=2)
    fresh_at = NOW - timedelta(minutes=5)

    open_usage_id = ai_ledger.reserve(
        db, "stories", CONFIG, LUNA_HOLD, stale_at, ruled_cap=Decimal(25)
    )
    not_sent_usage_id = ai_ledger.reserve(
        db, "stories", CONFIG, LUNA_HOLD, stale_at, ruled_cap=Decimal(25)
    )
    ai_ledger.settle(db, not_sent_usage_id, Decimal(0), "not_sent: KeyMissing", stale_at)

    r_open = _insert_briefing_run(db, briefing_id, claimed_at=stale_at, ai_usage_id=open_usage_id)
    r_null = _insert_briefing_run(db, briefing_id, claimed_at=stale_at, ai_usage_id=None)
    r_not_sent = _insert_briefing_run(
        db, briefing_id, claimed_at=stale_at, ai_usage_id=not_sent_usage_id
    )
    r_fresh = _insert_briefing_run(db, briefing_id, claimed_at=fresh_at, ai_usage_id=None)

    held, recovered = ai_run.recover(db, setup(tmp_path, clock=NOW))
    assert (held, recovered) == (1, 3)
    assert ai_ledger.switched_off(db) is not None
    open_status = db.execute(
        "SELECT status FROM ai_usage WHERE id = ?", (open_usage_id,)
    ).fetchone()[0]
    assert open_status == "unknown"

    rows = {
        int(r["id"]): (r["status"], r["error_code"], r["finished_at"])
        for r in db.execute("SELECT id, status, error_code, finished_at FROM briefing_runs")
    }
    expected_fin = store._utc_text(NOW)
    assert rows[r_open] == ("failed_interrupted", "INTERRUPTED_BEFORE_SETTLEMENT", expected_fin)
    assert rows[r_null] == ("failed_interrupted", "INTERRUPTED_BEFORE_SETTLEMENT", expected_fin)
    assert rows[r_not_sent] == ("failed_interrupted", "INTERRUPTED_BEFORE_SETTLEMENT", expected_fin)
    assert rows[r_fresh] == ("claimed", None, None)
    db.close()


def test_recover_succeeds_cleanly_on_legacy_pre_v12_db_without_briefing_runs(
    tmp_path: Path,
) -> None:
    db = sqlite3.connect(tmp_path / "legacy.db")
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    for script in store.MIGRATIONS[:11]:
        db.executescript(script)
    assert (
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='briefing_runs'"
        ).fetchone()
        is None
    )
    assert ai_run.recover(db, setup(tmp_path, clock=NOW)) == (0, 0)
    db.close()


def test_ai_gate_allows_issuer_check_public_header_below_purposes(gate_world: Any) -> None:
    db, rulings, env = gate_world
    text = _briefing_ruling().replace(
        "purposes: stories, digest, briefing\n",
        'purposes: stories, digest, briefing\nissuer_check_public: {"Next plc":["Next"]}\n',
    )
    (rulings / "2026-12-05-signal-ai-pass.md").write_text(text, encoding="utf-8")
    gate = ai_gate.check(db, {**env, "CREDIT_OS_SIGNAL_ISSUER_CHECK": "1"}, rulings, NOW)
    assert gate.on and gate.allows("briefing") and gate.issuer_scope == (("Next plc", ("Next",)),)


def test_recover_leaves_live_open_usage_claimed_and_distinguishes_sent_outcomes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = store.open_db(tmp_path / "store")
    ai_ledger.set_cap(db, Decimal(25), NOW)
    bid = _seed_briefing(db)
    t_claim = NOW - ai_ledger.CALL_BOUND - timedelta(minutes=2)
    t_reserve = NOW - ai_ledger.CALL_BOUND + timedelta(minutes=1)  # live after pre-model search
    uid_live = ai_ledger.reserve(db, "stories", CONFIG, LUNA_HOLD, t_reserve, ruled_cap=Decimal(25))
    rid_live = _insert_briefing_run(db, bid, claimed_at=t_claim, ai_usage_id=uid_live)
    in_tx: list[bool] = []
    orig = ai_run.recover_briefing_claims
    monkeypatch.setattr(
        ai_run,
        "recover_briefing_claims",
        lambda c, cut, n: (in_tx.append(c.in_transaction), orig(c, cut, n))[1],
    )
    s_sql = "SELECT status FROM briefing_runs WHERE id=?"
    assert ai_run.recover(db, setup(tmp_path, clock=NOW)) == (0, 0)
    assert in_tx == [True] and db.execute(s_sql, (rid_live,)).fetchone()[0] == "claimed"

    uid_old_open = ai_ledger.reserve(
        db, "stories", CONFIG, LUNA_HOLD, t_claim, ruled_cap=Decimal(25)
    )
    rid_old_open = _insert_briefing_run(db, bid, claimed_at=t_claim, ai_usage_id=uid_old_open)
    assert ai_run.recover_briefing_claims(db, NOW - ai_ledger.CALL_BOUND, NOW) == 0
    assert db.execute(s_sql, (rid_old_open,)).fetchone()[0] == "claimed"

    uid_known = ai_ledger.reserve(db, "stories", CONFIG, LUNA_HOLD, t_claim, ruled_cap=Decimal(25))
    ai_ledger.settle(db, uid_known, Decimal(0), "sent_known: 400", t_claim)
    uid_usage = ai_ledger.reserve(db, "stories", CONFIG, LUNA_HOLD, t_claim, ruled_cap=Decimal(25))
    ai_ledger.settle(db, uid_usage, Decimal("0.011"), "sent_usage: ok", t_claim)
    r_known = _insert_briefing_run(db, bid, claimed_at=t_claim, ai_usage_id=uid_known)
    r_usage = _insert_briefing_run(db, bid, claimed_at=t_claim, ai_usage_id=uid_usage)
    assert ai_run.recover_briefing_claims(db, NOW - ai_ledger.CALL_BOUND, NOW) == 2
    q = "SELECT status, error_code FROM briefing_runs WHERE id=?"
    assert tuple(db.execute(q, (r_known,)).fetchone()) == (
        "failed_interrupted",
        "INTERRUPTED_BEFORE_SETTLEMENT",
    )
    assert tuple(db.execute(q, (r_usage,)).fetchone()) == (
        "failed_unrecorded",
        "INTERRUPTED_AFTER_SETTLEMENT",
    )
    db.close()
