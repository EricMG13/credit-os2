"""Explicit metered opt-in for fresh OpenChamber Credit OS2 sessions (slice 3).

This module is read-only until a session opts in. It never enables paid execution by
default: a session becomes metered only when it declares an owner-approved run via
``CREDIT_OS2_METERED=1`` in its environment together with
``CREDIT_OS2_METERED_RUN`` naming an approved run, and the upstream key is supplied by
the launcher's environment (``CREDIT_OS2_METERED_KEY``) — never by this file, the
repository, or the ledger.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class OptIn:
    """A resolved metered opt-in for a fresh session, or ``None`` when not opted in."""

    run: str
    key: str

    @property
    def enabled(self) -> bool:
        return bool(self.run.strip() and self.key.strip())


def current_opt_in(environ: Any = None) -> OptIn | None:
    """The session's metered opt-in from its environment, or ``None``.

    ``environ`` is injectable for tests; the default reads ``os.environ``. A session
    opt-in is present only when every required signal is set: the flag, the approved
    run, and a non-empty upstream key. A partial declaration is refused, not guessed.
    """
    env = os.environ if environ is None else environ
    flag = env.get("CREDIT_OS2_METERED", "")
    run = env.get("CREDIT_OS2_METERED_RUN", "")
    key = env.get("CREDIT_OS2_METERED_KEY", "")
    if flag in ("", "0"):
        return None
    if flag != "1":
        raise ValueError("CREDIT_OS2_METERED must be '1' to opt in")
    if not run.strip():
        raise ValueError("CREDIT_OS2_METERED_RUN is required when metered is enabled")
    if not key.strip():
        raise ValueError("CREDIT_OS2_METERED_KEY is required when metered is enabled")
    return OptIn(run=run.strip(), key=key.strip())


def session_identity(client: str, environment: str) -> dict[str, str]:
    """The user-visible identity a metered worker reports to its coordinator.

    Deliberately minimal: the run and role are the coordinator's row; the worker
    reports only what the coordinator can already see (client and environment), plus
    the resolved metered route, so a key or prompt never appears.
    """
    return {"client": client, "environment": environment, "metered": "responses-v1"}
