"""Shared helpers for the start page's SEC filings tests (`run_start.public_sources`); ruling
docs/rulings/2026-11-30-public-filings-at-run-start.md.

Offline: each request is written into the handler's own input stream and its reply read back from
its output stream, and every SEC request is answered by an injected connector and resolver; the
pacing slot's wait is recorded, never slept. The filing list and the 8-K index are RETAINED SEC
responses for Caesars Entertainment (tests/fixtures/sec-edgar/README.md); the 10-K index is
DERIVED from a retained page, and the company list and every document body are SYNTHETIC. No
provider is called. The fixtures `box`, `offline` and `served` are registered by
`pytest_plugins = ["inbox_fixtures", "public_filings_fixtures"]` in each test module.
"""

from __future__ import annotations

import hashlib
import http.client
import io
import json
import socket
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import loopback_http
import pytest
from inbox_fixtures import settings

from deploy_workflow import http_base, public_origin
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.research.webfetch import ConnectionTarget
from deploy_workflow.run_start import public_sources, service, standing_portfolios
from deploy_workflow.signal import filings, store

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures" / "sec-edgar"
PORT = 8765
HOST = f"127.0.0.1:{PORT}"
NOW = datetime(2026, 11, 30, 9, 15, tzinfo=UTC)
CONTACT = "Credit OS tests research@example.com"
CIK = "0001590895"
SUBMISSIONS_PATH = f"/submissions/CIK{CIK}.json"
ARCHIVE = "/Archives/edgar/data/1590895"
TEN_K = "0001590895-26-000011"
Q3_RESULTS = "0001590895-26-000032"
TEN_K_INDEX = f"{ARCHIVE}/000159089526000011/{TEN_K}-index.htm"
Q3_INDEX = f"{ARCHIVE}/000159089526000032/{Q3_RESULTS}-index.htm"
RELEASE = "ex991-2026q3ceiearningsrel.htm"
RELEASE_PATH = f"{ARCHIVE}/000159089526000032/{RELEASE}"
ANNUAL_PATH = f"{ARCHIVE}/000159089526000011/czr-20251231.htm"
INDENTURE_PATH = f"{ARCHIVE}/000159089526000011/czr-20251231xex41.htm"
RELEASE_BODY = b"<html><body><p>SYNTHETIC earnings release for tests.</p></body></html>"
ANNUAL_BODY = b"<html><body><p>SYNTHETIC annual report for tests.</p></body></html>"
INDENTURE_BODY = b"<html><body><p>SYNTHETIC description of securities.</p></body></html>"
COMPANIES = {
    "0": {"cik_str": 1590895, "ticker": "CZR", "title": "Caesars Entertainment, Inc."},
    "1": {"cik_str": 858339, "ticker": "CZRX", "title": "Example Czr Holdings"},
    "2": {"cik_str": 1000001, "ticker": "ACME", "title": "Caesars Acme Partners"},
    "3": {"cik_str": True, "ticker": "BAD", "title": "A flag is not a number"},
}


class Reply:
    """An answer the connector gives: a status, headers and a body read in chunks."""

    def __init__(self, status: int, body: bytes = b"", headers: Mapping[str, str] | None = None):
        self.status = status
        self.headers = {name.lower(): value for name, value in (headers or {}).items()}
        self.body, self.consumed = body, 0

    def getheader(self, name: str, /) -> str | None:
        return self.headers.get(name.lower())

    def read(self, amt: int) -> bytes:
        chunk = self.body[self.consumed : self.consumed + amt]
        self.consumed += len(chunk)
        return chunk


def ok(body: bytes, content_type: str) -> Callable[[], Reply]:
    return lambda: Reply(
        200, body, {"Content-Type": content_type, "Content-Length": str(len(body))}
    )


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def answers() -> dict[tuple[str, str], Callable[[], Reply]]:
    html = "text/html; charset=utf-8"
    return {
        ("data.sec.gov", SUBMISSIONS_PATH): ok(fixture("czr-submissions.json"), "application/json"),
        ("www.sec.gov", "/files/company_tickers.json"): ok(
            json.dumps(COMPANIES).encode(), "application/json"
        ),
        ("www.sec.gov", Q3_INDEX): ok(fixture(f"czr-{Q3_RESULTS}-index.htm"), html),
        ("www.sec.gov", TEN_K_INDEX): ok(fixture(f"czr-{TEN_K}-index.DERIVED.htm"), html),
        ("www.sec.gov", RELEASE_PATH): ok(RELEASE_BODY, html),
        ("www.sec.gov", ANNUAL_PATH): ok(ANNUAL_BODY, "text/html"),
        ("www.sec.gov", INDENTURE_PATH): ok(INDENTURE_BODY, "text/html"),
    }


@dataclass
class Sec:
    """A connector answering each (host, path) from ``table`` and recording every request with
    its headers, and the hosts the resolver was asked for."""

    table: dict[tuple[str, str], Callable[[], Reply]] = field(default_factory=answers)
    requests: list[tuple[str, str, dict[str, str]]] = field(default_factory=list)
    looked_up: list[str] = field(default_factory=list)

    def resolve(self, host: str) -> Iterable[str]:
        self.looked_up.append(host)
        return ["93.184.216.34"]

    def __call__(self, target: ConnectionTarget) -> _Line:
        assert target.ip == "93.184.216.34"
        return _Line(self, target.host)

    def paths(self) -> list[str]:
        return [path for _, path, _ in self.requests]


class _Line:
    def __init__(self, sec: Sec, host: str) -> None:
        self.sec, self.host, self.path = sec, host, ""

    def request(self, method: str, url: str, *, headers: Mapping[str, str]) -> None:
        assert method == "GET"
        self.path = url
        self.sec.requests.append((self.host, url, dict(headers)))

    def getresponse(self) -> Reply:
        answer = self.sec.table.get((self.host, self.path))
        return answer() if answer is not None else Reply(404)

    def close(self) -> None:
        pass


class Pace(filings.Pace):
    """Signal's pacing on a fixed clock: each wait is recorded, never slept."""

    def __init__(self) -> None:
        self.waits: list[float] = []
        self.at = 1_800_000_000.0

    def clock(self) -> float:
        return self.at

    def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.at += seconds


@dataclass
class Box:
    """The server object the handler reads."""

    scheduler: Scheduler
    standing: standing_portfolios.Desk
    public: public_sources.Desk | None
    sec: Sec
    pace: Pace
    allowed_hosts: frozenset[str] = http_base.hosts("127.0.0.1", PORT)
    advertised_port: int = PORT
    origin_scheme: str = "http"

    @property
    def layout(self) -> Any:
        return self.scheduler.layout


@dataclass
class Answer:
    status: int
    body: bytes

    def json(self) -> Any:
        return json.loads(self.body)


class _Sent:
    def __init__(self, data: bytes) -> None:
        self.data = data

    def makefile(self, *args: object, **kwargs: object) -> io.BytesIO:
        return io.BytesIO(self.data)


def call(box: Box, method: str, path: str, body: bytes | None = None) -> Answer:
    """One request through ``service.Handler``, as the service's own page sends it."""
    sent = {"Host": HOST, "Origin": f"http://{HOST}"}
    if body is not None:
        sent["Content-Length"] = str(len(body))
    lines = [f"{method} {path} HTTP/1.1", *(f"{k}: {v}" for k, v in sent.items())]
    handler = service.Handler.__new__(service.Handler)
    handler.server = box  # type: ignore[assignment]
    handler.client_address = ("127.0.0.1", 50000)
    handler.rfile = io.BytesIO(("\r\n".join(lines) + "\r\n\r\n").encode("ascii") + (body or b""))
    handler.wfile = io.BytesIO()
    handler.handle_one_request()
    reply = http.client.HTTPResponse(_Sent(handler.wfile.getvalue()))  # type: ignore[arg-type]
    reply.begin()
    return Answer(reply.status, reply.read())


def get(box: Box, action: str, **query: str) -> Answer:
    return call(box, "GET", f"/api/public-filings/{action}?{urllib.parse.urlencode(query)}")


def fetch_doc(box: Box, sid: str, accession: str, document: str, as_of: str) -> Answer:
    ask = {"cik": "1590895", "accession": accession, "document": document, "as_of": as_of}
    return call(box, "POST", f"/api/submissions/{sid}/public-filings", json.dumps(ask).encode())


def set_contact(root: Path, contact: str | None) -> None:
    db = store.open_db(root)
    try:
        filings.set_contact(db, contact, NOW)
    finally:
        db.close()


@pytest.fixture
def box(root: Path) -> Iterator[Box]:
    set_contact(root, CONTACT)
    sec, pace = Sec(), Pace()
    wiring = public_sources.Wiring(sec, sec.resolve, lambda: 1000.0, pace, lambda: NOW)
    scheduler = Scheduler(settings(root), now=lambda: NOW)
    made = Box(scheduler, standing_portfolios.Desk(), public_sources.Desk(root, wiring), sec, pace)
    yield made
    scheduler.close()


@pytest.fixture
def offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any real name lookup or connection fails the test."""

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("the network was touched")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


def new_submission(box: Box) -> str:
    got = call(box, "POST", "/api/submissions")
    assert got.status == 200
    return str(got.json()["id"])


def txt_origin(name: str, body: bytes) -> public_origin.Origin:
    return public_origin.Origin(
        name=name,
        sha256=hashlib.sha256(body).hexdigest(),
        provider=public_origin.PROVIDER_SEC,
        url="https://www.sec.gov/Archives/edgar/data/1590895/000159089526000032/ex991.txt",
        cik=CIK,
        accession=Q3_RESULTS,
        form="8-K",
        filed="2026-10-27",
        document="ex991.txt",
        document_type="EX-99.1",
        fetched_at="2026-11-30T09:15:00Z",
    )


@dataclass
class Served:
    """The run-start service on a real loopback port, its SEC desk on the fake SEC."""

    server: Any
    watcher: Scheduler
    root: Path

    def call(self, method: str, path: str, body: object = None) -> Answer:
        host = f"127.0.0.1:{self.server.server_address[1]}"
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(f"http://{host}{path}", data=data, method=method)
        if method != "GET":
            request.add_header("Origin", f"http://{host}")
        if path.endswith(("/summary", "/submit")):
            request.add_header("X-Shown-Cap", "30")  # Full's cap, as the page shows it
        try:
            with loopback_http.urlopen(request, timeout=20) as response:
                return Answer(response.status, response.read())
        except urllib.error.HTTPError as error:
            return Answer(error.code, error.read())

    def fetched(self, as_of: str = "2026-11-30") -> str:
        sid = self.call("POST", "/api/submissions").json()["id"]
        ask = {"cik": "1590895", "accession": Q3_RESULTS, "document": RELEASE, "as_of": as_of}
        got = self.call("POST", f"/api/submissions/{sid}/public-filings", ask)
        assert got.status == 200, got.body
        return str(sid)


@pytest.fixture
def served(root: Path, fake_env: Callable[[dict[str, Any]], None]) -> Iterator[Served]:
    fake_env({"sleep": 30})
    set_contact(root, CONTACT)
    sec, pace = Sec(), Pace()
    watcher = Scheduler(settings(root))
    server = service.make_server(watcher, "127.0.0.1", 0)
    server.public = public_sources.Desk(  # type: ignore[attr-defined]
        root, public_sources.Wiring(sec, sec.resolve, lambda: 1000.0, pace, lambda: NOW)
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield Served(server, watcher, root)
    server.shutdown()
    server.server_close()
    watcher.close()


def answers_as_of(as_of: str) -> dict[str, Any]:
    from test_run_start_service import answers_for

    answers = answers_for()
    answers["context"]["run"]["as_of"] = as_of
    return answers
