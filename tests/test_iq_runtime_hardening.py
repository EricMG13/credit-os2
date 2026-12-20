"""Hardening regression tests for IQ runtime pricing, teardown, session guards, and scoping."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import Any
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
TOKEN = "fixture-credential"
WAIT_S = 5.0


def _luna_row(
    *, long_context: dict[str, Any] | None = None, include_long: bool = False
) -> dict[str, Any]:
    token_prices: dict[str, Any] = {
        "batchSize": 1_000_000,
        "inputPrice": 10.0,
        "cacheReadPrice": 1.0,
        "outputPrice": 50.0,
    }
    if include_long:
        token_prices["longContext"] = long_context
    return {
        "id": "gpt-6-luna",
        "capabilities": {"limits": {"max_prompt_tokens": 1_050_000}},
        "policy": {"state": "enabled"},
        "billing": {"tokenPrices": token_prices},
        "supportedReasoningEfforts": ["xhigh"],
    }


def _sol_row(*, long_context: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": "gpt-6.1-sol",
        "capabilities": {"limits": {"max_prompt_tokens": 1_050_000}},
        "policy": {"state": "enabled"},
        "billing": {
            "tokenPrices": {
                "batchSize": 1_000_000,
                "inputPrice": 200.0,
                "outputPrice": 1000.0,
                "longContext": long_context,
            }
        },
        "supportedReasoningEfforts": ["medium", "high"],
    }


# ---------------------------------------------------------------- B09a-01


@pytest.mark.parametrize("bad_batch", [None, True, False, 0, -1, 1.5, "1000000"])
def test_default_price_problem_fails_closed_on_bad_batch_size(bad_batch: Any) -> None:
    row = _luna_row()
    prices = row["billing"]["tokenPrices"]
    if bad_batch is None:
        del prices["batchSize"]
    else:
        prices["batchSize"] = bad_batch
    problem = _default_price_problem([row], "gpt-6-luna", reservation_rates(LUNA))
    assert problem is not None and "batchSize" in problem


def test_default_price_problem_allows_absent_token_prices() -> None:
    row = _luna_row()
    del row["billing"]
    assert _default_price_problem([row], "gpt-6-luna", reservation_rates(LUNA)) is None


@pytest.mark.parametrize("bad_batch", [None, True, False, 0, -5, "1000000"])
def test_seat_refuses_bad_batch_size_in_token_prices(bad_batch: Any) -> None:
    row = _luna_row()
    prices = row["billing"]["tokenPrices"]
    if bad_batch is None:
        del prices["batchSize"]
    else:
        prices["batchSize"] = bad_batch
    with pytest.raises(runtime.SeatUnavailable) as caught:
        runtime.seat([row], LUNA)
    assert caught.value.category == "prices_above_the_hold"


@pytest.mark.parametrize(
    "long_context",
    [
        "not-a-dict",
        None,
        {},
        {"inputPrice": 20.0},
        {"outputPrice": 50.0},
        {"inputPrice": 26.0, "outputPrice": 75.0},
        {"inputPrice": 20.0, "outputPrice": 76.0},
        {"inputPrice": 20.0, "cacheReadPrice": 26.0, "outputPrice": 75.0},
        {"inputPrice": 20.0, "cacheWritePrice": 26.0, "outputPrice": 75.0},
        {"inputPrice": 20.0, "cacheWrite1hPrice": 26.0, "outputPrice": 75.0},
        {"inputPrice": 20.0, "cachePrice": 26.0, "outputPrice": 75.0},
        {"inputPrice": True, "outputPrice": 75.0},
        {"inputPrice": "20", "outputPrice": 75.0},
    ],
)
def test_seat_refuses_over_hold_or_malformed_long_context_prices(long_context: Any) -> None:
    row = _luna_row(long_context=long_context, include_long=True)
    with pytest.raises(runtime.SeatUnavailable) as caught:
        runtime.seat([row], LUNA)
    assert caught.value.category == "prices_above_the_hold"


def test_seat_accepts_long_context_prices_within_hold_rates() -> None:
    luna = _luna_row(long_context={"inputPrice": 25.0, "outputPrice": 75.0}, include_long=True)
    assert runtime.seat([luna], LUNA) == runtime.Seat(1_050_000)

    sol = _sol_row(long_context={"inputPrice": 500.0, "outputPrice": 1500.0})
    assert runtime.seat([sol], SOL) == runtime.Seat(1_050_000)


# ---------------------------------------------------------------- B09a-05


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
    monkeypatch.setattr(
        adapter,
        "check_ruling",
        lambda config, _path, **kw: original(config, ruling, **kw),
    )
    sdks: list[SimpleNamespace] = []

    def build(**_options: Any) -> SimpleNamespace:
        sdk = SimpleNamespace(_client=None)

        async def start() -> None:
            sdk._client = SimpleNamespace(on_close=None, _transport_closed=False)

        async def stop() -> None:
            sdk._client = None

        sdk.start = AsyncMock(side_effect=start)
        sdk.stop = AsyncMock(side_effect=stop)
        sdk.force_stop = AsyncMock(side_effect=stop)
        sdk.list_models = AsyncMock(return_value=[])
        sdk.create_session = AsyncMock(return_value=SimpleNamespace(session_id="s1"))
        sdk.resume_session = AsyncMock(return_value=SimpleNamespace(session_id="s1"))
        sdk.get_session_metadata = AsyncMock(return_value=object())
        sdks.append(sdk)
        return sdk

    monkeypatch.setattr(copilot, "CopilotClient", Mock(side_effect=build))
    env = {"COPILOT_GITHUB_TOKEN": TOKEN, "COPILOT_CLI_PATH": str(executable)}
    return runtime.Runtime(runtime.real_client, tmp_path, env), sdks


def test_post_exit_teardown_errors_do_not_lock_account_unusable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host, sdks = _setup_sdk_host(tmp_path, monkeypatch)
    try:

        async def probe() -> None:
            first = await host.client_for(7, LUNA)
            hosted = host._clients[7]
            sdks[0].stop.side_effect = OSError("broken pipe on closed transport")
            sdks[0]._client.on_close()
            for _ in range(10):
                if hosted.retirement is not None:
                    break
                await asyncio.sleep(0)
            assert hosted.retirement is not None
            assert await asyncio.shield(hosted.retirement) is True
            assert not host.unusable(7)
            second = await host.client_for(7, LUNA)
            assert second is not first

            sdks[1].stop.side_effect = ProcessExitedError("confirmed exit")
            assert await host.terminate(7) is True
            assert not host.unusable(7)

            third = await host.client_for(7, LUNA)
            assert third is not second
            sdks[2].force_stop.side_effect = ValueError("live force_stop failed")
            assert await host.terminate(7) is False
            assert host.unusable(7)

        host.run(probe()).result(WAIT_S)
    finally:
        host.close()


# ---------------------------------------------------------------- B09a-06


@pytest.mark.parametrize("ending", ["stop", "force_stop"])
def test_list_models_refuses_retired_sdk_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ending: str
) -> None:
    host, sdks = _setup_sdk_host(tmp_path, monkeypatch)
    try:
        client: Any = host.run(host.client_for(7, LUNA)).result(WAIT_S)
        raw_client = client.client
        host.run(getattr(raw_client, ending)()).result(WAIT_S)
        with pytest.raises(runtime.RuntimeDied):
            host.run(raw_client.list_models()).result(WAIT_S)
        sdks[0].list_models.assert_not_awaited()
    finally:
        host.close()


# ---------------------------------------------------------------- B09a-07


def test_notify_close_handles_closed_event_loop(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    captured: list[Any] = []
    build = factory(lambda _text: Script([Idle()]))

    def make(request: runtime.ClientRequest) -> runtime.IqClient:
        client: Any = build(request)
        orig_on_close = client.on_close

        def record(handler: Any) -> None:
            captured.append(handler)
            orig_on_close(handler)

        client.on_close = record
        return client

    host = runtime.Runtime(make, tmp_path, {})
    host.run(host.client_for(7, LUNA)).result(WAIT_S)
    host.close()
    assert len(captured) == 1
    with caplog.at_level(logging.DEBUG, logger=runtime.__name__):
        with host._lock:
            host._closed = False
        try:
            captured[0]()
        finally:
            with host._lock:
                host._closed = True
    assert "IQ runtime close notification reached a closed event loop." in caplog.messages


# ---------------------------------------------------------------- B09a-08


def test_close_client_retries_force_stop_instead_of_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runtime, "_STOP_S", 0.05)
    monkeypatch.setattr(runtime, "_FORCE_S", 0.05)
    monkeypatch.setattr(runtime, "_JOIN_S", 0.1)
    build = factory(lambda _text: Script([Idle()]))
    clients: list[Any] = []

    def make(request: runtime.ClientRequest) -> runtime.IqClient:
        client: Any = build(request)
        client.stop = AsyncMock(side_effect=ValueError("stop failed"))
        client.force_stop = AsyncMock(side_effect=ValueError("force_stop failed"))
        clients.append(client)
        return client

    host = runtime.Runtime(make, tmp_path, {})
    host.run(host.client_for(7, LUNA)).result(WAIT_S)
    host.close()
    assert clients[0].stop.await_count == 1
    assert clients[0].force_stop.await_count == 2


# ---------------------------------------------------------------- B09a-13


def test_sdk_client_enforces_restrictions_and_reject_permission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host, sdks = _setup_sdk_host(tmp_path, monkeypatch)
    try:

        async def probe() -> None:
            hosted: Any = await host.client_for(7, LUNA)
            client = hosted.client
            permissive = {
                "model": "gpt-6-luna",
                "reasoning_effort": "xhigh",
                "enable_skills": True,
                "enable_file_hooks": True,
                "available_tools": ["*"],
                "on_permission_request": lambda *_args: "allow",
            }
            await client.create_session(**permissive)
            created = sdks[0].create_session.call_args.kwargs
            for key, expected in runtime.RESTRICTIONS.items():
                expected_val = list(expected) if key == "excluded_builtin_agents" else expected
                assert created[key] == expected_val
            assert created["available_tools"] == ["custom:*"]
            create_decision = await created["on_permission_request"](object(), object())
            assert isinstance(create_decision, PermissionDecisionReject)

            await client.resume_session("s1", **permissive)
            resumed = sdks[0].resume_session.call_args.kwargs
            for key, expected in runtime.RESTRICTIONS.items():
                expected_val = list(expected) if key == "excluded_builtin_agents" else expected
                assert resumed[key] == expected_val
            assert resumed["available_tools"] == ["custom:*"]
            resume_decision = await resumed["on_permission_request"](object(), object())
            assert isinstance(resume_decision, PermissionDecisionReject)

        host.run(probe()).result(WAIT_S)
    finally:
        host.close()


# ---------------------------------------------------------------- B09a-14


def test_check_live_enforces_iq_scope_and_rejects_other_scopes(tmp_path: Path) -> None:
    executable = tmp_path / "copilot-runtime"
    executable.touch()
    env = {"COPILOT_GITHUB_TOKEN": TOKEN, "COPILOT_CLI_PATH": str(executable)}

    opts = runtime.check_live(LUNA, env, tmp_path)
    assert opts.runtime == str(executable)

    with pytest.raises(adapter.LivePauseInForce):
        adapter.check_ruling(LUNA, runtime.IQ_RULING)
    with pytest.raises(adapter.LivePauseInForce):
        adapter.check_ruling(LUNA, runtime.IQ_RULING, scope="run")

    wrong_scope = tmp_path / "run-only.md"
    wrong_scope.write_text(
        f"lifts: live-provider-pause\nby: user\ndate: 2026-12-18\nconfigs: {LUNA}\n"
        "scope: run\n",
        encoding="utf-8",
    )
    with pytest.raises(runtime.RuntimeUnavailable) as caught:
        runtime.check_live(LUNA, env, tmp_path, ruling=wrong_scope, rulings_root=tmp_path)
    assert caught.value.reason == "pause_in_force"


# ---------------------------------------------------------------- B11/F2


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
