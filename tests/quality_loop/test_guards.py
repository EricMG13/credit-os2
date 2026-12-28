"""The network guards of ``tests/conftest.py`` hold under ``tests/quality_loop/``.

This module imports the harness and not the Signal package, so it also proves that importing the
harness is enough for the guards to apply. Each test provokes a guard on purpose and then empties
its record, which would otherwise fail the test at teardown.
"""

import json
import socket
from http.client import RemoteDisconnected
from pathlib import Path

import pytest
from harness import live_harness
from signal_guard import NETWORK_ATTEMPTS, imports_guarded


def require_guard() -> None:
    """Fail before a test below reaches for the network if the guard is not in place."""
    assert socket.getaddrinfo.__qualname__.startswith("no_real_network.")
    assert socket.socket.connect.__qualname__.startswith("no_real_network.")


def provoked() -> list[str]:
    seen = [what for _, _, what in NETWORK_ATTEMPTS]
    NETWORK_ATTEMPTS.clear()
    return seen


def test_importing_the_harness_marks_a_module_for_the_guards(tmp_path: Path) -> None:
    assert imports_guarded(Path(__file__))
    other = tmp_path / "other.py"
    other.write_text("import json\n", encoding="utf-8")
    assert not imports_guarded(other)


def test_a_lookup_and_a_connection_off_loopback_fail_inside_the_harness(web: Path) -> None:
    with live_harness(web=web):
        require_guard()
        with pytest.raises(pytest.fail.Exception, match="a lookup of 'example.invalid'"):
            socket.getaddrinfo("example.invalid", 443)
        with socket.socket() as sock:
            sock.settimeout(1)  # were the guard gone, the test would not hang
            # 192.0.2.0/24 is reserved for documentation (RFC 5737): no host answers there.
            with pytest.raises(pytest.fail.Exception, match="a connection to '192.0.2.1'"):
                sock.connect(("192.0.2.1", 443))
        assert provoked() == ["a lookup of 'example.invalid'", "a connection to '192.0.2.1'"]


# The guard fails the test on the handler's thread, so that thread ends with the failure: expected.
@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_a_fetch_the_server_itself_starts_is_stopped_on_its_thread(web: Path) -> None:
    """A standing portfolio's fetch is a route of the hosted application that leaves the machine."""
    with live_harness(web=web) as app:
        require_guard()
        cookie = app.sign_in(app.account("Ana", "Lyst", "analyst"))
        with pytest.raises(RemoteDisconnected):  # the guard ends the handler's thread: no reply
            app.call("POST", "/api/reference-portfolios/ensure", cookie=cookie)
        threads = {thread for _, thread, _ in NETWORK_ATTEMPTS}
        seen = provoked()
        assert seen == ["a lookup of 'www.ssga.com'"]  # the first publisher it would ask
        assert "MainThread" not in threads
        status, _, body = app.call("GET", "/auth/me", cookie=cookie)  # the server still answers
        assert status == 200 and json.loads(body)["account"]["profile_type"] == "analyst"
