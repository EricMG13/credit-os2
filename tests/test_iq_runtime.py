"""The slice 1a runtime answer key, checked without starting a provider client."""

import ast
import asyncio
import datetime
import functools
import inspect
import io
import logging
import re
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock

import copilot
import pytest
from copilot._jsonrpc import JsonRpcClient, ProcessExitedError

from deploy_workflow.iq import runtime
from deploy_workflow.model import adapter
from deploy_workflow.model.copilot_adapter import ClientOptions, reject_permission

LUNA = "copilot-luna-xhigh"
OPUS = "copilot-opus-high"
TOKEN = "fixture-credential"


def _event(event: Any) -> None:
    pass


def _ruling(path: Path, config: str) -> None:
    path.write_text(
        f"lifts: live-provider-pause\nby: user\ndate: 2026-12-17\nconfigs: {config}\n",
        encoding="utf-8",
    )


@pytest.fixture
def launch_env(tmp_path: Path) -> dict[str, str]:
    executable = tmp_path / "copilot-runtime"
    executable.touch()
    return {"COPILOT_GITHUB_TOKEN": TOKEN, "COPILOT_CLI_PATH": str(executable)}


@pytest.fixture
def ruling(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(adapter, "LIVE_RULINGS_ROOT", tmp_path)
    return tmp_path / "iq.md"


def _options(
    config: str = LUNA, *, resume: bool = False, on_event: Callable[[Any], None] = _event
) -> dict[str, Any]:
    build = runtime.resume_options if resume else runtime.session_options
    return build(config, (), "Answer from the supplied evidence.", {}, on_event)


def _client_options(tmp_path: Path) -> dict[str, Any]:
    return runtime.client_options(ClientOptions("/runtime", TOKEN, str(tmp_path / "iq-sdk" / "7")))


def test_each_dictionary_binds_to_the_real_signature(tmp_path: Path) -> None:
    constructor = inspect.signature(copilot.CopilotClient.__init__)
    constructor.bind(None, **_client_options(tmp_path))
    inspect.signature(copilot.CopilotClient.create_session).bind(None, **_options())
    resume = inspect.signature(copilot.CopilotClient.resume_session)
    resume.bind(None, "s1", **_options(resume=True))
    with pytest.raises(TypeError):
        constructor.bind(None, **_client_options(tmp_path), enable_skills=False)


def test_restrictions_are_on_both_session_methods_and_not_the_constructor(
    tmp_path: Path,
) -> None:
    expected = {
        "enable_file_hooks": False,
        "enable_session_store": False,
        "enable_skills": False,
        "enable_host_git_operations": False,
        "enable_config_discovery": False,
        "custom_agents_local_only": True,
        "excluded_builtin_agents": ["explore", "task", "general-purpose", "rubber-duck"],
    }
    for name, value in expected.items():
        assert _options()[name] == value
        assert _options(resume=True)[name] == value
        assert name not in _client_options(tmp_path)


def test_session_options_are_section_8s() -> None:
    assert _options() == {
        "model": "gpt-6-luna",
        "reasoning_effort": "xhigh",
        "system_message": {"mode": "replace", "content": "Answer from the supplied evidence."},
        "tools": [],
        "available_tools": ["custom:*"],
        "on_permission_request": reject_permission,
        "streaming": True,
        "infinite_sessions": {"enabled": False},
        "autopilot": {"continuation_enabled": False},
        "hooks": {},
        "on_event": _event,
        "enable_file_hooks": False,
        "enable_session_store": False,
        "enable_skills": False,
        "enable_host_git_operations": False,
        "enable_config_discovery": False,
        "custom_agents_local_only": True,
        "excluded_builtin_agents": ["explore", "task", "general-purpose", "rubber-duck"],
    }


def test_resume_options_pass_the_callback_and_no_pending_work() -> None:
    callback = Mock()
    options = _options(resume=True, on_event=callback)
    assert options["on_event"] is callback
    assert options.pop("continue_pending_work") is False
    assert options == _options(on_event=callback)


def test_the_frozen_restrictions_cannot_be_edited() -> None:
    agents = runtime.RESTRICTIONS["excluded_builtin_agents"]
    assert not hasattr(agents, "append") and not hasattr(agents, "clear")
    assert agents == ("explore", "task", "general-purpose", "rubber-duck")
    sent = _options()["excluded_builtin_agents"]
    assert isinstance(sent, list)
    sent.clear()
    assert _options(resume=True)["excluded_builtin_agents"] == [
        "explore",
        "task",
        "general-purpose",
        "rubber-duck",
    ]


def test_client_is_in_the_analysts_folder(tmp_path: Path) -> None:
    options = _client_options(tmp_path)
    assert set(options) == {
        "connection",
        "github_token",
        "use_logged_in_user",
        "mode",
        "base_directory",
        "log_level",
        "env",
    }
    assert Path(options["base_directory"]).parts[-2:] == ("iq-sdk", "7")
    assert options["connection"] == copilot.RuntimeConnection.for_stdio(path="/runtime")
    assert options["mode"] == "empty"
    assert options["log_level"] == "none"
    assert options["github_token"] == TOKEN
    assert options["use_logged_in_user"] is False
    assert TOKEN not in repr({k: v for k, v in options.items() if k != "github_token"})


def test_client_options_hide_credentials_in_repr_and_str(tmp_path: Path) -> None:
    marker = "fixture private proxy value"
    options = runtime.client_options(
        ClientOptions("/runtime", TOKEN, str(tmp_path), {"HTTPS_PROXY": marker})
    )
    assert TOKEN not in repr(options)
    assert marker not in repr(options)
    assert TOKEN not in str(options)
    assert marker not in str(options)
    assert options["github_token"] == TOKEN and options["env"] == {"HTTPS_PROXY": marker}
    inspect.signature(copilot.CopilotClient.__init__).bind(None, **options)


def test_the_runtime_sees_only_the_allow_listed_environment(
    tmp_path: Path, launch_env: dict[str, str], ruling: Path
) -> None:
    _ruling(ruling, LUNA)
    environ = launch_env | {
        "LANG": "C",
        "LC_ALL": "C",
        "OPENAI_API_KEY": "excluded",
        "GH_TOKEN": "excluded",
        "GITHUB_TOKEN": "excluded",
    }
    checked = runtime.check_live(LUNA, environ, tmp_path, ruling=ruling)
    assert runtime.client_options(checked)["env"] == {"LANG": "C", "LC_ALL": "C"}


def test_check_live_needs_credentials_and_a_lifting_ruling(
    tmp_path: Path, launch_env: dict[str, str], ruling: Path
) -> None:
    def check(environ: dict[str, str]) -> ClientOptions:
        return runtime.check_live(LUNA, environ, tmp_path, ruling=ruling, rulings_root=tmp_path)

    with pytest.raises(runtime.RuntimeUnavailable) as missing:
        check({"COPILOT_USE_GH_LOGIN": "1"})
    assert missing.value.reason == "no_credentials"
    with pytest.raises(runtime.RuntimeUnavailable) as absent:
        check(launch_env)
    assert absent.value.reason == "pause_in_force"
    _ruling(ruling, OPUS)
    with pytest.raises(runtime.RuntimeUnavailable) as wrong_config:
        check(launch_env)
    assert wrong_config.value.reason == "pause_in_force"
    _ruling(ruling, LUNA)
    checked = check(launch_env)
    assert isinstance(checked, ClientOptions)
    assert TOKEN not in repr(checked)


def _use_ruling(monkeypatch: pytest.MonkeyPatch, ruling: Path) -> None:
    original = adapter.check_ruling

    def check(config: str, path: Path, **kwargs: Any) -> Any:
        assert path == runtime.IQ_RULING
        return original(config, ruling, **kwargs)

    monkeypatch.setattr(adapter, "check_ruling", check)


def test_sdk_start_failure_exposes_no_runtime_text(
    tmp_path: Path,
    launch_env: dict[str, str],
    ruling: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _ruling(ruling, LUNA)
    _use_ruling(monkeypatch, ruling)
    marker = "fixture private runtime detail"
    monkeypatch.setattr(
        copilot.CopilotClient,
        "_start_cli_server",
        AsyncMock(side_effect=ProcessExitedError(marker)),
    )
    client = runtime.real_client(runtime.ClientRequest(7, LUNA, tmp_path, launch_env))
    with (
        caplog.at_level(logging.WARNING, logger="copilot.client"),
        pytest.raises(Exception) as caught,
    ):
        asyncio.run(client.start())
    assert marker not in caplog.text
    assert marker not in str(caught.value)
    assert isinstance(caught.value, runtime.RuntimeDied)
    (record,) = (item for item in caplog.records if item.name == "copilot.client")
    assert record.getMessage() == "copilot.client WARNING ProcessExitedError"
    assert not record.args and record.exc_info is record.exc_text is record.stack_info is None


def test_the_runtimes_own_text_reaches_no_log(caplog: pytest.LogCaptureFixture) -> None:
    runtime._sdk_bindings()
    rpc = JsonRpcClient(SimpleNamespace(stderr=io.BytesIO(b"text the runtime wrote\n")))
    rpc._running = True
    with caplog.at_level(logging.DEBUG):
        rpc._stderr_loop()
    assert "text the runtime wrote" not in caplog.text
    assert [record.getMessage() for record in caplog.records] == ["copilot._jsonrpc WARNING"]


def test_sdk_logger_filter_is_installed_once_and_clears_stack(
    caplog: pytest.LogCaptureFixture,
) -> None:
    runtime._sdk_bindings()
    logger = logging.getLogger("copilot")
    filters = tuple(logger.filters)
    runtime._sdk_bindings()
    assert filters and filters == tuple(logger.filters)
    logger.warning("runtime message: %s", "runtime argument", stack_info=True)
    (record,) = caplog.records
    assert record.getMessage() == "copilot WARNING"
    assert not record.args and record.stack_info is None


def test_real_client_refuses_whatever_calls_it(
    tmp_path: Path, launch_env: dict[str, str], ruling: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_ruling(monkeypatch, ruling)
    sdk = Mock()
    monkeypatch.setattr(copilot, "CopilotClient", sdk)

    def wrapped(request: runtime.ClientRequest) -> runtime.IqClient:
        return runtime.real_client(request)

    def refuse(environ: dict[str, str], reason: str) -> None:
        request = runtime.ClientRequest(7, LUNA, tmp_path, environ)
        for factory in (runtime.real_client, wrapped, functools.partial(runtime.real_client)):
            with pytest.raises(runtime.RuntimeUnavailable) as caught:
                factory(request)
            assert caught.value.reason == reason
        assert TOKEN not in repr(request)
        sdk.assert_not_called()

    refuse({}, "no_credentials")
    refuse(launch_env, "pause_in_force")
    _ruling(ruling, OPUS)
    refuse(launch_env, "pause_in_force")


@pytest.fixture
def sdk_client(
    tmp_path: Path, launch_env: dict[str, str], ruling: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[runtime.IqClient, Any]:
    _ruling(ruling, LUNA)
    _use_ruling(monkeypatch, ruling)
    session = SimpleNamespace(session_id="s1", send=AsyncMock(return_value="u1"))
    sdk = SimpleNamespace(
        _client=SimpleNamespace(on_close=Mock()),
        start=AsyncMock(),
        create_session=AsyncMock(return_value=session),
        resume_session=AsyncMock(return_value=session),
        get_session_metadata=AsyncMock(return_value=object()),
    )
    monkeypatch.setattr(copilot, "CopilotClient", Mock(return_value=sdk))
    return runtime.real_client(runtime.ClientRequest(7, LUNA, tmp_path, launch_env)), sdk


def test_resume_of_an_unknown_session_is_session_not_found(
    sdk_client: tuple[runtime.IqClient, Any],
) -> None:
    client, sdk = sdk_client

    async def probe() -> None:
        await client.start()
        sdk.get_session_metadata.return_value = None
        with pytest.raises(runtime.SessionNotFound):
            await client.resume_session("s1", **_options(resume=True))
        sdk.get_session_metadata.assert_awaited_once_with("s1")
        sdk.resume_session.assert_not_awaited()

        sdk.get_session_metadata.side_effect = ValueError("metadata lookup failed")
        with pytest.raises(ValueError, match="metadata lookup failed"):
            await client.resume_session("s1", **_options(resume=True))
        sdk.resume_session.assert_not_awaited()

        sdk.get_session_metadata.side_effect = None
        sdk.get_session_metadata.return_value = object()
        sdk.resume_session.side_effect = ValueError("resume failed")
        with pytest.raises(ValueError, match="resume failed"):
            await client.resume_session("s1", **_options(resume=True))
        sdk.resume_session.assert_awaited_once()

    asyncio.run(probe())


@pytest.mark.parametrize("replace", [False, True], ids=["withdrawn", "different-config"])
def test_a_ruling_withdrawn_while_the_runtime_starts_creates_no_session(
    sdk_client: tuple[runtime.IqClient, Any], ruling: Path, replace: bool
) -> None:
    client, sdk = sdk_client
    sdk._client = None

    async def start() -> None:
        if replace:
            _ruling(ruling, OPUS)
        else:
            ruling.unlink()
        sdk._client = SimpleNamespace(on_close=None)

    sdk.start.side_effect = start
    with pytest.raises(runtime.RuntimeUnavailable, match="pause_in_force") as caught:
        asyncio.run(client.create_session(**_options()))
    assert caught.value.reason == "pause_in_force"
    sdk.create_session.assert_not_awaited()


@pytest.mark.parametrize("restart", [False, True], ids=["first-start", "restart"])
def test_a_runtime_that_dies_while_starting_is_runtime_died(
    sdk_client: tuple[runtime.IqClient, Any], restart: bool
) -> None:
    client, sdk = sdk_client

    async def probe() -> None:
        if restart:
            await client.start()
            sdk._client = None
        sdk.start.side_effect = RuntimeError(
            "CLI process exited with code 1\nstderr: text the runtime wrote"
        )
        with pytest.raises(runtime.RuntimeDied) as died:
            await client.start()
        assert "text the runtime wrote" not in str(died.value)

    asyncio.run(probe())


@pytest.mark.parametrize("ending", ["stop", "force_stop"])
def test_a_stopped_sdk_client_never_starts_again(
    sdk_client: tuple[runtime.IqClient, Any], ending: str
) -> None:
    client, sdk = sdk_client
    sdk.stop = AsyncMock()
    sdk.force_stop = AsyncMock()

    async def probe() -> None:
        await client.start()
        await getattr(client, ending)()
        with pytest.raises(runtime.RuntimeDied):
            await client.start()
        with pytest.raises(runtime.RuntimeDied):
            await client.create_session(**_options())
        with pytest.raises(runtime.RuntimeDied):
            await client.resume_session("s1", **_options(resume=True))

    asyncio.run(probe())
    sdk.start.assert_awaited_once()
    getattr(sdk, ending).assert_awaited_once()
    sdk.create_session.assert_not_awaited()
    sdk.get_session_metadata.assert_not_awaited()
    sdk.resume_session.assert_not_awaited()


def test_resume_never_lets_the_sdk_start_an_unhooked_runtime(
    sdk_client: tuple[runtime.IqClient, Any],
) -> None:
    client, sdk = sdk_client

    async def stopped_meanwhile(session_id: str) -> object:
        sdk._client = None
        return object()

    async def probe() -> None:
        await client.start()
        sdk.get_session_metadata.side_effect = stopped_meanwhile
        with pytest.raises(runtime.RuntimeDied):
            await client.resume_session("s1", **_options(resume=True))
        sdk.resume_session.assert_not_awaited()

    asyncio.run(probe())


def test_a_session_on_another_configuration_is_checked_again(
    sdk_client: tuple[runtime.IqClient, Any],
) -> None:
    client, sdk = sdk_client

    async def probe() -> None:
        with pytest.raises(runtime.RuntimeUnavailable) as create:
            await client.create_session(**_options(OPUS))
        assert create.value.reason == "pause_in_force"
        with pytest.raises(runtime.RuntimeUnavailable) as resume:
            await client.resume_session("s1", **_options(OPUS, resume=True))
        assert resume.value.reason == "pause_in_force"

    asyncio.run(probe())
    sdk.create_session.assert_not_awaited()
    sdk.get_session_metadata.assert_not_awaited()
    sdk.resume_session.assert_not_awaited()


def test_the_iq_record_lifts_the_pause_for_the_five_configurations(
    tmp_path: Path, launch_env: dict[str, str]
) -> None:
    lifted = (
        "copilot-luna-xhigh",
        "copilot-sol-medium",
        "copilot-sol-high",
        "copilot-opus-medium",
        "copilot-opus-high",
    )
    for config in lifted:
        result = adapter.check_ruling(config, runtime.IQ_RULING, scope="iq")
        assert result.date == datetime.date(2026, 12, 18)
    with pytest.raises(adapter.LivePauseInForce):
        adapter.check_ruling("copilot-terra-high", runtime.IQ_RULING, scope="iq")
    with pytest.raises(runtime.RuntimeUnavailable) as caught:
        runtime.check_live("copilot-terra-high", launch_env, tmp_path)
    assert caught.value.reason == "pause_in_force"


def _catalogue_row() -> dict[str, Any]:
    return {
        "id": "gpt-6-luna",
        "name": "GPT-6 Luna",
        "capabilities": {
            "supports": {"vision": False, "reasoningEffort": True},
            "limits": {"max_prompt_tokens": 400000},
        },
        "policy": {"state": "enabled", "terms": ""},
        "billing": {
            "multiplier": 1.0,
            "tokenPrices": {
                "batchSize": 1000000,
                "inputPrice": 26.0,
                "cacheReadPrice": 1.0,
                "outputPrice": 76.0,
            },
        },
        "supportedReasoningEfforts": ["low", "medium", "high", "xhigh"],
        "defaultReasoningEffort": "medium",
    }


def test_seat_reads_the_catalogue() -> None:
    row = _catalogue_row()
    del row["billing"]
    assert runtime.seat([row], LUNA) == runtime.Seat(400000)
    row["capabilities"]["limits"]["max_prompt_tokens"] = 0
    assert runtime.seat([row], LUNA) == runtime.Seat(None)
    for models in (
        [],
        [row | {"supportedReasoningEfforts": ["high"]}],
        [row | {"policy": {"state": "disabled"}}],
    ):
        with pytest.raises(runtime.SeatUnavailable) as caught:
            runtime.seat(models, LUNA)
        assert caught.value.category == "not_listed"


def test_seat_refuses_default_prices_above_the_holds_rates(
    caplog: pytest.LogCaptureFixture,
) -> None:
    row = _catalogue_row()
    prices = row["billing"]["tokenPrices"]
    for input_price in (26.0, 25.0):
        prices["inputPrice"] = input_price
        caplog.clear()
        with pytest.raises(runtime.SeatUnavailable) as caught:
            runtime.seat([row], LUNA)
        assert caught.value.category == "prices_above_the_hold"
        assert len(caplog.records) == 1
        assert re.search(r"\d", str(caught.value) + caplog.records[0].getMessage()) is None
    prices["outputPrice"] = 75.0
    assert runtime.seat([row], LUNA) == runtime.Seat(400000)
    del row["billing"]
    assert runtime.seat([row], LUNA) == runtime.Seat(400000)


def test_transport_exceptions_become_runtime_died(
    sdk_client: tuple[runtime.IqClient, Any],
) -> None:
    client, sdk = sdk_client

    async def probe() -> None:
        await client.start()
        session = await client.create_session(**_options())
        send = sdk.create_session.return_value.send
        for failure in (ProcessExitedError("runtime detail"), OSError("runtime detail")):
            send.side_effect = failure
            with pytest.raises(runtime.RuntimeDied) as died:
                await session.send("question")
            assert "runtime detail" not in str(died.value)
        ordinary = ValueError("ordinary failure")
        send.side_effect = ordinary
        with pytest.raises(ValueError) as caught:
            await session.send("question")
        assert caught.value is ordinary

        sdk._client.on_close()
        send.side_effect = RuntimeError("Client not connected")
        with pytest.raises(runtime.RuntimeDied):
            await session.send("question")
        sdk.get_session_metadata.side_effect = ordinary
        with pytest.raises(runtime.RuntimeDied):
            await client.resume_session("s1", **_options(resume=True))

    asyncio.run(probe())


def _sdk_import(node: ast.AST) -> bool:
    if isinstance(node, ast.ImportFrom):
        return node.level == 0 and (node.module or "").split(".")[0] == "copilot"
    return isinstance(node, ast.Import) and any(
        name.name.split(".")[0] == "copilot" for name in node.names
    )


def test_the_sdk_is_imported_in_one_place() -> None:
    boundary = Path(runtime.__file__).resolve()
    repo = boundary.parents[3]
    adapter_path = repo / "src/deploy_workflow/model/copilot_adapter.py"
    for source in ("src", "react_frontend"):
        for path in (repo / source).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            nodes = set(ast.walk(tree))
            imports = {node for node in nodes if _sdk_import(node)}
            client_names = {
                node
                for node in nodes
                if (isinstance(node, ast.Attribute) and node.attr == "CopilotClient")
                or (isinstance(node, ast.Name) and node.id == "CopilotClient")
                or (isinstance(node, ast.alias) and "CopilotClient" in (node.name, node.asname))
            }
            if path not in (boundary, adapter_path):
                assert not imports and not client_names, path
                continue
            factory = next(
                node
                for node in tree.body
                if isinstance(node, ast.FunctionDef) and node.name == "real_client"
            )
            assert client_names and client_names <= set(ast.walk(factory)), path
            if path == adapter_path:
                # The module adapter already has its own SDK factory.
                assert {ast.unparse(node) for node in imports} == {
                    "from copilot import CopilotClient, RuntimeConnection, Tool, ToolResult",
                    "from copilot.generated.rpc import PermissionDecisionReject",
                }
                assert len(imports) == 2 and imports <= set(ast.walk(factory))
                continue
            helper = next(
                node
                for node in tree.body
                if isinstance(node, ast.FunctionDef) and node.name == "_sdk_bindings"
            )
            assert imports and imports <= set(ast.walk(helper))


def test_the_close_hook_is_where_the_wheel_calls_it() -> None:
    assert version("github-copilot-sdk") == "1.0.28"
    assert "self.on_close()" in inspect.getsource(JsonRpcClient._read_loop)


def test_the_close_hook_chains_once_and_is_reinstalled_on_restart(
    sdk_client: tuple[runtime.IqClient, Any],
) -> None:
    client, sdk = sdk_client
    seen: list[str] = []

    async def probe() -> None:
        sdk._client.on_close = lambda: seen.append("first SDK hook")
        client.on_close(lambda: seen.append("IQ"))
        await client.start()
        await client.start()
        sdk._client.on_close()
        assert seen == ["first SDK hook"]
        await asyncio.sleep(0)
        assert seen == ["first SDK hook", "IQ"]

        sdk._client = SimpleNamespace(on_close=lambda: seen.append("second SDK hook"))
        await client.start()
        sdk._client.on_close()
        await asyncio.sleep(0)
        assert seen == ["first SDK hook", "IQ", "second SDK hook", "IQ"]

    asyncio.run(probe())


def test_a_late_close_of_a_replaced_connection_is_not_reported(
    sdk_client: tuple[runtime.IqClient, Any],
) -> None:
    client, sdk = sdk_client
    seen: list[str] = []

    async def probe() -> None:
        client.on_close(lambda: seen.append("IQ"))
        await client.start()
        first = sdk._client
        sdk._client = SimpleNamespace(on_close=None)
        await client.start()
        first.on_close()
        await asyncio.sleep(0)
        assert seen == []

    asyncio.run(probe())


def test_a_close_after_loop_shutdown_is_logged(
    sdk_client: tuple[runtime.IqClient, Any], caplog: pytest.LogCaptureFixture
) -> None:
    client, sdk = sdk_client
    seen: list[str] = []
    client.on_close(lambda: seen.append("IQ"))
    asyncio.run(client.start())
    with caplog.at_level(logging.DEBUG):
        sdk._client.on_close()
    assert seen == []
    assert caplog.messages == ["IQ runtime close notification reached a closed event loop."]


def test_sdk_iq_client_three_arg_fork_session_fallback(
    tmp_path: Path, launch_env: dict[str, str], ruling: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ruling(ruling, LUNA)
    _use_ruling(monkeypatch, ruling)
    fork_rpc = AsyncMock(return_value=SimpleNamespace(session_id="forked-3arg"))
    raw_forked = SimpleNamespace(session_id="forked-3arg")
    sdk = SimpleNamespace(
        _client=SimpleNamespace(on_close=Mock()),
        rpc=SimpleNamespace(sessions=SimpleNamespace(fork=fork_rpc)),
        start=AsyncMock(),
        resume_session=AsyncMock(return_value=raw_forked),
    )
    monkeypatch.setattr(copilot, "CopilotClient", Mock(return_value=sdk))
    req = runtime.ClientRequest(7, LUNA, tmp_path, launch_env)
    real = runtime.real_client(req)
    assert isinstance(real, runtime._SdkIqClient)
    three_arg = runtime._SdkIqClient(real._sdk, req, ProcessExitedError)
    opts = _options()

    async def probe() -> None:
        await three_arg.start()
        sess = await three_arg.fork_session("src-1", "ev-2", **opts)
        assert sess.session_id == "forked-3arg"

    asyncio.run(probe())
    arg = fork_rpc.call_args.args[0]
    assert (arg.session_id, arg.to_event_id) == ("src-1", "ev-2")
