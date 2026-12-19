"""Where the AI pass is wired in: what the service and the command line give it, and its two jobs.

``Setup`` holds the launching environment, the rulings folder, the factory that builds the live
adapter and the clock the ledger reads. ``session`` builds a model only while ``ai_gate.status``
says the pass is on (not off, not at its cap), and closes it after the job; otherwise it yields None
and nothing is built, so with no ruling, cap or key the service runs exactly as before. The model is
built once per job, but every call the job makes checks the whole gate again first (``ai_call.call``
with ``Setup.guard``), so a precondition lost during a job ends it. The jobs: ``story_pass``
(``ai_pass.run``) and ``digest_pass`` (``digests.run_due`` with ``ai_digest.Writer`` while on,
without it otherwise).
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TypedDict, Unpack

from deploy_workflow.model.adapter import LIVE_RULINGS_ROOT
from deploy_workflow.signal import (
    ai_briefing,
    ai_call,
    ai_digest,
    ai_gate,
    ai_ledger,
    ai_pass,
    briefings,
    digests,
)
from deploy_workflow.signal.store import _utc_text, _write_transaction


def live_model(config_id: str, ruling: Path) -> ai_call.Model:
    """The project's live adapter for `config_id` (the GitHub Copilot one); building it runs the
    adapter's own ruling check first. Imported here only, when the pass is on."""
    from deploy_workflow.model.configs import CONFIGS
    from deploy_workflow.model.copilot_adapter import CopilotAdapter
    from deploy_workflow.model.turn import ModelSpec

    chosen = CONFIGS[config_id]
    spec = ModelSpec(chosen.config_id, chosen.provider, chosen.model, chosen.effort)
    return CopilotAdapter(spec, ruling)


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Setup:
    environ: Mapping[str, str] = field(default_factory=lambda: os.environ)
    rulings_root: Path = LIVE_RULINGS_ROOT
    factory: ai_call.ModelFactory = live_model
    clock: Callable[[], datetime] = utc_now  # read when a call is reserved, settled or expired

    @property
    def guard(self) -> ai_call.Guard:
        return ai_call.Guard(self.environ, self.rulings_root, self.clock)


def status(
    db: sqlite3.Connection, now: datetime, setup: Setup, purpose: str | None = None
) -> ai_gate.Status:
    return ai_gate.status(db, now, setup.environ, setup.rulings_root, purpose=purpose)


def shown_status(db: sqlite3.Connection, now: datetime, setup: Setup) -> ai_gate.Status:
    """The status pages show (``ai_gate.shown_status``): off when a setting cannot be read."""
    return ai_gate.shown_status(db, now, setup.environ, setup.rulings_root)


@dataclass(frozen=True)
class Job:
    """One job's model and the guard every one of its calls is checked against."""

    model: ai_call.Model
    guard: ai_call.Guard


@contextmanager
def session(
    db: sqlite3.Connection, now: datetime, setup: Setup, purpose: str = "stories"
) -> Iterator[Job | None]:
    """The model for one job while the pass is on, else None. When the job ends the model is
    closed (the adapter's exchanges are torn down) and the exchange homes its calls caused are
    removed (``ai_call.remove_homes``)."""
    ai_ledger.expire(db, setup.clock())
    held = status(db, now, setup, purpose=purpose)
    if held.state != "on" or held.gate.config_id is None or held.gate.ruling is None:
        yield None
        return
    job = Job(setup.factory(held.gate.config_id, held.gate.ruling), setup.guard)
    try:
        yield job
    finally:
        close = getattr(job.model, "close", None)
        try:
            if callable(close):
                close()
        finally:
            ai_call.remove_homes(job.guard)


def _usage_settled(usage: sqlite3.Row | None) -> bool:
    if usage is None:
        return False
    status = str(usage["status"])
    outcome = str(usage["outcome"])
    return status == "settled" and not outcome.startswith(("not_sent:", "sent_known:"))


def _briefing_failure(usage: sqlite3.Row | None) -> tuple[str, str] | None:
    if usage is not None and str(usage["status"]) == "open":
        return None
    if _usage_settled(usage):
        return "failed_unrecorded", "INTERRUPTED_AFTER_SETTLEMENT"
    if (
        usage is not None
        and str(usage["status"]) == "unknown"
        and str(usage["outcome"]) != "never settled"
    ):
        return "failed_interrupted", "INTERRUPTED_UNKNOWN_SETTLEMENT"
    return "failed_interrupted", "INTERRUPTED_BEFORE_SETTLEMENT"


def recover_briefing_claims(db: sqlite3.Connection, cutoff: datetime, now: datetime) -> int:
    """Record stale claimed ``briefing_runs`` older than ``cutoff`` as unrecorded or interrupted."""
    cutoff_text = _utc_text(cutoff)
    finished_text = _utc_text(now)
    updated = 0
    with _write_transaction(db):
        has_table = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='briefing_runs'"
        ).fetchone()
        if has_table is None:
            return 0
        rows = db.execute(
            "SELECT id, ai_usage_id FROM briefing_runs"
            " WHERE status = 'claimed' AND claimed_at IS NOT NULL AND claimed_at < ?",
            (cutoff_text,),
        ).fetchall()
        for row in rows:
            usage_id = row["ai_usage_id"]
            usage = (
                db.execute(
                    "SELECT status, outcome, reserved_at FROM ai_usage WHERE id = ?", (usage_id,)
                ).fetchone()
                if usage_id is not None
                else None
            )
            if usage is not None and usage["reserved_at"] >= cutoff_text:
                continue
            failure = _briefing_failure(usage)
            if failure is None:
                continue
            new_status, error_code = failure
            db.execute(
                "UPDATE briefing_runs SET status = ?, error_code = ?, finished_at = ? WHERE id = ?",
                (new_status, error_code, finished_text, int(row["id"])),
            )
            updated += 1
    return updated


def recover(db: sqlite3.Connection, setup: Setup) -> tuple[int, int]:
    """What a process does as it starts (the application hosting Signal, ``signal ai pass``): every
    open reservation older than the adapter's own bound on a call (``ai_ledger.CALL_BOUND``) is
    settled as unknown at its full hold, which switches the pass off; every digest or briefing run
    claimed before then with no result is recorded as failed. Younger ones are left: another
    process may own them. (reservations settled, runs recorded)."""
    now = setup.clock()
    cutoff = now - ai_ledger.CALL_BOUND
    with _write_transaction(db):
        held = ai_ledger.expire(db, now, ai_ledger.CALL_BOUND)
        recovered = digests.recover_claims(db, cutoff, now) + recover_briefing_claims(
            db, cutoff, now
        )
    return held, recovered


def story_pass(db: sqlite3.Connection, now: datetime, setup: Setup) -> ai_pass.Report | None:
    """One pass over the new stories; None when the pass is not on."""
    with session(db, now, setup) as job:
        return None if job is None else ai_pass.run(db, job.model, job.guard, now)


class DigestsLeftDue(RuntimeError):
    """A pass left digests due by a fault (a busy database before anything was sent, or a call the
    adapter did not send), or holds digests whose claim it could not release (a busy database after
    a paid call: not due again, the claim is held until older than ``ai_ledger.CALL_BOUND``, when
    the next pass or the digest's "Run once now" records it as unrecorded); digests left waiting
    for a limit or a refusal are not a fault."""


class _CappedWriter:
    """The digest writer while the AI pass is capped: it can make no call, so a digest with
    stories in scope waits unchanged (``blocked``: nothing is closed, no period is ended with its
    stories unwritten, ``api_settings._run_digest``); a digest with none still closes as it does."""

    CAPPED = "the AI pass is at its cap, so the digest waits; nothing was changed"

    def __init__(self, clock: Callable[[], datetime]) -> None:
        self.stopped: str | None = self.CAPPED
        self._clock = clock

    def blocked(self, owner: str) -> digests.WriterFailed:
        return digests.WriterFailed(self.CAPPED, again=True)

    def clock(self) -> datetime:
        return self._clock()

    def draft(self, scope: digests.Scope) -> object:
        raise digests.WriterFailed(self.CAPPED, again=True)

    def store(
        self, db: sqlite3.Connection, scope: digests.Scope, draft: object, now: datetime
    ) -> int:
        raise digests.WriterFailed(self.CAPPED, again=True)


def digest_pass(
    db: sqlite3.Connection, now: datetime, setup: Setup
) -> list[tuple[int, digests.Run]]:
    """The due digests, with the AI pass's writer while it is on. DigestsLeftDue when the pass
    left any due for the next tick or holds any claim, so the loop's digest error says so."""
    with session(db, now, setup, purpose="digest") as job:
        writer: digests.Writer | None = (
            None if job is None else ai_digest.Writer(db, job.model, job.guard, now)
        )
        if job is None and status(db, now, setup, purpose="digest").state == "capped":
            writer = _CappedWriter(setup.clock)
        ran = digests.run_due(db, now, writer, recovery_at=setup.clock())
    said = []
    if ran.left_due:
        said.append(f"{len(ran.left_due)} digests were left due for the next tick")
    if ran.held:
        said.append(f"{len(ran.held)} digests hold their claim (not due again; see the log)")
    if said:
        raise DigestsLeftDue("; ".join(said))
    return list(ran)


class BriefingOptions(TypedDict, total=False):
    principal_lookup: ai_briefing.PrincipalLookup | None
    scope_provider: briefings.ScopeProvider | None
    web_search: object | None
    web_search_factory: Callable[[date], object] | None
    nonce: Callable[[], str] | None


def briefing_pass(
    db: sqlite3.Connection,
    now: datetime,
    setup: Setup,
    **options: Unpack[BriefingOptions],
) -> list[ai_briefing.RunResult]:
    """Run queued briefings when the briefing gate is on and a principal lookup is supplied."""
    principal_lookup = options.get("principal_lookup")
    if principal_lookup is None:
        return []
    now_clk = setup.clock()
    with _write_transaction(db):
        ai_ledger.expire(db, now_clk, ai_ledger.CALL_BOUND)
        recover_briefing_claims(db, now_clk - ai_ledger.CALL_BOUND, now_clk)
    held = ai_gate.status(db, now, setup.environ, setup.rulings_root, purpose="briefing")
    if held.state != "on":
        return []
    with session(db, now, setup, purpose="briefing") as job:
        if job is None:
            return []
        return ai_briefing.run_queued(
            db,
            job.model,
            job.guard,
            now,
            principal_lookup=principal_lookup,
            scope_provider=options.get("scope_provider"),
            web_search=options.get("web_search"),
            web_search_factory=options.get("web_search_factory"),
            nonce=options.get("nonce"),
        )
