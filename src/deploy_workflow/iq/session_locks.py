"""Per-session mutual-exclusion locks with reference-counted cleanup."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass

from deploy_workflow.iq import outbound


@dataclass
class _Entry:
    lock: threading.Lock
    count: int = 0


class SessionLocks:
    """Registry of per-session mutual-exclusion locks.

    Locking order: ALWAYS acquire ``locks.hold(session_id)`` BEFORE opening
    ``store.write()`` / ``BEGIN IMMEDIATE``, and exit ``store.write()`` BEFORE
    releasing ``locks.hold(session_id)``; NEVER hold across ``await``.
    """

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._entries: dict[str, _Entry] = {}

    def hold(self, session_id: str) -> AbstractContextManager[None]:
        """Validate ``session_id`` and return a context manager holding its lock."""
        if not outbound.is_session_id(session_id):
            raise ValueError("session_id is invalid")
        return self._hold(session_id)

    @contextmanager
    def _hold(self, session_id: str) -> Iterator[None]:
        entry = self._acquire(session_id)
        try:
            yield
        finally:
            self._release(session_id, entry)

    def _acquire(self, session_id: str) -> _Entry:
        with self._guard:
            entry = self._entries.get(session_id)
            if entry is None:
                entry = _Entry(lock=threading.Lock())
                self._entries[session_id] = entry
            entry.count += 1
        acquired = False
        try:
            acquired = entry.lock.acquire()
        finally:
            if not acquired:
                self._decrement(session_id, entry)
        if not acquired:
            raise RuntimeError("session lock acquire returned False")
        return entry

    def _release(self, session_id: str, entry: _Entry) -> None:
        try:
            entry.lock.release()
        finally:
            self._decrement(session_id, entry)

    def _decrement(self, session_id: str, entry: _Entry) -> None:
        with self._guard:
            entry.count -= 1
            if entry.count == 0 and self._entries.get(session_id) is entry:
                del self._entries[session_id]
