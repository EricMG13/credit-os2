"""Group K regression: a long streaming turn keeps its client out of the idle sweep (#996)."""

import asyncio
from pathlib import Path
from typing import Any, cast

from deploy_workflow.iq import runtime
from deploy_workflow.iq.runtime import Runtime
from proof.iq_scripted_runtime import Idle, Script, factory

LUNA = "copilot-luna-xhigh"
WAIT_S = 5.0


def test_session_events_during_a_long_turn_keep_the_client_from_idle_retirement(
    tmp_path: Path, monkeypatch: Any
) -> None:
    ticks = [0.0]
    monkeypatch.setattr(runtime, "monotonic", lambda: ticks[0])
    host = Runtime(factory(lambda _text: Script([Idle()])), tmp_path, {}, idle_s=600)

    async def probe() -> None:
        client = await asyncio.create_task(host.client_for(7, LUNA))
        seen: list[Any] = []
        session = await client.create_session(on_event=seen.append)
        scripted = cast(Any, session)._raw
        # send() has returned; no hosted call is open. 590 s in, the turn streams a delta.
        ticks[0] = 590.0
        scripted._emit("assistant.message_delta", deltaContent="x", messageId="m1")
        assert len(seen) == 1
        ticks[0] = 1000.0  # 410 s after the last event, 1000 s after the send
        await host.release_idle()
        assert cast(Any, client).stopped == 0
        ticks[0] = 1191.0  # silent for more than 600 s: now idle
        await host.release_idle()
        assert cast(Any, client).stopped == 1

    try:
        host.run(probe()).result(WAIT_S)
    finally:
        host.close()


def test_a_handler_added_with_session_on_also_refreshes_last_used(
    tmp_path: Path, monkeypatch: Any
) -> None:
    ticks = [0.0]
    monkeypatch.setattr(runtime, "monotonic", lambda: ticks[0])
    host = Runtime(factory(lambda _text: Script([Idle()])), tmp_path, {}, idle_s=600)

    async def probe() -> None:
        client = await asyncio.create_task(host.client_for(7, LUNA))
        session = await client.create_session()
        seen: list[Any] = []
        session.on(seen.append)
        ticks[0] = 590.0
        cast(Any, session)._raw._emit("assistant.message_delta", deltaContent="x", messageId="m1")
        assert len(seen) == 1
        ticks[0] = 1000.0
        await host.release_idle()
        assert cast(Any, client).stopped == 0

    try:
        host.run(probe()).result(WAIT_S)
    finally:
        host.close()
