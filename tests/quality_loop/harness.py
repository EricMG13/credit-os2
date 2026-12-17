"""The quality loop's offline ``live-harness`` server mode: the application's own server in live
mode, in this process, on loopback.

* The shared folder and the account store are new temporary folders, removed on the way out.
* The server is given an empty launching environment, and the process's own environment is cut to
  ``KEPT_ENVIRONMENT`` while it is up: parts of the service read ``os.environ`` directly.
* Every fixture signs in through the application's real passcode routes on loopback.
* Signal's fetch is a fake serving only the documents the caller gave. No Signal thread runs:
  ``signal_pass`` runs one pass of the loop.
* No run can be submitted: no launcher can be given, no Copilot model is offered, and the
  scheduler's loop is never started.

The network guards are those of ``tests/conftest.py``, which apply to a test module that imports
this one (``conftest.py`` beside it). Other fetches the application can start (a standing
portfolio, a filing, the market file's identifier check) are stopped by those guards alone, so this
harness is for pytest only.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http.client import HTTPConnection, HTTPMessage
from http.cookies import SimpleCookie
from pathlib import Path
from uuid import uuid4

from account_fixtures import PASSCODE, make_account
from signal_app import short_folder, start_serving

from deploy_workflow.accounts import store as account_store
from deploy_workflow.signal import fetch
from react_frontend import Server, make_server
from react_frontend.auth_gate import COOKIE

# What a process needs to run at all. Every other variable, each key among them, is withheld.
KEPT_ENVIRONMENT = ("PATH", "HOME", "TMPDIR", "TMP", "TEMP", "LANG", "LC_ALL", "LC_CTYPE")


@dataclass
class Harness:
    server: Server
    root: Path
    accounts_dir: Path
    feeds: Mapping[str, bytes]
    fetched: list[str] = field(default_factory=list)  # every address Signal asked the fake for

    @property
    def port(self) -> int:
        return int(self.server.server_address[1])

    @property
    def label(self) -> str:
        """The server mode a result got from this harness is recorded under."""
        return "live-harness"

    def session_cookie(self, status: int, headers: HTTPMessage) -> str:
        """Extract the session cookie from a successful sign-in or invite reply."""
        if status != 200:
            raise RuntimeError(f"the session request answered {status}")
        jar: SimpleCookie = SimpleCookie()
        for value in headers.get_all("Set-Cookie", []):
            jar.load(value)
        return f"{COOKIE}={jar[COOKIE].value}"

    def account(self, given: str, family: str, profile_type: str) -> account_store.Account:
        """Register an enabled account in the local store and give it `profile_type`."""
        object_id = str(uuid4())
        db = account_store.open_db(self.accounts_dir)
        try:
            account = make_account(
                db,
                f"{given} {family}",
                f"{object_id}@example.org",
                profile_type,
                now=datetime.now(UTC),
                given_name=given,
                family_name=family,
            )
            found = account_store.account_by_id(db, account.id)
        finally:
            db.close()
        if found is None:
            raise LookupError(f"the account just registered ({account.id}) is not in the store")
        return found

    def sign_in(self, account: account_store.Account) -> str:
        """Sign a fixture account in over HTTP and return its session cookie."""
        status, headers, _ = self.call(
            "POST", "/auth/sign-in", body={"email": account.email, "passcode": PASSCODE}
        )
        return self.session_cookie(status, headers)

    def call(
        self,
        method: str,
        path: str,
        *,
        cookie: str | None = None,
        body: object | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> tuple[int, HTTPMessage, bytes]:
        """One request; a `body` of bytes is sent as it is, any other as JSON. A write carries the
        page's own Origin."""
        sent = {"Origin": f"http://127.0.0.1:{self.port}"} if method != "GET" else {}
        if cookie is not None:
            sent["Cookie"] = cookie
        sent.update(headers or {})
        data = body if isinstance(body, bytes | None) else json.dumps(body).encode()
        connection = HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            connection.request(method, path, body=data, headers=sent)
            reply = connection.getresponse()
            return reply.status, reply.headers, reply.read()
        finally:
            connection.close()

    def signal_pass(self, now: datetime) -> None:
        """One pass of Signal's loop, on this thread."""
        host = self.server.signal
        if host is None:
            raise RuntimeError("the live application hosts no Signal")
        host.loop.run_once(now)

    def _fetch(self, url: str, etag: str | None, modified: str | None) -> fetch.Fetched:
        self.fetched.append(url)
        if url not in self.feeds:
            # Signal's own refusal: the source records the failure and /api/status counts it.
            raise fetch.FetchRefused("the offline harness holds no document for this address")
        return fetch.Fetched(self.feeds[url], None, None)


@contextmanager
def _withheld_environment() -> Iterator[None]:
    """Take every variable outside ``KEPT_ENVIRONMENT`` out of this process's environment for the
    length of the block, then put the environment back exactly as it was: a variable the block
    added or changed does not outlive it."""
    before = dict(os.environ)
    for name in before.keys() - set(KEPT_ENVIRONMENT):
        del os.environ[name]
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(before)


@contextmanager
def live_harness(
    *,
    web: Path | None = None,
    feeds: Mapping[str, bytes] | None = None,
    seed: Callable[[Path], None] | None = None,
) -> Iterator[Harness]:
    """The application serving in live mode. `web` is the React build (``web/dist`` when left
    out), `feeds` the documents Signal's fake fetch serves by address, `seed` fills the new
    shared folder before the server starts."""
    with _withheld_environment(), short_folder() as shared, short_folder() as private:
        root, accounts_dir = Path(shared), Path(private) / "accounts"
        if seed is not None:
            seed(root)
        with make_server(root, web=web, accounts_dir=accounts_dir, environ={}) as server:
            app = Harness(server, root, accounts_dir.resolve(), feeds or {})
            if server.signal is None:
                raise RuntimeError("the live application hosts no Signal")
            server.signal.loop.fetch_fn = app._fetch
            server.signal.loop.logo_fetch = None
            thread = start_serving(server, daemon=True)
            try:
                yield app
            finally:
                server.shutdown()
                thread.join(timeout=10)
