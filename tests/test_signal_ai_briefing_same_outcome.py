"""D1663 API regressions using synthetic accounts and local provider transport."""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypedDict, cast

import pytest
import signal_ai_fakes as fakes
import test_signal_ai_briefing_r2 as r2
from signal_briefing_api import _api, _queue
from test_cpdr_websearch import TAVILY_KEY, FakePostNet
from test_weblookup import Answer, FakeTime, ok

from deploy_workflow import reference_portfolios as rp
from deploy_workflow.accounts.store import Account
from deploy_workflow.http_base import Reply
from deploy_workflow.research.weblookup import Runtime
from deploy_workflow.research.websearch import SEARCH_API_KEY_ENV, WebSearchClient
from deploy_workflow.signal import ai_briefing, ai_call, ai_ledger, store
from react_frontend.signal_host import SignalHost

FUND_NAME = "Larkspur Income Fund"
PUBLIC_TOPIC = "Bond refinancing"
EMPTY = ok(b'{"results":[]}', "application/json")
REFUSED: Answer = (500, {}, b"")
SEARCH_LOGGER = "deploy_workflow.signal.briefing_prep"
STOP_REASON = "blocked_private_name"


@dataclass(frozen=True)
class _Desk:
    db: sqlite3.Connection
    host: SignalHost
    requester: Account
    guard: ai_call.Guard


@dataclass(frozen=True)
class _SearchCase:
    answer: Answer = EMPTY
    configured: bool = True
    expected_posts: int = 1
    saved: Literal["empty", "truncated"] | None = None
    logged_lane: str | None = None


class _Result(TypedDict):
    lanes_status: dict[str, str]
    citations: list[dict[str, object]]


class _Run(TypedDict):
    briefing_id: str
    status: str
    error_code: str | None
    result: _Result | None


@pytest.fixture
def desk(tmp_path: Path) -> Iterator[_Desk]:
    requester = r2._acct(1, "analyst", "Alice")
    owner = r2._acct(2, "analyst", "Bob")
    root, _, portfolios, host = r2._host(tmp_path, run_owner_lookup={"run-b": owner.id}.get)
    with closing(host), closing(store.open_db(root)) as db:
        rp.Store(portfolios.root / "runs" / "run-b").save(
            rp.Portfolio("custom", FUND_NAME, "custom", r2.NOW.date(), r2.NOW, (), ())
        )
        scope = host.scope_provider
        assert scope.can_read(r2._principal(owner), "private_fund", "run-b:custom")
        assert not scope.can_read(r2._principal(requester), "private_fund", "run-b:custom")
        ai_ledger.set_cap(db, r2.CAP, r2.NOW)
        yield _Desk(db, host, requester, r2._guard(tmp_path))


def _search(answer: Answer, *, configured: bool = True) -> tuple[WebSearchClient, FakePostNet]:
    net = FakePostNet(handler=lambda _host, _path: answer)
    clock = FakeTime()
    runtime = Runtime(
        resolver=net.resolver,
        connect=net.connect,
        clock=clock.clock,
        sleep=clock.sleep,
        now=lambda: r2.NOW,
        env={SEARCH_API_KEY_ENV: TAVILY_KEY} if configured else {},
        post_connect=net.post_connect,
    )
    return WebSearchClient(runtime, r2.NOW.date()), net


def _dated_hit(day: str) -> Answer:
    hit = {
        "url": "https://public.example/refi",
        "title": "Public bond update",
        "content": "New bonds replace existing debt.",
        "published_date": day,
    }
    return ok(json.dumps({"results": [hit]}).encode(), "application/json")


def _queue_briefing(
    desk: _Desk, topic: str, *, mode: Literal["focused", "pulse"] = "focused"
) -> tuple[int, int]:
    return _queue(
        desk.host,
        desk.requester,
        {
            "name": "Credit briefing",
            "mode": mode,
            "scope_kind": "desk_all",
            "topic_query": topic,
            "allow_web_search": True,
        },
    )


def _run_briefing(
    desk: _Desk,
    client: WebSearchClient,
    queued: tuple[int, int],
    *,
    model: fakes.FakeModel | None = None,
) -> Reply:
    bid, rid = queued
    principal = r2._principal(desk.requester)
    (attempt,) = ai_briefing.run_queued(
        desk.db,
        model if model is not None else fakes.FakeModel(),
        desk.guard,
        r2.NOW,
        principal_lookup={principal.key: principal}.get,
        scope_provider=desk.host.scope_provider,
        web_search=client,
    )
    assert attempt.run_id == rid
    reply = _api(desk.host, desk.requester, "GET", f"/api/briefings/{bid}")
    assert reply.status == 200, reply.body
    return reply


def _only_run(reply: Reply) -> _Run:
    (raw_run,) = reply.body["runs"]
    run = cast(_Run, raw_run)
    assert run["briefing_id"] == reply.body["id"]
    return run


def test_stopped_focused_search_keeps_reason_in_server_log(
    desk: _Desk, caplog: pytest.LogCaptureFixture
) -> None:
    client, net = _search(EMPTY)
    queued = _queue_briefing(desk, FUND_NAME)
    with caplog.at_level(logging.INFO, logger=SEARCH_LOGGER):
        reply = _run_briefing(desk, client, queued)
    run = _only_run(reply)
    result = run["result"]
    assert result is not None
    assert not net.connections
    assert STOP_REASON in caplog.text
    assert STOP_REASON not in json.dumps(reply.body)
    assert result["lanes_status"]["web_search"] == "no usable result"


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(_SearchCase(logged_lane="searched"), id="empty"),
        pytest.param(_SearchCase(answer=REFUSED, logged_lane="refused"), id="refused"),
        pytest.param(_SearchCase(configured=False, expected_posts=0), id="unconfigured"),
        pytest.param(_SearchCase(answer=_dated_hit("2026-10-01")), id="screened-out"),
        pytest.param(_SearchCase(expected_posts=0, saved="empty"), id="saved-empty"),
        pytest.param(_SearchCase(expected_posts=0, saved="truncated"), id="saved-truncated"),
    ],
)
def test_empty_focused_outcomes_match(
    desk: _Desk, case: _SearchCase, caplog: pytest.LogCaptureFixture
) -> None:
    stopped_client, stopped_net = _search(EMPTY)
    public_client, public_net = _search(case.answer, configured=case.configured)
    with caplog.at_level(logging.INFO):
        stopped_queue = _queue_briefing(desk, FUND_NAME)
        stopped = _only_run(_run_briefing(desk, stopped_client, stopped_queue))
        public_log_start = len(caplog.records)
        public_queue = _queue_briefing(desk, PUBLIC_TOPIC)
        if case.saved is not None:
            result_json = '[[], "searched"]' if case.saved == "empty" else None
            with desk.db:
                desk.db.execute(
                    "INSERT INTO briefing_run_web_search_budget(run_id, attempts, result_json)"
                    " VALUES (?, 1, ?)",
                    (public_queue[1], result_json),
                )
        public = _only_run(_run_briefing(desk, public_client, public_queue))

    assert not stopped_net.connections
    assert len(public_net.post_requests) == case.expected_posts
    assert len(public_net.connections) == case.expected_posts
    assert public["status"] == "completed"
    assert public["error_code"] is None
    identity_fields = {"id", "briefing_id", "created_at"}
    assert {k: v for k, v in stopped.items() if k not in identity_fields} == {
        k: v for k, v in public.items() if k not in identity_fields
    }
    result = public["result"]
    assert result is not None
    assert result["lanes_status"]["web_search"] == "no usable result"
    if case.logged_lane is not None:
        assert any(
            record.name == SEARCH_LOGGER
            and record.getMessage().endswith(f"lane {case.logged_lane}")
            for record in caplog.records[public_log_start:]
        )
    assert all(
        text.casefold() not in record.getMessage().casefold()
        for record in caplog.records
        for text in (PUBLIC_TOPIC, FUND_NAME)
    )


@pytest.mark.parametrize("topic", [FUND_NAME, PUBLIC_TOPIC], ids=["stopped", "empty"])
def test_full_quota_defers_focused_search(
    desk: _Desk, topic: str, caplog: pytest.LogCaptureFixture
) -> None:
    ai_ledger.set_briefings_per_name(desk.db, 1, r2.NOW)
    owner = r2._principal(desk.requester).key
    with desk.db:
        desk.db.execute(
            "INSERT INTO ai_usage(purpose, owner, config_id, month, reserved_usd, settled_usd,"
            " status, outcome, reserved_at, settled_at)"
            " VALUES('briefing', ?, ?, ?, '0.35', '0.004', 'settled', 'ok', ?, ?)",
            (owner, r2.CFG, r2.NOW.strftime("%Y-%m"), r2.STAMP, r2.STAMP),
        )
    client, net = _search(EMPTY)
    queued = _queue_briefing(desk, topic)
    with caplog.at_level(logging.INFO, logger=SEARCH_LOGGER):
        run = _only_run(_run_briefing(desk, client, queued))
    assert run["status"] == "queued"
    assert run["result"] is None
    assert run["error_code"] is None
    assert not net.connections
    assert STOP_REASON not in caplog.text


def test_pulse_search_keeps_provider_refusal(desk: _Desk) -> None:
    client, net = _search(REFUSED)
    queued = _queue_briefing(desk, "", mode="pulse")
    run = _only_run(_run_briefing(desk, client, queued))
    result = run["result"]
    assert run["status"] == "completed"
    assert result is not None
    assert len(net.post_requests) == 1
    assert result["lanes_status"]["web_search"] == "refused"


def test_focused_search_keeps_usable_hit(desk: _Desk) -> None:
    client, net = _search(_dated_hit("2026-12-04"))
    model = fakes.FakeModel(
        [fakes.ok(r2._b_json("Public bond update", "New bonds replace existing debt.", ["web:1"]))]
    )
    queued = _queue_briefing(desk, PUBLIC_TOPIC)
    run = _only_run(_run_briefing(desk, client, queued, model=model))
    result = run["result"]
    assert run["status"] == "completed"
    assert result is not None
    assert len(net.post_requests) == 1
    assert result["lanes_status"]["web_search"] == "searched"
    assert [citation["id"] for citation in result["citations"]] == ["web:1"]
