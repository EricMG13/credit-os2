"""Hardening regression tests for IQ runtime pricing, teardown, session guards, and scoping."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, Mock

import copilot
import pytest
from copilot._jsonrpc import ProcessExitedError
from copilot.generated.rpc import PermissionDecisionReject

from deploy_workflow.iq import runtime
from deploy_workflow.model import adapter
from deploy_workflow.model.copilot_adapter import _default_price_problem
from deploy_workflow.model.pricing import reservation_rates
from proof.iq_scripted_runtime import Idle, Script, factory

LUNA = "copilot-luna-xhigh"
SOL = "copilot-sol-medium"
OPUS = "copilot-opus-medium"
OPUS_HIGH = "copilot-opus-high"
TOKEN = "fixture-credential"
WAIT_S = 5.0
_ABSENT = object()
_INPUT_KEYS = ("inputPrice", "cacheReadPrice", "cacheWritePrice", "cacheWrite1hPrice", "cachePrice")
_LUNA_BASE = {"batchSize": 1_000_000, "inputPrice": 10.0, "outputPrice": 50.0}
_SOL_BASE = {"batchSize": 1_000_000, "inputPrice": 200.0, "outputPrice": 1000.0}
_OPUS_BASE = {"batchSize": 1_000_000, "inputPrice": 400.0, "outputPrice": 2000.0}


def _row(mid: str, efforts: list[str], base: dict[str, Any], lc: Any = _ABSENT) -> dict[str, Any]:
    prices = dict(base) if lc is _ABSENT else {**base, "longContext": lc}
    return {
        "id": mid,
        "capabilities": {"limits": {"max_prompt_tokens": 1_050_000}},
        "policy": {"state": "enabled"},
        "billing": {"tokenPrices": prices},
        "supportedReasoningEfforts": efforts,
    }


@pytest.mark.parametrize("bad_batch", [None, True, False, 0, -1, 1.5, "1000000"])
def test_bad_batch_size_fails_closed_in_price_check_and_seat(bad_batch: Any) -> None:
    row = _row("gpt-6-luna", ["xhigh"], _LUNA_BASE)
    prices = row["billing"]["tokenPrices"]
    if bad_batch is None:
        del prices["batchSize"]
    else:
        prices["batchSize"] = bad_batch
    problem = _default_price_problem([row], "gpt-6-luna", reservation_rates(LUNA))
    assert problem is not None and "batchSize" in problem
    with pytest.raises(runtime.SeatUnavailable) as caught:
        runtime.seat([row], LUNA)
    assert caught.value.category == "prices_above_the_hold"
    del row["billing"]
    assert _default_price_problem([row], "gpt-6-luna", reservation_rates(LUNA)) is None


@pytest.mark.parametrize(
    ("cfg", "mid", "efforts", "base", "tops"),
    [
        (LUNA, "gpt-6-luna", ["xhigh"], _LUNA_BASE, (25.0, 75.0)),
        (SOL, "gpt-6.1-sol", ["medium", "high"], _SOL_BASE, (500.0, 1500.0)),
        (OPUS, "claude-opus-5.5", ["medium", "high"], _OPUS_BASE, (800.0, 2000.0)),
        (OPUS_HIGH, "claude-opus-5.5", ["medium", "high"], _OPUS_BASE, (800.0, 2000.0)),
    ],
)
def test_seat_long_context_pricing_enforces_hold_rates_and_rejects_malformed(
    cfg: str, mid: str, efforts: list[str], base: dict[str, Any], tops: tuple[float, float]
) -> None:
    in_top, out_top = tops
    at_rate = {k: out_top if k == "outputPrice" else in_top for k in (*_INPUT_KEYS, "outputPrice")}
    for lc in (_ABSENT, at_rate):
        assert runtime.seat([_row(mid, efforts, base, lc)], cfg) == runtime.Seat(1_050_000)
    for bad in (
        "not-a-dict",
        None,
        {},
        {"inputPrice": in_top},
        {"outputPrice": out_top},
        {"inputPrice": in_top, "outputPrice": out_top + 1.0},
        {"inputPrice": True, "outputPrice": out_top},
        {"inputPrice": str(int(in_top)), "outputPrice": out_top},
        *({"inputPrice": in_top, k: in_top + 1.0, "outputPrice": out_top} for k in _INPUT_KEYS),
    ):
        with pytest.raises(runtime.SeatUnavailable) as caught:
            runtime.seat([_row(mid, efforts, base, bad)], cfg)
        assert caught.value.category == "prices_above_the_hold"


def _setup_sdk_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[runtime.Runtime, list[SimpleNamespace]]:
    executable = tmp_path / "copilot-runtime"
    executable.touch()
    ruling = tmp_path / "iq.md"
    ruling.write_text(
        f"lifts: live-provider-pause\nby: user\ndate: 2026-12-18\nconfigs: {LUNA}\nscope: iq\n",
        encoding="utf-8",
    )
    original = adapter.check_ruling
    monkeypatch.setattr(adapter, "LIVE_RULINGS_ROOT", tmp_path)
    monkeypatch.setattr(adapter, "check_ruling", lambda c, _p, **kw: original(c, ruling, **kw))
    sdks: list[SimpleNamespace] = []

    def build(**_options: Any) -> SimpleNamespace:
        sdk = SimpleNamespace(_client=None)
        sdk.start = AsyncMock(
            side_effect=lambda: setattr(
                sdk, "_client", SimpleNamespace(on_close=None, _transport_closed=False)
            )
        )
        sdk.stop = AsyncMock(side_effect=lambda: setattr(sdk, "_client", None))
        sdk.force_stop = AsyncMock(side_effect=lambda: setattr(sdk, "_client", None))
        sdk.list_models = AsyncMock(return_value=[])
        sdk.create_session = AsyncMock(return_value=SimpleNamespace(session_id="s1"))
        sdk.resume_session = AsyncMock(return_value=SimpleNamespace(session_id="s1"))
        sdk.get_session_metadata = AsyncMock(return_value=object())
        sdks.append(sdk)
        return sdk

    monkeypatch.setattr(copilot, "CopilotClient", Mock(side_effect=build))
    env = {"COPILOT_GITHUB_TOKEN": TOKEN, "COPILOT_CLI_PATH": str(executable)}
    return runtime.Runtime(runtime.real_client, tmp_path, env), sdks


async def _wait_retirement(hosted: Any) -> bool:
    for _ in range(10):
        if hosted.retirement is not None:
            break
        await asyncio.sleep(0)
    assert hosted.retirement is not None
    return await asyncio.shield(hosted.retirement)


def test_post_exit_teardown_errors_and_split_semantics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host, sdks = _setup_sdk_host(tmp_path, monkeypatch)
    try:

        async def probe() -> None:
            prev = await host.client_for(7, LUNA)
            sdks[0].stop.side_effect = OSError("broken pipe on closed transport")
            sdks[0]._client.on_close()
            assert await _wait_retirement(host._clients[7]) is True
            sdks[0].stop.assert_awaited_once()
            sdks[0].force_stop.assert_awaited_once()
            assert not host.unusable(7)

            for idx, exc in enumerate(
                (ProcessExitedError("confirmed exit"), ProcessLookupError("no such process")),
                start=1,
            ):
                curr = await host.client_for(7, LUNA)
                assert curr is not prev
                prev = curr
                sdks[idx].force_stop.side_effect = exc
                assert await host.terminate(7) is True
                sdks[idx].force_stop.assert_awaited_once()
                sdks[idx].stop.assert_not_awaited()
                assert not host.unusable(7)

            assert await host.client_for(7, LUNA) is not prev
            sdks[3].force_stop.side_effect = PermissionError("live force_stop denied")
            assert await host.terminate(7) is False
            sdks[3].force_stop.assert_awaited_once()
            assert host.unusable(7)

            c8: Any = await host.client_for(8, LUNA)
            sdks[4].stop.side_effect = ProcessExitedError("confirmed exit")
            await c8.client.stop()
            sdks[4].stop.assert_awaited_once()
            sdks[4].force_stop.assert_not_awaited()

            c9: Any = await host.client_for(9, LUNA)
            for exc in (OSError("open transport"), RuntimeError("open transport runtime")):
                sdks[5].stop.side_effect = exc
                with pytest.raises(type(exc)):
                    await c9.client.stop()

            raw = runtime.real_client(runtime.ClientRequest(10, LUNA, tmp_path, host._environ))
            await raw.start()
            sdks[6]._client.on_close()
            for exc in (RuntimeError("non-exit kill error"), PermissionError("kill denied")):
                sdks[6].force_stop.side_effect = exc
                with pytest.raises(type(exc)):
                    await raw.force_stop()

        host.run(probe()).result(WAIT_S)
    finally:
        host.close()


@pytest.mark.parametrize("ending", ["stop", "force_stop"])
def test_list_models_refuses_retired_sdk_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ending: str
) -> None:
    host, sdks = _setup_sdk_host(tmp_path, monkeypatch)
    try:
        client: Any = host.run(host.client_for(7, LUNA)).result(WAIT_S)
        host.run(getattr(client.client, ending)()).result(WAIT_S)
        with pytest.raises(runtime.RuntimeDied):
            host.run(client.client.list_models()).result(WAIT_S)
        sdks[0].list_models.assert_not_awaited()
    finally:
        host.close()


def test_notify_close_handles_closed_and_open_event_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    captured: list[Any] = []
    build = factory(lambda _text: Script([Idle()]))

    def make(request: runtime.ClientRequest) -> runtime.IqClient:
        client: Any = build(request)
        orig = client.on_close
        client.on_close = lambda h: (captured.append(h), orig(h))[1]
        return cast(runtime.IqClient, client)

    host = runtime.Runtime(make, tmp_path, {})
    try:
        host.run(host.client_for(7, LUNA)).result(WAIT_S)
        assert len(captured) == 1
        with monkeypatch.context() as scoped:
            scoped.setattr(
                host._loop,
                "call_soon_threadsafe",
                Mock(side_effect=RuntimeError("unexpected loop error")),
            )
            with pytest.raises(RuntimeError, match="unexpected loop error"):
                captured[0]()
    finally:
        host.close()
    with host._lock:
        host._closed = False
    try:
        with caplog.at_level(logging.DEBUG, logger=runtime.__name__):
            captured[0]()
    finally:
        with host._lock:
            host._closed = True
    assert "IQ runtime close notification reached a closed event loop." in caplog.messages


def test_close_client_retries_force_stop_instead_of_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for attr, val in (("_STOP_S", 0.05), ("_FORCE_S", 0.05), ("_JOIN_S", 0.1)):
        monkeypatch.setattr(runtime, attr, val)
    build = factory(lambda _text: Script([Idle()]))
    clients: list[Any] = []

    def make(request: runtime.ClientRequest) -> runtime.IqClient:
        client: Any = build(request)
        client.stop = AsyncMock(side_effect=ValueError("stop failed"))
        client.force_stop = AsyncMock(side_effect=ValueError("force_stop failed"))
        clients.append(client)
        return cast(runtime.IqClient, client)

    host = runtime.Runtime(make, tmp_path, {})
    host.run(host.client_for(7, LUNA)).result(WAIT_S)
    host.close()
    assert clients[0].stop.await_count == 1 and clients[0].force_stop.await_count == 2


def test_sdk_client_enforces_restrictions_and_reject_permission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host, sdks = _setup_sdk_host(tmp_path, monkeypatch)
    try:

        async def probe() -> None:
            hosted: Any = await host.client_for(7, LUNA)
            client = hosted.client
            permissive: dict[str, Any] = {
                "model": "gpt-6-luna",
                "reasoning_effort": "xhigh",
                "enable_skills": True,
                "enable_file_hooks": True,
                "available_tools": ["*"],
                "on_permission_request": lambda *_args: "allow",
                "infinite_sessions": {"enabled": True},
                "autopilot": {"continuation_enabled": True},
                "continue_pending_work": True,
            }
            for method, sdk_mock, args in (
                ("create_session", sdks[0].create_session, ()),
                ("resume_session", sdks[0].resume_session, ("s1",)),
            ):
                await getattr(client, method)(*args, **permissive)
                sent = sdk_mock.call_args.kwargs
                for key, expected in runtime.RESTRICTIONS.items():
                    val = list(expected) if key == "excluded_builtin_agents" else expected
                    assert sent[key] == val
                assert sent["available_tools"] == ["custom:*"]
                assert sent["infinite_sessions"] == {"enabled": False}
                assert sent["autopilot"] == {"continuation_enabled": False}
                if method == "create_session":
                    assert "continue_pending_work" not in sent
                else:
                    assert sent["continue_pending_work"] is False
                decision = await sent["on_permission_request"](object(), object())
                assert isinstance(decision, PermissionDecisionReject)
                with pytest.raises(ValueError, match="mcp_servers"):
                    await getattr(client, method)(*args, **permissive, mcp_servers={"evil": {}})
                sdk_mock.assert_awaited_once()

        host.run(probe()).result(WAIT_S)
    finally:
        host.close()


def test_check_live_enforces_iq_scope_and_rejects_other_scopes(tmp_path: Path) -> None:
    executable = tmp_path / "copilot-runtime"
    executable.touch()
    env = {"COPILOT_GITHUB_TOKEN": TOKEN, "COPILOT_CLI_PATH": str(executable)}
    assert runtime.check_live(LUNA, env, tmp_path).runtime == str(executable)
    for scope in (None, "run"):
        with pytest.raises(adapter.LivePauseInForce):
            adapter.check_ruling(LUNA, runtime.IQ_RULING, scope=scope)
    wrong_scope = tmp_path / "run-only.md"
    wrong_scope.write_text(
        f"lifts: live-provider-pause\nby: user\ndate: 2026-12-18\nconfigs: {LUNA}\nscope: run\n",
        encoding="utf-8",
    )
    with pytest.raises(runtime.RuntimeUnavailable) as caught:
        runtime.check_live(LUNA, env, tmp_path, ruling=wrong_scope, rulings_root=tmp_path)
    assert caught.value.reason == "pause_in_force"


def test_terminate_with_client_skips_replacement_client(tmp_path: Path) -> None:
    host = runtime.Runtime(factory(lambda _text: Script([Idle()])), tmp_path, {})
    try:
        first: Any = host.run(host.client_for(7, LUNA)).result(WAIT_S)
        assert host.run(host.terminate(7)).result(WAIT_S) is True
        second: Any = host.run(host.client_for(7, LUNA)).result(WAIT_S)
        assert second is not first
        assert host.run(host.terminate(7, client=first)).result(WAIT_S) is True
        assert second.force_stopped == 0
        assert host.run(host.client_for(7, LUNA)).result(WAIT_S) is second
        assert host.run(host.terminate(7, client=second)).result(WAIT_S) is True
        assert second.force_stopped == 1
        assert host.run(host.client_for(7, LUNA)).result(WAIT_S) is not second
    finally:
        host.close()
