"""The quality loop's offline ``live-harness`` server mode: the application's own server in live
mode, in this process, on loopback.

* The shared folder and the account store are new temporary folders, removed on the way out.
* The server is given an empty launching environment, and the process's own environment is cut to
  ``KEPT_ENVIRONMENT`` while it is up: parts of the service read ``os.environ`` directly.
* Sign-in is on. Accounts are made in the account store itself and a session is minted for them.
  By default no Entra is configured, so the server has no sign-in, passcode, sign-out or account
  administration route.
* ``test_only_identity`` (owner ruling D132) serves those routes: the server's environment holds
  the synthetic tenant and client IDs of ``tests/auth_provider.py`` (identifiers, not keys) and
  that module's loopback provider stands in for Microsoft. ``serve`` refuses this plain-HTTP
  configuration, so a result got this way is TEST-ONLY (``Harness.label``) and says nothing about
  Entra sign-in.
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
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from auth_provider import CLIENT_ID, TENANT_ID, LoopbackHttpClient, LoopbackIdentityProvider
from signal_app import short_folder, start_serving

from deploy_workflow.accounts import sessions
from deploy_workflow.accounts import store as account_store
from deploy_workflow.accounts.entra import CLIENT_ENV, TENANT_ENV, EntraProvider, public_client
from deploy_workflow.signal import fetch
from react_frontend import Server, make_server

# What a process needs to run at all. Every other variable, each key among them, is withheld.
KEPT_ENVIRONMENT = ("PATH", "HOME", "TMPDIR", "TMP", "TEMP", "LANG", "LC_ALL", "LC_CTYPE")
_TENANT = "00000000-0000-4000-8000-000000000001"  # of the accounts made in the store
_SCOPES = ("offline_access", "openid", "profile")  # what MSAL asks the provider for


@dataclass
class Harness:
    server: Server
    root: Path
    accounts_dir: Path
    feeds: Mapping[str, bytes]
    identity: LoopbackIdentityProvider | None = None  # only under ``test_only_identity``
    fetched: list[str] = field(default_factory=list)  # every address Signal asked the fake for

    @property
    def port(self) -> int:
        return int(self.server.server_address[1])

    @property
    def label(self) -> str:
        """The server mode a result got from this harness is recorded under."""
        if self.identity is None:
            return "live-harness"
        return "live-harness, TEST-ONLY loopback identity provider"

    def register_by_identity(self) -> str:
        """Sign the provider's one identity in through ``/auth/start`` and ``/auth/callback``,
        which registers it as a Reader the first time; the new session's ``Cookie`` value."""
        provider = self.identity
        if provider is None:
            raise RuntimeError("there is no identity provider without test_only_identity=True")
        localhost = {"Host": f"localhost:{self.port}"}
        status, headers, body = self.call("GET", "/auth/start", headers=localhost)
        if status != 302:
            raise RuntimeError(f"/auth/start answered {status}: {body!r}")
        flow = headers["Set-Cookie"].partition(";")[0]
        authorize = urlsplit(headers["Location"])
        if provider.authorize_requests:  # its first authorization was declared when it was made
            provider.declare_signature("valid")
        provider.expect_flow(
            state=parse_qs(authorize.query, strict_parsing=True)["state"][0],
            redirect_uri=f"http://localhost:{self.port}/auth/callback",
        )
        connection = HTTPConnection("127.0.0.1", authorize.port, timeout=20)
        try:
            connection.request("GET", f"{authorize.path}?{authorize.query}")
            reply = connection.getresponse()
            location = reply.getheader("Location")
        finally:
            connection.close()
        if location is None:
            raise RuntimeError(f"the identity provider refused the authorization: {reply.status}")
        back = urlsplit(location)
        status, headers, body = self.call(
            "GET", f"{back.path}?{back.query}", cookie=flow, headers=localhost
        )
        if status != 303:
            raise RuntimeError(f"/auth/callback answered {status}: {body!r}")
        return headers["Set-Cookie"].partition(";")[0]

    def account(self, given: str, family: str, profile_type: str) -> account_store.Account:
        """Register an enabled account in the local store and give it `profile_type`."""
        object_id = str(uuid4())
        db = account_store.open_db(self.accounts_dir)
        try:
            account = account_store.register_reader(
                db,
                tenant_id=_TENANT,
                object_id=object_id,
                name=f"{given} {family}",
                email=f"{object_id}@example.org",
                given_name=given,
                family_name=family,
                now=datetime.now(UTC),
            )
            if profile_type != "reader":
                account_store.set_profile_type(db, account.id, profile_type)
            found = account_store.account_by_id(db, account.id)
        finally:
            db.close()
        if found is None:
            raise LookupError(f"the account just registered ({account.id}) is not in the store")
        return found

    def sign_in(self, account: account_store.Account) -> str:
        """A new session for `account`, as the value of a ``Cookie`` header."""
        db = account_store.open_db(self.accounts_dir)
        try:
            token = sessions.mint_session(db, account.id, now=datetime.now(UTC))
        finally:
            db.close()
        return f"credit_os_session={token}"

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
def _identity(test_only: bool) -> Iterator[tuple[LoopbackIdentityProvider | None, dict[str, Any]]]:
    """The identity provider, if one is asked for, and what ``make_server`` is given for it."""
    if not test_only:
        yield None, {"environ": {}}
        return
    with LoopbackIdentityProvider(
        signature_modes=["valid"],
        redirect_uri_path="/auth/callback",
        expected_scopes=_SCOPES,
        expected_state=None,
    ) as provider:
        transport = LoopbackHttpClient(provider.base_url)
        authority = f"{provider.authority_url}/{TENANT_ID}"

        def factory(client_id: str, _microsoft: str) -> EntraProvider:
            application = public_client(
                client_id, authority, instance_discovery=False, http_client=transport
            )
            return EntraProvider(application, f"{authority}/v2.0")

        environ = {TENANT_ENV: TENANT_ID, CLIENT_ENV: CLIENT_ID}
        try:
            yield provider, {"environ": environ, "provider_factory": factory}
        finally:
            transport.close()


@contextmanager
def live_harness(
    *,
    web: Path | None = None,
    feeds: Mapping[str, bytes] | None = None,
    seed: Callable[[Path], None] | None = None,
    test_only_identity: bool = False,
) -> Iterator[Harness]:
    """The application serving in live mode. `web` is the React build (``web/dist`` when left
    out), `feeds` the documents Signal's fake fetch serves by address, `seed` fills the new
    shared folder before the server starts, and `test_only_identity` serves the sign-in and
    account routes against the loopback identity provider."""
    with _withheld_environment(), short_folder() as shared, short_folder() as private:
        root, accounts_dir = Path(shared), Path(private) / "accounts"
        if seed is not None:
            seed(root)
        with (
            _identity(test_only_identity) as (provider, configured),
            make_server(
                root, web=web, sign_in=True, accounts_dir=accounts_dir, **configured
            ) as server,
        ):
            app = Harness(server, root, accounts_dir.resolve(), feeds or {}, provider)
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
