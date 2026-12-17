"""The slice 1a runtime answer key, checked without starting a provider client."""

import asyncio
import ast
import functools
import inspect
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


def test_the_iq_record_lifts_no_pause(tmp_path: Path, launch_env: dict[str, str]) -> None:
    with pytest.raises(runtime.RuntimeUnavailable) as caught:
        runtime.check_live(LUNA, launch_env, tmp_path)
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


def test_the_sdk_is_imported_in_one_place() -> None:
    imports: set[Path] = set()
    for path in Path(runtime.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "copilot":
                imports.add(path)
            if isinstance(node, ast.Import) and any(
                name.name.split(".")[0] == "copilot" for name in node.names
            ):
                imports.add(path)
    assert imports == {Path(runtime.__file__)}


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
