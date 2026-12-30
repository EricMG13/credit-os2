"""Task 4's runtime host contract, using the scripted client."""

import ast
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
from deploy_workflow.model.copilot_adapter import _FORCE_S, _SdkClient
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


def test_idle_release_leaves_an_inflight_sdk_call_alone(tmp_path, monkeypatch):
    ticks = [0.0]
    monkeypatch.setattr(runtime, "monotonic", lambda: ticks[0])
    build = factory(lambda _text: Script([]), create_barrier={"s1": "opening"})
    host = Runtime(build, tmp_path, {}, idle_s=60)

    async def probe():
        client = cast(ScriptedClient, await asyncio.create_task(host.client_for(7, LUNA)))
        opening = asyncio.create_task(client.create_session())
        try:
            await asyncio.sleep(0)
            assert client.created == 1 and not opening.done()
            ticks[0] = 61.0
            await host.release_idle()
            assert client.stopped == 0
        finally:
            client.release("opening")
            await asyncio.gather(opening, return_exceptions=True)
        session = opening.result()
        ticks[0] = 122.0
        await host.release_idle()
        assert client.stopped == 1
        with pytest.raises(runtime.RuntimeDied):
            await session.disconnect()

    try:
        host.run(probe()).result(WAIT_S)
    finally:
        host.close()


def test_a_connected_idle_session_does_not_pin_the_client(tmp_path, monkeypatch):
    ticks = [0.0]
    monkeypatch.setattr(runtime, "monotonic", lambda: ticks[0])
    host = Runtime(_factory(), tmp_path, {}, idle_s=60)

    async def probe():
        client = cast(ScriptedClient, await asyncio.create_task(host.client_for(7, LUNA)))
        await asyncio.sleep(0)  # client_for's done callback runs, as on a live loop
        session = await client.create_session()
        await session.send("q")
        ticks[0] = 61.0
        await host.release_idle()
        assert client.stopped == 1

    try:
        host.run(probe()).result(WAIT_S)
    finally:
        host.close()


def test_a_failed_disconnect_does_not_pin_the_client(tmp_path, monkeypatch):
    ticks = [0.0]
    monkeypatch.setattr(runtime, "monotonic", lambda: ticks[0])
    host = Runtime(_factory(), tmp_path, {}, idle_s=60)

    async def probe():
        client = cast(ScriptedClient, await asyncio.create_task(host.client_for(7, LUNA)))
        await asyncio.sleep(0)  # client_for's done callback runs, as on a live loop
        session = await client.create_session()
        await session.send("q")
        session._raw.disconnect = AsyncMock(side_effect=ValueError("x"))
        with pytest.raises(ValueError):
            await session.disconnect()
        ticks[0] = 61.0
        await host.release_idle()
        assert client.stopped == 1

    try:
        host.run(probe()).result(WAIT_S)
    finally:
        host.close()


def test_cancelled_force_stop_resolves_retirement(host, monkeypatch, caplog):
    async def probe():
        client = await host.client_for(7, LUNA)
        force_stop = AsyncMock(side_effect=asyncio.CancelledError)
        monkeypatch.setattr(client, "force_stop", force_stop)
        try:
            results = await asyncio.wait_for(_retirement_waiters(host), 1)
            _assert_failed_retirement(results)
            assert host.unusable(7)
            force_stop.assert_awaited_once()
        finally:
            # Unblock fixture shutdown if the candidate stranded the future.
            hosted = host._clients.get(7)
            pending = hosted.retirement if hosted is not None else None
            if pending is not None and not pending.done():
                pending.set_result(False)

    host.run(probe()).result(WAIT_S)
    assert caplog.messages == ["IQ runtime is unusable for account 7."]


def test_close_joins_when_force_stop_defers_cancellation(host, monkeypatch):
    release = asyncio.Event()
    monkeypatch.setattr(runtime, "_FORCE_S", 0.05)
    monkeypatch.setattr(runtime, "_STOP_S", 0.10)
    monkeypatch.setattr(runtime, "_JOIN_S", 0.20)

    async def blocked_force_stop():
        for _ in range(3):
            try:
                await release.wait()
                return
            except asyncio.CancelledError:
                continue

    async def probe():
        client = await host.client_for(7, LUNA)
        monkeypatch.setattr(client, "force_stop", blocked_force_stop)
        assert await host.terminate(7) is False
        return asyncio.get_running_loop()

    loop = host.run(probe()).result(WAIT_S)
    try:
        host.close()
        assert loop.is_closed()
    finally:
        if not loop.is_closed():
            loop.call_soon_threadsafe(release.set)
            host.close()


def _close_during_idle(tmp_path, monkeypatch, *, join_s, open_session):
    monkeypatch.setattr(runtime, "_STOP_S", 0.2)
    monkeypatch.setattr(runtime, "_FORCE_S", 0.1)
    monkeypatch.setattr(runtime, "_JOIN_S", join_s)
    entered, ready = Event(), Event()
    build = _factory()

    def make(request):
        client = build(request)

        async def stop():
            client.stopped += 1
            if request.account_id == 7:
                entered.set()
            await asyncio.sleep(1)

        async def force_stop():
            await asyncio.Future()

        client.stop = stop
        client.force_stop = force_stop
        return client

    host = Runtime(make, tmp_path, {}, idle_s=0.05)

    async def acquire(account):
        client = await host.client_for(account, LUNA)
        if open_session:
            session = await client.create_session()
            await session.send("q")
            if account == 7:
                await session.disconnect()

    async def hold():
        await acquire(8)
        ready.set()
        await asyncio.Event().wait()

    held = host.run(hold())
    try:
        assert ready.wait(WAIT_S)
        host.run(acquire(7)).result(WAIT_S)
        assert entered.wait(WAIT_S)
        host.close()
        assert not host._thread.is_alive()
    finally:
        held.cancel()
        host.close()


def test_close_bound_covers_an_idle_stop_in_progress(tmp_path, monkeypatch):
    _close_during_idle(tmp_path, monkeypatch, join_s=0.1, open_session=False)


def test_close_bound_holds_during_an_idle_release(tmp_path, monkeypatch):
    _close_during_idle(tmp_path, monkeypatch, join_s=0.05, open_session=True)


def test_close_joins_when_force_stop_ignores_cancellation(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "_STOP_S", 0.1)
    monkeypatch.setattr(runtime, "_FORCE_S", 0.1)
    monkeypatch.setattr(runtime, "_JOIN_S", 0.1)
    build = _factory()

    def make(request):
        client = build(request)

        async def force_stop():
            client.force_stopped += 1
            for _ in range(100):
                try:
                    await asyncio.sleep(0.05)
                except asyncio.CancelledError:
                    pass

        client.force_stop = force_stop
        return client

    host = Runtime(make, tmp_path, {})
    try:
        _client(host)
        assert host.run(host.terminate(7)).result(WAIT_S) is False
        host.close()
        assert not host._thread.is_alive()
    finally:
        host._thread.join(WAIT_S)


@pytest.mark.parametrize("account", ["../../escape", True, 0, -1])
def test_a_non_integer_account_never_leaves_iq_sdk(tmp_path: Path, account: object) -> None:
    data = tmp_path / "data"
    data.mkdir()
    host = Runtime(_factory(), data, {})
    try:
        with pytest.raises((TypeError, ValueError)):
            host.run(host.client_for(cast(int, account), LUNA)).result(WAIT_S)
        assert not (tmp_path / "escape").exists()
        assert not (data / "iq-sdk").exists()
    finally:
        host.close()


def test_runtime_module_adds_no_public_type_variable() -> None:
    assert "T" not in vars(runtime)


def test_client_for_waits_out_an_idle_stop(host, monkeypatch):
    async def probe():
        client = await host.client_for(7, LUNA)
        return client

    first = host.run(probe()).result(WAIT_S)

    async def reacquire():
        idle = asyncio.create_task(host.release_idle())
        await asyncio.sleep(0)
        client = await host.client_for(7, LUNA)
        await idle
        assert first.stopped == 1
        assert client is not first and client.started == 1

    monkeypatch.setattr(runtime, "monotonic", lambda: float("inf"))
    host.run(reacquire()).result(WAIT_S)


def test_forced_stop_takes_over_an_idle_stop(host, monkeypatch):
    first = _client(host)

    async def probe():
        idle = asyncio.create_task(host.release_idle())
        await asyncio.sleep(0)
        assert await host.terminate(7) is True
        await idle
        assert first.force_stopped == 1 and first.stopped == 0

    monkeypatch.setattr(runtime, "monotonic", lambda: float("inf"))
    host.run(probe()).result(WAIT_S)


async def _retirement_waiters(host):
    return await asyncio.gather(
        host.terminate(7), host.terminate(7), host.client_for(7, LUNA), return_exceptions=True
    )


def _assert_failed_retirement(results):
    assert results[:2] == [False, False]
    assert isinstance(results[2], runtime.RuntimeUnavailable)
    assert results[2].reason == "unusable"


def test_concurrent_retirement_waiters_share_one_result(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "_FORCE_S", 0.05)
    make = Mock(side_effect=_factory(hangs=True))
    host = Runtime(make, tmp_path, {})

    async def probe():
        client = await host.client_for(7, LUNA)
        await (await client.create_session()).send("q")
        _assert_failed_retirement(await _retirement_waiters(host))
        assert client.force_stopped == 1
        make.assert_called_once()

    try:
        host.run(probe()).result(WAIT_S)
    finally:
        host.close()


def test_idle_release_leaves_an_acquiring_task_alone(host, monkeypatch):
    monkeypatch.setattr(runtime, "monotonic", lambda: float("inf"))

    async def probe():
        client = await host.client_for(7, LUNA)
        await host.release_idle()
        assert client.stopped == 0

    host.run(probe()).result(WAIT_S)


def test_hosted_wrappers_keep_the_wrapped_attributes(host):
    client = _client(host)
    session = host.run(client.create_session()).result(WAIT_S)
    assert isinstance(client.sessions, list) and session.sent == []
    host.run(session.send("q")).result(WAIT_S)
    assert session.sent == ["q"]


def test_a_hosted_client_is_hashable(host):
    assert isinstance(hash(_client(host)), int)


def _is_copilot_import(node: ast.AST) -> bool:
    if isinstance(node, ast.ImportFrom):
        return node.level == 0 and (node.module or "").split(".")[0] == "copilot"
    return isinstance(node, ast.Import) and any(
        name.name.split(".")[0] == "copilot" for name in node.names
    )


def test_sdk_iq_client_three_arg_cold_fork_loads_bindings_before_start(
    tmp_path: Path, lifted_luna: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from copilot._jsonrpc import ProcessExitedError
    from copilot.generated.rpc import SessionsForkRequest

    source = Path(runtime.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source, filename=runtime.__file__)
    helper = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "_sdk_bindings"
    )
    imports = {node for node in ast.walk(tree) if _is_copilot_import(node)}
    assert imports and imports <= set(ast.walk(helper))

    events: list[str] = []
    real_bindings = runtime._sdk_bindings

    def spy_bindings() -> tuple[Any, type[Exception], type[Any], type[Any]]:
        events.append("bindings")
        return real_bindings()

    monkeypatch.setattr(runtime, "_sdk_bindings", spy_bindings)
    fork_rpc = AsyncMock(return_value=SimpleNamespace(session_id="forked-3arg"))
    raw_forked = SimpleNamespace(session_id="forked-3arg")
    raw = SimpleNamespace(
        _client=None,
        rpc=SimpleNamespace(sessions=SimpleNamespace(fork=fork_rpc)),
        resume_session=AsyncMock(return_value=raw_forked),
    )

    async def start() -> None:
        assert runtime._SDK_LOG_FILTER in logging.getLogger("copilot").filters
        events.append("start")
        raw._client = SimpleNamespace(on_close=None)

    raw.start = AsyncMock(side_effect=start)
    sdk = _SdkClient(raw, Mock(), Mock(), Mock())
    req = runtime.ClientRequest(7, LUNA, tmp_path, lifted_luna)
    client = runtime._SdkIqClient(sdk, req, ProcessExitedError)
    opts = runtime.resume_options(LUNA, (), "", {}, lambda _event: None)

    async def probe() -> None:
        sess = await client.fork_session("src-1", "ev-2", **opts)
        assert sess.session_id == "forked-3arg"

    asyncio.run(probe())
    assert events == ["bindings", "start"]
    req_arg = fork_rpc.call_args.args[0]
    assert isinstance(req_arg, SessionsForkRequest)
    assert (req_arg.session_id, req_arg.to_event_id) == ("src-1", "ev-2")
