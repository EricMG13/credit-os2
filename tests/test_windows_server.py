"""Exercise Windows startup's server handoff with real sockets and folders."""

import socket
import threading
from contextlib import contextmanager
from http.client import HTTPResponse
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from unittest.mock import Mock

import pytest
from web_serving import short_root, write_web_folder

from deploy_workflow.accounts import store as account_store
from react_frontend import Server, _check_accounts_folder, make_server, serve, service


def test_server_adopts_listener(tmp_path: Path) -> None:
    web = write_web_folder(tmp_path / "web")
    with contextmanager(short_root)() as root, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        address = listener.getsockname()
        with pytest.raises(ValueError, match="needs the account store"):
            serve(root, sign_in=True, environ={}, listener=listener)
        with make_server(root, web=web, read_only=True, environ={}, listener=listener) as server:
            assert server.socket is listener
            assert server.server_address == address
            server.timeout = 5
            with socket.create_connection(address, timeout=5) as client:
                client.sendall(
                    f"GET / HTTP/1.0\r\nHost: 127.0.0.1:{address[1]}\r\n\r\n".encode("ascii")
                )
                # Close the client's write side first so the server port avoids TIME_WAIT.
                client.shutdown(socket.SHUT_WR)
                server.handle_request()
                with HTTPResponse(client) as response:
                    response.begin()
                    assert response.status == 200
                    assert b'credit-os-mode" content="preview"' in response.read()
                assert client.recv(1) == b""
        assert listener.fileno() == -1
        with socket.socket() as rebound:
            rebound.bind(address)


@pytest.mark.parametrize(("host", "port"), [("0.0.0.0", 0), ("127.0.0.1", 1)])
def test_server_refuses_mismatched_listener(host: str, port: int) -> None:
    with socket.socket() as listener:
        listener.bind((host, 0))
        with pytest.raises(ValueError, match=r"^listener does not match the requested bind$"):
            Server(("127.0.0.1", port), BaseHTTPRequestHandler, listener)
        assert listener.fileno() == -1


@pytest.mark.parametrize("blocked", [False, True])
def test_offline_start_recovers_signal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, blocked: bool
) -> None:
    start = threading.Thread.start

    def start_non_signal_thread(thread: threading.Thread) -> None:
        assert thread.name != "signal-loop"
        start(thread)

    monkeypatch.setattr(threading.Thread, "start", start_non_signal_thread)
    monkeypatch.setattr(service, "time", Mock(sleep=Mock(side_effect=KeyboardInterrupt)))
    with contextmanager(short_root)() as root:
        if blocked:
            (root / "signal").touch()
        match = "cannot open the store under" if blocked else None
        with pytest.raises(OSError if blocked else KeyboardInterrupt, match=match):
            serve(root, web=write_web_folder(tmp_path / "web"), environ={}, offline_start=True)
        assert (root / "signal/signal.db").is_file() == (not blocked)


def test_folder_check_opens_no_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, outside = tmp_path / "shared", tmp_path / "private"
    root.mkdir()
    opener = Mock(wraps=account_store.open_db)
    monkeypatch.setattr(account_store, "open_db", opener)

    assert _check_accounts_folder(root, outside) == outside.resolve()
    with pytest.raises(ValueError, match="must not be inside the shared folder"):
        _check_accounts_folder(root, root / "accounts")

    opener.assert_not_called()
    assert not outside.exists()
    assert not list(root.iterdir())
