import json
import logging
import os
import sqlite3
import tempfile
import threading
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import CancelledError as _Cancel
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from random import SystemRandom
from time import monotonic, sleep
from typing import Any, Literal, NotRequired, TypedDict, Unpack

from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.signal import issuer_view, issuers
from react_frontend import market

PROJECTION_RELATIVE_PATH = Path("_engine") / "coverage_signal_projection.json"
CALLER_DEADLINE_SECONDS = 0.250
INTERNAL_WAIT_CAP_SECONDS = 0.200
SIGNAL_STATES = frozenset({"ok", "empty", "stale", "locked", "disconnected", "disabled"})
WINDOWS_REPLACE_RETRY_MS = 1500
type _State = Literal["ok", "empty", "stale", "locked", "disconnected", "disabled"]
type _Payload = Mapping[str, Any]
type _Load = Callable[[Path], SignalProjection | None] | None
_LOG = logging.getLogger(__name__)
_READ_ERRORS = (OSError, ValueError, TypeError, AttributeError, KeyError, RecursionError, _Cancel)
_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS: dict[Path, threading.Lock] = {}
_RESERVED: dict[Path, int] = {}
_PUBLISHED: dict[Path, int] = {}
_RETRY_JITTER = SystemRandom()


def replace_atomic_windows_retry(
    source: str | Path, target: Path, *, max_retry_ms: int = WINDOWS_REPLACE_RETRY_MS
) -> None:
    """Atomically replace a file with bounded retries on Windows access and sharing errors."""
    deadline = monotonic() + max_retry_ms / 1000.0
    backoff = 0.01
    max_attempts = 100
    for attempt in range(1, max_attempts + 1):
        try:
            os.replace(source, target)
            return
        except PermissionError as exc:
            # ERROR_ACCESS_DENIED, ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION.
            if getattr(exc, "winerror", None) not in (5, 32, 33):
                raise
            remaining = deadline - monotonic()
            if attempt >= max_attempts or remaining <= 0:
                raise
            delay = min(_RETRY_JITTER.uniform(backoff / 2, backoff), remaining)
            # Retry once after a sleep clipped to the remaining budget.
            sleep(delay)
            backoff = min(backoff * 2, 0.1)


def _lock_for(path: Path) -> threading.Lock:
    path = path.resolve(strict=False)
    with _LOCKS_GUARD:
        return _PATH_LOCKS.setdefault(path, threading.Lock())


def projection_path(root: Path) -> Path:
    return root / PROJECTION_RELATIVE_PATH


@dataclass(frozen=True)
class PinnedSignalIdentity:
    library_key: str
    name: str
    cik: str = ""
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class SignalProjection:
    generation: int
    published_at: str
    news_by_library_key: Mapping[str, Any]
    linked_identities: tuple[PinnedSignalIdentity, ...]
    story_count: int
    epoch: str = ""
    file_stamp: tuple[int, int] = (0, 0)  # (stamp time ns, inode); see market.stamp_time_ns


@dataclass(frozen=True)
class ProjectionReadResult:
    state: _State
    projection: SignalProjection | None
    elapsed_ms: float
    revision: str


def _read_json(path: Path) -> _Payload:
    return _read_stamped(path)[0]


def _read_stamped(path: Path) -> tuple[_Payload, tuple[int, int]]:
    """Read and stamp the same open file, using a zero stamp if the path has replaced it."""
    _refuse_links(path)
    try:
        with path.open("rb") as handle:
            status = os.fstat(handle.fileno())
            raw = json.loads(handle.read())
            current = _still_names(path, status)
    except FileNotFoundError:
        return {}, (0, 0)
    if not isinstance(raw, dict) or type(raw.get("generation")) is not int:
        raise ValueError("Invalid Signal projection generation")
    return raw, (market.stamp_time_ns(status), status.st_ino) if current else (0, 0)


def _still_names(path: Path, opened: os.stat_result) -> bool:
    """Whether `path` still names the file that was opened (same device and inode)."""
    try:
        now = os.stat(path)
    except FileNotFoundError:
        return False
    return (now.st_dev, now.st_ino) == (opened.st_dev, opened.st_ino)


def _refuse_links(path: Path) -> None:
    if path.is_symlink() or path.parent.is_symlink():
        raise OSError("Signal projection and store paths must not use symbolic links")


def _load_projection(path: Path) -> SignalProjection | None:
    raw, stamp = _read_stamped(path)
    if raw and stamp == (0, 0):
        # This file was replaced during the read. Only a fresh read can supply a projection.
        raw, stamp = _read_stamped(path)
        if raw and stamp == (0, 0):
            raise OSError("Signal projection was replaced during both read attempts")
    if not raw:
        return None
    news = raw["news"]
    links = tuple(
        PinnedSignalIdentity(**(i | {"aliases": tuple(i.get("aliases", ()))}))
        for i in raw.get("identities", ())
    )
    count = sum(i.get("count7d", 0) for i in news.values())
    epoch = raw.get("epoch", "")
    if not isinstance(epoch, str):
        raise TypeError("Invalid Signal projection epoch")
    return SignalProjection(raw["generation"], raw["publishedAt"], news, links, count, epoch, stamp)


class SignalProjectionPublisher:
    def __init__(self, root: Path) -> None:
        self._path = projection_path(Path(root))
        self._signal_db = Path(root) / "signal" / "signal.db"
        self._resolved = self._path.resolve(strict=False)
        self._lock = _lock_for(self._path)

    def _current(self) -> int:
        disk = int(_read_json(self._path).get("generation", 0))
        return max(_PUBLISHED.get(self._resolved, 0), disk)

    def next_generation(self) -> int:
        with self._lock:
            generation = 1 + max(_RESERVED.get(self._resolved, 0), self._current())
            _RESERVED[self._resolved] = generation
            return generation

    def publish_candidate(
        self, candidate_generation: int, payload: _Payload, *, published_at: str | None = None
    ) -> bool:
        with self._lock:
            if candidate_generation <= self._current():
                return False
            stamp = published_at or datetime.now(UTC).isoformat()
            data = {"news": payload.get("news", {}), "identities": payload.get("identities", [])}
            # A lost or absent file starts a new epoch; consumers treat it as a reset.
            epoch = _read_json(self._path).get("epoch")
            data.update(generation=candidate_generation, publishedAt=stamp)
            data["epoch"] = epoch if isinstance(epoch, str) and epoch else market.mint_epoch()
            self._path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self._path.parent, prefix=".cov-sig-", suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    os.fchmod(fd, 0o600)
                    json.dump(data, handle)
                    handle.flush()
                    os.fsync(handle.fileno())
                replace_atomic_windows_retry(tmp, self._path)
            except BaseException:
                Path(tmp).unlink(missing_ok=True)
                raise
            _PUBLISHED[self._resolved] = candidate_generation
            return True

    def publish_from_store(
        self, library: Sequence[Any] = (), *, now: datetime | None = None
    ) -> int | None:
        path = self._signal_db
        _refuse_links(path)
        if not path.is_file():
            return None
        generation = self.next_generation()
        at = now or datetime.now(UTC)
        with closing(sqlite3.connect(f"{path.absolute().as_uri()}?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            news = issuer_view.news_by_library_key(db, at, library)
            identities = [
                asdict(PinnedSignalIdentity(key, link.name, link.cik or "", link.aliases))
                for link in issuers.every(db)
                if (key := link.library_key) and key != issuers.UNLINKED
            ]
        payload = {"news": news, "identities": identities}
        saved = self.publish_candidate(generation, payload, published_at=at.isoformat())
        return generation if saved else None


class SignalProjectionReader:
    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(2, thread_name_prefix="coverage-projection")
        self._lock = threading.Lock()
        self._slots = threading.BoundedSemaphore(2)
        self._last_good: SignalProjection | None = None
        self._tickets = 0  # one per read, taken when it starts
        self._accepted_ticket = 0  # the ticket of the read `_last_good` came from
        self._restored = False  # `_last_good` came from a restore (`market.stale_same_epoch`)
        self._closed = False
        self._waiting: set[threading.Event] = set()
        # Thread startup can block in submit. Pay that cost before serving requests.
        started = threading.Event()
        try:
            for _ in range(2):
                self._executor.submit(started.wait)
        finally:
            started.set()

    def _submit_read(
        self, load: Callable[[Path], SignalProjection | None], path: Path
    ) -> tuple[Future[SignalProjection | None], threading.Event]:
        release_lock = threading.Lock()
        permit_released = False
        submit_failed, submitted = threading.Event(), threading.Event()

        def release_permit() -> None:
            nonlocal permit_released
            with release_lock:
                if not permit_released:
                    permit_released = True
                    self._slots.release()

        def run() -> SignalProjection | None:
            submitted.wait()
            try:
                if submit_failed.is_set():
                    return None
                return load(path)
            finally:
                release_permit()

        try:
            future = self._executor.submit(run)
        except BaseException:
            submit_failed.set()
            release_permit()
            submitted.set()
            raise
        woken = threading.Event()
        future.add_done_callback(lambda job: release_permit() if job.cancelled() else None)
        future.add_done_callback(lambda _: woken.set())
        self._waiting.add(woken)
        submitted.set()
        return future, woken

    def read(
        self, path: Path, *, enabled: bool = True, deadline_s: float = 0.25, reader_fn: _Load = None
    ) -> ProjectionReadResult:
        if not enabled:
            return ProjectionReadResult("disabled", None, 0.0, "disabled")
        t0, load = monotonic(), reader_fn or _load_projection
        expires = t0 + (deadline_s - 0.050)
        with self._lock:
            if self._closed:
                return _result("disconnected", None, t0)
            self._tickets += 1
            ticket = self._tickets
            if expires <= monotonic() or not self._slots.acquire(blocking=False):
                return _result("locked", self._last_good, t0)

            future, woken = self._submit_read(load, path)
        wait_for = max(0.0, min(INTERNAL_WAIT_CAP_SECONDS, expires - monotonic()))
        woken.wait(wait_for)
        with self._lock:
            self._waiting.discard(woken)
            closed = self._closed
        state: _State = "disconnected"
        proj = None
        if not future.done():
            future.cancel()
            state = "disconnected" if closed else "locked"
        else:
            try:
                proj = future.result()
            except _READ_ERRORS as err:
                _LOG.warning("Signal projection read failed (%s)", type(err).__name__)
        with self._lock:
            if self._closed:
                return _result("disconnected", None, t0)
            if proj is not None:
                last = self._last_good
                # A read that started before the accepted one may have opened an older file.
                # One epoch: ordered by generation; a lower generation from a fresher file is a
                # restore, and while restored a higher one from an older file is refused.
                if last is not None and (
                    ticket < self._accepted_ticket
                    or (
                        proj.epoch == last.epoch
                        and market.stale_same_epoch(
                            proj.generation,
                            proj.file_stamp,
                            last.generation,
                            last.file_stamp,
                            self._restored,
                        )
                    )
                ):
                    proj = last
                else:
                    self._accepted_ticket = ticket
                    if last is None or proj.epoch != last.epoch:
                        self._restored = False
                    elif proj.generation != last.generation:
                        self._restored = proj.generation < last.generation
                self._last_good = proj
                state = "ok" if proj.story_count or proj.news_by_library_key else "empty"
            return _result(state, self._last_good, t0)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._last_good = None
            self._executor.shutdown(wait=False, cancel_futures=True)
            for woken in self._waiting:
                woken.set()


def _result(state: _State, projection: SignalProjection | None, t0: float) -> ProjectionReadResult:
    revision = f"gen:{projection.generation}" if projection is not None else state
    state = "stale" if projection is not None and state in {"locked", "disconnected"} else state
    return ProjectionReadResult(state, projection, (monotonic() - t0) * 1_000, revision)


class _ReadOptions(TypedDict):
    signal_root: Path | None
    market_desk: market.Desk | None
    signal_reader: NotRequired[SignalProjectionReader | None]
    projection_path: NotRequired[Path | None]
    signal_enabled: NotRequired[bool]
    reader_fn: NotRequired[_Load]


def issuer_identities_with_pin(
    publication: _Payload | None, **options: Unpack[_ReadOptions]
) -> tuple[MarketIssuer, ...]:
    t0 = monotonic()
    desk = options["market_desk"]
    reader, path = options.get("signal_reader"), options.get("projection_path")
    pinned: tuple[MarketIssuer, ...] = ()
    if reader and path is not None:
        enabled, load = options.get("signal_enabled", True), options.get("reader_fn")
        budget = max(0.0, CALLER_DEADLINE_SECONDS - (monotonic() - t0))
        result = reader.read(path, enabled=enabled, deadline_s=budget, reader_fn=load)
        if result.state in {"ok", "empty"} and (proj := result.projection) is not None:
            pinned = tuple(
                MarketIssuer(i.library_key, i.name, i.cik, aliases=i.aliases)
                for i in proj.linked_identities
            )
            if desk is not None:
                left = max(0.0, CALLER_DEADLINE_SECONDS - (monotonic() - t0) - 0.025)
                desk.update_pinned_signal_identities(
                    pinned,
                    generation=proj.generation,
                    epoch=proj.epoch,
                    file_stamp=proj.file_stamp,
                    deadline_s=left,
                )
    if desk is not None:
        remaining = max(0.0, CALLER_DEADLINE_SECONDS - (monotonic() - t0) - 0.025)
        pinned = desk.pinned_signal_identities(deadline_s=remaining)
    ordered = sorted(pinned, key=lambda i: (i.key, i.name, i.cik))
    return market.issuer_identities(publication, None, pinned=ordered)
