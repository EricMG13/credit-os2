import json
import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any

_LOG = logging.getLogger(__name__)


def _digest(value: Any) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass
class SnapshotExpired(Exception):
    current_revision: str
    requested_revision: str


@dataclass(frozen=True)
class SnapshotKey:
    library_revision: str
    market_read_at: str | None
    market_catalog_version: int
    market_history_revision: int
    standing_store_revision: str
    run_portfolio_revisions: tuple[tuple[str, str], ...]
    signal_store_revision: str
    utc_hour: str
    caller_watchlist_revision: str
    market_history_state: tuple[bool, int, str | None, str | None] | None = None
    market_book_version: int = 0
    credit_bands_revision: str | None = None
    release_primary_deals: bool = False

    def revision_id(self) -> str:
        return _digest(asdict(self))


@dataclass(frozen=True)
class SnapshotEntry:
    revision: str
    key: SnapshotKey
    created_monotonic: float
    created_at: str
    market_history_revision: int
    payload: Any


class SnapshotRing:
    def __init__(
        self,
        max_entries: int = 8,
        ttl_seconds: float = 900.0,
        *,
        clock: Callable[[], float] = time.monotonic,
        history_revision_fn: Callable[[], int] | None = None,
        max_responses: int = 128,
    ) -> None:
        self.max_entries, self._max_responses = max_entries, max_responses
        self._clock, self._ttl = clock, ttl_seconds
        self._history_revision_fn = history_revision_fn
        self._purged_revision = 0
        self._latest_built_revision = ""
        self._lock = threading.Lock()
        self._entries: OrderedDict[str, SnapshotEntry] = OrderedDict()
        self._responses: OrderedDict[tuple[str, str, str, str], Any] = OrderedDict()

    def empty_peer(self) -> "SnapshotRing":
        """Create an independent cache that reads this ring's history revision."""

        def history_revision() -> int:
            with self._lock:
                return self._current_history()

        return SnapshotRing(
            self.max_entries,
            self._ttl,
            clock=self._clock,
            history_revision_fn=history_revision,
            max_responses=self._max_responses,
        )

    def _evict(self, revisions: set[str]) -> int:
        if self._latest_built_revision in revisions:
            self._latest_built_revision = ""
        for revision in revisions:
            del self._entries[revision]
        for key in [key for key in self._responses if key[0] in revisions]:
            del self._responses[key]
        return len(revisions)

    def _current_history(self) -> int:
        if self._history_revision_fn is None:  # no store to compare: only purge calls move it
            return self._purged_revision
        stored = int(self._history_revision_fn())
        if stored < self._purged_revision:
            # The purge hook runs after its commit and the stored revision is read under the
            # same ordering, so a lower stored value means the store went backwards (replaced).
            _LOG.warning(
                "Market history revision fell from %s to %s; the store was replaced.",
                self._purged_revision,
                stored,
            )
            self._purged_revision = stored
        return max(self._purged_revision, stored)

    def _prune(self) -> int:
        history, now = self._current_history(), self._clock()
        stale = {r for r, e in self._entries.items() if e.market_history_revision != history}
        stale.update(r for r, e in self._entries.items() if now - e.created_monotonic >= self._ttl)
        self._evict(stale)
        return history

    def _latest(self) -> str:
        return self._latest_built_revision or max(
            self._entries, key=lambda r: self._entries[r].created_monotonic, default=""
        )

    def _lookup(
        self, revision: str, history: int | None = None, *, copy: bool = True
    ) -> SnapshotEntry | None:
        current = self._prune()
        if history is not None and current != history:
            raise SnapshotExpired(self._latest(), revision)
        if (entry := self._entries.get(revision)) is not None:
            self._entries.move_to_end(revision)
        return deepcopy(entry) if copy else entry

    def get_or_build(
        self,
        key: SnapshotKey,
        builder: Callable[[], Any],
        *,
        created_at: str | None = None,
        copy: bool = True,
        adopt: bool = False,
    ) -> SnapshotEntry:
        """Return the entry for ``key``, building and storing its payload on a miss.

        With ``adopt=True`` the ring stores the builder's payload object itself instead of a
        deep copy. The caller's obligation: the builder must return a freshly built payload and
        neither retain nor mutate it (or anything it references) after this call returns.
        """
        revision, history = key.revision_id(), key.market_history_revision
        with self._lock:
            if (entry := self._lookup(revision, history, copy=copy)) is not None:
                return entry
        payload = builder()
        with self._lock:
            if (entry := self._lookup(revision, history, copy=copy)) is not None:
                return entry
            stamp = created_at or datetime.now(UTC).isoformat()
            entry = SnapshotEntry(
                revision,
                key,
                self._clock(),
                stamp,
                history,
                payload if adopt else deepcopy(payload),
            )
            self._entries[revision] = entry
            self._latest_built_revision = revision
            if len(self._entries) > self.max_entries:
                self._evict({next(iter(self._entries))})
            return deepcopy(entry) if copy else entry

    def get(
        self, revision: str, *, current_revision: str | None = None, copy: bool = True
    ) -> SnapshotEntry:
        with self._lock:
            if (entry := self._lookup(revision, copy=copy)) is None:
                raise SnapshotExpired(self._latest() or current_revision or "", revision)
            return entry

    def is_live(self, revision: str, created_at: str) -> bool:
        with self._lock:
            self._prune()
            entry = self._entries.get(revision)
            return entry is not None and entry.created_at == created_at

    def on_market_history_purged(self, new_revision: int) -> int:
        with self._lock:
            self._purged_revision = max(self._purged_revision, new_revision)
            floor = self._purged_revision
            return self._evict(
                {r for r, e in self._entries.items() if e.market_history_revision < floor}
            )

    def latest_revision(self) -> str:
        with self._lock:
            self._prune()
            return self._latest()

    def put_response(
        self,
        revision: str,
        caller_principal_key: str,
        endpoint_name: str,
        normalized_payload: Any,
        response: Any,
    ) -> None:
        key = (revision, caller_principal_key, endpoint_name, _digest(normalized_payload))
        with self._lock:
            self._prune()
            if revision in self._entries:
                stored = response if isinstance(response, bytes) else deepcopy(response)
                self._responses[key] = stored
                self._responses.move_to_end(key)
                if len(self._responses) > self._max_responses:
                    self._responses.popitem(last=False)

    def get_response(
        self, revision: str, caller_principal_key: str, endpoint_name: str, normalized_payload: Any
    ) -> Any | None:
        key = (revision, caller_principal_key, endpoint_name, _digest(normalized_payload))
        with self._lock:
            self._prune()
            if key in self._responses:
                self._responses.move_to_end(key)
                cached = self._responses[key]
                return cached if isinstance(cached, bytes) else deepcopy(cached)
            return None
