"""Signal inside the application's own process: its ``/signal/api/*`` routes and its loop.

There is one process and one port. The application's server answers a request under
``/signal/api/`` from Signal's route table (``deploy_workflow.signal.service.answer``) and, when
started with ``serve``, runs Signal's loop on a thread of its own. Nothing here opens a connection:
the only network use is the loop's, fetching the sources the owner approved.

A request reaches ``divert`` only after the application server's own checks (exact ``Host``,
``Origin`` on every write, ``Sec-Fetch-Site``, no ``Transfer-Encoding``: ``http_base.Handler``
runs them before any route). What is decided here:

* Where no Signal is hosted (the read-only preview, synthetic mode) every path under
  ``/signal/api/`` is 404, and PUT, PATCH, HEAD and OPTIONS keep the ``http.server`` 501.
* The path is Signal's with the ``/signal`` prefix dropped. Which paths and methods exist is the
  route table's: 404 for any other path, 405 with ``Allow`` for a listed path and another method.
* The query string goes with a GET only, printable ASCII and at most ``MAX_QUERY`` characters
  once percent-decoded, and
  ``MAX_RAW_QUERY`` as sent (400): the feed view reads 100 characters of search text, which
  percent-encode to up to 1,200 bytes.
* A body is read on a POST only, needs ``Content-Length`` where the route requires one (411), is
  at most ``MAX_BODY`` (413) and must be a JSON object (400); the read and the JSON rules are
  ``http_base``'s. A GET or DELETE that sends one is 400. PUT, PATCH, HEAD and OPTIONS have no
  route, so what they send is neither read nor judged: 405 or 404 as the route table says. An
  accepted body is read before the route runs; a refused request's is left unread, and the
  connection closes after the one reply.
* Every reply to a request whose target is under ``/signal/api/`` carries ``REPLY_HEADERS``, each
  once: Signal's own, the refusals of the application's checks, the fixed 500, and the replies
  ``http.server`` writes itself for a request it refuses (400, 414, 431, 501, 505). They are added
  in the application's ``end_headers`` (``reply_headers``), which every reply passes through. A
  reply is data, never a document that may run, load or be framed.

Money. The AI pass runs only while its gate holds (``deploy_workflow.signal.ai_gate``), and one
of the gate's preconditions is the model adapter's key in the environment of the process that runs
the loop. The application's environment already carries that key for analysis runs, so here the
loop is given the launching environment only when it also sets ``CREDIT_OS_SIGNAL_AI=1``; otherwise
it is given an empty one and the gate reports the pass off for want of a key (``ai_environ``).
"""

from __future__ import annotations

import json
import logging
import queue
import re
import sqlite3
import threading
import time
import urllib.parse
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import CancelledError, Future
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal, Protocol, TypedDict, TypeVar, Unpack, cast
from uuid import uuid4

from deploy_workflow import http_base, reference_portfolios
from deploy_workflow.accounts import store as account_store
from deploy_workflow.accounts import watchlists
from deploy_workflow.accounts.store import Account
from deploy_workflow.http_base import Reply, refuse
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq.safelog import error_frames
from deploy_workflow.research import weblookup, websearch
from deploy_workflow.signal import ai_briefing, ai_run, briefings, fetch, service, store
from deploy_workflow.signal.briefings import ScopePrincipal
from deploy_workflow.signal.routing import Incoming
from react_frontend.coverage_engine.authz import AuthzDenied, CoverageAuthorizer, Principal
from react_frontend.coverage_engine.snapshot_store import SnapshotExpired

from .coverage_engine.signal_projection import (
    WINDOWS_REPLACE_RETRY_MS,
    SignalProjectionPublisher,
    replace_atomic_windows_retry,
)
from .coverage_engine.signal_projection import (
    projection_path as legacy_projection_path,
)

__all__ = [
    "AI_SWITCH",
    "IMPORT_EMAIL_MAX_BODY",
    "IMPORT_MAX_BODY",
    "PAGE_PATHS",
    "REPLY_HEADERS",
    "CoverageScopeProvider",
    "FreshnessCheck",
    "ProjectionResult",
    "SignalHost",
    "ai_environ",
    "divert",
    "other_method",
    "reconcile_coverage_projection",
    "reply_headers",
    "running",
    "strip_vendor_email_rows",
]

API_PREFIX = "/signal/api/"
PAGE_PATHS = frozenset({"/signal", "/signal/"})
MAX_QUERY = 512  # decoded characters
MAX_RAW_QUERY = 2048  # as sent; holds 100 four-byte characters percent-encoded
MAX_BODY = 64 * 1024
IMPORT_MAX_BODY = fetch.MAX_BYTES
IMPORT_EMAIL_MAX_BODY = 2 * 1024 * 1024
_IMPORT_PATH = re.compile(r"/signal/api/sources/[0-9]{1,18}/import")
_IMPORT_EMAIL_PATH = re.compile(r"/signal/api/sources/[0-9]{1,18}/import-email", re.ASCII)
TICK = 60.0  # seconds between two passes of the loop
STOP_SECONDS = 5.0  # how long shutdown waits for a pass in flight (the thread is a daemon)
AI_SWITCH = "CREDIT_OS_SIGNAL_AI"
# A reply is data: it may load nothing, run nothing and be framed nowhere.
REPLY_HEADERS: Mapping[str, str] = MappingProxyType(
    {
        "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
        "X-Frame-Options": "DENY",
    }
)
_BODY_RULES = frozenset({"GET", "POST", "DELETE"})  # the methods the route table has routes for
_QUERY = re.compile(r"[\x21-\x7e]*")
_NO_ENVIRONMENT: Mapping[str, str] = MappingProxyType({})
log = logging.getLogger(__name__)


class _AccountHandler(Protocol):
    account: Account | None


def ai_environ(environ: Mapping[str, str]) -> Mapping[str, str]:
    """The environment the hosted loop's AI gate reads: `environ` itself when it sets
    ``CREDIT_OS_SIGNAL_AI`` to exactly ``1``, else an empty one that cannot be written to."""
    return environ if environ.get(AI_SWITCH) == "1" else _NO_ENVIRONMENT


@dataclass(frozen=True)
class FreshnessCheck:
    """Bounded read-only freshness check outcome against Signal's `meta` table."""

    fresh: bool
    store_id: str | None
    policy_epoch: int | None
    signal_generation: int | None
    timed_out: bool = False


@dataclass(frozen=True)
class ProjectionResult:
    """Outcome of reconciling a Coverage Signal projection against live Signal."""

    signal_state: str
    projection: dict[str, Any]
    refreshed: bool = False


_PUBLISH_ERRORS = (TimeoutError, OSError, sqlite3.Error, store.StoreError, ValueError, TypeError)
_PROJECTION_SQL = (
    "SELECT s.id, s.source_id, s.title, s.link, s.summary, s.published_at, s.category,"
    " s.display_only_url, s.fetch_eligible, src.name AS source_name, src.kind AS source_kind,"
    " src.shared_excerpt_permitted, src.ai_permitted, a.outcome AS ai_outcome, a.why AS ai_why"
    " FROM stories s JOIN sources src ON src.id = s.source_id"
    " LEFT JOIN story_ai a ON a.story_id = s.id"
    " WHERE src.state = 'approved' AND src.kind != 'market'"
)
_Result = TypeVar("_Result")


def strip_vendor_email_rows(projection: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy of `projection` with all `vendor_email` stories removed."""
    cleaned = dict(projection)
    stories = projection.get("stories")
    if isinstance(stories, list):
        cleaned["stories"] = [
            row
            for row in stories
            if not (isinstance(row, Mapping) and row.get("kind") == store.VENDOR_EMAIL)
        ]
    cleaned["hasVendorEmail"] = False
    return cleaned


def _strict_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _open_readonly_db(db_path: Path) -> sqlite3.Connection | None:
    if not db_path.is_file():
        return None
    db = sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True, timeout=0.2)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only = ON")
    except Exception:
        db.close()
        raise
    return db


def _read_meta_map(db: sqlite3.Connection) -> dict[str, str]:
    sql = (
        "SELECT key, value FROM meta WHERE key IN ('store_id', 'signal_generation', 'policy_epoch')"
    )
    return {str(row[0]): str(row[1]) for row in db.execute(sql).fetchall()}


def _read_meta_freshness(db_path: Path) -> tuple[str | None, int | None, int | None] | None:
    if (db := _open_readonly_db(db_path)) is None:
        return None
    with closing(db):
        meta_values = _read_meta_map(db)
    epoch, generation = meta_values.get("policy_epoch"), meta_values.get("signal_generation")
    return (
        meta_values.get("store_id"),
        int(epoch) if epoch is not None else None,
        int(generation) if generation is not None else None,
    )


def _fresh_keys(projection: Mapping[str, Any]) -> tuple[str, int, int] | None:
    store_id = projection.get("storeId")
    policy_epoch = _strict_int(projection.get("policyEpoch"))
    signal_generation = _strict_int(projection.get("signalGeneration"))
    if isinstance(store_id, str) and policy_epoch is not None and signal_generation is not None:
        return store_id, policy_epoch, signal_generation
    return None


def _project_story(row: sqlite3.Row) -> dict[str, Any]:
    kind = str(row["source_kind"])
    is_vendor = kind == store.VENDOR_EMAIL
    excerpt_permitted = bool(row["shared_excerpt_permitted"])
    ai_permitted = bool(row["ai_permitted"])
    title_only = is_vendor and not (excerpt_permitted and ai_permitted)
    ai_ok = row["ai_outcome"] == "written" and row["ai_why"] is not None and ai_permitted
    why = (
        str(row["ai_why"])
        if (ai_ok and (kind in store.KINDS or is_vendor) and not title_only)
        else None
    )
    return {
        "id": str(row["id"]),
        "sourceId": str(row["source_id"]),
        "sourceName": str(row["source_name"]),
        "kind": kind,
        "title": str(row["title"]),
        "summary": "" if title_only else str(row["summary"]),
        "why": why,
        "link": "" if is_vendor else str(row["link"]),
        "displayOnlyUrl": row["display_only_url"],
        "fetchEligible": False if is_vendor else bool(row["fetch_eligible"]),
        "publishedAt": str(row["published_at"]),
        "category": row["category"],
    }


def _has_vendor_rows(projection: Mapping[str, Any]) -> bool:
    stories = projection.get("stories")
    return isinstance(stories, list) and any(
        isinstance(row, Mapping) and row.get("kind") == store.VENDOR_EMAIL for row in stories
    )


def _existing_projection_current(
    projection_path: Path,
    candidate: Mapping[str, Any],
    policy_epoch: int,
    signal_generation: int,
) -> dict[str, Any] | None:
    if not projection_path.is_file():
        return None
    try:
        existing = json.loads(projection_path.read_text(encoding="utf-8"))
        if not isinstance(existing, dict):
            return None
        existing_gen = _strict_int(existing.get("signalGeneration"))
        existing_epoch = _strict_int(existing.get("policyEpoch"))
        if (
            existing_gen is None
            or existing_epoch is None
            or not isinstance(existing.get("stories"), list)
            or not isinstance(existing.get("issuers"), list)
        ):
            return None
        if (
            existing.get("storeId") == candidate["storeId"]
            and existing.get("hasVendorEmail") is candidate["hasVendorEmail"]
            and _has_vendor_rows(existing) == candidate["hasVendorEmail"]
            and existing_epoch == policy_epoch
            and existing_gen == signal_generation
            and (not candidate["hasVendorEmail"] or existing["stories"] == candidate["stories"])
        ):
            return existing
    except (OSError, ValueError, TypeError) as exc:
        log.warning("ignoring unreadable Coverage Signal projection: %s", exc)
    return None


def _write_projection_atomic(
    projection_path: Path,
    candidate: Mapping[str, Any],
    *,
    max_retry_ms: int = WINDOWS_REPLACE_RETRY_MS,
) -> None:
    """Publish one complete projection, retrying briefly on a sharing violation."""
    projection_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = projection_path.with_name(f".{projection_path.name}.{uuid4().hex}.tmp")
    try:
        temp_path.write_text(json.dumps(candidate, ensure_ascii=False), encoding="utf-8")
        replace_atomic_windows_retry(temp_path, projection_path, max_retry_ms=max_retry_ms)
    finally:
        temp_path.unlink(missing_ok=True)


class _DaemonPool:
    """Bounded daemon worker pool that skips cancelled queued futures."""

    def __init__(self, max_workers: int = 2, prefix: str = "sig") -> None:
        self._max_workers = max_workers
        self._prefix = prefix
        self._tasks: queue.SimpleQueue[
            tuple[Future[Any], Callable[..., Any], tuple[Any, ...]] | None
        ] = queue.SimpleQueue()
        self._lock = threading.Lock()
        self._threads: list[threading.Thread] = []
        self._closed = False

    def submit(self, fn: Callable[..., _Result], *args: Any) -> Future[_Result]:
        future: Future[_Result] = Future()
        with self._lock:
            if self._closed:
                raise RuntimeError("cannot schedule new futures after shutdown")
            if len(self._threads) < self._max_workers:
                name = f"{self._prefix}-{len(self._threads)}"
                worker = threading.Thread(target=self._worker, name=name, daemon=True)
                self._threads.append(worker)
                worker.start()
            self._tasks.put((future, fn, args))
        return future

    def _worker(self) -> None:
        while (item := self._tasks.get()) is not None:
            future, fn, args = item
            if not future.set_running_or_notify_cancel():
                continue
            try:
                result = fn(*args)
            except Exception as exc:
                log.debug("Signal worker task failed", exc_info=True)
                future.set_exception(exc)
            else:
                future.set_result(result)
            finally:
                if not future.done():
                    future.set_exception(RuntimeError("worker task aborted"))

    def shutdown(self, wait: bool = True, *, cancel_futures: bool = False) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            threads = list(self._threads)
            if cancel_futures:
                while True:
                    try:
                        item = self._tasks.get_nowait()
                    except queue.Empty:
                        break
                    if item is not None:
                        item[0].cancel()
            for _ in threads:
                self._tasks.put(None)
        if wait:
            for thread in threads:
                thread.join()


def _coverage_scope(scope_kind: str, scope_ref: str) -> dict[str, object] | None:
    if scope_kind in briefings.PUBLIC_SCOPES:
        return {"kind": "all"}
    if scope_kind in ("shared_watchlist", "private_watchlist"):
        return {"kind": "watchlist", "watchlistId": scope_ref}
    if scope_kind == "shared_portfolio":
        return {"kind": "portfolio", "key": scope_ref, "portfolioScope": "standing"}
    if scope_kind == "private_fund" and (p := briefings.parse_private_fund_ref(scope_ref)):
        return {"kind": "portfolio", "key": p[1], "portfolioScope": "run", "runFolder": p[0]}
    return None


_WL_UNAVAILABLE = (
    account_store.StoreError,
    watchlists.WatchlistError,
    sqlite3.Error,
    OSError,
    ValueError,
)


class CoverageScopeProvider:
    """ScopeProvider delegating to the real Coverage PR 2D CoverageAuthorizer."""

    def __init__(
        self,
        wl: watchlists.WatchlistStore | None,
        pf: reference_portfolios.Store | None,
        owners: Callable[[str], int | None] | None = None,
        watchlist_issuers: Callable[[Principal, Mapping[str, Any]], tuple[str, ...]] | None = None,
    ) -> None:
        self._authorizer, self._wl, self._pf = CoverageAuthorizer(wl, owners), wl, pf
        self._watchlist_issuers = watchlist_issuers

    def _get_wl(
        self, p: ScopePrincipal, ref: str, *, strict: bool = False
    ) -> dict[str, Any] | None:
        if not self._wl or p.account is None or p.mode == "preview" or not ref:
            return None
        try:
            return self._wl.get(p.account, ref)
        except (watchlists.Missing, watchlists.Forbidden):
            return None
        except _WL_UNAVAILABLE as error:
            log.warning("watchlist read failed for %s: %s", ref, error)
            if strict:
                raise briefings.ScopeResolutionError("watchlist unavailable") from error
            return None

    def _authorize_scope(self, principal: ScopePrincipal, cov: dict[str, object]) -> bool:
        try:
            self._authorizer.authorize_scope(Principal(principal.account, principal.mode), cov)
        except (AuthzDenied, watchlists.Forbidden):
            return False
        except _WL_UNAVAILABLE as error:
            log.warning("scope authorization failed: %s", error)
            raise briefings.ScopeResolutionError("watchlist unavailable") from error
        return True

    def _has_standing_portfolio(self, key: str) -> bool:
        if self._pf is None or not key:
            return False
        if reference_portfolios._is_link(self._pf.root):
            log.warning("linked portfolio store root rejected")
            raise briefings.ScopeResolutionError("portfolio unavailable")
        try:
            return key in set(self._pf.keys())
        except (reference_portfolios.StoreError, OSError, ValueError) as error:
            log.warning("portfolio keys failed for %s: %s", key, error)
            raise briefings.ScopeResolutionError("portfolio unavailable") from error

    def can_read(self, principal: ScopePrincipal, scope_kind: str, scope_ref: str) -> bool:
        cov = _coverage_scope(scope_kind, scope_ref)
        if (
            not briefings.principal_active(principal)
            or cov is None
            or not self._authorize_scope(principal, cov)
        ):
            return False
        if scope_kind in briefings.PUBLIC_SCOPES:
            return briefings.valid_public_ref(scope_kind, scope_ref)
        if scope_kind == "shared_watchlist":
            wl = self._get_wl(principal, scope_ref, strict=True)
            return wl is not None and wl["shared"] is True
        if scope_kind == "private_watchlist":
            wl, acct = self._get_wl(principal, scope_ref, strict=True), principal.account
            return wl is not None and acct is not None and wl["ownerId"] == acct.id
        return scope_kind != "shared_portfolio" or self._has_standing_portfolio(scope_ref)

    def _portfolio_issuers(
        self, pf_store: reference_portfolios.Store, key: str, *, strict: bool
    ) -> tuple[str, ...] | None:
        try:
            pos = pf_store.load(key).positions
        except reference_portfolios.NotStored:
            return None
        except (reference_portfolios.StoreError, OSError, ValueError) as error:
            log.warning("portfolio read failed for %s: %s", key, error)
            if strict:
                raise briefings.ScopeResolutionError("portfolio unavailable") from error
            return ()
        return tuple(dict.fromkeys(t for p in pos for t in (p.borrower, p.ticker) if t))

    def resolve_issuers_strict(
        self, principal: ScopePrincipal, scope_kind: str, scope_ref: str
    ) -> tuple[str, ...] | None:
        return self.resolve_issuers(principal, scope_kind, scope_ref, strict=True)

    def _private_fund_issuers(self, scope_ref: str, *, strict: bool) -> tuple[str, ...]:
        if self._pf is None or (parsed := briefings.parse_private_fund_ref(scope_ref)) is None:
            return ()
        run_folder, key = parsed
        runs_dir = self._pf.root / "runs"
        if reference_portfolios._is_link(runs_dir):
            log.warning("linked portfolio runs directory rejected")
            if strict:
                raise briefings.ScopeResolutionError("portfolio unavailable")
            return ()
        run_root = runs_dir / run_folder
        if not run_root.resolve(strict=False).is_relative_to(runs_dir.resolve(strict=False)):
            return ()
        return (
            self._portfolio_issuers(reference_portfolios.Store(run_root), key, strict=strict) or ()
        )

    def _resolve_portfolio_scope(
        self, scope_kind: str, scope_ref: str, *, strict: bool
    ) -> tuple[str, ...]:
        if self._pf is None:
            return ()
        if reference_portfolios._is_link(self._pf.root):
            log.warning("linked portfolio store root rejected")
            if strict:
                raise briefings.ScopeResolutionError("portfolio unavailable")
            return ()
        if scope_kind == "private_fund":
            return self._private_fund_issuers(scope_ref, strict=strict)
        return self._portfolio_issuers(self._pf, scope_ref, strict=strict) or ()

    def _resolve_watchlist_issuers(
        self, principal: ScopePrincipal, watchlist: Mapping[str, Any], *, strict: bool
    ) -> tuple[str, ...] | None:
        try:
            if self._watchlist_issuers is not None:
                coverage_principal = Principal(principal.account, principal.mode)
                return self._watchlist_issuers(coverage_principal, watchlist)
            if watchlist["kind"] != "instruments":
                return tuple(str(item) for item in watchlist["items"])
        except (OSError, ValueError, SnapshotExpired) as error:
            log.warning("briefing watchlist issuer resolution failed: %s", type(error).__name__)
            if strict:
                raise briefings.ScopeResolutionError("watchlist issuers unavailable") from error
            return None
        if strict:
            raise briefings.ScopeResolutionError("watchlist issuers unavailable")
        return None

    def resolve_issuers(
        self,
        principal: ScopePrincipal,
        scope_kind: str,
        scope_ref: str,
        *,
        strict: bool = False,
    ) -> tuple[str, ...] | None:
        if not self.can_read(principal, scope_kind, scope_ref):
            return None
        if scope_kind in ("desk_all", "market"):
            return ()
        if scope_kind == "public_issuer":
            return (scope_ref,)
        if scope_kind in ("shared_watchlist", "private_watchlist"):
            wl = self._get_wl(principal, scope_ref, strict=strict)
            return (
                None
                if wl is None
                else self._resolve_watchlist_issuers(principal, wl, strict=strict)
            )
        return self._resolve_portfolio_scope(scope_kind, scope_ref, strict=strict)


def _default_web_search_factory(
    ai_env: Mapping[str, str],
) -> Callable[[date], websearch.WebSearchClient]:
    def _build(today: date) -> websearch.WebSearchClient:
        return websearch.WebSearchClient(
            weblookup.Runtime(env=ai_env),
            today,
            max_searches=ai_briefing.MAX_BRIEFING_WEB_SEARCHES,
            follow_redirects=False,  # one budget slot covers one provider request
        )

    return _build


class _HostOptions(TypedDict, total=False):
    publish_vendor_to_coverage: bool
    watchlist_store: watchlists.WatchlistStore | None
    watchlist_issuers: Callable[[Principal, Mapping[str, Any]], tuple[str, ...]] | None
    portfolio_store: reference_portfolios.Store | None
    run_owner_lookup: Callable[[str], int | None] | None
    principal_lookup: ai_briefing.PrincipalLookup | None
    web_search: Any | None
    web_search_factory: Callable[[date], Any] | None
    local_user_id: int | None


class SignalHost:
    """Signal as the application hosts it: the one background loop, over the store under `root`
    (``loop.root``).

    `environ` is the launching environment. Whether the loop's AI gate may read it is decided
    here, once (``ai_environ``): a process started without the switch stays off until it is
    started again. Building a host starts no jobs."""

    def __init__(
        self,
        root: Path,
        *,
        environ: Mapping[str, str],
        library: Callable[[], Sequence[Any]] | None = None,
        projection_path: Path | None = None,
        on_pass_hook: Callable[[], None] | None = None,
        **options: Unpack[_HostOptions],
    ) -> None:
        if projection_path is not None and projection_path.resolve(
            strict=False
        ) == legacy_projection_path(root).resolve(strict=False):
            raise ValueError(
                "Coverage projection_path must differ from the legacy Signal projection"
            )
        self.publisher = SignalProjectionPublisher(root)
        self._library = library
        self._on_pass_hook = on_pass_hook
        ai_env = ai_environ(environ)
        self.projection_path = projection_path
        self._local_user_id = options.get("local_user_id")
        self.publish_vendor_to_coverage = options.get("publish_vendor_to_coverage", False)
        pf = (
            options["portfolio_store"]
            if "portfolio_store" in options
            else reference_portfolios.Store(Layout(root).engine / "reference_portfolios")
        )
        ws_factory = (
            options["web_search_factory"]
            if "web_search_factory" in options
            else (None if "web_search" in options else _default_web_search_factory(ai_env))
        )
        self.scope_provider = CoverageScopeProvider(
            options.get("watchlist_store"),
            pf,
            options.get("run_owner_lookup"),
            options.get("watchlist_issuers"),
        )
        self.loop = service.Loop(
            root,
            ai=ai_run.Setup(environ=ai_env),
            principal_lookup=options.get("principal_lookup"),
            scope_provider=self.scope_provider,
            web_search=options.get("web_search"),
            web_search_factory=ws_factory,
        )
        self._publish_lock = threading.Lock()
        self._executor_lock = threading.Lock()
        self._freshness_executor: _DaemonPool | None = None
        self._closed = False
        self.loop.on_pass = self._on_pass

    def publish_projection(self, library: Sequence[Any] | None = None) -> int | None:
        try:
            if library is None and self._library is not None:
                library = self._library()
            return self.publisher.publish_from_store(library if library is not None else ())
        except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, store.StoreError) as error:
            log.warning("Signal projection refresh failed (%s)", type(error).__name__)
            return None
        except Exception:
            # This projection is derived after a store change already committed, so a refresh bug
            # is logged while the original HTTP result or loop pass continues.
            log.exception("Signal projection refresh failed unexpectedly")
            return None

    def _refresh_coverage_projection(self) -> None:
        if self.projection_path is None:
            return
        try:
            self.publish_coverage_projection()
        except Exception:
            # Like the legacy projection, this is a derived refresh after committed work; preserve
            # the HTTP result or loop pass and log unexpected failures with their traceback.
            log.exception("Coverage Signal projection refresh failed unexpectedly")

    def _on_pass(self) -> None:
        self.publish_projection()
        self._refresh_coverage_projection()
        if self._on_pass_hook is not None:
            try:
                self._on_pass_hook()
            except Exception as err:  # noqa: BLE001 - fail-open: redact pass-hook errors
                error_frames(log, "Monitoring on-pass hook", err)

    def _executor(self) -> _DaemonPool:
        with self._executor_lock:
            if self._closed:
                raise RuntimeError("cannot schedule Signal freshness work after host shutdown")
            if self._freshness_executor is None:
                self._freshness_executor = _DaemonPool(max_workers=2, prefix="sig")
            return self._freshness_executor

    def close(self) -> None:
        """Cancel queued freshness work and stop the pool without waiting for active work."""
        with self._executor_lock:
            self._closed = True
            executor = self._freshness_executor
            self._freshness_executor = None
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)

    def publish_coverage_projection(self) -> dict[str, Any] | None:
        """Atomically publish Signal's Coverage projection JSON under `_publish_lock`."""
        projection_path = self.projection_path
        if projection_path is None:
            return None
        with self._publish_lock:
            db = _open_readonly_db(self.loop.root / "signal" / "signal.db")
            if db is None:
                return None
            with closing(db):
                db.execute("BEGIN")
                try:
                    meta_values = _read_meta_map(db)
                    vendor_filter = (
                        "" if self.publish_vendor_to_coverage else " AND src.kind != 'vendor_email'"
                    )
                    query = (
                        f"{_PROJECTION_SQL}{vendor_filter} ORDER BY s.published_at DESC, s.id DESC"
                    )
                    story_rows = db.execute(query).fetchall()
                    issuer_rows = db.execute(
                        "SELECT id, name, aliases FROM issuers ORDER BY id"
                    ).fetchall()
                finally:
                    db.execute("ROLLBACK")
            stories = [_project_story(row) for row in story_rows]
            signal_generation = int(meta_values.get("signal_generation", "0"))
            policy_epoch = int(meta_values.get("policy_epoch", "0"))
            candidate: dict[str, Any] = {
                "storeId": meta_values.get("store_id"),
                "signalGeneration": signal_generation,
                "policyEpoch": policy_epoch,
                "hasVendorEmail": any(story["kind"] == store.VENDOR_EMAIL for story in stories),
                "publishedAt": datetime.now(UTC).isoformat(),
                "stories": stories,
                "issuers": [
                    {"id": str(issuer_id), "name": name, "aliases": json.loads(aliases_json)}
                    for issuer_id, name, aliases_json in issuer_rows
                ],
            }
            current = _existing_projection_current(
                projection_path, candidate, policy_epoch, signal_generation
            )
            if current is not None:
                return current
            _write_projection_atomic(projection_path, candidate)
            return candidate

    def verify_projection_freshness(
        self,
        store_id: str,
        policy_epoch: int,
        signal_generation: int | None = None,
        *,
        timeout_ms: float = 200.0,
    ) -> FreshnessCheck:
        """Verify `(store_id, policy_epoch, signal_generation)` against live Signal `meta`."""
        db_path = self.loop.root / "signal" / "signal.db"
        result: tuple[str | None, int | None, int | None] | None = None
        timed_out = False
        try:
            future = self._executor().submit(_read_meta_freshness, db_path)
            result = future.result(timeout=max(timeout_ms, 1.0) / 1000.0)
        except TimeoutError:
            future.cancel()
            log.warning("Signal freshness check timed out after %.1f ms", timeout_ms)
            timed_out = True
        except (*_PUBLISH_ERRORS, RuntimeError, CancelledError) as exc:
            log.warning("Signal freshness check failed closed: %s", exc)
        if result is None:
            return FreshnessCheck(False, None, None, None, timed_out=timed_out)
        fresh = (
            result[0] == store_id
            and result[1] == policy_epoch
            and (signal_generation is None or result[2] == signal_generation)
        )
        return FreshnessCheck(fresh, *result)

    def _republish_bounded(self, deadline: float) -> dict[str, Any] | None:
        remaining_seconds = deadline - time.monotonic()
        if remaining_seconds <= 0:
            return None
        try:
            future = self._executor().submit(self.publish_coverage_projection)
            # Documented fail-closed bounded republish path: timeout/error -> stale.
            return future.result(timeout=remaining_seconds)
        except TimeoutError:
            future.cancel()
            log.warning("Signal projection republish failed closed: timed out")
            return None
        except (*_PUBLISH_ERRORS, RuntimeError, CancelledError) as exc:
            log.warning("Signal projection republish failed closed: %s", exc)
            return None

    def _projection_disallowed(self, projection: Mapping[str, Any]) -> bool:
        has_vendor_rows = _has_vendor_rows(projection)
        if has_vendor_rows and projection.get("hasVendorEmail") is not True:
            return True
        has_vendor = bool(projection.get("hasVendorEmail", False)) or has_vendor_rows
        return has_vendor and not self.publish_vendor_to_coverage

    def reconcile_projection(
        self, projection: Mapping[str, Any], *, timeout_ms: float = 200.0
    ) -> ProjectionResult:
        """Reconcile a Coverage projection; zero SQLite opens when `hasVendorEmail` is False."""
        has_vendor = bool(projection.get("hasVendorEmail", False)) or _has_vendor_rows(projection)
        if not has_vendor:
            return ProjectionResult("ok", dict(projection))
        deadline = time.monotonic() + max(timeout_ms, 1.0) / 1000.0
        keys = _fresh_keys(projection)
        if keys is None:
            return ProjectionResult("stale", strip_vendor_email_rows(projection))
        store_id, policy_epoch, signal_generation = keys
        disallowed = self._projection_disallowed(projection)
        check = self.verify_projection_freshness(
            store_id, policy_epoch, signal_generation, timeout_ms=timeout_ms
        )
        if not disallowed and check.fresh:
            return ProjectionResult("ok", dict(projection))
        if (
            not check.timed_out
            and check.store_id == store_id
            and check.policy_epoch is not None
            and self.projection_path is not None
        ):
            published = self._republish_bounded(deadline)
            if (
                isinstance(published, dict)
                and not self._projection_disallowed(published)
                and (published_keys := _fresh_keys(published)) is not None
            ):
                remaining_ms = (deadline - time.monotonic()) * 1000.0
                if (
                    remaining_ms > 0
                    and self.verify_projection_freshness(
                        *published_keys, timeout_ms=remaining_ms
                    ).fresh
                ):
                    return ProjectionResult("ok", published, refreshed=True)
        return ProjectionResult("stale", strip_vendor_email_rows(projection))

    def answer(self, handler: http_base.Handler, url: urllib.parse.SplitResult) -> Reply:
        """The reply to one request under ``/signal/api/``; a refusal is raised as ``Reply``."""
        query = url.query if handler.command == "GET" else ""
        if (
            len(query) > MAX_RAW_QUERY
            or not _QUERY.fullmatch(query)
            or len(urllib.parse.unquote(query)) > MAX_QUERY
        ):
            raise refuse(400, "the query string is not valid")
        is_import = handler.command == "POST" and _IMPORT_PATH.fullmatch(url.path) is not None
        is_email = handler.command == "POST" and _IMPORT_EMAIL_PATH.fullmatch(url.path) is not None
        account = cast(_AccountHandler, handler).account
        if is_email:
            if account is None or account.disabled:
                raise refuse(401, "sign in first")
            if account.profile_type != "admin":
                raise refuse(403, "only an Admin can do this")
        data = None if (is_import or is_email) else _body(handler)
        if data and handler.command == "POST":
            _json_object(data, required=True)  # a body that is sent is an object on every route
        raw_body = (
            (lambda: handler.sized_body(IMPORT_EMAIL_MAX_BODY))
            if is_email
            else ((lambda: handler.sized_body(IMPORT_MAX_BODY)) if is_import else _unused_raw_body)
        )
        local_id = (
            self._local_user_id
            if self._local_user_id is not None
            else getattr(handler, "local_user_id", None)
        )
        p_mode: Literal["account", "local_user"] = (
            "local_user"
            if local_id is not None and account is not None and account.id == local_id
            else "account"
        )
        request = Incoming(
            handler.command,
            url.path.removeprefix("/signal"),  # Signal's own routes start at /api/
            query,
            account,
            body=lambda: _json_object(data, required=True),
            optional_body=lambda: _json_object(data, required=False),
            raw_body=raw_body,
            scope_provider=self.scope_provider,
            principal_mode=p_mode,
        )
        reply = service.answer(self.loop.root, self.loop, request)
        if handler.command in {"POST", "DELETE"} and 200 <= reply.status < 300:
            self.publish_projection()
            self._refresh_coverage_projection()
        return reply

    def recover(self) -> None:
        """Open the local store and settle stale AI holds and interrupted runs (``ai_run.recover``).
        Recovery uses local files only. OSError naming the folder and cause when the
        store cannot be opened, so start-up stops there and not at each request."""
        try:
            db = store.open_db(self.loop.root)
            try:
                ai_run.recover(db, self.loop.ai)
            finally:
                db.close()
        except (OSError, sqlite3.Error, store.StoreError) as error:
            raise OSError(f"cannot open the store under {self.loop.root}: {error}") from error
        if self.projection_path is not None:
            self._refresh_coverage_projection()


def reconcile_coverage_projection(
    host: SignalHost | None,
    projection: Mapping[str, Any],
    *,
    timeout_ms: float = 200.0,
) -> ProjectionResult:
    """Reconcile a Coverage projection; fails closed when `host is None` and vendor rows exist."""
    has_vendor = bool(projection.get("hasVendorEmail", False)) or _has_vendor_rows(projection)
    if not has_vendor:
        return ProjectionResult("ok", dict(projection), refreshed=False)
    if host is None:
        return ProjectionResult("stale", strip_vendor_email_rows(projection), refreshed=False)
    return host.reconcile_projection(projection, timeout_ms=timeout_ms)


def _unused_raw_body() -> bytes:
    raise refuse(411, "a body needs Content-Length")


def _body(handler: http_base.Handler) -> bytes | None:
    """The bytes a POST sent, at most ``MAX_BODY``; None when the request declares no length (a
    browser's bodiless DELETE has none; a bodiless POST has 0). A GET or DELETE takes no body; a
    method the route table has no route for is left to it, its body unread."""
    if handler.command not in _BODY_RULES or handler.headers.get_all("Content-Length") is None:
        return None
    if handler.command != "POST" and handler.content_length():
        raise refuse(400, "this request takes no body")
    return handler.sized_body(MAX_BODY)


def _json_object(data: bytes | None, *, required: bool) -> dict[str, Any]:
    """`data` as the JSON object a route reads. A route that requires a body refuses a request
    with no ``Content-Length`` (411); one whose body is optional reads {} for none or no bytes."""
    if not required and not data:
        return {}
    if data is None:
        raise refuse(411, "a body needs Content-Length")
    found = http_base.json_value(data)
    if not isinstance(found, dict):
        raise refuse(400, "the request body must be a JSON object")
    return found


def _api_path(path: str) -> bool:
    """Whether `path` is under ``/signal/api/``, or is ``/signal/api`` itself (refused alike)."""
    return path.startswith(API_PREFIX) or path == API_PREFIX.rstrip("/")


def _api_target(target: str) -> bool:
    """``_api_path`` for a request target as received; one that cannot be split is not."""
    try:
        return _api_path(urllib.parse.urlsplit(target).path)
    except ValueError:
        return False


def divert(
    host: SignalHost | None, handler: http_base.Handler, url: urllib.parse.SplitResult
) -> None:
    """Raise the reply to a request under ``/signal/api/``: Signal's own, or 404 where none is
    hosted. Any other request passes."""
    if _api_path(url.path):
        if host is None:
            raise refuse(404, "not found")
        raise host.answer(handler, url)


# `host` comes second here, unlike in ``divert``: the application binds it with ``partialmethod``,
# which passes the handler (self) first.
def other_method(handler: http_base.Handler, host: SignalHost | None) -> None:
    """PUT, PATCH, HEAD and OPTIONS: under ``/signal/api/`` where Signal is hosted, what its route
    table says (405 for a listed path, else 404); anywhere else the ``http.server`` 501."""
    if host is None or not _api_target(handler.path):
        handler.send_error(501, f"Unsupported method ({handler.command!r})")
        return
    handler.serve_request(lambda url: divert(host, handler, url))


def reply_headers(host: SignalHost | None, request_line: bytes) -> Mapping[str, str]:
    """The headers every reply to the request that began with `request_line` carries besides its
    own: ``REPLY_HEADERS`` for a target under ``/signal/api/`` where Signal is hosted, none
    anywhere else. The line is the one received (``raw_requestline``), read as ``http.server``
    reads it, because that server refuses some requests before it has a path. Leading slashes are
    collapsed to one, as that server does before routing (gh-87389): ``//signal/api/me`` is
    Signal's."""
    words = request_line.decode("iso-8859-1").split()
    target = words[1] if len(words) > 1 else ""
    if target.startswith("//"):
        target = "/" + target.lstrip("/")
    hosted = host is not None and _api_target(target)
    return REPLY_HEADERS if hosted else {}


@contextmanager
def _loop_log(root: Path, worker: threading.Thread) -> Iterator[Path]:
    """Capture diagnostics from this hosted loop and its startup thread."""
    path = Layout(root).logs / "signal.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    owner = threading.get_ident()
    handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setLevel(logging.INFO)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    handler.addFilter(lambda record: record.thread in (owner, worker.ident))
    loggers = (logging.getLogger("deploy_workflow.signal"), log)
    levels = tuple(logger.level for logger in loggers)
    for logger in loggers:
        logger.addHandler(handler)
        if logger.getEffectiveLevel() > logging.INFO:
            logger.setLevel(logging.INFO)
    handler.handle(
        log.makeRecord(
            log.name,
            logging.INFO,
            __file__,
            0,
            "Signal log is available at %s",
            (path,),
            None,
        )
    )
    try:
        yield path
    finally:
        for logger, level in zip(loggers, levels, strict=True):
            logger.removeHandler(handler)
            logger.setLevel(level)
        handler.close()


@contextmanager
def running(host: SignalHost | None, tick: float = TICK, *, idle: bool = False) -> Iterator[None]:
    """Run the hosted loop for the length of the block: recovery, then a pass every `tick`
    seconds on one thread, stopped and joined on the way out; a pass still running after
    ``STOP_SECONDS`` is left to its daemon thread, with a warning. With no host, nothing."""
    if host is None:
        yield
        return
    if idle:
        with closing(host):
            host.recover()
            yield
        return
    stop = threading.Event()
    worker = threading.Thread(
        target=host.loop.run_until, args=(stop, tick), name="signal-loop", daemon=True
    )
    with _loop_log(host.loop.root, worker):
        try:
            host.recover()
            worker.start()
            try:
                yield
            finally:
                stop.set()
                worker.join(timeout=STOP_SECONDS)
                if worker.is_alive():
                    log.warning(
                        "a Signal pass was still running at shutdown; "
                        "it was left to end with the process"
                    )
        finally:
            host.close()
