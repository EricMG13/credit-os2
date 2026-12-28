"""Signal as a reader reaches it, for the tests of its API: the application's own server.

There is one process and one port (``react_frontend``): ``Live`` starts that server in live mode
on a loopback port, with an empty launching environment, and talks to Signal's routes through it
under ``/signal``. Its Signal loop is over the store the test seeded; no thread runs the loop, so
nothing is fetched unless the test calls ``run_once`` on a loop whose fetch it replaced.
"""

from __future__ import annotations

import http.client
import json
import os
import threading
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Self
from uuid import uuid4

from account_fixtures import make_account

from deploy_workflow.accounts import sessions
from deploy_workflow.accounts import store as accounts_store
from deploy_workflow.accounts.store import Account
from deploy_workflow.signal import ai_run
from deploy_workflow.signal.service import Loop
from react_frontend import Server, make_server

PREFIX = "/signal"  # where the application serves Signal's own paths (/api/...)
SAME = object()  # "the page's own origin", the default for a request that is not a GET
PAGE = (
    '<html><head><meta http-equiv="Content-Security-Policy" content="connect-src \'none\'">'
    "</head><body></body></html>"
)


class Live:
    """The application on a thread, hosting Signal over the store under `root`, and the helper
    that talks to it. `loop` is the test's own loop over that store; left out, the one the
    application builds for it. The application's own folders (its run store, a one-page build)
    are in a short temporary folder: the store's folder holds Signal's files only."""

    def __init__(
        self,
        root: Path,
        *,
        loop: Loop | None = None,
        signed_in: bool = False,
        accounts_dir: Path | None = None,
    ) -> None:
        with ExitStack() as opening:
            folder = Path(opening.enter_context(short_folder()))
            (folder / "web").mkdir()
            (folder / "app").mkdir()
            if signed_in and accounts_dir is None:
                accounts_dir = folder / "accounts"
            (folder / "web" / "index.html").write_text(PAGE, encoding="utf-8")
            self.server = opening.enter_context(
                make_server(
                    folder / "app",
                    web=folder / "web",
                    environ={},
                    sign_in=accounts_dir is not None,
                    accounts_dir=accounts_dir,
                )
            )
            host = self.server.signal
            assert host is not None  # live mode hosts Signal
            # The swap relies on SignalHost reading its root from `loop.root`.
            host.loop = loop or Loop(root, ai=ai_run.Setup(environ={}))
            self.port = self.server.server_address[1]
            self.thread = start_serving(self.server, daemon=True)
            self.accounts_dir = accounts_dir
            self._open = opening.pop_all()  # held until close(); undone above if a step failed

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        try:
            self.server.shutdown()
            self.thread.join(timeout=10)
        finally:
            self._open.close()

    def call(self, method: str, path: str, **request: Any) -> tuple[int, Any, Any]:
        """`path` is Signal's own (``/api/...``), asked for under ``/signal``. Keywords: body
        (JSON object), raw (bytes), origin (default: the page's own; None for none; ``{port}``
        is filled in), cookie, host, headers."""
        sent = {"Host": request.get("host") or f"127.0.0.1:{self.port}"}
        origin = request.get("origin", SAME)
        if origin is SAME:
            origin = f"http://127.0.0.1:{self.port}"
        if origin is not None and method != "GET":
            sent["Origin"] = str(origin).replace("{port}", str(self.port))
        if request.get("cookie"):
            sent["Cookie"] = request["cookie"]
        sent.update(request.get("headers") or {})
        body, raw = request.get("body"), request.get("raw")
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            connection.request(method, PREFIX + path, body=data, headers=sent)
            response = connection.getresponse()
            text = response.read().decode("utf-8", errors="replace")
            kind = response.getheader("Content-Type") or ""
            return response.status, response.headers, json.loads(text) if "json" in kind else text
        finally:
            connection.close()

    def create_account_session(self, display_name: str, profile_type: str) -> tuple[Account, str]:
        """Create a real local account and session for an authenticated HTTP test."""
        if self.accounts_dir is None:
            raise RuntimeError("this live application has sign-in disabled")
        now = datetime.now(UTC)
        object_id = str(uuid4())
        db = accounts_store.open_db(self.accounts_dir)
        try:
            account = make_account(
                db,
                display_name,
                f"{object_id}@example.org",
                profile_type,
                now=now,
                tenant_id="00000000-0000-4000-8000-000000000001",
                object_id=object_id,
            )
            assert account is not None
            token = sessions.mint_session(db, account.id, now=now)
            return account, token
        finally:
            db.close()


def short_folder() -> TemporaryDirectory[str]:
    """A temporary folder whose path the run store accepts (it refuses a long root)."""
    return TemporaryDirectory(dir=None if os.name == "nt" else "/tmp")


def start_serving(server: Server, *, daemon: bool) -> threading.Thread:
    """Run `server` on a thread, polling fast so a shutdown is quick; the thread is started."""
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=daemon
    )
    thread.start()
    return thread


def local_user_dirs() -> Iterator[tuple[Path, Path, Path]]:
    """(root, web, accounts) under a short temporary folder; `web` holds the one-page build."""
    with short_folder() as name:
        r, w, a = (Path(name) / d for d in ("root", "web", "accounts"))
        r.mkdir(), w.mkdir(), (w / "index.html").write_text(PAGE, encoding="utf-8")
        yield r, w, a


@contextmanager
def served(r: Path, w: Path, **kw: Any) -> Iterator[Any]:
    """`make_server` over (root, web) started on a thread and shut down on exit."""
    with make_server(r, web=w, environ=kw.pop("environ", {}), **kw) as s:
        t = start_serving(s, daemon=False)
        try:
            yield s
        finally:
            s.shutdown(), t.join()
