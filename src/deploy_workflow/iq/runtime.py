"""Copilot SDK boundary for IQ chat."""

from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import os
import stat
from collections.abc import Callable, Coroutine, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock, Thread, current_thread
from time import monotonic
from types import MappingProxyType, ModuleType
from typing import Any, Final, Literal, Protocol, cast

from deploy_workflow.iq import sdk_config
from deploy_workflow.model import adapter, pricing
from deploy_workflow.model.configs import CONFIGS
from deploy_workflow.model.copilot_adapter import (
    _FORCE_S,
    _JOIN_S,
    _STOP_S,
    ClientOptions,
    SessionLike,
    ToolDef,
    _attempt,
    _default_price_problem,
    _long_price_problem,
    _positive_limit,
    _SdkClient,
    _seat_catalogue,
    _token_prices,
    reject_permission,
    runtime_environment,
)

IQ_RULING = adapter.LIVE_RULINGS_ROOT / "2026-12-18-iq-live-provider-pause.md"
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
    async def fork_session(
        self, session_id: str, to_event_id: str, **options: Any
    ) -> IqSession: ...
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
        adapter.check_ruling(config_id, ruling, rulings_root=rulings_root, scope="iq")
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


def _sdk_bindings() -> tuple[ModuleType, type[Exception], type[Any], type[Any]]:
    # The same lazy imports serve client construction and the standalone option builder.
    import copilot
    from copilot._jsonrpc import ProcessExitedError
    from copilot.generated.rpc import PermissionDecisionReject, SessionsForkRequest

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
    return copilot, ProcessExitedError, PermissionDecisionReject, SessionsForkRequest


class _ClientOptionsDict(dict[str, Any]):
    def __repr__(self) -> str:
        return "<IQ SDK client options>"

    __str__ = __repr__


def client_options(options: ClientOptions) -> dict[str, Any]:
    sdk, _, _, _ = _sdk_bindings()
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


def _check_forked_id(value: Any) -> str:
    try:
        if isinstance(value, str) and value and value == value.strip() and "\x00" not in value:
            value.encode("utf-8")
            return value
    except UnicodeEncodeError:
        pass
    raise ValueError("Invalid forked SDK session id.")


async def _best_effort_disconnect(raw: Any) -> None:
    try:
        await raw.disconnect()
    except Exception as error:  # noqa: BLE001 -- best-effort cleanup before raising
        log.warning("IQ fork session cleanup failed (%s).", type(error).__name__)


class _SdkIqClient:
    def __init__(
        self,
        sdk: _SdkClient,
        request: ClientRequest,
        process_exited: type[Exception],
        fork_request: type[Any] | None = None,
    ) -> None:
        self._sdk = sdk
        self._raw = sdk._client
        self._request = request
        self._process_exited = process_exited
        self._fork_request = fork_request
        self._transport = _Transport(process_exited)
        self._rpc: Any = None
        self._close_handlers: list[Callable[[], None]] = []
        self._retired = False

    def _require_active(self) -> None:
        if self._retired:
            raise RuntimeDied("The IQ runtime client was retired.")

    async def start(self) -> None:
        self._require_active()
        try:
            await self._sdk.start()
        except (RuntimeUnavailable, SeatUnavailable, SessionNotFound):
            raise
        except Exception:  # noqa: BLE001 -- fail closed: RuntimeDied, no raw text
            # The SDK also flattens process loss into RuntimeError with raw stderr in it.
            raise RuntimeDied("The IQ runtime could not start.") from None
        self._require_active()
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
        self._require_active()
        with self._transport.classify():
            return await self._sdk.list_models()

    @staticmethod
    def _guarded_options(options: Mapping[str, Any], *, resume: bool = False) -> dict[str, Any]:
        if "mcp_servers" in options:
            raise ValueError("IQ sessions do not allow mcp_servers.")
        guarded: dict[str, Any] = {
            **options,
            **RESTRICTIONS,
            "excluded_builtin_agents": list(RESTRICTIONS["excluded_builtin_agents"]),
            "tools": list(options.get("tools", ())),
            "available_tools": ["custom:*"],
            "on_permission_request": reject_permission,
            "infinite_sessions": {"enabled": False},
            "autopilot": {"continuation_enabled": False},
        }
        if resume:
            guarded["continue_pending_work"] = False
        else:
            guarded.pop("continue_pending_work", None)
        return guarded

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
        self._require_active()
        guarded = self._guarded_options(options)
        self._check_session(guarded)
        if self._raw._client is None:
            await self.start()
            self._check_session(guarded)
        restricted = sdk_config.apply_restrictions(
            guarded, sdk_config.empty_config_dir(self._request.home)
        )
        transport = self._transport
        with transport.classify():
            raw = cast(IqSession, await self._sdk.create_session(**restricted))
        self._require_active()
        return _SdkSession(raw, transport)

    async def resume_session(self, session_id: str, **options: Any) -> IqSession:
        self._require_active()
        guarded = self._guarded_options(options, resume=True)
        self._check_session(guarded)
        rpc, transport = self._rpc, self._transport
        if rpc is None or self._raw._client is not rpc or transport.closed:
            raise RuntimeDied("The IQ runtime connection closed.")
        with transport.classify():
            metadata = await self._raw.get_session_metadata(session_id)
        self._require_active()
        if self._raw._client is not rpc or transport.closed:
            raise RuntimeDied("The IQ runtime connection closed.")
        if metadata is None:
            raise SessionNotFound("The IQ runtime session was not found.")
        self._check_session(guarded)
        restricted = sdk_config.apply_restrictions(
            guarded, sdk_config.empty_config_dir(self._request.home)
        )
        sdk_options = self._sdk._session_options(restricted)
        with transport.classify():
            raw: IqSession = await self._raw.resume_session(session_id, **sdk_options)
        self._require_active()
        return _SdkSession(raw, transport)

    async def fork_session(self, session_id: str, to_event_id: str, **options: Any) -> IqSession:
        self._require_active()
        guarded = self._guarded_options(options, resume=True)
        self._check_session(guarded)
        if self._fork_request is None:
            _, _, _, self._fork_request = _sdk_bindings()
        if self._raw._client is None:
            await self.start()
            self._check_session(guarded)
        rpc, transport = self._rpc, self._transport
        if rpc is None or self._raw._client is not rpc or transport.closed:
            raise RuntimeDied("The IQ runtime connection closed.")
        req = self._fork_request(session_id=session_id, to_event_id=to_event_id)
        with transport.classify():
            forked = await self._raw.rpc.sessions.fork(req)
            forked_id = _check_forked_id(forked.session_id)
        self._require_active()
        if self._raw._client is not rpc or transport.closed:
            raise RuntimeDied("The IQ runtime connection closed.")
        self._check_session(guarded)
        restricted = sdk_config.apply_restrictions(
            guarded, sdk_config.empty_config_dir(self._request.home)
        )
        sdk_options = self._sdk._session_options(restricted)
        with transport.classify():
            raw: IqSession = await self._raw.resume_session(forked_id, **sdk_options)
        if self._retired or raw.session_id != forked_id:
            await _best_effort_disconnect(raw)
            self._require_active()
            raise ValueError("Mismatched forked SDK session id.")
        return _SdkSession(raw, transport)

    async def _teardown(
        self,
        step: Callable[[], Coroutine[Any, Any, None]],
        ignored: tuple[type[Exception], ...],
    ) -> None:
        self._retired = True
        try:
            await step()
        except Exception as error:
            if isinstance(error, ignored):
                log.debug(
                    "IQ runtime teardown ignored post-exit error (%s).",
                    type(error).__name__,
                )
                return
            raise

    async def stop(self) -> None:
        await self._teardown(self._sdk.stop, (self._process_exited,))

    async def force_stop(self) -> None:
        await self._teardown(self._sdk.force_stop, (self._process_exited, ProcessLookupError))


def real_client(request: ClientRequest) -> IqClient:
    options = check_live(request.config_id, request.environ, request.home)
    sdk, process_exited, reject, fork_request = _sdk_bindings()
    raw = sdk.CopilotClient(**client_options(options))
    client = _SdkClient(raw, sdk.Tool, sdk.ToolResult, reject)
    return _SdkIqClient(client, request, process_exited, fork_request)


def _seat_price_problem(models: list[dict[str, Any]], config_id: str, model: str) -> str | None:
    rates = pricing.reservation_rates(config_id)
    if problem := _default_price_problem(models, model, rates):
        return problem
    prices = _token_prices(models, model)
    if prices is not None and "longContext" in prices:
        return _long_price_problem(models, model, rates)
    return None


def seat(models: list[dict[str, Any]], config_id: str) -> Seat:
    config = CONFIGS.get(config_id)
    if config is None or config.provider != "copilot":
        raise SeatUnavailable("not_listed")
    if config.effort not in _seat_catalogue(models).get(config.model, ()):
        raise SeatUnavailable("not_listed")
    if _seat_price_problem(models, config_id, config.model):
        log.warning("prices_above_the_hold")
        raise SeatUnavailable("prices_above_the_hold")
    row = next(model for model in models if model.get("id") == config.model)
    capabilities = row.get("capabilities")
    limits = capabilities.get("limits") if isinstance(capabilities, dict) else None
    return Seat(_positive_limit(limits, "max_prompt_tokens") if isinstance(limits, dict) else None)


class _HostedSession:
    def __init__(self, raw: IqSession, host: _HostedClient) -> None:
        self._raw = raw
        self._host = host
        self.session_id = raw.session_id

    def __getattr__(self, name: str) -> Any:
        return getattr(self._raw, name)

    def on(self, handler: Callable[[Any], None], /) -> Callable[[], None]:
        return self._raw.on(self._host.touching(handler))

    async def send(self, text: str, /) -> str:
        with self._host.operation():
            return await self._raw.send(text)

    async def abort(self) -> None:
        with self._host.operation():
            await self._raw.abort()

    async def disconnect(self) -> None:
        with self._host.operation():
            await self._raw.disconnect()


@dataclass(eq=False)
class _HostedClient:
    client: IqClient
    starting: asyncio.Task[None]
    last_used: float = field(default_factory=lambda: monotonic())
    users: set[asyncio.Task[Any]] = field(default_factory=set)
    calls: int = 0
    retirement: asyncio.Future[bool] | None = None
    stopping: asyncio.Task[None] | None = None
    forcing: bool = False

    def __getattr__(self, name: str) -> Any:
        return getattr(self.client, name)

    def idle(self, now: float, idle_s: float) -> bool:
        if not self.starting.done() or self.calls:
            return False
        if any(not task.done() for task in self.users):
            return False
        # The acquirer's waiter can resume before our done callback runs.
        if self.users:
            self.last_used = now
        return self.last_used <= now - idle_s

    @contextmanager
    def operation(self) -> Iterator[None]:
        if self.retirement is not None:
            raise RuntimeDied("The IQ runtime client was retired.")
        self.calls += 1
        try:
            yield
        finally:
            self.calls -= 1
            self.last_used = monotonic()

    async def start(self) -> None:
        with self.operation():
            await self.client.start()

    async def stop(self) -> None:
        await self.client.stop()

    async def force_stop(self) -> None:
        await self.client.force_stop()

    def on_close(self, handler: Callable[[], None]) -> None:
        self.client.on_close(handler)

    async def list_models(self) -> list[dict[str, Any]]:
        with self.operation():
            return await self.client.list_models()

    def touching(self, handler: Callable[[Any], None]) -> Callable[[Any], None]:
        """Wrap an event handler so each session event counts as activity.

        A turn streams after send() returns with no hosted call open; its events keep the
        client from being retired as idle in the middle of an answer.
        """

        def touch(event: Any) -> None:
            self.last_used = monotonic()
            handler(event)

        return touch

    def _touched(self, options: dict[str, Any]) -> dict[str, Any]:
        handler = options.get("on_event")
        return options if handler is None else {**options, "on_event": self.touching(handler)}

    async def create_session(self, **options: Any) -> IqSession:
        with self.operation():
            return self._opened(await self.client.create_session(**self._touched(options)))

    async def resume_session(self, session_id: str, **options: Any) -> IqSession:
        with self.operation():
            return self._opened(
                await self.client.resume_session(session_id, **self._touched(options))
            )

    async def fork_session(self, session_id: str, to_event_id: str, **options: Any) -> IqSession:
        with self.operation():
            return self._opened(
                await self.client.fork_session(session_id, to_event_id, **self._touched(options))
            )

    def _opened(self, raw: IqSession) -> _HostedSession:
        return _HostedSession(raw, self)

    def use(self, task: asyncio.Task[Any]) -> None:
        if task not in self.users:
            self.users.add(task)
            task.add_done_callback(self._finished)

    def _finished(self, task: asyncio.Task[Any]) -> None:
        self.last_used = monotonic()
        self.users.discard(task)


class Runtime:
    """Own the IQ client processes on a single event loop.

    An account's client is active while an acquiring task or SDK call is live.
    Client state belongs to the loop. Admission to the loop and the unusable-account
    set are also read from request threads and use the thread lock.
    """

    def __init__(
        self,
        factory: ClientFactory,
        folder: Path,
        environ: Mapping[str, str],
        *,
        idle_s: float = 600.0,
    ) -> None:
        self._factory = factory
        self._folder = folder / "iq-sdk"
        self._environ = environ
        self._idle_s = idle_s
        self._clients: dict[int, _HostedClient] = {}
        self._unusable: set[int] = set()
        self._lock = Lock()
        self._closed = False
        self._shutdown = asyncio.Event()
        self._loop = asyncio.new_event_loop()
        self._thread = Thread(target=self._run_loop, daemon=True, name="iq-runtime")
        self._thread.start()

    def run[T](self, coro: Coroutine[Any, Any, T]) -> concurrent.futures.Future[T]:
        with self._lock:
            if self._closed:
                coro.close()
                raise RuntimeError("The IQ runtime host is closed.")
            return asyncio.run_coroutine_threadsafe(coro, self._loop)

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.set_exception_handler(self._loop_failure)
        try:
            self._loop.run_until_complete(self._serve())
        finally:
            # Give cooperative cancellation a turn. SDK cleanup may ignore it.
            for task in asyncio.all_tasks(self._loop):
                task.cancel()
            self._loop.run_until_complete(asyncio.sleep(0))
            self._loop.close()
            asyncio.set_event_loop(None)

    @staticmethod
    def _loop_failure(_loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
        error = context.get("exception")
        category = type(error).__name__ if isinstance(error, BaseException) else "no exception"
        log.warning("IQ runtime event loop failure (%s).", category)

    async def _serve(self) -> None:
        interval = max(0.01, min(self._idle_s, 60.0))
        while not self._shutdown.is_set():
            try:
                await asyncio.wait_for(self._shutdown.wait(), interval)
            except TimeoutError:
                await self.release_idle()
        clients = tuple(self._clients.items())
        await asyncio.gather(*(self._close_client(account, hosted) for account, hosted in clients))
        self._clients.clear()

    def _home(self, account_id: int) -> Path:
        return self._folder / int.__repr__(account_id)

    def _start(self, account_id: int, config_id: str) -> _HostedClient:
        home = self._home(account_id)
        try:
            for folder in (self._folder, home):
                folder.mkdir(mode=0o700, exist_ok=True)
                mode = folder.lstat().st_mode
                if not stat.S_ISDIR(mode):
                    raise RuntimeDied("The IQ runtime folder is unavailable.")
                if os.name == "posix" and stat.S_IMODE(mode) != 0o700:
                    folder.chmod(0o700)
        except OSError:
            raise RuntimeDied("The IQ runtime folder is unavailable.") from None

        client = self._factory(ClientRequest(account_id, config_id, home, self._environ))
        starting = self._loop.create_task(client.start())
        hosted = _HostedClient(client, starting)
        self._clients[account_id] = hosted

        def lost() -> None:
            if not self._shutdown.is_set() and self._clients.get(account_id) is hosted:
                self._retire(account_id, hosted)

        def notify_close() -> None:
            with self._lock:
                if not self._closed:
                    try:
                        self._loop.call_soon_threadsafe(lost)
                    except RuntimeError:
                        if not self._loop.is_closed():
                            raise
                        log.debug("IQ runtime close notification reached a closed event loop.")

        def started(task: asyncio.Task[None]) -> None:
            if not task.cancelled() and task.exception() is not None:
                lost()

        starting.add_done_callback(started)
        hosted.on_close(notify_close)
        return hosted

    async def client_for(self, account_id: int, config_id: str) -> IqClient:
        while True:
            if self.unusable(account_id) or self._shutdown.is_set():
                raise RuntimeUnavailable("unusable")
            hosted = self._clients.get(account_id)
            if hosted is None:
                hosted = self._start(account_id, config_id)
            if hosted.retirement is None:
                break
            await asyncio.shield(hosted.retirement)

        task = asyncio.current_task()
        if task is None:
            raise RuntimeError("An IQ client requires an asyncio task.")
        hosted.use(task)
        try:
            await asyncio.shield(hosted.starting)
        except asyncio.CancelledError:
            if hosted.starting.cancelled() and not task.cancelling():
                raise RuntimeDied("The IQ runtime closed during startup.") from None
            raise
        if hosted.retirement is not None:
            raise RuntimeDied("The IQ runtime closed during startup.")
        return hosted

    async def seat(self, account_id: int, config_id: str) -> Seat:
        if self.unusable(account_id):
            raise RuntimeUnavailable("unusable")
        check_live(config_id, self._environ, self._home(account_id))
        client = await self.client_for(account_id, config_id)
        return seat(await client.list_models(), config_id)

    async def release_idle(self) -> None:
        now = monotonic()
        retirements = [
            self._retire(account, hosted)
            for account, hosted in self._clients.items()
            if hosted.idle(now, self._idle_s)
        ]
        await asyncio.gather(*(asyncio.shield(task) for task in retirements))

    def _retire(
        self, account_id: int, hosted: _HostedClient, *, force: bool = False
    ) -> asyncio.Future[bool]:
        pending = hosted.retirement
        if pending is None:
            pending = hosted.retirement = self._loop.create_future()
            hosted.starting.cancel()
        elif force and not hosted.forcing and not pending.done() and hosted.stopping is not None:
            # A forced stop can supersede an idle or transport cleanup already in progress.
            hosted.stopping.cancel()
        else:
            return pending
        hosted.forcing = force
        hosted.stopping = self._loop.create_task(self._end(account_id, hosted, pending))
        return pending

    async def _end(
        self, account_id: int, hosted: _HostedClient, pending: asyncio.Future[bool]
    ) -> None:
        note = None
        if not hosted.forcing:
            note = await self._stop_within("stop", hosted.stop(), _STOP_S)
            if asyncio.current_task() is not hosted.stopping:
                return
            if note is not None:
                log.warning("IQ runtime stop failed for account %s (%s).", account_id, note)
                hosted.forcing = True
        if hosted.forcing:
            note = await self._stop_within("force_stop", hosted.force_stop(), _FORCE_S)
        if note is None:
            del self._clients[account_id]
        else:
            with self._lock:
                self._unusable.add(account_id)
            log.warning("IQ runtime is unusable for account %s.", account_id)
        pending.set_result(note is None)

    async def _stop_within(
        self, name: str, operation: Coroutine[Any, Any, None], bound: float
    ) -> str | None:
        task = self._loop.create_task(operation)

        def drain(done: asyncio.Task[None]) -> None:
            if not done.cancelled():
                # The result is accounted for by _attempt, even if cleanup finishes late.
                done.exception()

        task.add_done_callback(drain)
        try:
            # Waiting out the deadline must not depend on the SDK taking cancellation.
            return await _attempt(name, asyncio.shield(task), bound)
        except asyncio.CancelledError:
            caller = asyncio.current_task()
            if task.cancelled() and caller is not None and not caller.cancelling():
                return f"{name} failed: CancelledError"
            raise
        finally:
            task.cancel()

    def pending_client(self, account_id: int) -> IqClient | None:
        """Return the account's client only when it is still starting or retiring."""
        hosted = self._clients.get(account_id)
        if hosted is not None and (not hosted.starting.done() or hosted.retirement is not None):
            return hosted
        return None

    def has_client(self, account_id: int, client: IqClient) -> bool:
        """Report whether `client` is currently hosted for `account_id`."""
        return self._clients.get(account_id) is client

    async def terminate(self, account_id: int, client: IqClient | None = None) -> bool:
        """Force-stop the client; `client` must be the exact handle returned by `client_for()`."""
        if self.unusable(account_id):
            return False
        hosted = self._clients.get(account_id)
        if hosted is None or (client is not None and hosted is not client):
            return True
        return await asyncio.shield(self._retire(account_id, hosted, force=True))

    def unusable(self, account_id: int) -> bool:
        if not isinstance(account_id, int) or isinstance(account_id, bool):
            raise TypeError("An IQ account id must be an integer.")
        if account_id <= 0:
            raise ValueError("An IQ account id must be positive.")
        with self._lock:
            return account_id in self._unusable

    async def _close_client(self, account_id: int, hosted: _HostedClient) -> None:
        if not await self._retire(account_id, hosted):
            note = await self._stop_within("force_stop", hosted.force_stop(), _FORCE_S)
            if note is not None:
                log.warning("IQ runtime shutdown failed for account %s (%s).", account_id, note)

    def close(self) -> None:
        if current_thread() is self._thread:
            raise RuntimeError("Close the IQ runtime host from outside its event loop.")
        with self._lock:
            if not self._closed:
                self._closed = True
                self._loop.call_soon_threadsafe(self._shutdown.set)
        # An in-flight idle retirement can precede shutdown's stop, force and retry.
        self._thread.join(timeout=3 * _STOP_S + 2 * _FORCE_S + _JOIN_S)
        if self._thread.is_alive():
            raise RuntimeError("The IQ runtime event loop did not stop.")
