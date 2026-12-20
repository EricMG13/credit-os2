"""Append-only event log of a live CP-OS run (``events.jsonl``).

Only a live run writes it: ``run_live_handoffs`` passes its directory; retained
replays and verify scripts pass nothing and so never gain this file.
"""

import io
import json
import logging
import os
import threading
import warnings
from collections import deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal, Self

from deploy_workflow.handoff_contract import SignalAuthorityRevoked
from deploy_workflow.model.adapter import LivePauseInForce
from deploy_workflow.model.budget import BudgetExhausted, OverrunStop, RunStopped

_LOG = logging.getLogger(__name__)

EVENTS = "events.jsonl"
# One append at a time in this process: modules in flight at once each write events, and a failed
# write is cut back to the size the file had before it, which must not be another thread's line.
_APPENDING = threading.Lock()

# A module's (or the Report's) state in a run, as `progress` reads it from the log.
ModuleState = Literal["waiting", "running", "done", "stopped"]


class CheckerReason(StrEnum):
    """The closed list of reasons the engine records for a checker stop (ruling R15, OQ-15; owner
    D206, 2026-12-04): only causes an analyst can act on, each set by the one check that refused.
    The log holds the code, never the checker's text; the run page has a sentence for each."""

    # CP-4's source gate (`cpos_launch._source_gate_issues`): no legal documents are declared and
    # the draft did not stop at the gate.
    NO_AGREEMENT_CHOSEN = "no_agreement_chosen"


class ReasonedIssue(str):
    """A checker issue whose check has a listed reason. As text it is the issue itself, so what
    the model is sent and what is retained are unchanged."""

    reason: CheckerReason | None

    def __new__(cls, text: str, reason: CheckerReason | None = None) -> Self:
        issue = super().__new__(cls, text)
        issue.reason = reason  # optional above only so that a copy can rebuild the string
        return issue


def listed_reason(issues: Iterable[str]) -> CheckerReason | None:
    """The listed reason among one refused draft's issues, the first in the checker's order."""
    return next((i.reason for i in issues if isinstance(i, ReasonedIssue) and i.reason), None)


def reason_field(reason: CheckerReason | None) -> dict[str, str]:
    """The event field that records a listed reason; no field where there is none."""
    return {} if reason is None else {"checker_reason": reason.value}


class ModuleNotAccepted(RuntimeError):
    """A live module's loop ended without an accepted draft; ``issues`` are the last refused
    draft's, none when no draft was refused."""

    def __init__(
        self,
        message: str,
        issues: Iterable[str] = (),
        *,
        turn_limit_exhausted: bool = False,
    ) -> None:
        super().__init__(message)
        self.checker_reason = listed_reason(issues)
        self.turn_limit_exhausted = turn_limit_exhausted


class ResponseRefused(ValueError):
    """CP-OS's check refused a response it holds; ``issues`` are that response's."""

    def __init__(self, message: str, issues: Iterable[str]) -> None:
        super().__init__(message)
        self.checker_reason = listed_reason(issues)


@dataclass(frozen=True)
class Progress:
    """What a run's event log says (see ``progress``)."""

    modules: Mapping[str, ModuleState]  # each module the log names, in the order first started
    report: ModuleState
    delivered: bool  # some launch delivered
    stop: str | None  # the reason of a ``stopped`` that no later start followed
    checker_reason: str | None = None  # the listed reason code that ``stopped`` recorded
    stopped_module: str | None = None
    stopped_module_recorded: bool = False


def _ended(states: Mapping[str, ModuleState]) -> dict[str, ModuleState]:
    return {module: "stopped" if state == "running" else state for module, state in states.items()}


def progress(events: Iterable[Mapping[str, Any]]) -> Progress:
    """The one reading of the log, in order. A module runs from ``module_started`` until
    ``module_accepted`` (done), or until the run's ``stopped`` or ``delivery_started`` (stopped: it
    was not finished; a CP-8 not produced is one). The Report entry likewise runs from
    ``delivery_started`` until ``delivered`` or ``stopped``. One log spans every launch of a run
    folder, so a later start (a relaunch) runs a module again and ends the earlier stop.

    A launch that was killed wrote no ``stopped``, so what it left running must end when the next
    launch begins. A launch writes ``launch_started`` before it starts anything: that ends what
    was running, and from then on another module's ``module_started`` ends nothing, because CP-OS
    may run independent modules at once. A log written before that event existed has none, and
    is read as it always was: every ``module_started`` ends the module running before it, which
    is right for the one-at-a-time loop that wrote it."""
    modules: dict[str, ModuleState] = {}
    report: ModuleState = "waiting"
    delivered = False
    stop: str | None = None
    recorded: str | None = None
    stopped_module: str | None = None
    stopped_module_recorded = False
    launches = False  # the log names its launches
    for event in events:
        name = event.get("event")
        if name in ("launch_started", "module_started", "delivery_started"):
            stop, recorded = None, None
            stopped_module, stopped_module_recorded = None, False
        if name in ("stopped", "launch_started"):
            modules = _ended(modules)
            report = "stopped" if report == "running" else report
            if name == "stopped":
                stop = str(event.get("reason", ""))
                code = event.get("checker_reason")
                recorded = code if isinstance(code, str) else None
                module = event.get("module")
                stopped_module = module if isinstance(module, str) and module else None
                stopped_module_recorded = "module" in event
            else:
                launches = True
        elif name == "module_started":
            if not launches:
                modules = _ended(modules)
            modules[str(event.get("module"))] = "running"
        elif name == "module_accepted":
            modules[str(event.get("module"))] = "done"
        elif name == "delivery_started":
            modules, report = _ended(modules), "running"
        elif name == "delivered":
            report, delivered = "done", True
    return Progress(
        modules, report, delivered, stop, recorded, stopped_module, stopped_module_recorded
    )


def _end_torn_line(handle: io.FileIO) -> bytes:
    """What must precede the next line of a log whose last line has no newline (a launch killed
    mid-write); appended to as it is, the next event would share that line and `read_events`
    would refuse the log from then on. An unparsable remainder is an event never recorded: it is
    cut off, with a logged warning. A whole event keeps its line: the newline it lacks is
    returned."""
    end = handle.seek(0, io.SEEK_END)
    if not end:
        return b""
    handle.seek(end - 1)
    if handle.read(1) == b"\n":
        return b""
    handle.seek(0)
    data = handle.read()
    cut = data.rfind(b"\n") + 1
    try:
        json.loads(data[cut:])
    except (ValueError, RecursionError):
        _LOG.warning("the run event log ended in a torn line; %d bytes dropped", end - cut)
        handle.truncate(cut)
        return b""
    return b"\n"


def append_event(directory: Path, event: str, **fields: str | int | list[str] | None) -> None:
    """Append one ASCII JSON line, then flush and fsync it. Amounts are ``str(Decimal)``.

    Documented fail-open: the log is advisory, so an OSError (disk full, permissions) is
    surfaced as a RuntimeWarning and the write is skipped; it never stops or fails a run.
    A write that fails part-way is cut back to the file's size before it, and a torn last line
    left by a killed launch is ended first (`_end_torn_line`), so the next event starts on its
    own line and the log stays readable.
    """
    if event == "stopped":
        fields.setdefault("module", None)  # An explicit run-level stop, distinct from legacy logs.
    record = {"at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "event": event, **fields}
    line = (json.dumps(record) + "\n").encode("ascii")
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with _APPENDING, (directory / EVENTS).open("a+b", buffering=0) as handle:
            line = _end_torn_line(handle) + line
            before = handle.seek(0, io.SEEK_END)
            try:
                if handle.write(line) != len(line):  # unbuffered: a short write is a torn line
                    raise OSError("short write")
                os.fsync(handle.fileno())
            except OSError:
                handle.truncate(before)
                raise
    except OSError as error:
        warnings.warn(f"run event not recorded: {event}: {error}", RuntimeWarning, stacklevel=2)


_KEY_EVENTS = frozenset(
    {
        "launch_started",
        "module_started",
        "module_accepted",
        "delivery_started",
        "delivered",
        "stopped",
        "compaction_multiple",
        "values_dropped_on_repair",
        "dropped_values_check_failed",
        "context_compaction_started",
        "context_compacted",
        "compaction_uncharged",
        "compaction_charge_late",
    }
)


def _parse_event_line(line: str, path_name: str, number: int) -> Any:
    try:
        return json.loads(line)
    except (ValueError, RecursionError) as error:  # nested too deep is not an event either
        raise ValueError(f"{path_name}: line {number} is not valid JSON") from error


def _scan_prefix_events(
    handle: io.BufferedReader, tail_start: int, path_name: str, limit: int
) -> tuple[list[dict[str, Any]], int]:
    handle.seek(0)
    kept: deque[tuple[dict[str, Any], int]] = deque()
    retained_bytes = 0
    last_launch: dict[str, Any] | None = None
    number = 0
    while handle.tell() < tail_start:
        raw_line = handle.readline(tail_start - handle.tell())
        if not raw_line:
            break
        number += 1
        parsed = _parse_event_line(raw_line.decode("utf-8", errors="replace"), path_name, number)
        if isinstance(parsed, dict) and parsed.get("event") in _KEY_EVENTS:
            if parsed.get("event") == "launch_started":
                last_launch = parsed
            kept.append((parsed, len(raw_line)))
            retained_bytes += len(raw_line)
            while retained_bytes > limit and kept:
                _, dropped = kept.popleft()
                retained_bytes -= dropped
    events = [item for item, _ in kept]
    if last_launch is not None and not any(e.get("event") == "launch_started" for e in events):
        events.insert(0, last_launch)
    return events, number


def read_events(path: Path, limit: int = 4 * 1024 * 1024) -> list[dict[str, Any]]:
    """Read at most ``limit`` bytes of recent events; preserve older state and review markers.

    A log larger than ``limit`` stream-scans older lines to retain launch, module-state,
    review and stop events, then yields the newest events (the last ``limit`` bytes, the cut
    line dropped from the tail) with a warning, so concurrent-launch, review and stop state
    are preserved. An unparsable earlier line raises ValueError naming its line number.
    """
    prefix_events: list[dict[str, Any]] = []
    prefix_lines = 0
    with path.open("rb") as handle:
        size = handle.seek(0, io.SEEK_END)
        if size > limit:
            tail_seek = size - limit - 1
            handle.seek(tail_seek)
            raw = handle.read()
            cut = raw.find(b"\n")
            if cut >= 0:
                tail_start = tail_seek + cut + 1
                raw = raw[cut + 1 :]
                prefix_events, prefix_lines = _scan_prefix_events(
                    handle, tail_start, path.name, limit
                )
            else:
                raw = b""
            _LOG.warning("%s exceeds %d bytes; older non-state events omitted", path, limit)
        else:
            handle.seek(0)
            raw = handle.read(limit)
    lines = raw.decode("utf-8", errors="replace").splitlines()
    events = prefix_events
    for offset, line in enumerate(lines, start=1):
        number = prefix_lines + offset
        try:
            events.append(json.loads(line))
        except (ValueError, RecursionError) as error:  # nested too deep is not an event either
            if offset == len(lines):
                break
            raise ValueError(f"{path.name}: line {number} is not valid JSON") from error
    return events


def stop_fields(error: BaseException) -> dict[str, str]:
    """The fixed stop kind, causal module if known, and listed checker reason if present."""
    fields = {"reason": stop_reason(error)}
    module = getattr(error, "causal_module", None)
    if isinstance(module, str) and module:
        fields["module"] = module
    if isinstance(error, ModuleNotAccepted | ResponseRefused):
        fields |= reason_field(error.checker_reason)
    return fields


def _message_stop_reason(message: str) -> str | None:
    if message.startswith("cpos_live_stopped"):
        return "budget" if "overrun=True" in message else "provider"
    for prefixes, code in (
        (("cpos_module_failed", "cpos_live_not_accepted", "cpos_retained_rejected"), "checker"),
        (("cpos_interrupted", "cpos_live_already_started"), "interrupted"),
    ):
        if message.startswith(prefixes):
            return code
    if "compact prompt exceeds" in message.lower():
        return "context_limit"
    return None


def stop_reason(error: BaseException) -> str:
    """Fixed reason a live run stopped: signal_authority_revoked, turn_limit, context_limit,
    budget, checker, provider, interrupted, ruling or other."""
    if isinstance(error, SignalAuthorityRevoked):
        return "signal_authority_revoked"
    if isinstance(error, ModuleNotAccepted) and error.turn_limit_exhausted:
        return "turn_limit"
    if isinstance(error, RunStopped | BudgetExhausted):
        # Only a cap or an overrun is a spending stop; any other RunStopped (an unknown charge)
        # is the provider's, and the cap was not what stopped the run.
        return "budget" if isinstance(error, BudgetExhausted | OverrunStop) else "provider"
    return _message_stop_reason(str(error)) or (
        "ruling" if isinstance(error, LivePauseInForce) else "other"
    )
