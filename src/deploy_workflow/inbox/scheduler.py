"""The scheduler: the one long-running part that turns submitted runs into filed reports.

Each poll it reaps ended runs, starts queued runs within the limits, files finished reports and
publishes run activity. A record is saved before every step that an interruption could cut short,
so a restart always finds what to do next: a run is marked running (and counted) before its
process starts, and is shown as finished only when the library lists it.

``submit`` takes an approved submission from the start page: under ``lock`` (also held by every
poll) it saves the run's record, then renames the sealed files folder to ``drops/<id>``. A record
whose folder is still missing is finished by the next poll or restart; one submission is never
two records. Records written by the earlier folder watcher still load and show in Run activity;
every run it left queued (one with no submission) is marked failed at start-up, and none of them
is ever started: only Submit on an approved summary starts a run.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import IO, Any, Literal, cast

from deploy_vii.contracts import PATHWAY_CAP_USD
from deploy_workflow import library_index
from deploy_workflow.accounts.analyst_names import (
    ANALYST_NAME_RULE,
    SUBMITTER_AT_MOST,
    is_analyst_name,
)
from deploy_workflow.context import load_context
from deploy_workflow.credit_os import library_store
from deploy_workflow.credit_os_catalogue import handoff_metrics, summary_fields
from deploy_workflow.inbox import activity, filing, layout, runs, startup
from deploy_workflow.inbox.runs import Record
from deploy_workflow.inbox.startup import StartupRefused
from deploy_workflow.inbox.teams import Config as TeamsConfig
from deploy_workflow.inbox.teams import Notifier
from deploy_workflow.model import run_lock
from deploy_workflow.owners import cpos_custom, cpos_launch
from deploy_workflow.run_start import public_sources, reference_portfolio, submissions
from deploy_workflow.run_start.submissions import Answers
from deploy_workflow.storage_core import analytics_proj, fact_publisher
from deploy_workflow.storage_core.caps import new_run_cap
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE, open_host_private
from deploy_workflow.storage_core.protocols import StoreError
from deploy_workflow.storage_core.shared_catalog import SHARED_CATALOG_FILE

__all__ = ["MAX_QUEUED", "Scheduler", "Settings", "StartupRefused"]

_TIME = "%Y-%m-%dT%H:%M:%SZ"
_REBUILD_FAILED = "the library could not be rebuilt ({}); ended runs wait for it"
_CUT_SHORT = (
    "the service stopped while starting this run; its process may still be running"
    " \N{EM DASH} check before submitting it again"
)
_OLD_WATCHER = (
    "queued by the folder watcher before the run start page replaced it;"
    " submit it again from the run start page"
)
_NO_CONTEXT = "no context.json in _engine/drops/{}; submit it again from the run page"
# ponytail: a run whose launcher writes its PID file after 60 s is cut short; a reused process ID
# after a reboot reads as alive. Both are known ceilings, not handled.
# trigger: raise or record start time if slow launchers hit the 60 s grace or PID reuse occurs.
_PID_GRACE_SECONDS = 60
_SID = re.compile(r"[0-9a-f]{32}")
_CHANGED = "the submitted documents changed before the run could start"
# Ceiling on submissions waiting for a slot: their files sit outside the uploads store limit.
MAX_QUEUED = 30
_PROJECTION_ERRORS = (
    OSError,
    ValueError,
    sqlite3.Error,
    StoreError,
    RecursionError,
    LookupError,
    TypeError,
)


@dataclass(frozen=True)
class Settings:
    root: Path
    max_running: int = 3
    max_per_day: int = 30
    poll_seconds: float = 10
    ruling: Path = startup.STANDING_RULING
    teams: TeamsConfig | None = None  # Teams cards are posted only when the service sets this
    copilot_models: Mapping[str, frozenset[str]] | None = field(default_factory=dict)
    launcher: tuple[str, ...] = (
        sys.executable,
        "-X",
        "utf8",
        "-m",
        "deploy_workflow.owners.cpos_launch",
    )
    submission_blocker: Callable[[Path, Answers, str], str] | None = None
    publish_on_start: bool = True
    host_private_dir: Path | None = None
    shared_catalog_dir: Path | None = None
    accounts_dir: Path | None = None


def _local_now() -> datetime:
    return datetime.now().astimezone()


def _stop(child: subprocess.Popen[bytes]) -> None:
    child.terminate()
    try:
        child.wait(timeout=10)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


def _lead(library: Any, run_id: str) -> str:
    """The bottom line the library's Overview leads with for this run, exactly as its module
    wrote it; ``""`` when the library holds none."""
    try:
        run = next(run for run in library.runs if run["id"] == run_id)
        return str(summary_fields(run)[0])
    except (StopIteration, LookupError, TypeError):
        return ""  # fail-open, display only: the card goes out without the line


def _sealed_catalogue_facts(
    run_dir: Path, delivery: Mapping[str, Any], row: Mapping[str, Any]
) -> list[fact_publisher.LibFact]:
    """Project the same exact CP-1 cells the Library already cites."""
    digest = delivery["files"].get("CP-1.md")
    if digest is None:
        return []
    path = f"{delivery['folder']}/CP-1.md"
    text = library_index.read_pinned(run_dir, path, digest).decode("utf-8", errors="replace")
    sources: dict[str, Any] = {}
    issues: list[str] = []
    metrics = handoff_metrics(run_dir.name, {"path": path, "sha256": digest}, text, sources, issues)
    label: Literal["public", "private"] = "public" if row["case_kind"] == "public" else "private"
    issuer = row["issuer_id"] or row["issuer_key"]
    return [
        fact_publisher.LibFact(
            issuer_id=issuer,
            module="CP-1",
            metric_key=key,
            period=metric["period"],
            value_exact=metric["value"].replace(",", ""),
            unit=metric["unit"],
            currency=_fact_currency(metric["unit"]),
            source_locator=f"{path}#L{sources[metric['source']]['line']}",
            mnpi_label=label,
        )
        for key, metric in metrics.items()
    ]


def _fact_currency(unit: str) -> str | None:
    if unit == "US$m":
        return "USD"
    return unit[:-1] if re.fullmatch(r"[A-Z]{3}m", unit) else None


def _unreadable_note(count: int) -> str:
    """The activity note for ``count`` unreadable run records; it names no file."""
    if count == 0:
        return ""
    if count == 1:
        return (
            "1 run record could not be read. Its run is not started, tracked or shown, and it "
            "takes one running slot and one of each day's starts until the file is repaired and "
            "the service restarted."
        )
    return (
        f"{count} run records could not be read. Their runs are not started, tracked or shown, "
        f"and they take {count} running slots and {count} of each day's starts until the files "
        "are repaired and the service restarted."
    )


_MAX_PID_DIGITS = 10  # a longer number is no process ID (and int() refuses thousands of digits)


class Scheduler:
    def __init__(
        self,
        settings: Settings,
        *,
        clock: Callable[[], float] = time.time,
        now: Callable[[], datetime] = _local_now,
    ) -> None:
        self.settings, self.clock, self.now = settings, clock, now
        self.model_choices = runs.available_choices(settings.copilot_models)
        self.layout = layout.ensure_layout(settings.root)
        startup.check_launchable(settings.ruling)
        self._lock: IO[str] | None = startup.take_lock(self.layout)
        self._logger = startup.open_log(self.layout, __name__)  # only the lock holder logs
        self.lock = threading.Lock()  # held by step() and submit(): a submit never splits a poll
        # One resume of a run at a time: a second request for the same digest waits for the first
        # and then replays its run, rather than meeting the run lock the first holds.
        self._resume_serial: dict[str, threading.Lock] = {}
        readable, self._unreadable = runs.load_readable(self.layout)
        # A readable record carrying the run ID of an unreadable file (a backup copy made before a
        # hand edit) is not tracked: saving or starting it would overwrite or double the run of the
        # bad file. It is counted with that file's run, once.
        stems = {runs.name_key(Path(name).stem) for name in self._unreadable}
        shadows = [r.id for r in readable if runs.name_key(r.id) in stems]
        self._records = {r.id: r for r in readable if r.id not in shadows}
        if self._unreadable:
            # Documented fail-open for display and tracking only: a bad record file is skipped, and
            # the operator is told here and in the activity note. It is never written, its stem is
            # never minted as a run ID, and it keeps one running slot and one start each day.
            self._logger.warning(
                "unreadable run record file(s) %s%s: their runs are not started, tracked or shown "
                "until the file is repaired and the service restarted",
                ", ".join(self._unreadable),
                f" (and the readable copies of runs {', '.join(shadows)})" if shadows else "",
            )
        self._children: dict[str, subprocess.Popen[bytes]] = {}
        self._rebuild_error = ""
        self._logged_rebuild_error = ""  # the last rebuild error written to the log
        self._stopped: dict[str, str] = {}  # run ID -> why the scheduler stopped its process
        self._kept_activity: dict[str, tuple[runs.Record, dict[str, Any]]] = {}
        self._bad_pid_files: set[str] = set()  # run IDs whose unusable PID file is logged
        self._limit_held = ""
        self._unreadable_held = _unreadable_note(len(self._unreadable))
        # Run ID -> the report's lead bottom line, for its Teams card. Kept in memory only: a
        # run that ends just before a restart gets its card without the line.
        self._leads: dict[str, str] = {}
        self._teams = (
            Notifier(self.layout, settings.teams, self._logger) if settings.teams else None
        )
        self._recover()
        if settings.publish_on_start:
            self._rebuild()

    def close(self) -> None:
        """Release the folder lock and the log file. Safe to call twice."""
        handle, self._lock = self._lock, None
        if handle is not None:
            startup.release_lock(handle)
        startup.close_log(self.layout)

    def _recover(self) -> None:
        """Decide what an earlier stop left: runs cut short while starting, half-finished moves,
        and runs the earlier folder watcher queued without ever checking."""
        self._track_untracked()
        self._finish_moves()
        self._fail_unchecked()

    def _fail_unchecked(self) -> None:
        """A queued record with no ``submission`` and no ``resumed_from`` was queued by the old
        folder watcher. Only a run started by Submit on an approved summary (or Resume) may start
        (ruling 2026-11-11): fail it, with the reason, rather than leave it waiting for ever."""
        for record in self._with_status("queued"):
            if not record.submission and not record.resumed_from:
                with self._guard(f"run {record.id}"):
                    self._fail(record, _OLD_WATCHER)

    def _fail(self, record: Record, reason: str) -> None:
        self._put(replace(record, status="failed", reason=reason, ended_at=self._utc(self.now())))

    def _track_untracked(self) -> None:
        """A running record with no PID and no child of this scheduler was cut short between the
        child's start and the PID save: take the PID from the file the launcher wrote, or wait out
        the grace, then mark it interrupted (never restarted)."""
        for record in self._with_status("running"):
            if record.pid != 0 or record.id in self._children:
                continue
            with self._guard(f"run {record.id}"):
                pid = self._pid_from_file(record)
                if pid:
                    self._put(replace(record, pid=pid))
                elif self._past_grace(record):
                    self._put(
                        replace(
                            record,
                            status="interrupted",
                            reason=_CUT_SHORT,
                            ended_at=self._utc(self.now()),
                        )
                    )

    def _pid_from_file(self, record: Record) -> int:
        """The positive process ID in the run's PID file, else 0 (bad content: logged once)."""
        try:
            raw = runs.pid_file(self.layout, record.id).read_bytes()
        except FileNotFoundError:
            return 0
        text = raw.decode("ascii", "replace").strip()
        if text.isascii() and text.isdigit() and len(text) <= _MAX_PID_DIGITS and int(text) > 0:
            return int(text)
        if record.id not in self._bad_pid_files:
            self._bad_pid_files.add(record.id)
            self._logger.warning(
                "run %s: PID file holds %r, not a process ID", record.id, text[:40]
            )
        return 0

    def _past_grace(self, record: Record) -> bool:
        try:
            started = datetime.strptime(record.started_at, _TIME).replace(tzinfo=UTC)
        except ValueError:
            return True  # an unreadable time is treated as past the grace
        return (self.now().astimezone(UTC) - started).total_seconds() >= _PID_GRACE_SECONDS

    def _finish_moves(self) -> None:
        """A queued submission whose folder is still in ``uploads`` was cut short between its
        record and the rename: finish the rename, once the files are shown to be the approved ones.

        A record is failed only when that check fails; a rename that fails is retried."""
        for record in self._with_status("queued"):
            if record.submission and not os.path.lexists(self.layout.drops / record.id):
                with self._guard(f"submission {record.submission}"):
                    self._move_files(record)

    def _sealed(self, record: Record) -> Path:
        return self.layout.uploads / record.submission / "sealed"

    def _move_files(self, record: Record) -> None:
        sealed = self._sealed(record)
        if not sealed.is_dir() or sealed.is_symlink():
            return
        if not record.digest or self._approval_digest(record, sealed) != record.digest:
            self._put(
                replace(
                    record,
                    status="failed",
                    reason=_CHANGED,
                    ended_at=self._utc(self.now()),
                )
            )
            return
        os.rename(sealed, self.layout.drops / record.id)
        submissions.release(self.layout, record.submission)

    @staticmethod
    def _cap_is_approved(record: Record) -> bool:
        """Check the ruled bounds; the approval digest checks the exact pinned amount."""
        if record.pathway == submissions.CUSTOM:
            return submissions.custom_cap_ok(record.cap)
        if not record.cap:
            return False
        try:
            runs.cap_of(record)
        except ValueError:
            return False
        return True

    def _submission_approval_digest(self, record: Record, folder: Path) -> str:
        try:
            context = folder / "context.json"
            if folder.is_symlink() or context.is_symlink():
                return ""
            saved = {
                "context": json.loads(context.read_bytes()),
                "modules": list(record.modules),
                "max_turns": record.max_turns,
                "level": record.level,
                "model": record.model,
                "effort": record.effort,
                "submitted_by": record.submitted_by,
            }
            if record.preset_modules is not None and record.modules:
                return ""
            if record.newest_document_date:
                saved["newest_document_date"] = record.newest_document_date
            answers = submissions.validated(saved)
            if record.config:
                pathway = load_context(submissions.context_bytes(answers)).run.pathway
                if pathway != record.pathway or not self._cap_is_approved(record):
                    return ""
            submissions.refuse_filed_elsewhere(self.layout, answers)
            options: submissions.FolderDigestOptions = {}
            if record.preset_modules is not None:
                options["preset_modules"] = record.preset_modules
            if (
                record.config
                and record.pathway != submissions.CUSTOM
                and record.cap
                and record.cap != str(submissions.legacy_folder_cap(record.pathway))
            ):
                options["cap"] = record.cap
            source_digest = submissions.folder_digest(folder, answers, **options)
            value = submissions.bound(source_digest, record.prior)
            if record.pathway == submissions.CUSTOM:
                return submissions.bound_cap(value, record.cap)
            return value
        except (OSError, ValueError, TypeError):
            return ""

    def _approval_digest(self, record: Record, folder: Path) -> str:
        """Recreate the approved digest from the queued settings and current sources."""
        if not record.resumed_from:
            return self._submission_approval_digest(record, folder)
        try:
            return submissions.resume_digest_for_staged(self.layout, record, folder)
        except (OSError, ValueError, TypeError, submissions.Refused):
            return ""

    def model_available(self, model: str, effort: str) -> bool:
        """Whether the verified launch seat offers this intake model and effort."""
        return effort in self.model_choices.get(model, ())

    def record_of_submission(self, sid: str) -> Record | None:
        """The run already taken for this submission, or None."""
        with self.lock:
            return next((r for r in self._records.values() if r.submission == sid), None)

    def run_account_id(self, run_id: str) -> int | None:
        """The account id that submitted `run_id`, if recorded."""
        with self.lock:
            rec = self._records.get(run_id)
            return None if rec is None else rec.account_id

    def _accepted_submission(self, sid: str, actor: submissions.RunActor | None) -> Record | None:
        """Return the one prior run unless this signed account is not its owner."""
        record = next((item for item in self._records.values() if item.submission == sid), None)
        if (
            record is not None
            and actor is not None
            and record.account_id is not None
            and record.account_id != actor.account_id
        ):
            raise submissions.Refused("this submission was already accepted by another account")
        return record

    def new_run_cap(self, pathway: str) -> Decimal:
        return new_run_cap(
            pathway,
            host_private_dir=self.settings.host_private_dir,
            shared_root=self.layout.root,
            fallback_caps=cast("Mapping[str, Decimal]", PATHWAY_CAP_USD),
        )

    def issue_summary(
        self,
        sid: str,
        answers: Answers,
        actor: submissions.RunActor | None = None,
    ) -> dict[str, Any]:
        """Issue an approved summary; acceptance synchronizes against sealing the draft."""
        summary = submissions.summary(
            self.layout, sid, answers, actor, host_private_dir=self.settings.host_private_dir
        )
        if self.settings.submission_blocker and summary.get("digest"):
            files = submissions.files_folder(self.layout, sid)
            if reason := self.settings.submission_blocker(files, answers, summary["prior_choice"]):
                summary["synthetic_blocker"] = reason
        return summary

    def _is_run_alive(self, record: Record) -> bool:
        """Check whether ``record`` still has a live launcher process without reaping ``Popen``."""
        if child := self._children.get(record.id):
            return child.poll() is None
        pid = record.pid or self._pid_from_file(record)
        return pid > 0 and runs.alive(pid)

    def _others_in_chain(self, run_id: str) -> list[Record]:
        """The other runs of ``run_id``'s resume chain: earlier, later and side branches."""
        chains = runs.resume_chains(self._records.values())
        return [
            item
            for item in self._records.values()
            if item.id != run_id and chains[item.id] == chains[run_id]
        ]

    def _accepted_resume(
        self, run_id: str, approved_digest: str, actor: submissions.RunActor | None
    ) -> Record | None:
        matches = [
            item
            for item in self._records.values()
            if item.resumed_from == run_id and item.digest == approved_digest
        ]
        if not matches:
            return None
        record = max(matches, key=lambda item: item.id)
        if (
            actor is not None
            and record.account_id is not None
            and record.account_id != actor.account_id
        ):
            raise submissions.Refused("this resume was already approved by another account")
        return record

    def record_of_resume(
        self,
        run_id: str,
        approved_digest: str,
        actor: submissions.RunActor | None = None,
    ) -> Record | None:
        """Return the resumed run matching ``(run_id, approved_digest)``, or None."""
        with self.lock:
            return self._accepted_resume(run_id, approved_digest, actor)

    def _check_resume_preconditions(self, run_id: str, *, for_preview: bool) -> Record:
        record = self._records.get(run_id)
        if record is None:
            raise submissions.NotFound("unknown run")
        if self._is_run_alive(record):
            raise submissions.Refused("This run's process is still running.")
        if record.status not in runs.RESUMABLE_STATUSES:
            raise submissions.Refused("Only a stopped, capped, or interrupted run can be resumed.")
        others = self._others_in_chain(run_id)
        if any(r.status in ("queued", "running") for r in others):
            message = (
                f"Run {run_id} is already being resumed."
                if for_preview
                else "A resumed run for this stopped run is already queued or running."
            )
            raise submissions.Refused(message)
        if any(r.status == "finished" for r in others):
            raise submissions.Refused(
                "This stopped run has already been resumed to a finished report."
            )
        return record

    def issue_resume_preview(
        self,
        run_id: str,
        actor: submissions.RunActor | None = None,
    ) -> dict[str, Any]:
        """Inspect ``run_id`` and persist a per-actor resume approval outside ``self.lock``."""
        submissions._require_run_id(run_id)
        with self.lock:
            self._check_resume_preconditions(run_id, for_preview=True)
        return submissions.resume_preview(
            self.layout,
            run_id,
            actor=actor,
            copilot_models=self.settings.copilot_models,
            active_pids_checked=True,
        )

    @staticmethod
    def _resume_approver(
        actor: submissions.RunActor | None, submitted_by: str
    ) -> tuple[str, int | None]:
        if actor is not None:
            return actor.analyst_name, actor.account_id
        if (
            not isinstance(submitted_by, str)
            or len(submitted_by) > SUBMITTER_AT_MOST
            or not is_analyst_name(submitted_by)
        ):
            raise submissions.Refused(ANALYST_NAME_RULE)
        return submitted_by, None

    def _fresh_resume_approval(
        self,
        run_id: str,
        approved_digest: str,
        actor: submissions.RunActor | None,
        expected_cap: str | None = None,
    ) -> submissions.IssuedApproval | None:
        approval = submissions.issued_resume_approval(self.layout, run_id, actor)
        if not approval.digest:
            return None
        if actor is not None:
            if (approval.actor_id, approval.actor_name) != (actor.account_id, actor.analyst_name):
                raise submissions.Refused(
                    "this summary was approved by another account or name; review the summary again"
                )
        elif approval.actor_id is not None:
            raise submissions.Refused(
                "this summary was approved by another account; review the summary again"
            )
        if approval.digest != approved_digest or (
            expected_cap is not None and approval.cap != expected_cap
        ):
            raise submissions.Refused(
                "The stopped run changed after preview; review the resume summary again."
            )
        return approval

    def _prepare_resume_under_lock(
        self,
        run_id: str,
        approved_digest: str,
        actor: submissions.RunActor | None,
        *,
        expected_cap: str | None = None,
    ) -> tuple[bool, Record]:
        """Return ``(True, existing)`` on idempotent replay or ``(False, old)`` when ready."""
        fresh = self._fresh_resume_approval(
            run_id, approved_digest, actor, expected_cap=expected_cap
        )
        if fresh is None:
            if existing := self._accepted_resume(run_id, approved_digest, actor):
                return True, existing
            raise submissions.Refused(submissions.NO_SUMMARY_ISSUED)
        old = self._check_resume_preconditions(run_id, for_preview=False)
        if len(self._with_status("queued")) >= MAX_QUEUED:
            raise submissions.Refused("too many runs are waiting; try again later")
        return False, old

    def _build_resumed_record(
        self,
        new_id: str,
        old: Record,
        plan: submissions.ResumePlan,
        approver: str,
        account_id: int | None,
    ) -> Record:
        return Record(
            new_id,
            old.pathway,
            old.folder,
            "queued",
            self._utc(self.now()),
            issuer_id=old.issuer_id,
            issuer_name=old.issuer_name,
            as_of=old.as_of,
            files=tuple(rel for rel, _ in plan.source_files),
            prepared=True,
            submission="",
            modules=old.modules,
            preset_modules=old.preset_modules,
            max_turns=old.max_turns,
            level=old.level,
            model=old.model,
            effort=old.effort,
            config=plan.config,
            submitted_by=approver,
            account_id=account_id,
            digest=plan.digest,
            prior=plan.prior_choice,
            cap=str(plan.cap),
            approved_summary_limits=plan.approved_summary_limits,
            newest_document_date=old.newest_document_date,
            resumed_from=old.id,
            retained_modules=tuple(h.module_id for h in plan.accepted),
            signal_authority_required=True,
        )

    def _stage_resume_under_lock(
        self, run_id: str, plan: submissions.ResumePlan, new_id: str
    ) -> None:
        old_run_dir = self.layout.runs / run_id
        if old_run_dir.is_symlink() or not old_run_dir.is_dir():
            raise submissions.Refused("The earlier run folder is missing or invalid.")
        try:
            lock_cm = run_lock._single_writer(old_run_dir)
            lock_cm.__enter__()
        except run_lock.RunDirBusy as err:
            raise submissions.Refused(
                "This run is still active and cannot be resumed yet."
            ) from err
        except OSError as err:
            raise submissions.Refused(
                "The earlier run folder could not be locked for resume."
            ) from err
        try:
            submissions.stage_resume_files(self.layout, plan, new_id)
        finally:
            lock_cm.__exit__(None, None, None)

    def resume(
        self,
        run_id: str,
        approved_digest: str,
        *,
        actor: submissions.RunActor | None = None,
        submitted_by: str = "",
    ) -> Record:
        """Stage accepted modules from ``run_id`` into a fresh queued run and return its record."""
        submissions._require_run_id(run_id)
        if not isinstance(approved_digest, str) or not approved_digest:
            raise submissions.Refused(submissions.NO_SUMMARY_ISSUED)
        approver, account_id = self._resume_approver(actor, submitted_by)
        with self.lock:
            is_replay, existing = self._prepare_resume_under_lock(run_id, approved_digest, actor)
            if is_replay:
                return existing
        with self._resume_serial.setdefault(run_id, threading.Lock()):
            return self._resume_once(run_id, approved_digest, actor, approver, account_id)

    def _resume_once(
        self,
        run_id: str,
        approved_digest: str,
        actor: submissions.RunActor | None,
        approver: str,
        account_id: int | None,
    ) -> Record:
        with self.lock:  # a resume that held the run-serial lock first may have accepted it
            is_replay, existing = self._prepare_resume_under_lock(run_id, approved_digest, actor)
            if is_replay:
                return existing
        plan = submissions.inspect_resume(
            self.layout,
            run_id,
            actor=actor,
            copilot_models=self.settings.copilot_models,
            active_pids_checked=True,
        )
        if plan.digest != approved_digest:
            raise submissions.Refused(
                "The stopped run changed after preview; review the resume summary again."
            )
        with self.lock:
            is_replay, old = self._prepare_resume_under_lock(
                run_id, approved_digest, actor, expected_cap=str(plan.cap)
            )
            if is_replay:
                return old
            if not self.model_available(old.model, old.effort):
                raise submissions.Refused(
                    "This model and effort are unavailable on the Copilot seat."
                )
            new_id = self._new_id()
            self._stage_resume_under_lock(run_id, plan, new_id)
            record = self._build_resumed_record(new_id, old, plan, approver, account_id)
            try:
                self._put(record)
            except BaseException:
                submissions.cleanup_staged_resume(
                    self.layout, new_id, include_ref=bool(plan.reference_portfolio_files)
                )
                raise
            submissions.clear_resume_approval(self.layout, run_id, actor)
            return record

    def submit(
        self,
        sid: str,
        answers: object,
        approved_digest: str,
        *,
        actor: submissions.RunActor | None = None,
    ) -> Record:
        """Start one run for an approved submission. Repeating a submission returns its record.

        ``Refused`` if the answers are not valid, the pathway is deactivated (the short credit
        snapshot), a module is unknown, or the approval is not the
        digest this service issued for exactly the files and answers now held. The files are
        sealed first (no upload or removal lands after that), checked, then the record is saved
        and only then is the sealed folder renamed, so an interruption between them is finished
        by the next poll against the digest the record keeps."""
        with self.lock:
            answers = submissions.validated(submissions.authorized_answers(answers, actor))
            if not isinstance(sid, str) or not _SID.fullmatch(sid):
                raise submissions.Refused("unknown submission")
            if record := self._accepted_submission(sid, actor):
                return record
            if not self.model_available(answers["model"], answers["effort"]):
                raise submissions.Refused(
                    "This model and effort are unavailable on the Copilot seat."
                )
            try:  # a context the launcher would refuse, or a deactivated pathway, is a 400
                run = load_context(submissions.context_bytes(answers)).run
                cpos_launch.refuse_deactivated(run.pathway)
            except ValueError as refusal:
                raise submissions.Refused(str(refusal)) from refusal
            for name in answers["modules"]:
                if not runs.known_module(name, run.pathway):
                    raise submissions.Refused(f"unknown module {name}")
            if run.pathway == submissions.CUSTOM:
                # The launcher's own completion text, as the summary showed it: a list it refuses
                # was never issued a digest, so the approval check below would only say "changed".
                try:
                    cpos_custom.complete(
                        answers["modules"], owned=cpos_launch.custom_owned_modules()
                    )
                except cpos_custom.CustomRefused as refused:
                    raise submissions.Refused(str(refused)) from refused
            if len(self._with_status("queued")) >= MAX_QUEUED:
                raise submissions.Refused("too many runs are waiting; try again later")
            sealed = submissions.seal(self.layout, sid, actor)
            try:
                record = self._record_for(sid, answers, approved_digest, sealed, actor)
            except BaseException:
                submissions.unseal(self.layout, sid)
                raise
            os.rename(sealed, self.layout.drops / record.id)
            submissions.release(self.layout, sid)
            return record

    @staticmethod
    def _check_approval_actor(
        approval: submissions.IssuedApproval, actor: submissions.RunActor | None
    ) -> None:
        if actor is not None:
            if not approval.digest:
                raise submissions.Refused(submissions.NO_SUMMARY_ISSUED)
            if (approval.actor_id, approval.actor_name) != (actor.account_id, actor.analyst_name):
                raise submissions.Refused(
                    "this summary was approved by another account or name; review the summary again"
                )
        elif approval.actor_id is not None:
            raise submissions.Refused(
                "this summary was approved by another account; review the summary again"
            )

    def _record_for(
        self,
        sid: str,
        answers: Answers,
        approved_digest: str,
        sealed: Path,
        actor: submissions.RunActor | None = None,
    ) -> Record:
        """Check the sealed files against the issued approval, write ``context.json`` into them
        and save the queued record. Nothing has moved when this raises."""
        approval = submissions.issued_approval(self.layout, sid)
        self._check_approval_actor(approval, actor)
        context = answers["context"]
        pathway = context["run"]["pathway"]
        new_cap = self.new_run_cap(pathway)
        custom = pathway == submissions.CUSTOM
        cap = approval.cap if custom else str(new_cap)
        if custom and not submissions.custom_cap_ok(approval.cap):
            raise submissions.CostRefused(
                "the run's cap is not the one the summary showed; review the summary again"
            )
        if custom and Decimal(cap) > new_cap:
            raise submissions.CapChanged(submissions.CAP_CHANGED, str(new_cap))
        # Report an obsolete cap before checking the roster pin. Older summaries can lack both.
        if approval.digest and approval.cap != cap:
            raise submissions.CapChanged(submissions.CAP_CHANGED, cap)
        if not answers["modules"] and approval.digest and approval.preset_modules is None:
            raise submissions.Refused(
                "This default module approval cannot be verified; review the summary again."
            )
        # context.json is made here from the answers; a left-over one (an earlier cut-short
        # attempt) is ours, since an upload may not carry that name. Verify actor consent first.
        (sealed / "context.json").unlink(missing_ok=True)
        current = submissions.bound(
            submissions.digest(
                self.layout,
                sid,
                answers,
                preset_modules=approval.preset_modules,
                cap=None if custom else cap,
            ),
            approval.prior,
        )
        if custom:
            # The cap the launcher computed and the summary issued: bound into the approval.
            current = submissions.bound_cap(current, cap)
        # The approval also covers the comparison portfolio, when one was supplied. The record
        # keeps the documents' digest (``current``), which the launch re-checks against the drop;
        # the portfolio never goes to the drop.
        compared = reference_portfolio.held(self.layout, sid)
        approved = reference_portfolio.folded(current, compared)
        if not approved_digest or not (approved_digest == approval.digest == approved):
            raise submissions.Refused(
                "the documents or answers changed after approval; review the summary again"
            )
        if self.settings.submission_blocker and (
            reason := self.settings.submission_blocker(sealed, answers, approval.prior)
        ):
            raise submissions.Refused(reason)
        # Records may have been added (a carry) after the summary was approved: check again.
        as_of = context["run"]["as_of"]
        submissions.refuse_filed_after_as_of(sealed, as_of)
        submissions.refuse_written_for_other_as_of(sealed, as_of)
        submissions.refuse_written_answers_missing(sealed)
        (sealed / "context.json").write_bytes(submissions.context_bytes(answers))
        record = Record(
            self._new_id(),
            context["run"]["pathway"],
            context["identity"]["issuer_name"],
            "queued",
            self._utc(self.now()),
            issuer_id=context["identity"]["issuer_id"],
            issuer_name=context["identity"]["issuer_name"],
            as_of=context["run"]["as_of"],
            files=tuple(submissions.document_names(sealed)),
            prepared=True,  # a submission arrives already checked
            submission=sid,
            modules=tuple(answers["modules"]),
            preset_modules=approval.preset_modules,
            max_turns=answers["max_turns"],
            level=answers["level"],
            model=answers["model"],
            effort=answers["effort"],
            config=runs.config_for(answers["model"], answers["effort"]),
            submitted_by=answers["submitted_by"],
            account_id=actor.account_id if actor is not None else None,
            digest=current,
            prior=approval.prior,
            cap=cap,
            approved_summary_limits=approval.limits(),
            newest_document_date=answers.get("newest_document_date", ""),
            signal_authority_required=True,
        )
        submitted = self.now().astimezone(UTC)
        with (
            reference_portfolio.kept_for_run(self.layout, record.id, compared, submitted),
            public_sources.kept_for_run(self.layout, record.id, sealed, as_of),
        ):
            self._put(record)
        return record

    # -- shared helpers ---------------------------------------------------------------------

    @contextmanager
    def _guard(self, what: str) -> Iterator[None]:
        """Log an OSError with its traceback and carry on; the next poll retries."""
        try:
            yield
        except OSError:
            self._logger.exception("%s", what)

    def _utc(self, moment: datetime) -> str:
        return moment.astimezone(UTC).strftime(_TIME)

    def _put(self, record: Record) -> None:
        runs.save(self.layout, record)  # the in-memory copy changes only once the file has
        self._records[record.id] = record
        if record.status not in ("queued", "running"):
            self._remove_pid_file(record.id)

    def _remove_pid_file(self, run_id: str) -> None:
        try:
            runs.pid_file(self.layout, run_id).unlink(missing_ok=True)
        except OSError:
            self._logger.exception("run %s: its PID file could not be removed", run_id)

    def _with_status(self, status: str) -> list[Record]:
        return sorted((r for r in self._records.values() if r.status == status), key=lambda r: r.id)

    def _rebuild(self) -> Any:
        try:
            library = cpos_launch.update_library_at(self.layout.engine)
        except Exception as error:  # noqa: BLE001
            # Documented fail-open: the rebuild is display. Ended runs wait unfiled and the next
            # poll retries; the traceback is logged and the page says why. KeyboardInterrupt and
            # SystemExit (BaseException) still stop the scheduler.
            self._rebuild_failed(f"library rebuild failed: {error}", type(error).__name__, exc=True)
            return None
        if library is None:
            self._rebuild_failed(
                "library rebuild skipped: update_library.py not found",
                "update_library.py not found",
            )
            return None
        self._rebuild_error = ""
        if self._logged_rebuild_error:
            self._logged_rebuild_error = ""
            self._logger.info("library rebuild works again")
        return library

    def _rebuild_failed(self, log_text: str, error: str, *, exc: bool = False) -> None:
        """Keep the page notice (``error`` is its kind only: the page serves it as written, and the
        operating system's text names the server's paths); write the log line, which keeps the
        full error, only when it differs from the last."""
        self._rebuild_error = _REBUILD_FAILED.format(error)
        if log_text != self._logged_rebuild_error:
            self._logged_rebuild_error = log_text
            if exc:
                self._logger.exception("library rebuild failed")
            else:
                self._logger.error("%s", log_text)

    # -- one poll ---------------------------------------------------------------------------

    def step(self) -> None:
        with self.lock:
            self._step()
            records, leads = list(self._records.values()), dict(self._leads)
        if self._teams is not None:  # outside the lock: a slow webhook never holds up a Submit
            self._teams.tick(records, self.now(), leads)
            for run_id in [i for i in self._leads if self._teams.settled(i)]:
                del self._leads[run_id]  # only this thread writes _leads (here and in _reap)

    def _step(self) -> None:
        self._track_untracked()
        self._finish_moves()
        with self._guard("sweep of the uploads"):
            queued = frozenset(r.submission for r in self._with_status("queued") if r.submission)
            if self._unreadable:
                # Fail closed: an unreadable record may be a waiting run, so no sealed upload goes.
                queued |= {p.parent.name for p in self.layout.uploads.glob("*/sealed")}
            submissions.sweep(self.layout, self.clock(), queued)
        self._reap()
        self._start_queued()
        with self._guard("activity"):
            snapshot = activity.snapshot(
                self.layout,
                list(self._records.values()),
                now=self.now(),
                kept=self._kept_activity,
                held="; ".join(
                    t for t in (self._rebuild_error, self._limit_held, self._unreadable_held) if t
                ),
            )
            activity.write(self.layout, snapshot)

    # -- reap and finish --------------------------------------------------------------------

    def _exit_of(self, record: Record) -> tuple[bool, int | None]:
        child = self._children.get(record.id)
        if child is not None:  # poll() only: alive() would reap it and hide the exit code
            code = child.poll()
            return code is not None, code
        return not runs.alive(record.pid), None  # adopted after a restart

    def _reap(self) -> None:
        ended: list[tuple[Record, int | None]] = []
        for record in self._with_status("running"):
            if record.pid == 0 and record.id not in self._children:
                continue  # inside the PID grace: _track_untracked decides it
            with self._guard(f"run {record.id}"):
                done, code = self._exit_of(record)
                if done:
                    ended.append((record, code))
        library = self._rebuild() if ended or self._rebuild_error else None
        if library is None:
            return  # nothing is decided without a rebuild; the next poll tries again
        for record, code in ended:
            with self._guard(f"run {record.id}"):
                decided = self._decide(record, code, library)
                self._put(decided)
                if decided.status == "finished":
                    self._project_completed_run(decided, library)
                    if self._teams is not None:
                        self._leads[record.id] = _lead(library, record.id)
                self._children.pop(record.id, None)
                self._stopped.pop(record.id, None)

    def _project_completed_run(self, record: Record, library: library_index.Library) -> None:
        """Run optional host projections after committing completion to the run record."""
        private, shared = self.settings.host_private_dir, self.settings.shared_catalog_dir
        if private is None or shared is None:
            return
        delivery = library.deliveries.get(record.id)
        if delivery is None or not isinstance(digest := delivery.get("manifest_sha256"), str):
            return
        try:
            library_dir = self.layout.engine / "library"
            with closing(library_store.open_db(library_dir, read_only=True)) as db:
                row = library_store.get_run_row(db, record.id)
            if row is None or row["publication_verified"] != 1 or row["manifest_sha256"] != digest:
                raise StoreError("Run has no matching verified Library publication.")
            files = {
                HOST_PRIVATE_FILE: private / HOST_PRIVATE_FILE,
                SHARED_CATALOG_FILE: shared / SHARED_CATALOG_FILE,
                "library.db": library_store.db_path(library_dir),
                "signal.db": self.layout.root / "signal" / "signal.db",
            }
            run_dir = self.layout.runs / record.id
            facts = _sealed_catalogue_facts(run_dir, delivery, row)
            fact_publisher.publish_run_facts(files, run_dir, digest, facts)
        except _PROJECTION_ERRORS as error:
            self._logger.warning(
                "run %s: fact projection failed (%s)", record.id, type(error).__name__
            )
            return

        try:
            self._record_run_metric(private, record)
        except _PROJECTION_ERRORS as error:
            self._logger.warning(
                "run %s: metrics projection failed (%s)", record.id, type(error).__name__
            )

    def _record_run_metric(self, private: Path, record: Record) -> None:
        duration = None
        if record.started_at:
            elapsed = datetime.strptime(record.ended_at, _TIME) - datetime.strptime(
                record.started_at, _TIME
            )
            if elapsed >= timedelta(0):
                duration = elapsed // timedelta(milliseconds=1)
        with closing(open_host_private(private, shared_root=self.layout.root)) as db, db:
            analytics_proj.record_metric_event(
                db,
                event_kind="run",
                issuer_id=record.issuer_id or None,
                pathway=record.pathway,
                duration_ms=duration,
                status=record.status,
                recorded_at=record.ended_at,
            )

    def _decide(self, record: Record, code: int | None, library: Any) -> Record:
        if record.id in self._stopped:  # its process was stopped because its record failed to save
            reason = self._stopped[record.id]
            return replace(record, status="failed", reason=reason, ended_at=self._utc(self.now()))
        state, reason = runs.outcome(self.layout, record, code)
        ended = replace(record, status=state, reason=reason, ended_at=self._utc(self.now()))
        if state != "finished":
            return ended
        if record.id not in {run["id"] for run in library.runs}:
            why = dict(library.excluded).get(record.id, "the library did not list it")
            return replace(ended, status="failed", reason=f"not listed: {why}")
        deliveries = sorted((self.layout.runs / record.id / "deliveries").glob("*/delivery.json"))
        if len(deliveries) != 1:
            reason = f"expected one deliveries/*/delivery.json, found {len(deliveries)}"
            return replace(ended, status="failed", reason=reason)
        # A delivery has no report page: the library shows the run itself, so nothing is filed.
        # An earlier-format delivery that still holds one is filed as before.
        page = deliveries[0].with_name("report.html")
        if page.is_file() and not (record.report and (self.layout.root / record.report).is_file()):
            try:
                filed = filing.file_report(
                    self.layout,
                    page,
                    issuer_id=record.issuer_id,
                    issuer_name=record.issuer_name,
                    as_of=record.as_of,
                    pathway=record.pathway,
                    claimed=frozenset(
                        self.layout.root / r.report
                        for r in self._records.values()
                        if r.report and r.id != record.id
                    ),
                )
                _, differs = filing.issuer_folder(self.layout, record.issuer_id, record.issuer_name)
            except ValueError as error:  # a corrupt issuer registry; the report stays in its run
                self._logger.exception("run %s could not be filed", record.id)
                return replace(ended, status="failed", reason=f"could not be filed: {error}")
            # Kept in memory at once: if the save below fails, the retry must not file it again.
            record.report = filed.relative_to(self.layout.root).as_posix()
            record.name_differs = differs
        return replace(ended, report=record.report, name_differs=record.name_differs)

    # -- ids --------------------------------------------------------------------------------

    def _new_id(self) -> str:
        stamp = datetime.now(UTC) if self.now().tzinfo is None else self.now().astimezone(UTC)
        number = 1
        while True:
            name = f"{stamp:%Y%m%d-%H%M%S}-{number:02d}"
            taken = (
                self.layout.drops / name,
                self.layout.runs / name,
                self.layout.logs / f"{name}.log",
                self.layout.state / f"{name}.json",  # taken whether or not the record is readable
                self.layout.engine / "reference_portfolios" / "runs" / name,
            )
            if name not in self._records and not any(os.path.lexists(p) for p in taken):
                return name
            number += 1

    # -- start ------------------------------------------------------------------------------

    def _started_today(self) -> int:
        # Each moment's own local date, by the machine's time-zone rules: on a clock-change day
        # the offset of "now" would put the day's first hour on the day before.
        today = self.now().astimezone().date()
        count = len(self._unreadable)  # fail closed: each bad file counts as one start today
        for record in self._records.values():
            if not record.started_at:
                continue
            try:
                started = datetime.strptime(record.started_at, _TIME).replace(tzinfo=UTC)
            except ValueError:
                # Fail closed: an unreadable time counts toward today's limit.
                self._logger.warning(
                    "run %s: started_at %r unreadable", record.id, record.started_at
                )
                count += 1
                continue
            count += started.astimezone().date() == today
        return count

    def _start_queued(self) -> None:
        today = self._started_today()
        self._limit_held = ""
        for record in self._with_status("queued"):
            if today >= self.settings.max_per_day:  # first: shown even while every slot is busy
                limit = self.settings.max_per_day
                self._limit_held = f"daily limit of {limit} runs reached; waiting until tomorrow"
                break
            # Fail closed: each unreadable record file takes one running slot.
            if (
                len(self._with_status("running")) + len(self._unreadable)
                >= self.settings.max_running
            ):
                break
            if record.config and not self.model_available(record.model, record.effort):
                self._limit_held = "Waiting for a Copilot seat that supports this model and effort."
                continue
            with self._guard(f"run {record.id}"):
                today += self._launch(record)

    def _launch_approval_problem(self, record: Record) -> str:
        if (not record.submission and not record.resumed_from) or not record.digest:
            return _OLD_WATCHER
        if (not record.config and self.settings.copilot_models is not None) or (
            record.resumed_from and not record.config
        ):
            return "This approval predates Copilot routing. Open a new draft and review it."
        if not record.modules and record.preset_modules is None:
            return "This default module approval cannot be verified; review the summary again."
        return ""

    def _verify_drop_approval(
        self, record: Record, drop: Path, context: Path
    ) -> tuple[str, submissions.StagedResumeApproval | None]:
        if context.is_symlink() or not context.is_file():
            return _NO_CONTEXT.format(record.id), None
        if record.resumed_from:
            try:
                approved = submissions.staged_resume_approval(self.layout, record, drop)
            except (OSError, ValueError, TypeError):
                return _CHANGED, None
            if approved.digest == record.digest:
                return "", approved
            return _CHANGED, None
        if record.config and self._submission_approval_digest(record, drop) != record.digest:
            return _CHANGED, None
        return "", None

    def _launch(self, record: Record) -> bool:
        """Start one run. True once it is recorded as started (and so counted for the day)."""
        if refusal := self._launch_approval_problem(record):
            self._fail(record, refusal)
            return False
        drop = self.layout.drops / record.id
        if not os.path.lexists(drop) and record.submission and self._sealed(record).is_dir():
            return False  # its move is not finished yet (a failed rename): _finish_moves retries
        context = drop / "context.json"
        refusal, approved_resume = self._verify_drop_approval(record, drop, context)
        if refusal:
            self._fail(record, refusal)
            return False
        try:
            command = runs.command(  # reject unusable options before counting the run
                self.layout,
                record,
                context,
                launcher=self.settings.launcher,
                ruling=startup.STANDING_RULING,
            )
        except (ValueError, TypeError) as error:
            # Documented fail-open: a hand-edited or wrongly typed field must not stop the poll for
            # every other run. Logged with the run's ID; the record is failed and uses no slot.
            self._logger.exception("run %s cannot be built into a command", record.id)
            reason = f"could not be started: {error}"
            self._put(
                replace(record, status="failed", reason=reason, ended_at=self._utc(self.now()))
            )
            return False
        running = replace(record, status="running", started_at=self._utc(self.now()), pid=0)
        self._put(running)  # first: whatever happens next, this run is counted and never repeated
        private_dirs = tuple(
            folder
            for folder in (self.settings.accounts_dir, self.settings.host_private_dir)
            if folder is not None
        )
        try:
            child = runs.start(
                self.layout,
                running,
                command,
                *private_dirs,
                legacy_signal_origins=(
                    approved_resume.legacy_signal_origins if approved_resume else None
                ),
                resume_hybrid=approved_resume.resume_hybrid if approved_resume else None,
                resume_trust=approved_resume.resume_trust if approved_resume else None,
            )
        except (OSError, ValueError, TypeError) as error:
            # Documented fail-open: one record that cannot be turned into a command or started (a
            # hand-edited or wrongly typed field raises ValueError or TypeError, not only OSError)
            # must not stop the poll for every other run. The traceback is logged with the run's
            # ID and the record is marked failed with the error text; nothing else is hidden.
            self._logger.exception("run %s could not be started", record.id)
            reason = f"could not be started: {error}"
            self._put(
                replace(running, status="failed", reason=reason, ended_at=self._utc(self.now()))
            )
            return True
        self._children[record.id] = child
        try:
            self._put(replace(running, pid=child.pid))
        except BaseException as error:
            _stop(child)  # a run nobody can track must not keep spending
            if not isinstance(error, OSError):
                self._children.pop(record.id, None)
                raise
            # The process has ended; the next poll reaps it through the Popen kept in _children.
            self._stopped[record.id] = (
                f"stopped by the scheduler: its record could not be saved ({error})"
            )
            self._logger.exception("run %s: its process ID could not be saved", record.id)
        return True
