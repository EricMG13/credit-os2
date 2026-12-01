"""Office sign-in uses a fixed HTTPS origin and a loopback backend."""

from __future__ import annotations

import json
import re
import shutil
import socket
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
import test_auth_startup as startup
from auth_provider import (
    CLIENT_ID,
    TENANT_ID,
    LoopbackHttpClient,
    LoopbackIdentityProvider,
)

from deploy_workflow import http_base
from deploy_workflow.accounts import passcodes, store
from deploy_workflow.accounts.entra import (
    ACCOUNTS_DIR_ENV,
    CLIENT_ENV,
    PUBLIC_ORIGIN_ENV,
    TENANT_ENV,
    EntraIds,
    EntraProvider,
    configured_https_origin,
    public_client,
)
from deploy_workflow.inbox.scheduler import Scheduler, Settings
from deploy_workflow.run_start import service
from react_frontend import Server

OFFICE = "credit-os.example.org"
ANALYST_PASSCODE = "office-analyst-passcode-12"
ADMIN_PASSCODE = "office-admin-passcode-12"
SCOPES = ("offline_access", "openid", "profile")
root = startup.root
web = startup.web


class _OfficeIdentityProvider(LoopbackIdentityProvider):
    """Loopback identity provider whose declared redirect URI may use the office HTTPS origin."""

    def expect_office_flow(
        self,
        *,
        state: str,
        redirect_uri: str,
        include_session_state: bool = False,
        name_parts: tuple[str | None, str | None] = (None, None),
    ) -> None:
        parsed = urlsplit(redirect_uri)
        if (
            not state
            or not state.isascii()
            or parsed.scheme != "https"
            or parsed.netloc != OFFICE
            or parsed.path != self._redirect_uri_path
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("declare an HTTPS office callback URI and nonempty ASCII state")
        self._expected_state = state
        self._expected_redirect_uri = redirect_uri
        self._next_identity_mode = "valid"
        self._include_session_state = include_session_state
        self._next_identity_names = name_parts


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
    shutil.copyfile(public / "sign-in.html", folder / "sign-in.html")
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
    root_dir: Path,
    web_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    ids: tuple[str, str] = (TENANT_ID, CLIENT_ID),
) -> Iterator[tuple[Server, _OfficeIdentityProvider, Path]]:
    accounts_dir = tmp_path / "accounts"
    db = store.open_db(accounts_dir)
    try:
        passcodes.set_passcode(db, "analyst", passcode=ANALYST_PASSCODE, now=datetime.now(UTC))
        passcodes.set_passcode(db, "admin", passcode=ADMIN_PASSCODE, now=datetime.now(UTC))
    finally:
        db.close()

    with _OfficeIdentityProvider(
        signature_modes=["valid", "valid"],
        redirect_uri_path="/auth/callback",
        expected_scopes=SCOPES,
        expected_state=None,
    ) as provider:
        original_getaddrinfo = socket.getaddrinfo
        original_connect = socket.socket.connect
        permitted = {"127.0.0.1", "::1", "localhost"}

        def guarded_getaddrinfo(host: str | None, *args: Any, **kwargs: Any) -> Any:
            if host not in permitted:
                raise AssertionError(f"DNS {host!r}")
            return original_getaddrinfo(host, *args, **kwargs)

        def guarded_connect(
            connection: socket.socket, address: Any, *args: Any, **kwargs: Any
        ) -> Any:
            if isinstance(address, tuple) and address and address[0] not in permitted:
                raise AssertionError(f"connect {address[0]!r}")
            return original_connect(connection, address, *args, **kwargs)

        monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)
        monkeypatch.setattr(socket.socket, "connect", guarded_connect)

        transport = LoopbackHttpClient(provider.base_url)

        def provider_factory(client: str, authority: str) -> EntraProvider:
            assert authority == f"https://login.microsoftonline.com/{TENANT_ID}"
            assert client == CLIENT_ID
            application = public_client(
                client,
                f"{provider.authority_url}/{TENANT_ID}",
                instance_discovery=False,
                http_client=transport,
            )
            return EntraProvider(application, f"{provider.authority_url}/{TENANT_ID}/v2.0")

        tenant_id, client_id = ids
        env = {
            TENANT_ENV: tenant_id,
            CLIENT_ENV: client_id,
            ACCOUNTS_DIR_ENV: str(accounts_dir),
            PUBLIC_ORIGIN_ENV: f"https://{OFFICE}",
        }
        try:
            with startup.serving(
                root_dir,
                web_dir,
                environ=env,
                provider_factory=provider_factory,
            ) as server:
                yield server, provider, accounts_dir
        finally:
            transport.close()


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
        return reply.status, dict(reply.getheaders()), reply.read()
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


def _complete_oauth_login(
    server: Server,
    provider: _OfficeIdentityProvider,
    *,
    name_parts: tuple[str | None, str | None] = (None, None),
) -> tuple[str, dict[str, str], dict[str, str]]:
    status, start_headers, _ = _request(server, "GET", "/auth/start")
    assert status == 302
    auth_uri = urlsplit(start_headers["Location"])
    state = parse_qs(auth_uri.query, strict_parsing=True)["state"][0]
    expected_redirect = f"https://{OFFICE}/auth/callback"
    assert parse_qs(auth_uri.query, strict_parsing=True)["redirect_uri"] == [expected_redirect]

    flow_cookie = SimpleCookie(start_headers["Set-Cookie"])["__Host-credit_os_signin_flow"]
    provider.expect_office_flow(
        state=state,
        redirect_uri=expected_redirect,
        include_session_state=True,
        name_parts=name_parts,
    )
    connection = HTTPConnection("127.0.0.1", auth_uri.port, timeout=10)
    try:
        connection.request("GET", f"{auth_uri.path}?{auth_uri.query}")
        response = connection.getresponse()
        assert response.status == 302
        callback = urlsplit(response.getheader("Location"))
    finally:
        connection.close()
    assert callback.scheme == "https"
    assert callback.netloc == OFFICE

    cookie_header = f"__Host-credit_os_signin_flow={flow_cookie.value}; credit_os_signin_flow=decoy"
    cb_status, cb_headers, _ = _request(
        server,
        "GET",
        f"{callback.path}?{callback.query}",
        headers=[("Cookie", cookie_header)],
    )
    assert cb_status == 303
    assert cb_headers["Location"] == "/workspace"
    session_cookie = SimpleCookie(cb_headers["Set-Cookie"])["__Host-credit_os_session"]
    return session_cookie.value, start_headers, cb_headers


def test_origin_requires_both_identity_ids() -> None:
    with pytest.raises(ValueError, match="set both Entra tenant and client IDs"):
        configured_https_origin({PUBLIC_ORIGIN_ENV: f"https://{OFFICE}"}, None)


@pytest.mark.parametrize("origin", ["http://office.example.org", "https://office.example.org/app"])
def test_wrong_origin_configuration_is_refused(origin: str) -> None:
    with pytest.raises(ValueError, match="dedicated HTTPS hostname"):
        configured_https_origin(
            {PUBLIC_ORIGIN_ENV: origin}, EntraIds(startup.TENANT, startup.CLIENT)
        )


def test_configured_office_backend_applies_role_gate(root: Path, web: Path, tmp_path: Path) -> None:
    env = {
        TENANT_ENV: startup.TENANT,
        CLIENT_ENV: startup.CLIENT,
        ACCOUNTS_DIR_ENV: str(tmp_path / "accounts"),
        PUBLIC_ORIGIN_ENV: f"https://{OFFICE}",
    }
    with startup.serving(root, web, environ=env) as server:
        assert server.server_address[0] == "127.0.0.1"
        assert server.auth_config is not None
        assert server.auth_config.https_origin == f"https://{OFFICE}"
        assert _request_status(server, "GET", "/", OFFICE) == 303
        assert _request_status(server, "GET", "/", "localhost") == 403
        assert _request_status(server, "POST", "/auth/passcode", OFFICE, f"http://{OFFICE}") == 403
        assert _request_status(server, "POST", "/auth/passcode", OFFICE, f"https://{OFFICE}") == 401


def test_standalone_run_start_refuses_an_office_address() -> None:
    assert service.main(["--root", ".", "--host", "192.0.2.56"]) == 2


def test_bloomberg_status_requires_office_session(
    root: Path, proxy_web: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = "/connected/sector-rv/status"
    with _office_app(root, proxy_web, tmp_path, monkeypatch) as (server, provider, _):
        assert _request_status(server, "GET", path, OFFICE) == 401
        token, _, _ = _complete_oauth_login(server, provider)
        status, _, body = _request(
            server, "GET", path, headers=[("Cookie", f"__Host-credit_os_session={token}")]
        )
        assert (status, json.loads(body)) == (200, {"configured": False})


def test_https_proxy_full_oauth_flow_uses_host_cookies_and_ignores_plain_cookie(
    root: Path, proxy_web: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _office_app(root, proxy_web, tmp_path, monkeypatch) as (server, provider, _):
        sign_in_status, sign_in_headers, _ = _request(server, "GET", "/sign-in")
        assert sign_in_status == 200
        assert sign_in_headers["X-Frame-Options"] == "DENY"
        assert sign_in_headers["Content-Security-Policy"] == "frame-ancestors 'none'"

        token, start_headers, cb_headers = _complete_oauth_login(server, provider)

        raw_flow = start_headers["Set-Cookie"]
        assert "Domain" not in raw_flow
        flow_morsel = SimpleCookie(raw_flow)["__Host-credit_os_signin_flow"]
        assert flow_morsel["path"] == "/"
        assert flow_morsel["max-age"] == "600"
        assert flow_morsel["httponly"]
        assert flow_morsel["samesite"] == "Lax"
        assert flow_morsel["secure"]
        assert "credit_os_signin_flow" not in SimpleCookie(raw_flow)

        raw_session = cb_headers["Set-Cookie"]
        assert "Domain" not in raw_session
        sess_morsel = SimpleCookie(raw_session)["__Host-credit_os_session"]
        assert sess_morsel["path"] == "/"
        assert sess_morsel["max-age"] == "43200"
        assert sess_morsel["httponly"]
        assert sess_morsel["samesite"] == "Lax"
        assert sess_morsel["secure"]
        assert "credit_os_session" not in SimpleCookie(raw_session)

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
    root: Path, proxy_web: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _office_app(root, proxy_web, tmp_path, monkeypatch) as (server, _, _):
        for host in (
            f"{OFFICE}:443",
            OFFICE.upper(),
            f"{OFFICE.upper()}:443",
        ):
            assert (
                _request_status(server, "POST", "/auth/passcode", host, f"https://{OFFICE}") == 401
            ), host
            assert (
                _request_status(server, "POST", "/auth/passcode", host, f"http://{OFFICE}") == 403
            ), host
        assert (
            _request_status(
                server, "POST", "/auth/passcode", f"{OFFICE}:443", f"https://{OFFICE}:443"
            )
            == 401
        )
        assert _request_status(server, "GET", "/", f"{OFFICE}:8443") == 403


def test_uppercase_canonical_uuids_normalized_and_malformed_uuids_refused(
    root: Path, proxy_web: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _office_app(
        root,
        proxy_web,
        tmp_path,
        monkeypatch,
        ids=(TENANT_ID.upper(), CLIENT_ID.upper()),
    ) as (server, provider, _):
        assert server.auth_config is not None
        assert server.auth_config.tenant_id == TENANT_ID
        assert server.auth_config.client_id == CLIENT_ID
        token, _, _ = _complete_oauth_login(server, provider)
        status, _, body = _request(
            server,
            "GET",
            "/auth/me",
            headers=[("Cookie", f"__Host-credit_os_session={token}")],
        )
        assert status == 200
        assert json.loads(body)["account"]["display_name"] == "A. Kovac"

    for bad_uuid in ("not-a-uuid", f"{{{TENANT_ID}}}", TENANT_ID.replace("-", "")):
        with pytest.raises(ValueError, match="Entra tenant and client IDs must be canonical UUIDs"):
            configured_https_origin(
                {PUBLIC_ORIGIN_ENV: f"https://{OFFICE}"},
                EntraIds(bad_uuid, CLIENT_ID),
            )
        with pytest.raises(ValueError, match="Entra tenant and client IDs must be canonical UUIDs"):
            configured_https_origin(
                {PUBLIC_ORIGIN_ENV: f"https://{OFFICE}"},
                EntraIds(TENANT_ID, bad_uuid),
            )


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
        configured_https_origin(
            {PUBLIC_ORIGIN_ENV: bad_origin},
            EntraIds(TENANT_ID, CLIENT_ID),
        )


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
    root: Path, proxy_web: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _office_app(root, proxy_web, tmp_path, monkeypatch) as (server, provider, _):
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

        token, _, _ = _complete_oauth_login(server, provider)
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


def test_https_proxy_role_gate_on_submissions(
    root: Path, proxy_web: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _office_app(root, proxy_web, tmp_path, monkeypatch) as (server, provider, _):
        token, _, _ = _complete_oauth_login(server, provider, name_parts=("Eric", "Green"))
        headers = [
            ("Origin", f"https://{OFFICE}"),
            ("Cookie", f"__Host-credit_os_session={token}"),
        ]

        # Reader is refused 403 on run-start submission POST.
        status, _, body = _request(server, "POST", "/api/submissions", headers=headers)
        assert status == 403
        assert json.loads(body) == {"error": "only an Analyst or Admin can prepare or submit a run"}

        # Promote to Analyst -> rotated __Host- cookie, old token invalidated, 200 on submission.
        promo_status, promo_headers, promo_body = _request(
            server,
            "POST",
            "/auth/passcode",
            headers=headers,
            body=json.dumps({"passcode": ANALYST_PASSCODE}).encode(),
        )
        assert promo_status == 200
        assert json.loads(promo_body)["account"]["profile_type"] == "analyst"
        analyst_cookie = SimpleCookie(promo_headers["Set-Cookie"])["__Host-credit_os_session"]
        assert analyst_cookie["secure"]
        assert analyst_cookie["httponly"]
        assert analyst_cookie["samesite"] == "Lax"
        assert analyst_cookie["path"] == "/"
        assert analyst_cookie["max-age"] == "43200"
        assert analyst_cookie.value != token
        assert _request(server, "POST", "/api/submissions", headers=headers)[0] == 401
        analyst_headers = [
            ("Origin", f"https://{OFFICE}"),
            ("Cookie", f"__Host-credit_os_session={analyst_cookie.value}"),
        ]

        analyst_status, _, analyst_body = _request(
            server, "POST", "/api/submissions", headers=analyst_headers
        )
        assert analyst_status == 200
        assert json.loads(analyst_body)["id"]

        # Promote to Admin -> rotated __Host- cookie, analyst token invalidated, 200 on submission.
        admin_promo, admin_promo_headers, admin_promo_body = _request(
            server,
            "POST",
            "/auth/passcode",
            headers=analyst_headers,
            body=json.dumps({"passcode": ADMIN_PASSCODE}).encode(),
        )
        assert admin_promo == 200
        assert json.loads(admin_promo_body)["account"]["profile_type"] == "admin"
        admin_cookie = SimpleCookie(admin_promo_headers["Set-Cookie"])["__Host-credit_os_session"]
        assert admin_cookie["secure"]
        assert admin_cookie.value != analyst_cookie.value
        assert _request(server, "POST", "/api/submissions", headers=analyst_headers)[0] == 401
        admin_headers = [
            ("Origin", f"https://{OFFICE}"),
            ("Cookie", f"__Host-credit_os_session={admin_cookie.value}"),
        ]

        admin_status, _, admin_body = _request(
            server, "POST", "/api/submissions", headers=admin_headers
        )
        assert admin_status == 200
        assert json.loads(admin_body)["id"]
