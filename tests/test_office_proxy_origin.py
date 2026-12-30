"""Office sign-in uses a fixed HTTPS origin and a loopback backend."""

from __future__ import annotations

import json
import re
import shutil
import socket
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from pathlib import Path

import pytest
import test_auth_startup as startup
from account_fixtures import PASSCODE, make_account

from deploy_workflow import http_base
from deploy_workflow.accounts import store
from deploy_workflow.accounts.office import (
    ACCOUNTS_DIR_ENV,
    PUBLIC_ORIGIN_ENV,
    configured_https_origin,
)
from deploy_workflow.inbox.scheduler import Scheduler, Settings
from deploy_workflow.run_start import service
from react_frontend import Server, make_server, serve

OFFICE = "credit-os.example.org"
OFFICE_IP = "10.20.30.40"
root = startup.root
web = startup.web
EMAIL = "reader@example.org"


@pytest.fixture
def proxy_web(tmp_path: Path) -> Path:
    folder = tmp_path / "proxy-web"
    folder.mkdir()
    (folder / "index.html").write_text(
        '<!doctype html><html><head><meta http-equiv="Content-Security-Policy" '
        "content=\"connect-src 'none'\"></head><body>fixture</body></html>",
        encoding="utf-8",
    )
    public = Path(__file__).resolve().parents[1] / "web" / "public"
    (folder / "front.html").write_text("<html>Sign in</html>", encoding="utf-8")
    shutil.copyfile(public / "symbol.svg", folder / "symbol.svg")
    (folder / "fonts").mkdir()
    for name in ("Geist-Regular.woff2", "Geist-SemiBold.woff2"):
        shutil.copyfile(public / "fonts" / name, folder / "fonts" / name)
    (folder / "fonts" / "Other.woff2").write_bytes(b"font-other")
    (folder / "connected-assets").mkdir()
    (folder / "connected-assets" / "app-12345678.js").write_bytes(b"console.log('app');\n")
    (folder / "connected-assets" / "plain.js").write_bytes(b"console.log('plain');\n")
    (folder / "data.js").write_bytes(b"window.DATA = {};\n")
    return folder


@contextmanager
def _office_app(
    root_dir: Path, web_dir: Path, tmp_path: Path, *, address: str = OFFICE, profile: str = "reader"
) -> Iterator[tuple[Server, Path]]:
    accounts = tmp_path / "accounts"
    with closing(store.open_db(accounts)) as db:
        now = datetime.now(UTC)
        make_account(db, "A. Kovac", EMAIL, profile, now=now, given_name="Ana", family_name="Kovac")
    env = {ACCOUNTS_DIR_ENV: str(accounts), PUBLIC_ORIGIN_ENV: f"https://{address}"}
    with startup.serving(root_dir, web_dir, environ=env) as server:
        yield server, accounts


def _request(
    server: Server,
    method: str,
    path: str,
    *,
    headers: list[tuple[str, str]] | None = None,
    body: bytes = b"",
) -> tuple[int, dict[str, str], bytes]:
    items = list(headers or [])
    has_host = any(name.lower() == "host" for name, _ in items)
    connection = HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
    try:
        connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        if not has_host:
            connection.putheader("Host", OFFICE)
        for name, value in items:
            connection.putheader(name, value)
        if method != "GET":
            connection.putheader("Content-Length", str(len(body)))
        connection.endheaders(body)
        reply = connection.getresponse()
        response_headers = dict(reply.getheaders())
        for cookie in reply.headers.get_all("Set-Cookie", []):
            name = cookie.partition("=")[0]
            response_headers[name] = cookie
        return reply.status, response_headers, reply.read()
    finally:
        connection.close()


def _request_status(
    server: Server, method: str, path: str, host: str, origin: str | None = None
) -> int:
    headers = [("Host", host)]
    if origin is not None:
        headers.append(("Origin", origin))
    status, _, _ = _request(server, method, path, headers=headers)
    return status


def _sign_in(
    server: Server, *, email: str = EMAIL, old_session: str | None = None, address: str = OFFICE
) -> tuple[str, dict[str, str], dict[str, object]]:
    headers = [("Host", address), ("Origin", f"https://{address}")]
    if old_session is not None:
        headers.append(("Cookie", f"__Host-credit_os_session={old_session}"))
    status, response, body = _request(
        server,
        "POST",
        "/auth/sign-in",
        headers=headers,
        body=json.dumps({"email": email, "passcode": PASSCODE}).encode(),
    )
    assert status == 200
    token = SimpleCookie(response["__Host-credit_os_session"])["__Host-credit_os_session"]
    return token.value, response, json.loads(body)["account"]


@pytest.mark.parametrize("origin", ["http://office.example.org", "https://office.example.org/app"])
def test_wrong_origin_configuration_is_refused(origin: str) -> None:
    with pytest.raises(ValueError, match="dedicated HTTPS hostname"):
        configured_https_origin({PUBLIC_ORIGIN_ENV: origin})


def test_configured_office_backend_applies_role_gate(root: Path, web: Path, tmp_path: Path) -> None:
    env = {
        ACCOUNTS_DIR_ENV: str(tmp_path / "accounts"),
        PUBLIC_ORIGIN_ENV: f"https://{OFFICE}",
    }
    with startup.serving(root, web, environ=env) as server:
        assert server.server_address[0] == "127.0.0.1"
        assert server.origin_scheme == "https"
        assert server.allowed_hosts == frozenset((OFFICE, f"{OFFICE}:443"))
        assert _request_status(server, "GET", "/", OFFICE) == 303
        assert _request_status(server, "GET", "/", "localhost") == 403
        assert _request_status(server, "POST", "/auth/sign-in", OFFICE, f"http://{OFFICE}") == 403
        assert _request_status(server, "POST", "/auth/sign-in", OFFICE, f"https://{OFFICE}") == 400


def test_standalone_run_start_refuses_an_office_address() -> None:
    assert service.main(["--root", ".", "--host", "192.0.2.56"]) == 2


def test_bloomberg_status_requires_office_session(
    root: Path, proxy_web: Path, tmp_path: Path
) -> None:
    path = "/connected/sector-rv/status"
    with _office_app(root, proxy_web, tmp_path) as (server, _):
        assert _request_status(server, "GET", path, OFFICE) == 401
        token, _, _ = _sign_in(server)
        status, _, body = _request(
            server, "GET", path, headers=[("Cookie", f"__Host-credit_os_session={token}")]
        )
        assert (status, json.loads(body)) == (200, {"configured": False})


def test_https_proxy_sign_in_uses_host_cookies_and_ignores_plain_cookie(
    root: Path, proxy_web: Path, tmp_path: Path
) -> None:
    with _office_app(root, proxy_web, tmp_path) as (server, _):
        sign_in_status, sign_in_headers, _ = _request(server, "GET", "/sign-in")
        assert sign_in_status == 200
        assert sign_in_headers["X-Frame-Options"] == "DENY"
        assert sign_in_headers["Content-Security-Policy"].endswith("; frame-ancestors 'none'")

        token, login_headers, _ = _sign_in(server)
        for name, max_age in (
            ("__Host-credit_os_session", "2592000"),
            ("__Host-credit_os_device", "34560000"),
        ):
            morsel = SimpleCookie(login_headers[name])[name]
            assert not morsel["domain"]
            assert morsel["path"] == "/"
            assert morsel["max-age"] == max_age
            assert morsel["httponly"]
            assert morsel["samesite"] == "Lax"
            assert morsel["secure"]

        # Sibling-subdomain plain credit_os_session cookie does not disrupt or forge session.
        status, _, body = _request(
            server,
            "GET",
            "/auth/me",
            headers=[("Cookie", f"credit_os_session=stale; __Host-credit_os_session={token}")],
        )
        assert status == 200
        assert json.loads(body) == {
            "account": {"id": 1, "display_name": "A. Kovac", "profile_type": "reader"}
        }
        status, _, body = _request(
            server,
            "GET",
            "/auth/me",
            headers=[
                ("Cookie", "credit_os_session=forged"),
                ("Cookie", f"__Host-credit_os_session={token}"),
            ],
        )
        assert status == 200
        assert json.loads(body)["account"]["id"] == 1

        # Plain cookie alone is not accepted in HTTPS proxy mode.
        status, _, body = _request(
            server, "GET", "/auth/me", headers=[("Cookie", f"credit_os_session={token}")]
        )
        assert (status, json.loads(body)) == (200, {"account": None})

        # /workspace is served when signed in.
        workspace_status, _, _ = _request(
            server,
            "GET",
            "/workspace",
            headers=[("Cookie", f"__Host-credit_os_session={token}")],
        )
        assert workspace_status == 200

        # Sign-out clears __Host-credit_os_session with Secure and returns 204 without length.
        out_status, out_headers, out_body = _request(
            server,
            "POST",
            "/auth/sign-out",
            headers=[
                ("Origin", f"https://{OFFICE}"),
                ("Cookie", f"__Host-credit_os_session={token}"),
            ],
        )
        assert out_status == 204
        assert out_body == b""
        assert "Content-Length" not in out_headers
        raw_out = out_headers["Set-Cookie"]
        assert "Domain" not in raw_out
        cleared = SimpleCookie(raw_out)["__Host-credit_os_session"]
        assert cleared.value == ""
        assert cleared["max-age"] == "0"
        assert cleared["path"] == "/"
        assert cleared["secure"]
        assert cleared["httponly"]
        assert cleared["samesite"] == "Lax"

        status, _, body = _request(
            server,
            "GET",
            "/auth/me",
            headers=[("Cookie", f"__Host-credit_os_session={token}")],
        )
        assert (status, json.loads(body)) == (200, {"account": None})


def test_https_proxy_accepts_port_443_and_case_insensitive_host(
    root: Path, proxy_web: Path, tmp_path: Path
) -> None:
    with _office_app(root, proxy_web, tmp_path) as (server, _):
        for host in (
            f"{OFFICE}:443",
            OFFICE.upper(),
            f"{OFFICE.upper()}:443",
        ):
            assert (
                _request_status(server, "POST", "/auth/sign-in", host, f"https://{OFFICE}") == 400
            ), host
            assert (
                _request_status(server, "POST", "/auth/sign-in", host, f"http://{OFFICE}") == 403
            ), host
        assert (
            _request_status(
                server, "POST", "/auth/sign-in", f"{OFFICE}:443", f"https://{OFFICE}:443"
            )
            == 400
        )
        assert _request_status(server, "GET", "/", f"{OFFICE}:8443") == 403


@pytest.mark.parametrize(
    "bad_origin",
    [
        "https://bad-.example.org",
        "https://app.localhost",
        "https://localhost",
        f"https://{'a.' * 126}org",
        "https://[::1",
        "https://[bad",
    ],
)
def test_invalid_dns_hostnames_and_malformed_origins_refused(bad_origin: str) -> None:
    with pytest.raises(ValueError, match="dedicated HTTPS hostname"):
        configured_https_origin({PUBLIC_ORIGIN_ENV: bad_origin})


def test_run_start_make_server_refuses_non_loopback_and_wildcard(root: Path) -> None:
    scheduler = Scheduler(Settings(root))
    try:
        with pytest.raises(
            ValueError,
            match="Use the authenticated application for office access. Run Start is local only.",
        ):
            service.make_server(scheduler, "192.0.2.56", 0)
        for wildcard_host in ("0.0.0.0", ""):
            with pytest.raises(ValueError, match=re.escape(http_base.WILDCARD_MESSAGE)):
                service.make_server(scheduler, wildcard_host, 0)
    finally:
        scheduler.close()


def test_https_proxy_cache_control_and_workspace_gate(
    root: Path, proxy_web: Path, tmp_path: Path
) -> None:
    with _office_app(root, proxy_web, tmp_path) as (server, _):
        downloads = server.scheduler.layout.engine / "library" / "downloads"
        downloads.mkdir(parents=True, exist_ok=True)
        (downloads / "report.pdf").write_bytes(b"%PDF-1.4\n")
        (server.scheduler.layout.engine / "activity.js").write_bytes(b"window.ACTIVITY = {};\n")

        assert _request(server, "GET", "/library/downloads/report.pdf")[0] == 401
        sym_status, sym_headers, _ = _request(server, "GET", "/symbol.svg")
        assert sym_status == 200
        assert sym_headers["Cache-Control"] == "public, max-age=86400"
        font_status, font_headers, _ = _request(server, "GET", "/fonts/Geist-Regular.woff2")
        assert font_status == 200
        assert font_headers["Cache-Control"] == "public, max-age=86400"

        token, _, _ = _sign_in(server)
        auth_headers = [("Cookie", f"__Host-credit_os_session={token}")]

        dl_status, dl_headers, _ = _request(
            server, "GET", "/library/downloads/report.pdf", headers=auth_headers
        )
        assert dl_status == 200
        assert dl_headers["Cache-Control"] == "no-store"

        act_status, act_headers, _ = _request(server, "GET", "/activity.js", headers=auth_headers)
        assert act_status == 200
        assert act_headers["Cache-Control"] == "no-store"

        hashed_status, hashed_headers, _ = _request(
            server, "GET", "/connected-assets/app-12345678.js", headers=auth_headers
        )
        assert hashed_status == 200
        assert hashed_headers["Cache-Control"] == "private, max-age=31536000, immutable"

        plain_status, plain_headers, _ = _request(
            server, "GET", "/connected-assets/plain.js", headers=auth_headers
        )
        assert plain_status == 200
        assert plain_headers["Cache-Control"] == "no-store"

        data_status, data_headers, _ = _request(server, "GET", "/data.js", headers=auth_headers)
        assert data_status == 200
        assert data_headers["Cache-Control"] == "no-store"

        other_font_status, other_font_headers, _ = _request(
            server, "GET", "/fonts/Other.woff2", headers=auth_headers
        )
        assert other_font_status == 200
        assert other_font_headers["Cache-Control"] == "private, max-age=86400"

    # When sign-in is off, /workspace and /workspace/ return 404.
    with startup.serving(root, proxy_web, environ={}) as open_server:
        own = f"127.0.0.1:{open_server.server_address[1]}"
        assert _request(open_server, "GET", "/workspace", headers=[("Host", own)])[0] == 404
        assert _request(open_server, "GET", "/workspace/", headers=[("Host", own)])[0] == 404


def test_https_proxy_role_gate_on_submissions(root: Path, proxy_web: Path, tmp_path: Path) -> None:
    origin = ("Origin", f"https://{OFFICE}")
    with _office_app(root, proxy_web, tmp_path) as (server, accounts):
        with closing(store.open_db(accounts)) as db:
            admin = make_account(
                db, "Support Admin", "admin@example.org", "admin", now=datetime.now(UTC)
            )
        admin_token, _, _ = _sign_in(server, email=admin.email)
        token, _, reader = _sign_in(server)
        headers = [origin, ("Cookie", f"__Host-credit_os_session={token}")]
        status, _, body = _request(server, "POST", "/api/submissions", headers=headers)
        assert status == 403
        assert json.loads(body) == {"error": "only an Analyst or Admin can prepare or submit a run"}

        for profile in ("analyst", "admin"):
            mutation, _, _ = _request(
                server,
                "POST",
                f"/auth/accounts/{reader['id']}/profile-type",
                headers=[origin, ("Cookie", f"__Host-credit_os_session={admin_token}")],
                body=json.dumps({"profile_type": profile}).encode(),
            )
            assert mutation == 200
            fresh, response, person = _sign_in(server, old_session=token)
            assert person["profile_type"] == profile
            assert fresh != token
            assert SimpleCookie(response["__Host-credit_os_session"])["__Host-credit_os_session"][
                "secure"
            ]
            assert _request(server, "POST", "/api/submissions", headers=headers)[0] == 401
            headers = [origin, ("Cookie", f"__Host-credit_os_session={fresh}")]
            status, _, body = _request(server, "POST", "/api/submissions", headers=headers)
            assert status == 200
            assert json.loads(body)["id"]
            token = fresh


@pytest.mark.parametrize(("address", "port"), [(OFFICE_IP, 443), (f"{OFFICE_IP}:8443", 8443)])
def test_ipv4_office_checks_host_and_origin(
    root: Path, web: Path, tmp_path: Path, address: str, port: int
) -> None:
    origin = f"https://{address}"
    env = {ACCOUNTS_DIR_ENV: str(tmp_path / "accounts"), PUBLIC_ORIGIN_ENV: origin}
    assert configured_https_origin(env) == origin
    with startup.serving(root, web, environ=env) as server:
        assert server.server_address[0] == "127.0.0.1"
        assert server.advertised_port == port
        login = "/auth/sign-in"
        assert _request_status(server, "GET", "/", address) == 303
        assert _request_status(server, "POST", login, address, origin) == 400
        wrong_origins = [f"http://{address}", f"https://{OFFICE_IP}:443"]
        if port == 443:
            host = f"{address}:443"
            assert _request_status(server, "GET", "/", host) == 303
            for own_origin in (origin, f"https://{host}"):
                assert _request_status(server, "POST", login, host, own_origin) == 400
            wrong_hosts = ("10.20.30.41",)
        else:
            wrong_hosts = (OFFICE_IP, f"{OFFICE_IP}:443", f"{address}:443", f"{OFFICE_IP}:8444")
            wrong_origins.append(f"https://{OFFICE_IP}")
        for host in wrong_hosts:
            assert _request_status(server, "GET", "/", host) == 403, host
        backend_port = server.server_address[1]
        with closing(HTTPConnection("127.0.0.1", backend_port, timeout=5)) as connection:
            connection.putrequest("GET", "/", skip_host=True)
            connection.endheaders()
            with connection.getresponse() as reply:
                assert reply.status == 403
        hosts, origins = [("Host", address)], [("Origin", origin)]
        assert _request(server, "GET", "/", headers=hosts * 2)[0] == 403
        assert _request(server, "POST", login, headers=hosts + origins * 2)[0] == 403
        assert _request_status(server, "POST", login, address) == 403
        for wrong_origin in wrong_origins:
            assert _request_status(server, "GET", "/", address, wrong_origin) == 403
            assert _request_status(server, "POST", login, address, wrong_origin) == 403


@pytest.mark.parametrize(
    "origin",
    [
        f"http://{OFFICE_IP}",
        "https://127.0.0.2",
        "https://0.0.0.0",
        "https://224.0.0.1",
        "https://169.254.1.2",
        "https://240.0.0.1",
        "https://255.255.255.255",
        "https://[fd00::1]",
        "https://010.20.30.40",
        "https://10.20.40",
        "https://0x0a141e28",
        "https://169090600",
        f"https://{OFFICE_IP}.",
        f" https://{OFFICE_IP}",
        f"https://{OFFICE_IP} ",
        f"https://{OFFICE_IP}:0",
        f"https://{OFFICE_IP}:65536",
        f"https://{OFFICE_IP}:443",
        f"https://{OFFICE_IP}:08443",
        f"https://{OFFICE_IP}:",
        f"https://someone@{OFFICE_IP}",
        f"https://{OFFICE_IP}/",
        f"https://{OFFICE_IP}?q=example",
        f"https://{OFFICE_IP}#example",
        f"https://{OFFICE}:443",
        f"https://{OFFICE}:8443",
    ],
)
def test_office_origin_refusals_name_the_setting_without_its_value(origin: str) -> None:
    with pytest.raises(ValueError, match="dedicated HTTPS hostname") as caught:
        configured_https_origin({PUBLIC_ORIGIN_ENV: origin})
    message = str(caught.value)
    assert origin.strip() not in message
    assert PUBLIC_ORIGIN_ENV in message and "IPv4 address" in message


@pytest.mark.parametrize("address", [OFFICE_IP, f"{OFFICE_IP}:8443"])
def test_ipv4_office_sign_in_gates_signal_and_runtime_diagnostics(
    root: Path, proxy_web: Path, tmp_path: Path, address: str
) -> None:
    app = _office_app(root, proxy_web, tmp_path, address=address, profile="admin")
    with app as (server, accounts):
        headers = [("Host", address)]
        paths = ("/signal/api/me", "/connected/admin/runtime-diagnostics")
        token, cookies, _ = _sign_in(server, address=address)
        for name in ("__Host-credit_os_session", "__Host-credit_os_device"):
            morsel = SimpleCookie(cookies[name])[name]
            assert morsel["secure"] and morsel["path"] == "/" and not morsel["domain"]
        headers.append(("Cookie", f"__Host-credit_os_session={token}"))
        for path in paths:
            assert _request(server, "GET", path, headers=headers)[0] == 200, path
        sign_out_headers = [*headers, ("Origin", f"https://{address}")]
        assert _request(server, "POST", "/auth/sign-out", headers=sign_out_headers)[0] == 204
        for path in paths:
            assert _request(server, "GET", path, headers=headers)[0] == 401, path
    env = {ACCOUNTS_DIR_ENV: str(accounts), PUBLIC_ORIGIN_ENV: f"https://{address}"}
    with (
        pytest.raises(ValueError, match="local-user mode.*HTTPS origin") as caught,
        make_server(root, web=proxy_web, local_user="Local Admin", environ=env),
    ):
        pass
    assert address not in str(caught.value)


@pytest.mark.parametrize("address", [None, OFFICE, OFFICE_IP, f"{OFFICE_IP}:8443"])
def test_office_start_line_uses_the_address_people_open(
    root: Path,
    proxy_web: Path,
    address: str | None,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def stop_after_start(_scheduler: Scheduler) -> None:
        raise KeyboardInterrupt

    assets = proxy_web / "front-assets"
    assets.mkdir()
    shutil.copyfile(proxy_web / "symbol.svg", assets / "symbol.svg")
    env = {ACCOUNTS_DIR_ENV: str(proxy_web.parent / "accounts")}
    if address is not None:
        env[PUBLIC_ORIGIN_ENV] = f"https://{address}"
    monkeypatch.setattr(service, "_loop", stop_after_start)
    with socket.socket() as listener, pytest.raises(KeyboardInterrupt):
        listener.bind(("127.0.0.1", 0))
        backend_port = listener.getsockname()[1]
        serve(root, web=proxy_web, environ=env, offline_start=True, listener=listener)
    (line,) = capsys.readouterr().out.splitlines()
    if address is None:
        assert line == f"http://127.0.0.1:{backend_port}/"
    else:
        assert line.removesuffix("/") == f"https://{address}"
