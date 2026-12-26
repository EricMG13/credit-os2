"""Shared setup for the tests under tests/.

``no_live_copilot_adapter`` (autouse) keeps every test module that imports the Signal package
(``deploy_workflow.signal``) from reaching a provider (the run start tests in
``test_react_frontend.py`` build the adapter on purpose over a stand-in SDK module and are not
covered). For such a test it wraps ``CopilotAdapter.__init__``: building the live adapter without a
fake client (``client_factory`` left out, or the SDK's own ``real_client``) is recorded in
``signal_guard.LIVE_ATTEMPTS`` and fails at once with ``pytest.fail``. That raises ``Failed``, a
``BaseException``, so no ``except Exception`` in the service or its loop can swallow it, and the
adapter is never built, so nothing can start the Copilot runtime or send a request. Because an
attempt made on another thread (the service's loop, a server's handler) only ends that thread, the
fixture also fails the test at its teardown whenever ``LIVE_ATTEMPTS`` is not empty, whichever
thread made the attempt. A test that drives the real adapter class passes the adapter test rig's
``FakeClient`` through ``client_factory`` (``tests/test_signal_ai_adapter.py``). Test modules that
import neither (the analytical modules' live tests) are not touched.

``no_real_network`` (autouse, the same modules) keeps them off the network the same way: the real
legs of ``fetch.fetch`` (its system lookup ``fetch._resolve`` and the pinned connection's
``webfetch.PinnedHTTPSConnection.connect``), any ``socket.getaddrinfo`` of a name that is not the
loopback or wildcard address (an address written in numbers, or a name the system cannot encode,
asks no name server and is let through), and any socket connection to an address that is not the
loopback one are each recorded in ``signal_guard.NETWORK_ATTEMPTS`` and fail the test at once with
``pytest.fail`` (a test that replaces ``fetch.fetch``'s resolver or connector, or the fetch
function itself, never reaches them); an attempt on another thread fails the test at its
teardown. A test may still replace ``fetch._resolve`` with its own answer (``monkeypatch.setattr``
after this fixture).

``pytest_collection_modifyitems`` splits the run into shards when ``PYTEST_SHARD_TOTAL`` is above
1; with no such variable nothing changes.
"""

from __future__ import annotations

import os
import socket
import sys
import threading
import zlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

# pypdf 7.2.0 apply_legacy_configuration compares JBIG2DEC_BINARY with the default lookup.
# Import both under the same PATH before a test can change it and trigger a mismatch.
import pypdf.filters  # noqa: F401
import pytest
from signal_guard import LIVE_ATTEMPTS, NETWORK_ATTEMPTS, imports_guarded

_LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost", "0.0.0.0", "::", "", None})


@pytest.fixture
def live_adapter_attempts() -> list[tuple[str, str]]:
    """The guard's record, for a test that provokes the guard on purpose and then empties it."""
    return LIVE_ATTEMPTS


@pytest.fixture(autouse=True)
def no_live_copilot_adapter(request: pytest.FixtureRequest) -> Any:
    path = Path(str(request.node.path))
    if not (path.name.startswith("test_signal") or imports_guarded(path)):
        yield
        return
    from deploy_workflow.model import copilot_adapter

    built = copilot_adapter.CopilotAdapter.__init__
    LIVE_ATTEMPTS.clear()

    def guarded(self: Any, *args: Any, **kwargs: Any) -> None:
        factory = kwargs.get("client_factory")
        if factory is None or factory is copilot_adapter.real_client:
            LIVE_ATTEMPTS.append((request.node.nodeid, threading.current_thread().name))
            pytest.fail("a Signal test built the live Copilot adapter without a fake client")
        built(self, *args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(copilot_adapter.CopilotAdapter, "__init__", guarded)
        yield
    attempts, LIVE_ATTEMPTS[:] = list(LIVE_ATTEMPTS), []
    if attempts:
        threads = ", ".join(sorted({name for _, name in attempts}))
        pytest.fail(
            f"the live Copilot adapter was built without a fake client {len(attempts)} time(s),"
            f" on thread(s) {threads}"
        )


@pytest.fixture(autouse=True, scope="module")
def release_snapshot_deals(request: pytest.FixtureRequest) -> Iterator[None]:
    """The answer key's shared run is a synthetic new issue.
    Its expected values cover the whole page.
    The product shows new-issue fields only with the release decision on.
    """
    if request.node.path.name not in {
        "test_credit_snapshot_payload.py",
        "test_credit_snapshot_fidelity.py",
    }:
        yield
        return
    from deploy_workflow import analysis_projection

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", True)
        yield


def _guarded_test(request: pytest.FixtureRequest) -> bool:
    path = Path(str(request.node.path))
    return path.name.startswith("test_signal") or imports_guarded(path)


def _asks_no_server(real_lookup: Any, host: Any) -> bool:
    """Whether looking `host` up is answered on this machine: an address written in numbers
    ("10.1.2.3", "0x0", "::ffff:0.0.0.0") is read without a name server, and a name the system
    cannot even encode (a label over 63 characters) is refused before any query is sent."""
    if not isinstance(host, str):
        return False
    try:
        real_lookup(host, None, flags=socket.AI_NUMERICHOST)
    except UnicodeError:
        return True
    except (OSError, ValueError):
        return False
    return True


@pytest.fixture(autouse=True)
def release_store_counter_fds(request: pytest.FixtureRequest) -> Any:
    """The market store keeps one read-only descriptor per store file for the life of the process
    (`market._counter_fd`), so a test process that opens many stores would run out of descriptors.
    After a test that used `tmp_path`, close the descriptors under it. Only safe because every
    store connection of such a test is closed by then."""
    # asked for before the yield, so `tmp_path` is torn down after this fixture, not before
    root = request.getfixturevalue("tmp_path") if "tmp_path" in request.fixturenames else None
    yield
    market = sys.modules.get("react_frontend.market")
    if market is not None and root is not None:
        market._release_counter_fds(root)


@pytest.fixture(autouse=True)
def no_real_network(request: pytest.FixtureRequest) -> Any:
    if not _guarded_test(request):
        yield
        return
    from deploy_workflow.research import webfetch
    from deploy_workflow.signal import fetch

    NETWORK_ATTEMPTS.clear()
    real_lookup, real_connect = socket.getaddrinfo, socket.socket.connect

    def attempt(what: str) -> None:
        NETWORK_ATTEMPTS.append((request.node.nodeid, threading.current_thread().name, what))
        pytest.fail(f"a Signal test reached the network: {what}")

    def lookup(host: Any, *args: Any, **kwargs: Any) -> Any:
        numeric_only = (
            int(kwargs.get("flags", args[3] if len(args) > 3 else 0)) & socket.AI_NUMERICHOST
        )
        if host not in _LOOPBACK and not numeric_only and not _asks_no_server(real_lookup, host):
            attempt(f"a lookup of {host!r}")
        return real_lookup(host, *args, **kwargs)

    def connect(self: socket.socket, address: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(address, tuple) and address[0] not in _LOOPBACK:
            attempt(f"a connection to {address[0]!r}")
        return real_connect(self, address, *args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(fetch, "_resolve", lambda host: attempt(f"fetch's lookup of {host!r}"))
        patch.setattr(
            webfetch.PinnedHTTPSConnection,
            "connect",
            lambda self: attempt(f"fetch's pinned connection to {self.host!r}"),
        )
        patch.setattr(socket, "getaddrinfo", lookup)
        patch.setattr(socket.socket, "connect", connect)
        yield
    attempts, NETWORK_ATTEMPTS[:] = list(NETWORK_ATTEMPTS), []
    if attempts:
        pytest.fail(f"a Signal test reached the network {len(attempts)} time(s): {attempts[:3]}")


# The autouse fixtures take only ``request`` and patch through their own ``MonkeyPatch`` context: a
# test's own ``monkeypatch`` then keeps its place in that test's fixture order, so whatever it
# patches (a failing ``shutil.rmtree``, say) is undone before that test's other fixtures clean up.


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Keep the tests whose node id's crc32 modulo PYTEST_SHARD_TOTAL is PYTEST_SHARD_INDEX.

    Runs last, after -m and --deselect, so shards split only the tests that would run. Selection by
    crc32 of the node id makes the shards a partition whatever order each runner collects in. The
    two variables are popped, so only this session is sharded: a test that launches its own pytest
    (the signal-adapter probes) does not inherit them and run its single test deselected.
    """
    total = int(os.environ.pop("PYTEST_SHARD_TOTAL", "1"))
    index_text = os.environ.pop("PYTEST_SHARD_INDEX", None)
    if total <= 1:
        return
    if index_text is None:
        raise pytest.UsageError("PYTEST_SHARD_TOTAL is set without PYTEST_SHARD_INDEX")
    index = int(index_text)
    if not 0 <= index < total:
        raise pytest.UsageError(f"PYTEST_SHARD_INDEX={index} outside 0..{total - 1}")
    keep = [t for t in items if zlib.crc32(t.nodeid.encode()) % total == index]
    kept = {t.nodeid for t in keep}
    config.hook.pytest_deselected(items=[t for t in items if t.nodeid not in kept])
    items[:] = keep
