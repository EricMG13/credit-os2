"""With sign-in on, no route runs without a session: proved over a path set built from the code.

The path set is read from the sources (every string literal that starts with ``/`` in
``react_frontend`` and the run start service, every module-level route pattern, Signal's route
table), so a route added later is covered without editing this file. Each request is one real HTTP
connection to the application's own localhost server, sent one after another (never more than 1,000
in a test function, no pool). Spies wrap the generated handler's route methods and Signal's
``divert`` and call the originals. A route needs a session unless its method and path are open.
With a valid session the same rows reach their routes. Expected statuses are written by hand.
No network beyond the test's own localhost server.
"""

import ast
import importlib
import json
import pkgutil
import random
import re
import shutil
import urllib.parse
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from http.client import HTTPConnection
from pathlib import Path
from typing import Any, NamedTuple

import pytest
from account_fixtures import make_account
from hypothesis import HealthCheck, Phase, given, settings
from hypothesis import strategies as st
from test_p4_01e_wiring import ADMIN_METHODS, ADMIN_PAGES, PAGES
from web_serving import serving, short_root, write_web_folder

import react_frontend
from deploy_workflow.accounts import sessions, store
from deploy_workflow.run_start import service as run_start_service
from deploy_workflow.signal import service as signal_service
from react_frontend import Server, routes_notes, signal_host

REPO = Path(__file__).resolve().parent.parent
METHODS = ("GET", "POST", "DELETE", "PUT", "PATCH", "HEAD", "OPTIONS")
DO_METHODS = {
    "do_GET",
    "do_POST",
    "do_DELETE",
    "do_PUT",
    "do_PATCH",
    "do_HEAD",
    "do_OPTIONS",
}
OTHER_METHODS = ("PUT", "PATCH", "HEAD", "OPTIONS")
OPEN_STATUSES = {
    ("GET", "/sign-in"): 200,
    ("GET", "/auth/me"): 200,
    ("GET", "/symbol.svg"): 200,
    ("GET", "/fonts/Geist-Regular.woff2"): 200,
    ("GET", "/fonts/Geist-SemiBold.woff2"): 200,
    ("GET", "/front-assets/entry.js"): 200,
    ("POST", "/auth/sign-in"): 400,
    ("POST", "/auth/invite"): 400,
    ("POST", "/auth/sign-out"): 204,
}
CAP = 1000
GATE_BODY = b'{"error": "sign in first"}'
FLOOR = 300
PCHAR_SAFE = "/:@!$&'()*+,;=-._~"
PER_PATTERN = 5
SEED = 20261126
GENERATED = 200

# Hand-written rows (no session): GET of a page is 303, GET of data is 401, each by the key.
PAGES_303 = (
    "/",
    "/index.html",
    "/start",
    "/runs",
    "/coverage",
    "/help",
    "/settings",
    "/run/R1",
    "/report/x",
    *PAGES,
    # the library's redirect paths, written out (not read from the gate): 303 without a session
    "/library",
    "/library/",
    "/library/index.html",
    "/library.html",
)
SIGNAL_PAGES = ("/signal", "/signal/")
DATA_401 = (
    "/connected/reports",
    "/data.js",
    "/api/runs/R1",
    "/signal/api/me",
    "/signal/api/status",
    "/assets/x.js",
    "/report/..",
    "/connected/iq/notes",
    "/connected/iq/notes/1",
    "/connected/iq/notes/1/deliver",
    "/connected/iq/notes/1/deliveries",
    "/connected/iq/notes/1/export",
    "/connected/iq/evidence",
    "/connected/iq/doc-versions",
    "/connected/iq/doc-versions/aliases",
    "/connected/iq/doc-replacements",
    "/connected/iq/notes/1/doc-pins",
    "/connected/iq/notes/1/reviews",
    "/connected/iq/notes/1/reviews/event-1/disposition",
    "/connected/iq/review-queue",
    "/connected/iq/admin/monitoring/status",
)
APPS = "/connected/iq/apps"
APP_CATALOGUE = "/connected/iq/app-catalogue"
APP_TEMPLATES = "/connected/iq/app-templates"
_TEMPLATE_INSTANTIATE = APP_TEMPLATES + "/tpl-rv-challenge/instantiate"
_APP_SHARE_REVOKE = APPS + "/rv_app_1/shares/shr-000000000000000000000000/revoke"
APP_METHODS = {
    APP_CATALOGUE: "GET",
    APP_TEMPLATES: "GET",
    _TEMPLATE_INSTANTIATE: "POST",
    APPS + "/validate": "POST",
    APPS + "/preview": "POST",
    APPS + "/trial-grid": "POST",
    APPS: "GET, POST",
    APPS + "/rv_app_1": "GET",
    APPS + "/rv_app_1/versions": "GET, POST",
    APPS + "/rv_app_1/rollback-pointer": "POST",
    APPS + "/rv_app_1/archive": "POST",
    APPS + "/rv_app_1/screen-ref": "POST",
    APPS + "/rv_app_1/shares": "GET, POST",
    _APP_SHARE_REVOKE: "POST",
    APPS + "/rv_app_1/clone": "POST",
}
FIXED_ODD = (
    "/auth/../x",
    "/sign-in/../connected/reports",
    "/%2e%2e/",
    "//connected/reports",
    "/AUTH/ME",
    "/Sign-In",
    "/auth/me/",
    "/auth/me.json",
    "/sign-in?x=1",
    "/auth%2Fme",
    "/connected%2Freports",
    "/connected/watchlists/",
    "/connected/watchlists/a/b",
    "/connected/watchlists/a-b",
    "/connected/watchlists/a?x=1",
    "/connected/watchlists/a#fragment",
    "/connected/coverage/",
    "/connected/coverage/unknown",
    "/connected/coverage/issuer/id:acme",
    "/connected/coverage/issuer/name%3AExample%20Name",
    "/connected/coverage/trace/issuer-id%3Aacme",
    "/connected/coverage/issuer/x/y",
    "/connected/coverage/issuer/%C3%A9",
    "/connected/coverage/issuer/x%GG",
    "/connected/coverage/issuer/%2e%2E",
    "/connected/coverage/issuer/%C2%85",
    "/connected/coverage/trace/x%2Fy",
    "/sign-in/",
)


# -- the path set, built from the code ---------------------------------------------------------


def _source_files() -> list[Path]:
    return sorted(
        p for p in (REPO / "react_frontend").rglob("*.py") if "__pycache__" not in p.parts
    ) + [REPO / "src" / "deploy_workflow" / "run_start" / "service.py"]


def _literal_paths() -> set[str]:
    found: set[str] = set()
    for file in _source_files():
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and node.value.startswith("/")
                and node.value.isprintable()
            ):
                found.add(node.value)
    return found


def _modules() -> list[Any]:
    names = [
        info.name
        for info in pkgutil.walk_packages(react_frontend.__path__, "react_frontend.")
        if not info.name.endswith(".__main__")
    ]
    mods = [importlib.import_module("react_frontend")]
    mods += [importlib.import_module(name) for name in names]
    mods.append(run_start_service)
    return mods


def _patterns() -> list[re.Pattern[str]]:
    found: dict[str, re.Pattern[str]] = {}
    for module in _modules():
        for value in vars(module).values():
            if isinstance(value, re.Pattern) and str(value.pattern).startswith("/"):
                found[str(value.pattern)] = value
    for route in signal_service._ROUTES:
        prefixed = re.compile("/signal" + route.pattern.pattern)
        found[prefixed.pattern] = prefixed
    return list(found.values())


def _encode(path: str) -> str:
    return urllib.parse.quote(path, safe=PCHAR_SAFE)


def _drawn(pattern: re.Pattern[str]) -> set[str]:
    """PER_PATTERN paths that fully match `pattern`, drawn deterministically."""
    seen: list[str] = []

    @settings(
        derandomize=True,
        database=None,
        max_examples=PER_PATTERN,
        phases=[Phase.generate],
        suppress_health_check=list(HealthCheck),
        deadline=None,
    )
    @given(st.from_regex(pattern, fullmatch=True))
    def draw(value: str) -> None:
        seen.append(value)

    draw()
    return {_encode(value) for value in seen if value.startswith("/")}


def _generated() -> set[str]:
    rng = random.Random(SEED)
    bases = [
        *(path for _, path in OPEN_STATUSES),
        *PAGES_303,
        *DATA_401,
        *SIGNAL_PAGES,
        "/connected/reports/x",
        "/connected/snapshot",
        "/signal/api/feed",
        "/signal/api/me",
        "/library/downloads/x",
    ]
    mutations: list[Callable[[str], str]] = [
        str.upper,
        str.title,
        lambda p: p + "/",
        lambda p: p + ".json",
        lambda p: p + "%00",
        lambda p: "/" + p,
        lambda p: p[:1] + p[1:].replace("/", "%2f"),
        lambda p: p[:1] + p[1:].replace("/", "%2F", 1),
        lambda p: "/%2e%2e" + p,
        lambda p: "/x/.." + p,
        lambda p: p + "/..",
        lambda p: p.replace("/", "//"),
        lambda p: p + "?x=1",
        lambda p: p + "/%2e%2e/auth/me",
        lambda p: p + "%20",
        lambda p: p.replace("-", "%2d"),
    ]
    made: set[str] = set()
    while len(made) < GENERATED:
        path = rng.choice(bases)
        for _ in range(rng.randint(1, 2)):
            path = rng.choice(mutations)(path)
        if path.startswith("/"):  # a target that is not a path is the server's own 400
            made.add(path)
    return made


def build_paths() -> list[str]:
    paths: set[str] = set()
    paths |= {_encode(literal) for literal in _literal_paths()}
    for pattern in _patterns():
        paths |= _drawn(pattern)
    paths |= _generated() | set(FIXED_ODD)
    paths.update(path for _, path in OPEN_STATUSES)
    paths.update(PAGES_303, SIGNAL_PAGES, DATA_401)
    paths.update(ADMIN_METHODS)
    paths.update(APP_METHODS)
    paths.update(COVERAGE_PREFIX + endpoint for endpoint in COVERAGE_METHODS)
    return sorted(paths)


def _shards(paths: list[str]) -> list[list[str]]:
    per_shard = CAP // len(METHODS)
    count = -(-len(paths) // per_shard)
    return [paths[i::count] for i in range(count)]


COVERAGE_PREFIX = "/connected/coverage/"
COVERAGE_METHODS = {"meta": "GET"} | dict.fromkeys(("query", "series", "compare", "export"), "POST")
ALL_PATHS = build_paths()
SHARDS = _shards(ALL_PATHS)


# -- servers -----------------------------------------------------------------------------------


@pytest.fixture
def web(tmp_path: Path) -> Path:
    folder = write_web_folder(tmp_path / "web")
    (folder / "front.html").write_text("<html>Sign in</html>", encoding="utf-8")
    (folder / "front-assets").mkdir()
    (folder / "front-assets" / "entry.js").write_text("void 0", encoding="utf-8")
    public = REPO / "web" / "public"
    shutil.copyfile(public / "symbol.svg", folder / "symbol.svg")
    shutil.copytree(public / "fonts", folder / "fonts")
    return folder


@pytest.fixture
def root() -> Iterator[Path]:
    yield from short_root()


def _mint(accounts_dir: Path, profile_type: str = "reader") -> str:
    db = store.open_db(accounts_dir)
    try:
        account = make_account(
            db,
            "A. Kovac",
            "a.kovac@example.org",
            profile_type,
            now=datetime.now(UTC),
            tenant_id="t-1",
            object_id="o-1",
        )
        return sessions.mint_session(db, account.id, now=datetime.now(UTC))
    finally:
        db.close()


class Spies:
    """Records which routes ran; each wrapper calls the original."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def install(self, server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
        handler = server.RequestHandlerClass
        for name in ("_get", "_post", "_delete"):
            monkeypatch.setattr(handler, name, self._wrap(name, getattr(handler, name)))
        monkeypatch.setattr(signal_host, "divert", self._wrap("divert", signal_host.divert))
        # the market route answers its own anonymous 401, so without this spy a gate bypass on
        # its four own-answer rows (CV-069) would leave calls == [] (#390 review M1)
        # (GET, POST and DELETE reach it on every request, and their rows pin their own calls)
        original = react_frontend._market_request
        calls = self.calls

        def market_spy(handler: Any, *args: Any, **kwargs: Any) -> Any:
            if handler.command in ("PATCH", "PUT", "HEAD", "OPTIONS"):
                calls.append("market")
            return original(handler, *args, **kwargs)

        monkeypatch.setattr(react_frontend, "_market_request", market_spy)

        original_watchlists = react_frontend._watchlists_request

        def watchlists_spy(handler: Any, *args: Any, **kwargs: Any) -> Any:
            if handler.command in OTHER_METHODS:
                calls.append("watchlists")
            return original_watchlists(handler, *args, **kwargs)

        monkeypatch.setattr(react_frontend, "_watchlists_request", watchlists_spy)

        original_coverage = react_frontend._coverage_v2_request

        def coverage_spy(handler: Any, *args: Any, **kwargs: Any) -> Any:
            if _coverage_own_answer(handler.path):
                calls.append("coverage_v2")
            return original_coverage(handler, *args, **kwargs)

        monkeypatch.setattr(react_frontend, "_coverage_v2_request", coverage_spy)
        monkeypatch.setattr(
            react_frontend,
            "_scenario_request",
            self._wrap("scenarios", react_frontend._scenario_request, other_only=True),
        )
        iq_request = react_frontend._iq_request
        assert iq_request is routes_notes._iq_request

        def iq_spy(handler: Any, url: urllib.parse.SplitResult, routes: Any) -> None:
            if (
                handler.command in OTHER_METHODS
                or _data_sources_path(url.path)
                or _apps_path(url.path)
            ):
                calls.append("iq")
            iq_request(handler, url, routes)

        monkeypatch.setattr(react_frontend, "_iq_request", iq_spy)
        for name, label in (
            ("_admin_api_request", "admin"),
            ("_iq_1b_request", "iq"),
            ("_iq_chat_any_request", "iq"),
        ):
            spy = self._wrap(label, getattr(react_frontend, name), other_only=True)
            monkeypatch.setattr(react_frontend, name, spy)

    def _wrap(self, name: str, original: Callable[..., Any], *, other_only: bool = False) -> Any:
        calls = self.calls

        def spy(*args: Any, **kwargs: Any) -> Any:
            if not other_only or args[0].command in OTHER_METHODS:
                calls.append(name)
            return original(*args, **kwargs)

        return spy


class Client:
    def __init__(self, server: Server, token: str | None, *, host_name: str = "127.0.0.1") -> None:
        self.port = server.server_address[1]
        self.host = f"{host_name}:{self.port}"
        self.token = token
        self.sent = 0

    def send(
        self, path: str, method: str, *, payload: bytes = b""
    ) -> tuple[int, bytes, dict[str, str]]:
        self.sent += 1
        assert self.sent <= CAP, "more than 1,000 connections in one test function"
        connection = HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            connection.putheader("Host", self.host)
            connection.putheader("Origin", f"http://{self.host}")
            if method != "GET":
                connection.putheader("Content-Length", str(len(payload)))
            if self.token is not None:
                connection.putheader("Cookie", f"credit_os_session={self.token}")
            connection.endheaders(payload or None)
            reply = connection.getresponse()
            return reply.status, reply.read(), dict(reply.getheaders())
        finally:
            connection.close()


MARKET_PATH = "/connected/admin/market"
WATCHLISTS_PATH = "/connected/watchlists"


def _own_path(path: str) -> str:
    """The path the server routes on: the query dropped, and leading slashes collapsed to one
    as ``http.server`` does before routing."""
    target = "/" + path.lstrip("/") if path.startswith("//") else path
    return urllib.parse.urlsplit(target).path


def _under_signal_api(path: str) -> bool:
    own = _own_path(path)
    return own.startswith("/signal/api/") or own == "/signal/api"


# -- the answer key's rows (hand-written) ----------------------------------------------------------


def _market_own_answer(path: str, method: str) -> bool:
    """CV-069 (#390): PATCH, PUT, HEAD and OPTIONS on the market path are answered by the market
    route itself, not the server's 501. Without a session the gate still answers first (401); with
    a reader's session the route's role check answers 403.
    Ruling: docs/rulings/2026-12-04-market-route-other-methods.md."""
    return method in ("PATCH", "PUT", "HEAD", "OPTIONS") and _own_path(path) in {
        MARKET_PATH,
        "/connected/market/match",
    }


def _watchlist_own_answer(path: str, method: str) -> bool:
    own = _own_path(path)
    return method in METHODS and (own == WATCHLISTS_PATH or own.startswith(WATCHLISTS_PATH + "/"))


def _watchlist_closed_status(path: str, method: str) -> int:
    target = urllib.parse.urlsplit(path)
    if target.query or target.fragment:
        return 400
    suffix = _own_path(path).removeprefix(WATCHLISTS_PATH)
    if not suffix:
        return 405
    item = suffix[1:]
    if not item or "/" in item:
        return 404
    if method != "PUT":
        return 405
    if not re.fullmatch(r"[A-Za-z0-9]{1,64}", item):
        return 404
    return 400  # Client sends an empty body for PUT.


def _coverage_own_answer(path: str) -> bool:
    return _own_path(path).startswith(COVERAGE_PREFIX)


def _admin_own_answer(path: str) -> bool:
    own = _own_path(path)
    return own in {"/admin/api", "/auth/sessions", "/auth/sessions/revoke"} or own.startswith(
        "/admin/api/"
    )


def _monitoring_suffix(suffix: str) -> bool:
    return suffix in {
        "/doc-versions",
        "/doc-versions/aliases",
        "/doc-replacements",
        "/review-queue",
        "/admin/monitoring/status",
    } or bool(
        re.fullmatch(
            r"/notes/[1-9][0-9]{0,15}/(?:doc-pins|reviews(?:/[A-Za-z0-9_-]+/disposition)?)",
            suffix,
        )
    )


def _data_sources_path(path: str) -> bool:
    return bool(re.fullmatch(r"/connected/iq/data-sources(?:/[^/]+/observations/[^/]+)?", path))


def _apps_path(path: str) -> str | None:
    """Expected Allow header for a mounted app route."""
    if path in APP_METHODS:
        return APP_METHODS[path]
    if re.fullmatch(r"/connected/iq/app-templates/[^/]+/instantiate", path):
        return APP_METHODS[_TEMPLATE_INSTANTIATE]
    if re.fullmatch(r"/connected/iq/apps/[^/]+/shares/[^/]+/revoke", path):
        return APP_METHODS[_APP_SHARE_REVOKE]
    if item := re.fullmatch(r"/connected/iq/apps/[^/]+(?P<suffix>/[^/]+)?", path):
        return APP_METHODS.get(APPS + "/rv_app_1" + (item["suffix"] or ""))
    return None


def _iq_reader_status(path: str) -> int:
    suffix = path.removeprefix("/connected/iq")
    if re.fullmatch(r"/notes(?:/[1-9][0-9]{0,15})?/keep", suffix):
        return 409  # Keeping evidence requires the library.
    if re.fullmatch(
        r"/notes(?:/[1-9][0-9]{0,15}"
        r"(?:/(?:publish-preview|publish|withdraw|deliver|deliveries|export))?)?",
        suffix,
    ):
        return 503  # This fixture has no host-private store.
    if re.match(r"/admin/mcp-servers(?:/|$)", suffix):
        return 409
    if re.match(r"/(?:memory|run-drafts)(?:/|$)", suffix) or re.fullmatch(
        r"/sessions/[^/]+/(?:queries|drafts|fork|queue(?:/[^/]+)?)", suffix
    ):
        return 403
    if suffix in {"/evidence", "/inputs", "/marks", "/unmatched"} or re.fullmatch(
        r"/(?:inputs/[^/]+/withdraw|unmatched/[^/]+/assign)", suffix
    ):
        return 405
    return 405 if _monitoring_suffix(suffix) or _data_sources_path(path) else 404


def _assert_coverage_reader(
    path: str, method: str, status: int, calls: list[str], headers: dict[str, str]
) -> None:
    suffix = _own_path(path).removeprefix(COVERAGE_PREFIX)
    allowed: str | None = COVERAGE_METHODS.get(suffix)
    if seg := re.fullmatch(r"(?:issuer|trace)/([0-9A-Za-z._~!*()':%-]{1,3072})", suffix):
        raw, allowed = seg[1], "invalid"
        try:
            key = urllib.parse.unquote(raw, errors="strict")
        except UnicodeDecodeError:
            key = ""
        bad = re.search(r"%(?![0-9a-fA-F]{2})", raw) or re.search(r"[/\\\x00-\x1f\x7f-\x9f]", key)
        if 0 < len(key) <= 256 and key not in (".", "..") and not bad:
            allowed = "GET"
    on_verb = {"meta": 200, "issuer": 404}.get(suffix.split("/", 1)[0], 400)
    expected = 404 if allowed is None else 405 if method != allowed else on_verb
    expected = 400 if allowed == "invalid" else expected
    entry = {"GET": "_get", "POST": "_post", "DELETE": "_delete"}.get(method)
    assert calls == ([entry, "coverage_v2"] if entry else ["coverage_v2"])
    assert status == expected, (method, path, status)
    assert headers.get("Allow") == (allowed if expected == 405 else None)


def _closed_row(path: str, method: str) -> tuple[list[str], int]:
    """The routes run and status a session-holding reader gets on a PUT, PATCH, HEAD or OPTIONS
    row outside Signal's table."""
    if _watchlist_own_answer(path, method):
        return ["watchlists"], _watchlist_closed_status(path, method)
    own = _own_path(path)
    if _admin_own_answer(path):
        if own.startswith("/admin/api/caps/"):
            return ["admin"], 403 if method == "PUT" else 405
        mounted = own in ADMIN_METHODS or re.fullmatch(
            r"/admin/api/(?:spend/iq-step-holds/[^/]+/settle"
            r"|data/connectors/[^/]+/(?:impact-preview|repair)|app-templates/[^/]+/withdrawal)",
            own,
        )
        return ["admin"], 405 if mounted else 404
    scenarios = "/connected/iq/scenarios"
    if own == scenarios or own.startswith(scenarios + "/"):
        suffix = own.removeprefix(scenarios)
        mounted = suffix in {"/context", "/checkpoints"} or re.fullmatch(
            r"/checkpoints/[0-9a-f]{32}(?:/transfer)?", suffix
        )
        return ["scenarios"], 405 if mounted else 404
    if own.startswith("/connected/iq/"):
        return ["iq"], _iq_reader_status(own)
    return (["market"], 403) if _market_own_answer(path, method) else ([], 501)


def expected_without_session(path: str, method: str, *, hosted: bool) -> int | None:
    """The status the key fixes for a named row, else None (the row is checked against the set)."""
    own = _own_path(path)
    if (
        _coverage_own_answer(path)
        or _watchlist_own_answer(path, method)
        or _admin_own_answer(path)
        or own.startswith("/connected/iq/")
    ):
        allow = _apps_path(own)
        return 405 if allow is not None and method not in allow.split(", ") else 401
    if method == "GET":
        if (
            own in PAGES_303
            or re.fullmatch(r"/(?:iq|research-notes)/s/[0-9a-f]{32}/?", own)
            or own.removesuffix("/") in {"/iq", "/iq/admin", "/iq/memory", *ADMIN_PAGES}
        ):
            return 303
        if path in SIGNAL_PAGES:
            return 303 if hosted else 401
        return 401 if path in DATA_401 else None
    if method in ("POST", "DELETE") or _market_own_answer(path, method):
        return 401  # CV-069: the market route's four methods meet the gate first
    # PUT, PATCH, HEAD, OPTIONS: the 501 is sent before the gate unless Signal's route table
    # answers them, which only a hosted Signal under /signal/api/ does (the gate comes first there)
    return 401 if hosted and _under_signal_api(path) else 501


def _exercise(
    server: Server,
    token: str | None,
    spies: Spies,
    paths: list[str],
) -> tuple[Client, list[tuple[str, str, int, list[str], dict[str, str], bytes]]]:
    client = Client(server, token, host_name="localhost")
    rows = []
    pairs = [(path, method) for path in paths for method in METHODS]
    # A successful sign-out would invalidate the fixture session for subsequent rows.
    pairs.sort(key=lambda pair: pair == ("/auth/sign-out", "POST"))
    for path, method in pairs:
        spies.calls.clear()
        status, body, headers = client.send(path, method)
        rows.append((path, method, status, list(spies.calls), headers, body))
    return client, rows


class Places(NamedTuple):
    root: Path
    web: Path
    accounts: Path


@pytest.fixture
def places(root: Path, web: Path, tmp_path: Path) -> Places:
    return Places(root, web, tmp_path / "accounts")


@contextmanager
def application(
    where: Places, *, hosted: bool, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Server]:
    """The live server with sign-in on. `hosted` False is the topology the key also names, Signal
    not hosted (the real application with sign-in always hosts it): ``SignalHost`` builds none, so
    ``make_server`` runs its own code with ``hosted`` None. Nothing else is replaced."""
    if not hosted:
        monkeypatch.setattr(signal_host, "SignalHost", lambda *_args, **_kwargs: None)
    with serving(where.root, where.web, sign_in=True, accounts_dir=where.accounts) as server:
        assert (server.signal is not None) is hosted
        yield server


def test_the_set_of_do_methods_is_the_one_the_key_names(
    root: Path, web: Path, tmp_path: Path
) -> None:
    with serving(root, web, sign_in=True, accounts_dir=tmp_path / "a") as server:
        found = {name for name in dir(server.RequestHandlerClass) if name.startswith("do_")}
    assert found == DO_METHODS
    assert set(METHODS) == {name.removeprefix("do_") for name in DO_METHODS}


def test_the_path_set_is_built_from_the_code() -> None:
    assert len(ALL_PATHS) == len(set(ALL_PATHS))
    for key in ("/auth/me", "/sign-in", "/connected/reports", "/signal/api/me", "/", "/data.js"):
        assert key in ALL_PATHS
    # a literal, a module pattern and a Signal pattern each contribute
    assert any(path.startswith("/api/submissions/") for path in ALL_PATHS)
    assert any(path.startswith("/signal/api/stories/") for path in ALL_PATHS)
    assert any(path.startswith("/run/") for path in ALL_PATHS)
    total = sum(len(shard) * len(METHODS) for shard in SHARDS)
    assert total == len(ALL_PATHS) * len(METHODS)
    for shard in SHARDS:
        assert FLOOR < len(shard) * len(METHODS) <= CAP


@pytest.mark.parametrize("hosted", [True, False], ids=["signal", "no-signal"])
@pytest.mark.parametrize("index", range(len(SHARDS)))
def test_no_route_runs_without_a_session(
    places: Places, monkeypatch: pytest.MonkeyPatch, hosted: bool, index: int
) -> None:
    paths = SHARDS[index]
    with application(places, hosted=hosted, monkeypatch=monkeypatch) as server:
        spies = Spies()
        spies.install(server, monkeypatch)
        client, rows = _exercise(server, None, spies, paths)
    assert FLOOR < client.sent <= CAP
    assert client.sent == len(paths) * len(METHODS)
    for path, method, status, calls, headers, _body in rows:
        row = f"{method} {path} -> {status}"
        if _assert_open_row(path, method, status, calls):
            continue
        if (allow := _apps_path(_own_path(path))) is not None and method not in allow.split(", "):
            assert (status, headers.get("Allow"), calls) == (405, allow, []), row
            continue
        assert status not in (400, 403), f"never reached the gate: {row}"
        assert calls == [], f"a route ran without a session: {row} {calls}"
        assert status in {401, 303, 501}, row
        if status == 303:
            assert method == "GET" and headers["Location"] == "/sign-in", row
        wanted = expected_without_session(path, method, hosted=hosted)
        if wanted is not None:
            assert status == wanted, row
    # the named rows were all met (the hand-written key was exercised, not skipped)
    named = [row for row in rows if expected_without_session(row[0], row[1], hosted=hosted)]
    assert len(named) > 0


def _assert_open_row(path: str, method: str, status: int, calls: list[str]) -> bool:
    pair = (method, _own_path(path))
    expected = OPEN_STATUSES.get(pair)
    if expected is None:
        return False
    target = urllib.parse.urlsplit(path)
    rejects_query = method == "POST" or pair[1] in {"/sign-in", "/auth/me"}
    if rejects_query and (target.query or target.fragment):
        expected = 400
    assert status == expected, (method, path, status)
    entry = "_get" if method == "GET" else "_post"
    assert calls[:1] == [entry], (method, path, calls)
    return True


@pytest.mark.parametrize("hosted", [True, False], ids=["signal", "no-signal"])
@pytest.mark.parametrize("index", range(len(SHARDS)))
def test_the_same_rows_reach_their_routes_with_a_session(
    places: Places, monkeypatch: pytest.MonkeyPatch, hosted: bool, index: int
) -> None:
    paths = SHARDS[index]
    with application(places, hosted=hosted, monkeypatch=monkeypatch) as server:
        token = _mint(places.accounts)
        spies = Spies()
        spies.install(server, monkeypatch)
        client, rows = _exercise(server, token, spies, paths)
    assert FLOOR < client.sent <= CAP
    assert client.sent == len(paths) * len(METHODS)
    fired = 0
    refused = 0
    method_refused = 0
    for path, method, status, calls, headers, body in rows:
        row = f"{method} {path} -> {status} {calls}"
        assert not (status == 303 and headers.get("Location") == "/sign-in"), row
        # 401 with the gate's own body is the gate; Signal's own 401 (a route that needs a name)
        # has another body
        assert not (status == 401 and body == GATE_BODY), row
        apps_allow = _apps_path(_own_path(path))
        if apps_allow is not None and method not in apps_allow.split(", "):
            assert (status, headers.get("Allow"), calls) == (405, apps_allow, []), row
            method_refused += 1
            continue
        if _coverage_own_answer(path):
            _assert_coverage_reader(path, method, status, calls, headers)
        elif method == "GET":
            assert calls[:1] == ["_get"], row
        elif method == "POST":
            assert calls[:1] == ["_post"], row
        elif method == "DELETE":
            assert calls[:1] == ["_delete"], row
        elif hosted and _under_signal_api(path):
            assert calls == ["divert"], row
        else:
            assert (calls, status) == _closed_row(path, method), row
        if _data_sources_path(_own_path(path)):
            assert calls[-1:] == ["iq"], row
            assert status == (404 if method == "GET" else 405), row
        if apps_allow is not None:
            assert (status, body, calls[-1:]) == (503, b'{"error": "unavailable"}', ["iq"]), row
        fired += bool(calls)
        refused += status == 501
    assert fired == client.sent - refused - method_refused
    assert refused > 0


def test_data_sources_unavailable_for_an_authorized_analyst(
    places: Places, monkeypatch: pytest.MonkeyPatch
) -> None:
    with application(places, hosted=True, monkeypatch=monkeypatch) as server:
        analyst = Client(server, _mint(places.accounts, "analyst"))
        status, body, _ = analyst.send("/connected/iq/data-sources", "GET")
        assert (status, json.loads(body)) == (503, {"error": "unavailable"})


def test_monitoring_routes_keep_the_session_gate(places: Places, monkeypatch: pytest.MonkeyPatch):
    with application(places, hosted=True, monkeypatch=monkeypatch) as server:
        reader = Client(server, _mint(places.accounts))
        path = "/connected/iq/admin/monitoring/status"
        for method in ("GET", "POST"):
            assert reader.send(path, method)[0] == 403
        assert reader.send("/connected/iq/notes/0/reviews", "GET")[0] == 404
        assert Client(server, None).send(path, "TRACE")[0] == 401


def test_reader_can_use_coverage_v2(places: Places, monkeypatch: pytest.MonkeyPatch) -> None:
    with application(places, hosted=True, monkeypatch=monkeypatch) as server:
        reader = Client(server, _mint(places.accounts))
        st, body, _ = reader.send(COVERAGE_PREFIX + "meta", "GET")
        assert st == 200
        rev = json.loads(body)["snapshotRevision"]
        for ep, data in (("query", {}), ("series", {}), ("compare", {"ids": ["x"]})):
            raw = json.dumps(dict(data, snapshotRevision=rev)).encode()
            st, resp, _ = reader.send(COVERAGE_PREFIX + ep, "POST", payload=raw)
            assert st == 200 and json.loads(resp)["snapshotRevision"] == rev
        st, resp, hdr = reader.send(COVERAGE_PREFIX + "export", "POST", payload=b"{}")
        assert (st, resp, hdr["Content-Type"]) == (200, b"issuer.name\n", "text/csv; charset=utf-8")
        for path, msg in (
            (f"issuer/x?snapshotRevision={rev}", "Coverage item not found."),
            (f"trace/x?snapshotRevision={rev}", "Coverage item not found."),
            ("issuer/x?scopeKind=watchlist&watchlistId=x", "Watchlist not found."),
            ("issuer/x?recRefKind=watchlist&recRefWatchlistId=x", "Watchlist not found."),
        ):
            st, resp, _ = reader.send(COVERAGE_PREFIX + path, "GET")
            assert st == 404 and json.loads(resp)["message"] == msg


def test_every_response_without_a_session_for_a_named_get_is_json_or_a_redirect(
    places: Places, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The refusal's body is the fixed one, so a client can tell the gate from a route's own 401."""
    with application(places, hosted=True, monkeypatch=monkeypatch) as server:
        client = Client(server, None)
        status, body, _ = client.send("/connected/reports", "GET")
        assert (status, json.loads(body)) == (401, {"error": "sign in first"})
        assert body == GATE_BODY  # the exact bytes the with-session rows are checked against
        status, body, _ = client.send("/auth/me", "GET")
        assert (status, json.loads(body)) == (200, {"account": None})
        assert client.send("/sign-in", "GET")[0] == 302
