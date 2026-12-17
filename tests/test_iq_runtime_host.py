"""Task 4's runtime host contract, using the scripted client."""

import asyncio
import inspect
import logging
import os
import stat
from collections.abc import Iterator
from pathlib import Path
from threading import Event, Thread, current_thread
from time import monotonic
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, Mock

import pytest

from deploy_workflow.iq import runtime
from deploy_workflow.iq.runtime import Runtime
from deploy_workflow.model import adapter
from deploy_workflow.model.copilot_adapter import _FORCE_S
from proof.iq_scripted_runtime import Idle, Script, ScriptedClient, factory

LUNA = "copilot-luna-xhigh"
OPUS = "copilot-opus-high"
WAIT_S = 5.0


def _factory(*, hangs: bool = False) -> runtime.ClientFactory:
    return factory(lambda _text: Script([Idle()], force_stop_hangs=hangs))


def _client(host: Runtime, account: int = 7) -> ScriptedClient:
    return cast(ScriptedClient, host.run(host.client_for(account, LUNA)).result(WAIT_S))


@pytest.fixture
def host(tmp_path: Path) -> Iterator[Runtime]:
    runtime_host = Runtime(_factory(), tmp_path, {})
    try:
        yield runtime_host
    finally:
        runtime_host.close()


@pytest.fixture
def lifted_luna(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    executable = tmp_path / "copilot-runtime"
    executable.touch()
    ruling = tmp_path / "iq.md"
    ruling.write_text(
        f"lifts: live-provider-pause\nby: user\ndate: 2026-12-17\nconfigs: {LUNA}\n",
        encoding="utf-8",
    )
    original = adapter.check_ruling

    def check(config: str, path: Path, **kwargs: Any) -> Any:
        assert path == runtime.IQ_RULING
        return original(config, ruling, **kwargs)

    monkeypatch.setattr(adapter, "LIVE_RULINGS_ROOT", tmp_path)
    monkeypatch.setattr(adapter, "check_ruling", check)
    return {"COPILOT_GITHUB_TOKEN": "fixture-credential", "COPILOT_CLI_PATH": str(executable)}


def test_one_client_per_account_in_its_own_folder(tmp_path: Path) -> None:
    build = _factory()
    requests: list[runtime.ClientRequest] = []

    def record(request: runtime.ClientRequest) -> runtime.IqClient:
        requests.append(request)
        return build(request)

    host = Runtime(record, tmp_path, {})

    async def open_session(account: int) -> tuple[runtime.IqClient, runtime.IqSession]:
        client = await host.client_for(account, LUNA)
        return client, await client.create_session()

    async def open_both() -> list[tuple[runtime.IqClient, runtime.IqSession]]:
        return await asyncio.gather(open_session(7), open_session(7), open_session(8))

    try:
        opened = host.run(open_both()).result(WAIT_S)
        (first, first_session), (same, second_session), (other, _) = opened
        assert first is same and first is not other
        assert first_session.session_id != second_session.session_id
        assert cast(ScriptedClient, first).started == cast(ScriptedClient, other).started == 1
        assert [request.home for request in requests] == [
            tmp_path / "iq-sdk" / "7",
            tmp_path / "iq-sdk" / "8",
        ]
        if os.name == "posix":
            assert [stat.S_IMODE(request.home.stat().st_mode) for request in requests] == [
                0o700,
                0o700,
            ]
    finally:
        host.close()


def test_an_idle_client_is_stopped_and_replaced(tmp_path: Path) -> None:
    host = Runtime(_factory(), tmp_path, {}, idle_s=0)
    try:
        first = _client(host)
        host.run(host.release_idle()).result(WAIT_S)
        assert first.stopped == 1
        replacement = _client(host)
        assert replacement is not first
        assert replacement.started == 1
    finally:
        host.close()


def test_terminate_within_the_bound(host: Runtime) -> None:
    first = _client(host)
    assert host.run(host.terminate(7)).result(_FORCE_S + 1) is True
    assert first.force_stopped == 1
    replacement = _client(host)
    assert replacement is not first
    assert replacement.started == 1


def test_seat_checks_the_sessions_own_configuration(
    tmp_path: Path, lifted_luna: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    build = _factory()

    def checked(request: runtime.ClientRequest) -> runtime.IqClient:
        runtime.check_live(request.config_id, request.environ, request.home)
        return build(request)

    host = Runtime(checked, tmp_path, lifted_luna)
    try:
        client = _client(host)
        catalogue = AsyncMock(side_effect=AssertionError("Catalogue was called"))
        monkeypatch.setattr(client, "list_models", catalogue)
        with pytest.raises(runtime.RuntimeUnavailable) as caught:
            host.run(host.seat(7, OPUS)).result(WAIT_S)
        assert caught.value.reason == "pause_in_force"
        catalogue.assert_not_called()
    finally:
        host.close()


def test_a_force_stop_that_hangs_marks_the_account_unusable(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    build = _factory(hangs=True)
    make = Mock(side_effect=build)
    host = Runtime(make, tmp_path, {})
    prompt = "An analyst's private question"

    async def open_and_send() -> None:
        client = await host.client_for(7, LUNA)
        session = await client.create_session()
        await session.send(prompt)

    try:
        host.run(open_and_send()).result(WAIT_S)
        other = _client(host, 8)
        started = monotonic()
        with caplog.at_level(logging.WARNING, logger=runtime.__name__):
            assert host.run(host.terminate(7)).result(_FORCE_S + 1) is False
        assert monotonic() - started <= _FORCE_S + 1
        assert host.unusable(7)
        assert not host.unusable(8)
        with pytest.raises(runtime.RuntimeUnavailable) as caught:
            host.run(host.client_for(7, LUNA)).result(WAIT_S)
        assert caught.value.reason == "unusable"
        assert _client(host, 8) is other
        assert make.call_count == 2
        assert [(record.levelno, record.getMessage()) for record in caplog.records] == [
            (logging.WARNING, "IQ runtime is unusable for account 7."),
        ]
    finally:
        host.close()

    restarted = Runtime(_factory(), tmp_path, {})
    try:
        assert not restarted.unusable(7)
        assert _client(restarted).started == 1
    finally:
        restarted.close()


def test_seat_goes_through_the_adapters_functions(
    tmp_path: Path, lifted_luna: dict[str, str]
) -> None:
    row = {
        "id": "gpt-6-luna",
        "capabilities": {"limits": {"max_prompt_tokens": 400_000}},
        "supportedReasoningEfforts": ["xhigh"],
        "policy": {"state": "enabled"},
    }
    catalogue: list[dict[str, Any]] = [row]
    host = Runtime(factory(lambda _text: Script([]), catalogue=catalogue), tmp_path, lifted_luna)
    try:
        assert host.run(host.seat(7, LUNA)).result(WAIT_S) == runtime.Seat(400_000)
        catalogue[0] = {**row, "supportedReasoningEfforts": ["high"]}
        with pytest.raises(runtime.SeatUnavailable) as not_listed:
            host.run(host.seat(7, LUNA)).result(WAIT_S)
        assert not_listed.value.category == "not_listed"
        catalogue[0] = {
            **row,
            "billing": {
                "tokenPrices": {
                    "batchSize": 1_000_000,
                    "inputPrice": 26.0,
                    "cacheReadPrice": 1.0,
                    "outputPrice": 76.0,
                },
            },
        }
        with pytest.raises(runtime.SeatUnavailable) as too_dear:
            host.run(host.seat(7, LUNA)).result(WAIT_S)
        assert too_dear.value.category == "prices_above_the_hold"
    finally:
        host.close()


def test_a_factory_refusal_reaches_the_caller(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bindings = Mock(side_effect=AssertionError("SDK construction was attempted"))
    monkeypatch.setattr(runtime, "_sdk_bindings", bindings)
    host = Runtime(runtime.real_client, tmp_path, {})
    try:
        with pytest.raises(runtime.RuntimeUnavailable) as caught:
            host.run(host.client_for(7, LUNA)).result(WAIT_S)
        assert caught.value.reason == "no_credentials"
        bindings.assert_not_called()
    finally:
        host.close()


def test_runtime_does_not_branch_on_the_factory() -> None:
    source = inspect.getsource(Runtime)
    assert "real_client" not in source
    assert "iq_scripted_runtime" not in source


def test_close_stops_every_client_and_joins_the_thread(host: Runtime) -> None:
    first, second = _client(host), _client(host, 8)

    async def thread() -> Thread:
        return current_thread()

    loop_thread = host.run(thread()).result(WAIT_S)
    assert loop_thread is not current_thread()
    assert loop_thread is host.run(thread()).result(WAIT_S)
    host.close()
    assert first.stopped == second.stopped == 1
    assert not loop_thread.is_alive()


def test_a_coroutines_exception_reaches_the_callers_future(host: Runtime) -> None:
    error = ValueError("test failure")

    async def fail() -> None:
        raise error

    with pytest.raises(ValueError) as caught:
        host.run(fail()).result(WAIT_S)
    assert caught.value is error


@pytest.mark.parametrize("force", [False, True], ids=["stop", "force-stop"])
def test_retired_client_cannot_restart(tmp_path, lifted_luna, monkeypatch, force):
    import copilot

    def build_sdk(**_options):
        sdk = SimpleNamespace(_client=None)

        async def start():
            sdk._client = SimpleNamespace(on_close=None)

        async def stop():
            sdk._client = None

        sdk.start = AsyncMock(side_effect=start)
        sdk.stop = sdk.force_stop = AsyncMock(side_effect=stop)
        sdk.create_session = AsyncMock(return_value=SimpleNamespace(session_id="s1"))
        return sdk

    build = Mock(side_effect=build_sdk)
    monkeypatch.setattr(copilot, "CopilotClient", build)
    host = Runtime(runtime.real_client, tmp_path, lifted_luna)

    async def probe():
        retired = await asyncio.create_task(host.client_for(7, LUNA))
        if force:
            assert await asyncio.create_task(host.terminate(7)) is True
        else:
            await host.release_idle()
        assert await host.client_for(7, LUNA) is not retired
        options = runtime.session_options(LUNA, (), "", {}, lambda _event: None)
        with pytest.raises(runtime.RuntimeDied):
            await retired.create_session(**options)
        with pytest.raises(runtime.RuntimeDied):
            await retired.start()
        options = runtime.resume_options(LUNA, (), "", {}, lambda _event: None)
        with pytest.raises(runtime.RuntimeDied):
            await retired.resume_session("s1", **options)
        assert build.call_count == 2

    host._idle_s = 0
    try:
        host.run(probe()).result(WAIT_S)
    finally:
        host.close()


