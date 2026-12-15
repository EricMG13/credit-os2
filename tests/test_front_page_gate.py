"""What is served before sign-in under the test-only switch (K3a.2, K3a.3).

``make_server(..., passcode_routes=True)`` serves the front page and its files without a session.
The route inventory is the one ``tests/test_auth_deny_by_default.py`` builds from the code, reused
here, not copied. The policy is written out below word for word from the spec (section 7). Expected
statuses are written by hand. No network beyond the test's own localhost servers.
"""

import importlib
import inspect
import logging
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest
from account_fixtures import get_or_make_account
from test_auth_deny_by_default import (
    ALL_PATHS,
    GATE_BODY,
    Client,
    _own_path,
    expected_without_session,
)

import react_frontend
from deploy_workflow.accounts import sessions, store
from react_frontend import Server, make_server

META_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'"
)
HEADER_POLICY = META_POLICY + "; frame-ancestors 'none'"
FRONT = (
    '<!doctype html><html><head><meta http-equiv="Content-Security-Policy" '
    f'content="{META_POLICY}">'
    '<script type="module" src="/front-assets/front-Dk3x9QpA.js"></script></head>'
    "<body><main>front page</main></body></html>"
).encode()
HASHED = {
    "front-Dk3x9QpA.js": b"export const front = 1;",
    "front-Zq81LmN0.css": b"main{margin:0}",
    "mark-Qw98ErTy.svg": b"<svg xmlns='http://www.w3.org/2000/svg'/>",
    "Geist-Ab12Cd34.woff2": b"wOF2 not a real font",
}
UNHASHED = {"plain.js": b"export const plain = 1;", "my-app.js": b"export const app = 1;"}
SERVED = HASHED | UNHASHED
INVALID_NAMES = (".hidden.js", "-leading.css", "_leading.js", "has space.js", "upper.JS")
TYPES = {
    ".js": {"text/javascript", "application/javascript"},
    ".css": {"text/css"},
    ".svg": {"image/svg+xml"},
    ".woff2": {"font/woff2"},
}
OPEN_GETS = {"/sign-in", "/auth/me", "/symbol.svg"} | {
    "/fonts/Geist-Regular.woff2",
    "/fonts/Geist-SemiBold.woff2",
}
OPEN_POSTS = {"/auth/sign-in", "/auth/invite", "/auth/sign-out"}
SYMLINKS = os.name != "nt"


def front_assets(web: Path) -> dict[str, Path]:
    module = importlib.import_module("react_frontend.passcode_routes")
    found: dict[str, Path] = module.front_assets(web)
    return found


def write_web(folder: Path, *, front: bool = True, assets: dict[str, bytes] | None = None) -> Path:
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text(
        '<html><head><meta http-equiv="Content-Security-Policy" content="connect-src \'none\'">'
        "</head><body></body></html>",
        encoding="utf-8",
    )
    (folder / "symbol.svg").write_bytes(b"<svg xmlns='http://www.w3.org/2000/svg'/>")
    (folder / "fonts").mkdir()
    for name in ("Geist-Regular.woff2", "Geist-SemiBold.woff2"):
        (folder / "fonts" / name).write_bytes(b"wOF2 " + name.encode())
    if front:
        (folder / "front.html").write_bytes(FRONT)
    if assets is not None:
        (folder / "front-assets").mkdir()
        for name, body in assets.items():
            (folder / "front-assets" / name).write_bytes(body)
    return folder


def front_folder(folder: Path) -> Path:
    """The test folder: real files, and what the start must leave out."""
    write_web(folder, assets=SERVED)
    assets = folder / "front-assets"
    (assets / ".DS_Store").write_bytes(b"junk")
    (assets / "front-Dk3x9QpA.js.map").write_bytes(b"{}")
    (assets / "notes.txt").write_bytes(b"notes")
    (assets / "folder.js").mkdir()
    for name in INVALID_NAMES:  # regular files with an allowed extension and a name that fails
        (assets / name).write_bytes(b"x")
    if SYMLINKS:
        (assets / "linked-Ab12Cd34.js").symlink_to(assets / "front-Dk3x9QpA.js")
    return folder


@contextmanager
def serving(root: Path, web: Path, **options: Any) -> Iterator[Server]:
    with make_server(root, web=web, environ={}, **options) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


def mint(accounts: Path, *, now: datetime | None = None) -> str:
    db = store.open_db(accounts)
    try:
        now = now or datetime.now(UTC)
        account = get_or_make_account(db, "A. Kovac", "a.kovac@example.org", now=now)
        return sessions.mint_session(db, account.id, now=now)
    finally:
        db.close()


@pytest.fixture(scope="module")
def front(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Server, str, Path]]:
    base = tmp_path_factory.mktemp("front")
    web = front_folder(base / "web")
    accounts = base / "accounts"
    with (
        TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as root,
        serving(Path(root), web, sign_in=True, accounts_dir=accounts, passcode_routes=True) as s,
    ):
        yield s, mint(accounts), web


@pytest.fixture
def root() -> Iterator[Path]:
    with TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as name:  # a short path
        yield Path(name)


def get(server: Server, path: str, token: str | None = None) -> tuple[int, bytes, dict[str, str]]:
    return Client(server, token, host_name="localhost").send(path, "GET")


# -- K3a.2: signed out ----------------------------------------------------------------------------


@pytest.mark.parametrize("half", [0, 1])
def test_signed_out_only_the_spec_list_is_open(front: tuple[Server, str, Path], half: int) -> None:
    server = front[0]
    names = {f"/front-assets/{name}" for name in SERVED}
    client = Client(server, None, host_name="localhost")
    for path in ALL_PATHS[half::2]:
        for method in ("GET", "POST"):
            status, body, headers = client.send(path, method)
            own = _own_path(path)
            row = f"{method} {path} -> {status}"
            if own in (OPEN_GETS | names if method == "GET" else OPEN_POSTS):
                assert body != GATE_BODY and status != 303, row  # past the gate
                continue
            assert status in {303, 401}, row
            if status == 303:
                assert method == "GET" and headers["Location"] == "/sign-in", row
            else:
                assert body == GATE_BODY, row
            wanted = expected_without_session(path, method, hosted=server.signal is not None)
            if wanted is not None:
                assert status == wanted, row


def test_the_open_list_is_exact_on_method_and_path(front: tuple[Server, str, Path]) -> None:
    server = front[0]
    client = Client(server, None, host_name="localhost")

    def gate_refuses(method: str, path: str) -> None:
        status, body, _ = client.send(path, method)
        assert (status, body) == (401, GATE_BODY), f"{method} {path}"

    for path in ("/sign-in", "/front-assets/plain.js", "/symbol.svg", "/auth/passcode"):
        gate_refuses("POST", path)
    for path in ("/auth/sign-in", "/auth/invite", "/auth/sign-out", "/auth/passcode"):
        gate_refuses("GET", path)
    for path in (
        "/sign-in/",
        "/Sign-In",
        "/front-assets",
        "/front-assets/",
        "/FRONT-ASSETS/plain.js",
    ):
        gate_refuses("GET", path)
    for path in ("/auth/start", "/auth/callback", "/auth/accounts"):
        gate_refuses("GET", path)
    status, _, headers = get(server, "/workspace")
    assert (status, headers["Location"]) == (303, "/sign-in")


@pytest.mark.parametrize("path", sorted(OPEN_POSTS))
def test_each_open_post_gets_past_the_gate_signed_out(
    front: tuple[Server, str, Path], path: str
) -> None:
    status, body, _ = Client(front[0], None, host_name="localhost").send(path, "POST")
    assert status not in {303, 403}
    assert (status, body) != (401, GATE_BODY)  # whatever the route answers, the gate let it in


def test_asset_names_outside_the_start_time_list_are_refused(
    front: tuple[Server, str, Path],
) -> None:
    server, token, web = front
    late = web / "front-assets" / "late-Zz99Zz99.js"  # appears after the start
    late.write_bytes(b"late")
    refused = [
        "front-Nope0000.js",
        "late-Zz99Zz99.js",
        ".DS_Store",
        "front-Dk3x9QpA.js.map",
        "notes.txt",
        "folder.js",
        "../index.html",
        "%2e%2e/index.html",
        "..%2findex.html",
        "plain.js/",
        "plain.js%00",
        "PLAIN.JS",
        "sub/plain.js",
        ".hidden.js",
        "-leading.css",
        "_leading.js",
        "has%20space.js",
        "upper.JS",
    ]
    if SYMLINKS:
        refused.append("linked-Ab12Cd34.js")
    for name in refused:
        path = f"/front-assets/{name}"
        assert get(server, path)[0] == 401, path
        status, body, _ = get(server, path, token)  # a session does not widen the list
        assert status != 200 and body not in (*SERVED.values(), b"late", b"junk", b"notes"), path
    assert get(server, "/front-assets/plain.js")[0] == 200  # control: a listed name


def test_a_session_opens_the_workspace_and_nothing_extra(front: tuple[Server, str, Path]) -> None:
    server, token, _ = front
    status, _, headers = get(server, "/sign-in", token)
    assert (status, headers["Location"]) == (303, "/workspace")
    status, _, headers = get(server, "/sign-in?return_to=https://evil.example/", token)
    assert status == 400
    assert "Location" not in headers


def test_a_cookie_that_is_no_session_still_gets_the_page(front: tuple[Server, str, Path]) -> None:
    server, _, web = front
    accounts = web.parent / "accounts"
    expired = mint(accounts, now=datetime.now(UTC) - sessions.SESSION_LENGTH - timedelta(hours=1))
    ended = mint(accounts)
    db = store.open_db(accounts)
    try:
        sessions.end_session(db, ended)
    finally:
        db.close()
    for token in (expired, ended, "A" * 43, "short"):
        assert get(server, "/sign-in", token)[:2] == (200, FRONT), token


def test_a_loopback_address_is_moved_to_localhost_first(front: tuple[Server, str, Path]) -> None:
    server = front[0]
    port = server.server_address[1]
    status, _, headers = Client(server, None).send("/sign-in", "GET")  # Host: 127.0.0.1
    assert (status, headers["Location"]) == (302, f"http://localhost:{port}/sign-in")


# -- K3a.3: what is served ------------------------------------------------------------------------


def test_the_front_page_headers_and_body(front: tuple[Server, str, Path]) -> None:
    status, body, headers = get(front[0], "/sign-in")
    assert status == 200
    assert body == FRONT
    assert headers["Content-Security-Policy"] == HEADER_POLICY
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Cache-Control"] == "no-store"
    assert headers["Content-Type"] == "text/html; charset=utf-8"


def test_a_query_on_the_front_page_is_400(front: tuple[Server, str, Path]) -> None:
    server = front[0]
    assert get(server, "/sign-in?x=1")[0] == 400
    assert get(server, "/sign-in?return_to=/workspace")[0] == 400


@pytest.mark.parametrize("name", sorted(SERVED))
def test_each_front_asset_is_served_as_is(front: tuple[Server, str, Path], name: str) -> None:
    status, body, headers = get(front[0], f"/front-assets/{name}")
    assert (status, body) == (200, SERVED[name])
    cache = headers.get("Cache-Control", "")
    assert ("immutable" in cache) is (name in HASHED)
    if name in HASHED:
        assert cache == "public, max-age=31536000, immutable"
    suffix = Path(name).suffix
    if suffix in TYPES:
        assert headers["Content-Type"].partition(";")[0] in TYPES[suffix]
    assert headers["X-Content-Type-Options"] == "nosniff"


def test_the_sign_in_files_stay_open(front: tuple[Server, str, Path]) -> None:
    for path in ("/symbol.svg", "/fonts/Geist-Regular.woff2", "/fonts/Geist-SemiBold.woff2"):
        assert get(front[0], path)[0] == 200, path
    assert get(front[0], "/auth/me")[:2] == (200, b'{"account": null}')


def test_front_assets_lists_the_valid_files(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    web = front_folder(tmp_path / "web")
    caplog.set_level(logging.INFO)
    found = front_assets(web)
    messages = [record.getMessage() for record in caplog.records]
    rejected = [".DS_Store", "front-Dk3x9QpA.js.map", "notes.txt", "folder.js", *INVALID_NAMES]
    if SYMLINKS:
        rejected.append("linked-Ab12Cd34.js")
    for name in rejected:  # each failing file is logged once, by name
        assert sum(name in message for message in messages) == 1, name
    assert set(found) == set(SERVED)
    for name, path in found.items():
        assert path.resolve() == (web / "front-assets" / name).resolve()


def test_sixteen_assets_pass_and_seventeen_stop_the_start(
    tmp_path: Path, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sixteen = {f"chunk-{i:08d}.js": b"x" for i in range(16)}
    ok = write_web(tmp_path / "ok", assets=sixteen)
    (ok / "front-assets" / ".DS_Store").write_bytes(b"junk")  # a leftover is not counted
    assert set(front_assets(ok)) == set(sixteen)
    web = write_web(tmp_path / "many", assets=sixteen | {"chunk-extra000.js": b"x"})
    with pytest.raises(ValueError):
        front_assets(web)

    def made(*_: object, **__: object) -> None:
        raise AssertionError("the scheduler was made")

    monkeypatch.setattr(react_frontend, "Scheduler", made)
    with (
        pytest.raises(ValueError),
        serving(root, web, sign_in=True, accounts_dir=tmp_path / "accounts", passcode_routes=True),
    ):
        pytest.fail("the server started with 17 front assets")


def test_without_a_front_page_the_server_starts_and_sign_in_is_404(
    tmp_path: Path, root: Path
) -> None:
    web = write_web(tmp_path / "web", front=False)
    with serving(
        root, web, sign_in=True, accounts_dir=tmp_path / "a", passcode_routes=True
    ) as server:
        assert get(server, "/sign-in")[0] == 404
        assert get(server, "/auth/me")[0] == 200


def test_the_page_and_its_files_need_no_store_read(
    tmp_path: Path, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    web = front_folder(tmp_path / "web")
    accounts = tmp_path / "accounts"
    with serving(root, web, sign_in=True, accounts_dir=accounts, passcode_routes=True) as s:
        token = mint(accounts)
        assert get(s, "/sign-in", token)[0] == 303  # with a session the store is read

        def blocked(*_: object, **__: object) -> None:
            raise AssertionError("the account store was read")

        monkeypatch.setattr(store, "open_db", blocked)
        monkeypatch.setattr(sessions, "session_account", blocked)
        (web / "front.html").unlink()
        assert get(s, "/sign-in")[:2] == (200, FRONT)  # served from memory
        assert get(s, "/front-assets/plain.js")[:2] == (200, SERVED["plain.js"])


# -- the switch -----------------------------------------------------------------------------------


def test_without_the_switch_the_files_are_not_served(tmp_path: Path, root: Path) -> None:
    web = front_folder(tmp_path / "web")
    accounts = tmp_path / "accounts"
    with serving(root, web, sign_in=True, accounts_dir=accounts) as server:
        token = mint(accounts)
        for name in SERVED:
            assert get(server, f"/front-assets/{name}")[0] == 401
            status, body, _ = get(server, f"/front-assets/{name}", token)
            assert status != 200 and body != SERVED[name]
        assert get(server, "/sign-in")[1] != FRONT  # the old page, whatever it is


def test_the_switch_needs_an_account_store(tmp_path: Path, root: Path) -> None:
    web = write_web(tmp_path / "web")
    with pytest.raises(ValueError), serving(root, web, passcode_routes=True):
        pytest.fail("the server started without an account store")


def test_serve_and_the_launcher_cannot_reach_the_switch() -> None:
    assert "passcode_routes" in inspect.signature(make_server).parameters
    serve = inspect.signature(react_frontend.serve).parameters
    assert "passcode_routes" not in serve
    assert all(p.kind is not inspect.Parameter.VAR_KEYWORD for p in serve.values())
    launcher = Path(inspect.getsourcefile(react_frontend) or "").with_name("__main__.py")
    assert "passcode_routes" not in launcher.read_text(encoding="utf-8")
