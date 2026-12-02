"""Log a repeating failure once, not on every pass.

A loop or a request path that keeps failing the same way would write one traceback per call.
`FailureStreak` keeps the failure's state on its owner (one instance per owner, never module
state): the first failure of an exception type logs its traceback at ERROR (or the level the
caller gives it), repeats of the same type log at DEBUG, a different type logs its traceback
again, and the first success after failures logs one INFO with the failed count and the first
failure's time. The lock guards the streak's own fields and the record written for them,
never the work being logged."""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime


class FailureStreak:
    def __init__(self, logger: logging.Logger) -> None:
        self._logger = logger
        self._lock = threading.Lock()
        self._type: type[BaseException] | None = None
        self._count = 0
        self._first_at: datetime | None = None

    def failed(self, error: BaseException, message: str, *, level: int = logging.ERROR) -> None:
        """Log one failure. `message` is written as given, followed by the exception type. The
        record is written under the lock so the log's order matches the streak's state."""
        with self._lock:
            new_type = type(error) is not self._type
            if self._count == 0:
                self._first_at = datetime.now(UTC)
            self._count += 1
            self._type = type(error)
            text = f"{message} ({type(error).__name__})"
            if new_type:
                self._logger.log(level, text, exc_info=error)
            else:
                self._logger.debug("%s, repeated", text)

    def succeeded(self, message: str) -> None:
        """After failures, log one INFO with their count and the first one's time; else nothing."""
        with self._lock:
            count, first_at = self._count, self._first_at
            self._type, self._count, self._first_at = None, 0, None
            if count and first_at is not None:
                self._logger.info(
                    "%s after %d failed; the first at %s.", message, count, first_at.isoformat()
                )
