"""Copilot SDK boundary for IQ chat."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from types import MappingProxyType, ModuleType
from typing import Any, Final, Literal, Protocol, cast

from deploy_workflow.model import adapter, pricing
from deploy_workflow.model.configs import CONFIGS
from deploy_workflow.model.copilot_adapter import (
    ClientOptions,
    SessionLike,
    ToolDef,
    _default_price_problem,
    _positive_limit,
    _SdkClient,
    _seat_catalogue,
    reject_permission,
    runtime_environment,
)

IQ_RULING = adapter.LIVE_RULINGS_ROOT / "2026-12-14-iq-chat.md"
RESTRICTIONS: Final[Mapping[str, Any]] = MappingProxyType(
    {
        "enable_file_hooks": False,
        "enable_session_store": False,
        "enable_skills": False,
        "enable_host_git_operations": False,
        "enable_config_discovery": False,
        "custom_agents_local_only": True,
        "excluded_builtin_agents": ("explore", "task", "general-purpose", "rubber-duck"),
    }
)
REPORTED_ERRORS: Final[frozenset[str]] = frozenset()
log = logging.getLogger(__name__)


class RuntimeUnavailable(Exception):
    def __init__(self, reason: Literal["no_credentials", "pause_in_force", "unusable"]) -> None:
        super().__init__(reason)
        self.reason = reason


class SessionNotFound(Exception):
    """The runtime's metadata lookup returned no session."""


class RuntimeDied(Exception):
    """The SDK process or its transport was lost."""


class SeatUnavailable(ValueError):
    def __init__(self, category: Literal["not_listed", "prices_above_the_hold"]) -> None:
        super().__init__(category)
        self.category = category


@dataclass(frozen=True)
class ClientRequest:
    account_id: int
    config_id: str
    home: Path
    environ: Mapping[str, str] = field(repr=False)


@dataclass(frozen=True)
class Seat:
    prompt_tokens: int | None


class IqSession(SessionLike, Protocol):
    session_id: str


class IqClient(Protocol):
    async def start(self) -> None: ...
    async def list_models(self) -> list[dict[str, Any]]: ...
    async def create_session(self, **options: Any) -> IqSession: ...
    async def resume_session(self, session_id: str, **options: Any) -> IqSession: ...
    async def stop(self) -> None: ...
    async def force_stop(self) -> None: ...
    def on_close(self, handler: Callable[[], None]) -> None: ...


ClientFactory = Callable[[ClientRequest], IqClient]


def check_live(
    config_id: str,
    environ: Mapping[str, str],
    home: Path,
    *,
    ruling: Path = IQ_RULING,
    rulings_root: Path | None = None,
) -> ClientOptions:
    token = environ.get(adapter.KEY_VARIABLES["copilot"])
    if not token:
        raise RuntimeUnavailable("no_credentials")
    try:
        adapter.check_ruling(config_id, ruling, rulings_root=rulings_root)
    except adapter.LivePauseInForce:
        raise RuntimeUnavailable("pause_in_force") from None
    runtime = environ.get(adapter.COPILOT_RUNTIME_VARIABLE)
    if not runtime or not Path(runtime).is_file():
        raise RuntimeUnavailable("no_credentials")
    return ClientOptions(runtime, token, str(home), runtime_environment(environ))


class _SdkLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        exception = record.exc_info[0] if record.exc_info else None
        message = f"{record.name} {record.levelname}"
        if exception is not None:
            message += f" {exception.__name__}"
        record.msg = message
        record.args = ()
        record.exc_info = record.exc_text = record.stack_info = None
        return True


_SDK_LOG_FILTER = _SdkLogFilter()
_SDK_LOG_LOCK = Lock()


def _sdk_bindings() -> tuple[ModuleType, type[Exception], type[Any]]:
    # The same lazy imports serve client construction and the standalone option builder.
    import copilot
    from copilot._jsonrpc import ProcessExitedError
    from copilot.generated.rpc import PermissionDecisionReject

    with _SDK_LOG_LOCK:
        logger = logging.getLogger("copilot")
        if _SDK_LOG_FILTER not in logger.filters:
            # Parent logger filters don't run on propagated records. These are the emitters
            # declared by SDK 1.0.28, including the logger shared by the module adapter.
            for suffix in (
                "_jsonrpc",
                "client",
                "ffi",
                "host",
                "installation_confirmation",
                "session",
            ):
                logging.getLogger(f"copilot.{suffix}").addFilter(_SDK_LOG_FILTER)
            logger.addFilter(_SDK_LOG_FILTER)
    return copilot, ProcessExitedError, PermissionDecisionReject


class _ClientOptionsDict(dict[str, Any]):
    def __repr__(self) -> str:
        return "<IQ SDK client options>"

    __str__ = __repr__


def client_options(options: ClientOptions) -> dict[str, Any]:
    sdk, _, _ = _sdk_bindings()
    return _ClientOptionsDict(
        connection=sdk.RuntimeConnection.for_stdio(path=options.runtime),
        github_token=options.token,
        use_logged_in_user=False,
        mode="empty",
        base_directory=options.home,
        log_level="none",
        env=dict(options.env),
    )


def session_options(
    config_id: str,
    tools: Sequence[ToolDef],
    system: str,
    hooks: Mapping[str, Any],
    on_event: Callable[[Any], None],
) -> dict[str, Any]:
    config = CONFIGS[config_id]
    return {
        **RESTRICTIONS,
        "excluded_builtin_agents": list(RESTRICTIONS["excluded_builtin_agents"]),
        "model": config.model,
        "reasoning_effort": config.effort,
        "system_message": {"mode": "replace", "content": system},
        "tools": list(tools),
        "available_tools": ["custom:*"],
        "on_permission_request": reject_permission,
        "streaming": True,
        "infinite_sessions": {"enabled": False},
        "autopilot": {"continuation_enabled": False},
        "hooks": dict(hooks),
        "on_event": on_event,
    }


def resume_options(
    config_id: str,
    tools: Sequence[ToolDef],
    system: str,
    hooks: Mapping[str, Any],
    on_event: Callable[[Any], None],
) -> dict[str, Any]:
    return {
        **session_options(config_id, tools, system, hooks, on_event),
        "continue_pending_work": False,
    }


class _Transport:
    """A loss latch shared by calls on one SDK connection, including its sessions."""

    def __init__(self, process_exited: type[Exception]) -> None:
        self._process_exited = process_exited
        self._lock = Lock()
        self.closed = False

    def mark_closed(self) -> bool:
        with self._lock:
            was_closed = self.closed
            self.closed = True
            return not was_closed

    @contextmanager
    def classify(self) -> Iterator[None]:
        try:
            yield
        except Exception as error:
            if self.closed or isinstance(error, (self._process_exited, OSError)):
                raise RuntimeDied("The IQ runtime connection closed.") from None
            raise


class _SdkSession:
    def __init__(self, raw: IqSession, transport: _Transport) -> None:
        self._raw = raw
        self._transport = transport
        self.session_id = raw.session_id

    def on(self, handler: Callable[[Any], None], /) -> Callable[[], None]:
        with self._transport.classify():
            return self._raw.on(handler)

    async def send(self, text: str, /) -> str:
        with self._transport.classify():
            return await self._raw.send(text)

    async def abort(self) -> None:
        with self._transport.classify():
            await self._raw.abort()

    async def disconnect(self) -> None:
        with self._transport.classify():
            await self._raw.disconnect()


class _SdkIqClient:
    def __init__(
        self, sdk: _SdkClient, request: ClientRequest, process_exited: type[Exception]
    ) -> None:
        self._sdk = sdk
        self._raw = sdk._client
        self._request = request
        self._process_exited = process_exited
        self._transport = _Transport(process_exited)
        self._rpc: Any = None
        self._close_handlers: list[Callable[[], None]] = []

    async def start(self) -> None:
        try:
            await self._sdk.start()
        except (RuntimeUnavailable, SeatUnavailable, SessionNotFound):
            raise
        except Exception:
            # The SDK also flattens process loss into RuntimeError with raw stderr in it.
            raise RuntimeDied("The IQ runtime could not start.") from None
        rpc = self._raw._client
        if rpc is None:
            raise RuntimeDied("The IQ runtime connection closed.")
        if rpc is not self._rpc:
            self._chain_close(rpc)

    def _chain_close(self, rpc: Any) -> None:
        loop = asyncio.get_running_loop()
        transport = _Transport(self._process_exited)
        previous = rpc.on_close

        def is_current() -> bool:
            current_rpc = self._raw._client
            return self._transport is transport and (current_rpc is rpc or current_rpc is None)

        def report(handler: Callable[[], None]) -> None:
            if is_current():
                handler()

        def notify() -> None:
            if not transport.mark_closed() or not is_current():
                return
            try:
                for handler in tuple(self._close_handlers):
                    loop.call_soon_threadsafe(report, handler)
            except RuntimeError:
                if not loop.is_closed():
                    raise
                log.debug("IQ runtime close notification reached a closed event loop.")

        def closed() -> None:
            try:
                if previous is not None and is_current():
                    previous()
            finally:
                notify()

        # SDK 1.0.28 has no public close notification (W-2).
        self._transport = transport
        self._rpc = rpc
        rpc.on_close = closed
        # The read loop may have failed between the SDK's start returning and our hook.
        if getattr(rpc, "_transport_closed", False):
            notify()

    def on_close(self, handler: Callable[[], None]) -> None:
        self._close_handlers.append(handler)

    async def list_models(self) -> list[dict[str, Any]]:
        with self._transport.classify():
            return await self._sdk.list_models()

    def _check_session(self, options: Mapping[str, Any]) -> None:
        request = self._request
        for config in CONFIGS.values():
            if (
                config.provider == "copilot"
                and config.model == options.get("model")
                and config.effort == options.get("reasoning_effort")
            ):
                check_live(config.config_id, request.environ, request.home)
                return
        raise RuntimeUnavailable("pause_in_force")

    async def create_session(self, **options: Any) -> IqSession:
        self._check_session(options)
        if self._raw._client is None:
            await self.start()
            self._check_session(options)
        transport = self._transport
        with transport.classify():
            raw = cast(IqSession, await self._sdk.create_session(**options))
            return _SdkSession(raw, transport)

    async def resume_session(self, session_id: str, **options: Any) -> IqSession:
        self._check_session(options)
        rpc, transport = self._rpc, self._transport
        if rpc is None or self._raw._client is not rpc or transport.closed:
            raise RuntimeDied("The IQ runtime connection closed.")
        with transport.classify():
            metadata = await self._raw.get_session_metadata(session_id)
        if self._raw._client is not rpc or transport.closed:
            raise RuntimeDied("The IQ runtime connection closed.")
        if metadata is None:
            raise SessionNotFound("The IQ runtime session was not found.")
        self._check_session(options)
        sdk_options = self._sdk._session_options(options)
        with transport.classify():
            raw: IqSession = await self._raw.resume_session(session_id, **sdk_options)
            return _SdkSession(raw, transport)

    async def stop(self) -> None:
        with self._transport.classify():
            await self._sdk.stop()

    async def force_stop(self) -> None:
        with self._transport.classify():
            await self._sdk.force_stop()


def real_client(request: ClientRequest) -> IqClient:
    options = check_live(request.config_id, request.environ, request.home)
    sdk, process_exited, reject = _sdk_bindings()
    raw = sdk.CopilotClient(**client_options(options))
    client = _SdkClient(raw, sdk.Tool, sdk.ToolResult, reject)
    return _SdkIqClient(client, request, process_exited)


def seat(models: list[dict[str, Any]], config_id: str) -> Seat:
    config = CONFIGS.get(config_id)
    if config is None or config.provider != "copilot":
        raise SeatUnavailable("not_listed")
    if config.effort not in _seat_catalogue(models).get(config.model, ()):
        raise SeatUnavailable("not_listed")
    if _default_price_problem(models, config.model, pricing.reservation_rates(config_id)):
        log.warning("prices_above_the_hold")
        raise SeatUnavailable("prices_above_the_hold")
    row = next(model for model in models if model.get("id") == config.model)
    capabilities = row.get("capabilities")
    limits = capabilities.get("limits") if isinstance(capabilities, dict) else None
    return Seat(_positive_limit(limits, "max_prompt_tokens") if isinstance(limits, dict) else None)
