"""Run activity for the library page: module progress, spend and the written activity.js."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import asdict, replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

from deploy_vii.contracts import PATHWAY_MODULES, PathwayId
from deploy_vii.registry import plan
from deploy_workflow import platform_io
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.inbox.plain_reason import served_reason
from deploy_workflow.inbox.runs import Record, Status, cap_of
from deploy_workflow.model.budget import BudgetError, exact_sum, read_reservation_snapshot
from deploy_workflow.model.pricing import money_text
from deploy_workflow.owners.cpos_custom import CustomRefused, complete
from deploy_workflow.owners.cpos_launch import custom_owned_modules
from deploy_workflow.owners.cpos_launch_methods import METHODS, NOT_ANALYTICAL
from deploy_workflow.run_events import EVENTS, progress, read_events

log = logging.getLogger(__name__)

STALLED_AFTER = 3600  # seconds without a new event
KEPT_ENDED = 200
# Ended statuses whose launcher the scheduler knows is gone: _reap saw it exit, or it never started.
# "interrupted" is excluded: a run cut short before its process ID was saved may still spend.
# So is a run with a start time but no process ID, whatever its status: "failed: could not be
# started" after Popen (scheduler start path) leaves a live child; see _shown.
_SETTLED: frozenset[Status] = frozenset({"finished", "failed", "capped", "rejected"})
_TIME = "%Y-%m-%dT%H:%M:%SZ"
_ORDER = {"running": 0, "queued": 1}


def custom_modules(chosen: Sequence[str]) -> tuple[str, ...]:
    """A custom run's modules as the launcher completes the analyst's choice (CP-0, CP-1 and every
    required producer included), for the views that show a run before its modules start. A
    choice the rules refuse (a record edited by hand; the launcher refuses it too) is logged and
    gives none."""
    try:
        return complete(chosen, owned=custom_owned_modules()).modules
    except (CustomRefused, TypeError) as refused:  # TypeError: a non-text entry
        # Documented fail-open (display only): the run's views fall back to the pathway's list.
        log.warning("a custom run's modules cannot be completed (%s)", refused)
        return ()


def module_states(
    pathway: str,
    events: Sequence[Mapping[str, Any]],
    chosen: Sequence[str] = (),
    *,
    pinned: Sequence[str] | None = None,
) -> list[list[str]]:
    """[[module, waiting|running|done|stopped], ...] in plan order, then the final Report entry
    (`run_events.progress`). ``chosen`` is the run's requested modules: a custom run lists them
    completed (`custom_modules`), so the modules it will add show as waiting before they start.
    ``pinned`` is the ordered module roster saved from the approved default preview."""
    state = progress(events)
    # A pathway the plan does not know (a record edited by hand) has no modules to show.
    listed = PATHWAY_MODULES.get(cast(PathwayId, pathway), ())
    if pathway == "custom":
        listed = custom_modules(chosen) or listed
    elif pinned is not None and listed:
        # This run's ordered pin is the roster: a newer pathway default must not change it.
        listed = tuple(module for module in pinned if module not in {"CP-MODEL", "CP-8"})
    # An explicit --modules run may start a module the preset does not list.
    extra = sorted(m for m in state.modules if m in METHODS and m not in listed)
    if pinned is not None and pathway != "custom" and listed:
        modules = (*listed, *extra)
    else:
        modules = plan((*(m for m in listed if m not in NOT_ANALYTICAL), *extra)) if listed else ()
    states = [[m, state.modules.get(m, "waiting")] for m in modules]
    return [*states, ["Report", state.report]]


def spent(run_dir: Path) -> Decimal | None:
    """Settled charges plus the full hold of unknown ones; None when the journal cannot be read."""
    live = run_dir / "live"
    try:
        if not live.exists() and not live.is_symlink():
            return Decimal(0)
        if not live.is_dir():
            raise BudgetError("live is not a folder")
        amounts = [
            item.settled_usd
            if item.status in ("settled", "overrun") and item.settled_usd is not None
            else item.usd
            for item in read_reservation_snapshot(live)
            if item.status in ("settled", "overrun", "unknown", None)
        ]
        return exact_sum(amounts)
    except (BudgetError, OSError, RecursionError) as error:
        # Documented fail-open (display only): an unreadable journal shows as an unknown spend.
        log.warning(
            "budget journal under %s unreadable (%s); spend shown as unknown", run_dir, error
        )
        return None


def _events(run_dir: Path, run_id: str) -> tuple[list[dict[str, Any]], bool]:
    """The events, and whether a log was read (False: there is none, or the fail-open below)."""
    try:
        # A valid JSON line need not be an event; only objects are kept.
        return [e for e in read_events(run_dir / EVENTS) if isinstance(e, dict)], True
    except FileNotFoundError:
        return [], False  # no log yet (a prepared run waiting for a slot): nothing to report
    except (OSError, ValueError) as error:
        # Documented fail-open (display only): an unreadable log shows every module as waiting.
        log.warning("run %s: event log unreadable (%s); modules shown as waiting", run_id, error)
        return [], False


def _age_seconds(
    record: Record, events: Sequence[Mapping[str, Any]], now: datetime
) -> float | None:
    last = str(events[-1].get("at", "")) if events else ""
    text = last or record.started_at
    if not text:  # Nothing to measure from: simply not stalled.
        return None
    try:
        then = datetime.fromisoformat(text)
    except ValueError:
        log.warning("run %s: time %r cannot be parsed; stall check skipped", record.id, text)
        return None
    if then.tzinfo is None:
        then = then.replace(tzinfo=UTC)
    return (now.astimezone(UTC) - then).total_seconds()


def _entry(layout: Layout, record: Record, now: datetime) -> tuple[dict[str, Any], bool]:
    """The run's entry, and whether it is complete: a rejected run reads nothing, and any other
    run is complete only when its event log and budget journal were both there and read. One
    that is absent reads as "nothing yet", which may only mean it was out of sight this poll."""
    entry: dict[str, Any] = asdict(record)
    entry.pop("account_id", None)
    entry["files"] = list(record.files)
    if isinstance(record.reason, str):  # the stored text keeps the server's paths; this is shown
        entry["reason"] = served_reason(layout, record.reason)
    entry.pop("modules")  # the modules asked for; "modules" here is each one's state, set below
    try:  # the cap the run launches with: its own, or a record's from before per-pathway caps
        entry["cap"] = str(cap_of(record))
    except (ValueError, TypeError):
        # Documented fail-open: a hand-edited record shows no cap (and cannot be started).
        entry["cap"] = None
    run_dir = layout.runs / record.id
    events: list[dict[str, Any]] = []
    complete = record.status == "rejected"
    if record.status != "rejected" and run_dir.is_dir():
        events, readable = _events(run_dir, record.id)
        entry["modules"] = module_states(
            record.pathway,
            events,
            record.modules,
            pinned=record.preset_modules,
        )
        amount = spent(run_dir)
        entry["spent"] = None if amount is None else money_text(amount)
        complete = readable and amount is not None and (run_dir / "live").is_dir()
    if record.status == "running":
        age = _age_seconds(record, events, now)
        if age is not None and age > STALLED_AFTER:
            entry["stalled"] = True
    return entry, complete


def _shown(
    layout: Layout, record: Record, now: datetime, kept: dict[str, tuple[Record, dict[str, Any]]]
) -> dict[str, Any]:
    """The entry for a shown run; an ended run with a gone launcher is read once, not per poll."""
    if record.status not in _SETTLED or (record.started_at and not record.pid):
        return _entry(layout, record, now)[0]
    saved = kept.get(record.id)
    if saved is not None and saved[0] == record:  # any changed field is a miss
        return saved[1]
    entry, complete = _entry(layout, record, now)
    if complete:  # a fail-open result is read again next poll
        kept[record.id] = (replace(record), entry)
    return entry


def snapshot(
    layout: Layout,
    records: Sequence[Record],
    *,
    now: datetime,
    held: str = "",
    kept: dict[str, tuple[Record, dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """``kept`` is the caller's store of finished entries (run ID -> record, entry); pass the
    same dict on every poll to read each ended run once. It is pruned to the runs shown."""
    store = {} if kept is None else kept
    live = [r for r in records if r.status in _ORDER]
    live.sort(key=lambda r: (_ORDER[r.status], r.id))
    ended = [r for r in records if r.status not in _ORDER]
    ended.sort(key=lambda r: (r.ended_at or r.claimed_at, r.id), reverse=True)
    shown = [*live, *ended[:KEPT_ENDED]]
    runs = [_shown(layout, r, now, store) for r in shown]
    for run_id in store.keys() - {r.id for r in shown}:
        del store[run_id]
    return {
        "updated": now.astimezone(UTC).strftime(_TIME),
        "held": held,
        "runs": runs,
    }


def write(layout: Layout, data: Mapping[str, Any]) -> None:
    """Write _engine/activity.js through a temporary file, then ``os.replace`` it."""
    text = json.dumps(data, ensure_ascii=True, allow_nan=False).replace("<", "\\u003c")
    layout.engine.mkdir(parents=True, exist_ok=True)
    platform_io.write_atomic(
        layout.engine / "activity.js",
        f"window.RUN_ACTIVITY={text};window.onRunActivity&&window.onRunActivity();\n",
    )
