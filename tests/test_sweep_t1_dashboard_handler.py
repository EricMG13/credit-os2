"""Serve the real dashboard handler: Host guard, path prefix and security headers.

Oracle: spec "Running the coordinator locally" (private loopback URL with an unguessable
path) names only that a wrong Host or path is refused; the 404 status and the exact header
values are code-only (no spec or ruling names them).
"""

import http.client
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from tools.dev_dashboard import DashboardServer

HEADERS = {
    "content-security-policy": (
        "default-src 'none'; style-src 'self'; script-src 'self'; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'; connect-src 'self'"
    ),
    "x-content-type-options": "nosniff",
    "cache-control": "no-store",
    "referrer-policy": "no-referrer",
}


@pytest.fixture
def server(tmp_path: Path) -> Iterator[DashboardServer]:
    srv = DashboardServer(tmp_path / "x.sqlite", 0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        yield srv
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=10)


def get(srv: DashboardServer, path: str, host: str) -> http.client.HTTPResponse:
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=10)
    conn.putrequest("GET", path, skip_host=True)
    conn.putheader("Host", host)
    conn.endheaders()
    response = conn.getresponse()
    response.read()
    conn.close()
    return response


@pytest.mark.parametrize("host", ["evil.example", "localhost"])
def test_wrong_host_is_refused(server: DashboardServer, host: str) -> None:
    assert get(server, server.path, host).status == 404


@pytest.mark.parametrize("target", ["/other/", "?run=x", "dashboard.css"])
def test_wrong_path_prefix_is_refused(server: DashboardServer, target: str) -> None:
    assert get(server, target, server.host).status == 404


@pytest.mark.parametrize("name", sorted(HEADERS))
@pytest.mark.parametrize("which", ["page", "refused"])
def test_security_header_value(server: DashboardServer, name: str, which: str) -> None:
    path = server.path if which == "page" else "/other/"
    assert get(server, path, server.host).getheader(name) == HEADERS[name]
