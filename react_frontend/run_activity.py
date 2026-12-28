"""Project RBOT-HTML's run records and recorded milestones for the React activity pages."""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import stat
import threading
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from itertools import islice
from pathlib import Path
from typing import Any

from deploy_vii.registry import is_audit_id
from deploy_workflow import http_base
from deploy_workflow.inbox import activity, runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.inbox.plain_reason import plain_reason as _plain_reason
from deploy_workflow.intel.news_pack import (
    NEWS_PACK_SEALED_NAME,
    NEWS_PACK_VIEW_NAME,
    is_news_pack_reserved,
)
from deploy_workflow.library_index import Refused, chain_execution, read_inside
from deploy_workflow.model.budget import BudgetError, exact_sum, read_reservation_snapshot
from deploy_workflow.model.pricing import money_text
from deploy_workflow.owners.cpos_launch import METHODS
from deploy_workflow.run_events import EVENTS, CheckerReason, progress, read_events
from deploy_workflow.run_start import submissions

from . import admission, run_metadata
from .admission import _is_link
from .admission import _open_regular_reader as _open_record_file
from .run_metadata import execution, library_admission, module_outputs

_DEFAULT_LOAD_READABLE = runs.load_readable
_DEFAULT_RUN_LOAD = runs._load

_MAX_STATE_DIRS = 64
_MAX_RECORDS_PER_DIR = 2048

type _StatToken = tuple[int | None, ...]
type _DirKey = tuple[str, int, int]
type _Candidate = tuple[str, os.stat_result | None]
type _CachedRecord = tuple[_StatToken, runs.Record]


@dataclass
class _DirCache:
    generation: int
    records: OrderedDict[str, _CachedRecord]


type _CacheVersion = tuple[_DirCache | None, int]


_RECORD_LOCK = threading.Lock()
_RECORD_CACHE: OrderedDict[_DirKey, _DirCache] = OrderedDict()
# Invalidates scans that observed no directory entry before a structural removal.
_CACHE_EPOCH: int = 0


def clear_record_cache() -> None:
    """Discard cached run records and stat tokens."""
    global _CACHE_EPOCH
    with _RECORD_LOCK:
        _RECORD_CACHE.clear()
        _CACHE_EPOCH += 1


def _stat_token(i: os.stat_result) -> _StatToken:
    base = (i.st_dev, i.st_ino, i.st_mode, i.st_size, i.st_mtime_ns, i.st_ctime_ns)
    return base


def _clone_record(record: runs.Record) -> runs.Record | None:
    cloned = copy.copy(record)
    limits = record.approved_summary_limits
    if limits is not None:
        try:
            cloned.approved_summary_limits = copy.deepcopy(limits) if limits else []
        except RecursionError:
            return None
    return cloned


def _is_record_name(name: str) -> bool:
    if name == runs._REGISTRY or name.startswith("."):
        return False
    return name.endswith(".json")


def _scan_state_entries(state: Path) -> list[_Candidate]:
    candidates: list[_Candidate] = []
    with os.scandir(state) as entries:
        for entry in entries:
            name = entry.name
            if not _is_record_name(name):
                continue
            try:
                info = entry.stat(follow_symlinks=False)
            except OSError:
                candidates.append((name, None))
                continue
            plain = stat.S_ISREG(info.st_mode) and not _is_link(info)
            candidates.append((name, info if plain else None))
    return candidates


def _plain_state_identity(state: Path) -> tuple[int, int] | None:
    try:
        for folder in (*reversed(state.parents), state):
            info = folder.lstat()
            if _is_link(info) or not stat.S_ISDIR(info.st_mode):
                return None
    except OSError:
        return None
    return info.st_dev, info.st_ino


def _scan_plain_state(state: Path) -> tuple[_DirKey, _CacheVersion, list[_Candidate]] | None:
    identity = _plain_state_identity(state)
    if identity is None:
        return None
    try:
        dir_key: _DirKey = (str(state.resolve()), *identity)
        with _RECORD_LOCK:
            entry = _RECORD_CACHE.get(dir_key)
            version: _CacheVersion = (
                entry,
                entry.generation if entry is not None else _CACHE_EPOCH,
            )
        candidates = _scan_state_entries(state)
    except OSError:
        return None
    return (dir_key, version, candidates) if _plain_state_identity(state) == identity else None


def _same_record(info: os.stat_result, opened: os.stat_result) -> bool:
    expected, actual = _stat_token(info), _stat_token(opened)
    return expected == actual


def _read_guarded_record(path: Path, info: os.stat_result) -> runs.Record | None:
    try:
        reader = _open_record_file(path)
        if reader is None:
            return None
        with reader:
            opened = os.fstat(reader.fileno())
            if not _same_record(info, opened):
                return None
            raw = reader.read()
            if _stat_token(os.fstat(reader.fileno())) != _stat_token(opened):
                return None
    except OSError:
        # The original loader decides readability when the guarded read cannot be used.
        return None
    return admission._decode_record(raw)


def _load_record_miss(
    path: Path, info: os.stat_result | None
) -> tuple[runs.Record | None, _CachedRecord | None]:
    try:
        if info is not None and (record := _read_guarded_record(path, info)) is not None:
            cloned = _clone_record(record)
            return record, (_stat_token(info), cloned) if cloned is not None else None
        record = runs._load(path)
    except (ValueError, TypeError, AttributeError):
        return None, None
    return (record if isinstance(record.id, str) else None), None


def _lookup_cached_records(
    dir_key: _DirKey, candidates: Sequence[_Candidate]
) -> tuple[dict[str, runs.Record], bool]:
    hits: dict[str, runs.Record] = {}
    with _RECORD_LOCK:
        entry = _RECORD_CACHE.get(dir_key)
        if entry is None:
            return hits, False
        _RECORD_CACHE.move_to_end(dir_key)
        for name, info in candidates:
            cached = entry.records.get(name)
            if info is not None and cached is not None and cached[0] == _stat_token(info):
                entry.records.move_to_end(name)
                hits[name] = cached[1]
        return hits, len(entry.records) != len(hits)


def _update_dir_cache(
    dir_key: _DirKey,
    version: _CacheVersion,
    hits: Mapping[str, runs.Record],
    newly_loaded: dict[str, _CachedRecord],
) -> None:
    """Prune deleted entries and commit records if the cache version still matches."""
    global _CACHE_EPOCH
    with _RECORD_LOCK:
        current = _RECORD_CACHE.get(dir_key)
        expected_entry, expected_version = version
        if current is None:
            if expected_entry is not None or _CACHE_EPOCH != expected_version or not newly_loaded:
                return
            current = _DirCache(generation=0, records=OrderedDict())
            _RECORD_CACHE[dir_key] = current
        elif current is not expected_entry or current.generation != expected_version:
            return
        for stale in [k for k in current.records if k not in hits and k not in newly_loaded]:
            del current.records[stale]
        for name, item in newly_loaded.items():
            current.records[name] = item
            current.records.move_to_end(name)
            if len(current.records) > _MAX_RECORDS_PER_DIR:
                current.records.popitem(last=False)
        if not current.records:
            _RECORD_CACHE.pop(dir_key, None)
            _CACHE_EPOCH += 1
            return
        current.generation += 1
        _RECORD_CACHE.move_to_end(dir_key)
        if len(_RECORD_CACHE) > _MAX_STATE_DIRS:
            _RECORD_CACHE.popitem(last=False)
            _CACHE_EPOCH += 1


def _load_readable_cached(layout: Layout) -> tuple[list[runs.Record], list[str]]:
    """Stat-validated per-workspace cache preserving runs.load_readable(layout) semantics."""
    # Windows file ctime is creation time and cannot detect an in-place edit with restored mtime.
    if os.name == "nt":
        return runs.load_readable(layout)
    if runs.load_readable is not _DEFAULT_LOAD_READABLE or runs._load is not _DEFAULT_RUN_LOAD:
        return runs.load_readable(layout)
    state = layout.state.absolute()
    scan = _scan_plain_state(state)
    if scan is None:
        return runs.load_readable(layout)

    dir_key, version, candidates = scan
    hits, has_stale = _lookup_cached_records(dir_key, candidates)
    records: list[runs.Record] = []
    bad_files: list[str] = []
    newly_loaded: dict[str, _CachedRecord] = {}
    for name, info in candidates:
        if (cached := hits.get(name)) is not None:
            if (cloned := _clone_record(cached)) is not None:
                records.append(cloned)
                continue
            del hits[name]
            has_stale = True
            info = None
        record, cache_entry = _load_record_miss(state / name, info)
        if record is None:
            bad_files.append(name)
        else:
            records.append(record)
            if cache_entry is not None:
                newly_loaded[name] = cache_entry
    if (len(hits) != len(candidates) or has_stale) and _plain_state_identity(state) != dir_key[1:]:
        return runs.load_readable(layout)
    if newly_loaded or has_stale:
        _update_dir_cache(dir_key, version, hits, newly_loaded)
    return sorted(records, key=lambda r: r.id), sorted(bad_files)


_MODULE_EVENTS = frozenset({"module_started", "module_accepted", "draft_rejected"})
_RUN_EVENTS = frozenset(
    {"delivery_started", "delivered", "stopped", "changes_not_produced", "model_not_published"}
)
_LOG = logging.getLogger(__name__)
_FEED_LIMIT = 80
_ENDED: tuple[runs.Status, ...] = ("failed", "capped", "rejected", "interrupted")
_ENDED_SHOWN = 20
_PUBLISHED = "window.RUN_ACTIVITY="  # how deploy_workflow.inbox.activity.write opens the file


def _usage(directory: Path) -> dict[str, str | None]:
    """Break cap usage into settled charges and unresolved holds from the same journal."""
    live = directory / "live"
    try:
        if not live.exists() and not live.is_symlink():
            settled = held = Decimal(0)
        else:
            if not live.is_dir():
                raise BudgetError("live is not a folder")
            rows = read_reservation_snapshot(live)
            settled = exact_sum(
                row.settled_usd
                for row in rows
                if row.status in ("settled", "overrun") and row.settled_usd is not None
            )
            held = exact_sum(row.usd for row in rows if row.status in ("unknown", None))
        return {
            "spent": money_text(exact_sum((settled, held))),
            "settled_spent": money_text(settled),
            "held": money_text(held),
        }
    except (BudgetError, OSError, RecursionError):
        return {"spent": None, "settled_spent": None, "held": None}


def _milestone(raw: dict[str, Any], modules: set[str]) -> dict[str, str] | None:
    name, at = raw.get("event"), raw.get("at")
    if not isinstance(name, str) or not isinstance(at, str):
        return None
    try:
        datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None
    if name in _RUN_EVENTS:
        return {"kind": name, "at": at}
    module = raw.get("module")
    if name in _MODULE_EVENTS and isinstance(module, str) and module in modules:
        return {"kind": name, "at": at, "module": module}
    return None


def _audit_open_at_last_stop(events: Sequence[dict[str, Any]]) -> bool:
    # Replay up to the stop: progress marks open tasks as stopped at the boundary, the same
    # state it keeps for interrupted tasks from older launches.
    for index in reversed(range(len(events))):
        if events[index].get("event") == "stopped":
            before_stop = progress(islice(events, index))
            return any(
                state == "running" and is_audit_id(code)
                for code, state in before_stop.modules.items()
            )
    return False


def _event_fields(
    directory: Path, modules: set[str]
) -> dict[str, list[dict[str, str]] | str | None]:
    try:
        events = [raw for raw in read_events(directory / EVENTS) if isinstance(raw, dict)]
    except FileNotFoundError:
        return {"events": []}
    except (OSError, ValueError):
        return {"events": None}
    state = progress(events)
    milestones = [item for raw in events if (item := _milestone(raw, modules)) is not None]
    fields: dict[str, list[dict[str, str]] | str | None] = {"events": milestones[-_FEED_LIMIT:]}
    if state.stopped_module_recorded:
        module = state.stopped_module
        valid = module in modules and module != "Report" and not is_audit_id(module)
        fields["stopped_module"] = module if valid else None
    elif state.stop == "checker" and _audit_open_at_last_stop(events):
        fields["stopped_module"] = None
    return fields


def _log_ended(directory: Path) -> bool:
    """Whether the run's log shows its launch ended: delivered, or a stop no later start followed.
    Read from the log, not the process: probing a PID the scheduler's ``Popen`` tracks could reap
    it and take its exit status (``runs.alive``)."""
    try:
        state = progress(e for e in read_events(directory / EVENTS) if isinstance(e, dict))
    except (OSError, ValueError):
        return False  # display only: no readable log is no sign of an end
    return state.delivered or state.stop is not None


def _manifest(directory: Path) -> dict[str, Any]:
    try:
        manifest = json.loads(read_inside(directory, "workflow.json"))
    except (Refused, OSError, ValueError, RecursionError):
        return {}
    return manifest if isinstance(manifest, dict) else {}


def _planned(manifest: dict[str, Any], fallback: list[list[str]]) -> list[list[str]]:
    instructions = manifest.get("instructions")
    if not isinstance(instructions, dict):
        return fallback
    codes = [code for code in instructions if code in METHODS]
    if not codes:
        return fallback
    states = dict(fallback)
    return [[code, states.get(code, "waiting")] for code in (*codes, "Report")]


def _cap(manifest: dict[str, Any], recorded: str | None) -> str | None:
    amount = manifest.get("provider_cap_usd")
    if isinstance(amount, str):
        try:
            pinned = Decimal(amount)
            if pinned.is_finite() and pinned >= 0:
                return str(pinned)
        except InvalidOperation:
            pass
    return recorded


def _held(layout: Layout) -> str:
    """Why the scheduler holds the queue or the ended runs, from the activity file it writes."""
    try:
        text = (layout.engine / "activity.js").read_text(encoding="utf-8")
        if not text.startswith(_PUBLISHED):
            return ""
        held = json.JSONDecoder().raw_decode(text, len(_PUBLISHED))[0]["held"]
    except (OSError, ValueError, LookupError, TypeError):
        # Documented fail-open (display only): with no readable file (none is written before the
        # first poll) the note is left out; the runs themselves are read from their records.
        return ""
    return held if isinstance(held, str) else ""


_TRY_AGAIN = "To try again, choose Use this run's inputs on the run's page."
_REPEATS = "If it ends the same way again, ask whoever runs the service to check the run's"
_ASK_LOG = f"{_REPEATS} log."
_ASK_RECORD = f"{_REPEATS} record."
# The scheduler writes the details of a failure of its own (a start, a filing, a save, a rebuild)
# to the service's log, not to the run's log (``logs/<run>.log`` holds only the launcher's output).
_SERVICE_LOG_THEN_TRY_AGAIN = (
    "Ask whoever runs the service to check the service's log, then choose Use this run's inputs on "
    "the run's page."
)
_NO_REASON = (
    f"The run ended before it finished, and the service recorded no reason. {_TRY_AGAIN} {_ASK_LOG}"
)
_UNCLASSIFIED = (
    f"The run stopped for a reason the service did not classify. {_TRY_AGAIN} {_ASK_LOG}"
)
_NOT_LISTED = (
    "The run finished, but the library would not list it, so it has no report. "
    f"{_TRY_AGAIN} {_ASK_RECORD}"
)
_DELIVERIES = (
    "The run finished, but the service did not find exactly one delivery for it, so it has no "
    f"report. {_TRY_AGAIN} {_ASK_RECORD}"
)
_NOT_FILED = (
    "The run finished, but the service could not file its report. Ask whoever runs the service "
    "to check the service's log before starting it again."
)
_NOT_STARTED = f"The run could not be started, so it did not run. {_SERVICE_LOG_THEN_TRY_AGAIN}"
_NOT_SAVED = (
    "The service stopped this run because it could not save the run's record. "
    f"{_SERVICE_LOG_THEN_TRY_AGAIN}"
)
_NO_CONTEXT = f"The run's submission record was missing, so it was not started. {_TRY_AGAIN}"
_NOT_REBUILT = (
    "The library could not be rebuilt, so runs that have ended wait to be filed. The service "
    "tries again on each check; if this stays, ask whoever runs the service to check the "
    "service's log."
)
# What ``runs.outcome`` stores as "stopped at the cap" and the scheduler as "approval not in place".
_CAPPED = "The run reached its spending cap and stopped before the report."
_REJECTED = "The run was not started because its approval was not in place."
_UNREADABLE_RECORD = (
    "this run's record cannot be read; ask whoever runs the service to check its log"
)
_STOPPED = re.compile(r"stopped: (?P<kind>.*)", re.DOTALL)  # ``outcome``: the log's stop kind
_STOPS = {  # the kinds ``run_events.stop_reason`` writes (budget ends as "capped", not here)
    "provider": (
        "The run stopped because of a problem with a model provider call, not because it "
        f"reached the spending cap. {_TRY_AGAIN}"
    ),
    "checker": f"The run stopped because a module's answer did not pass the checks. {_TRY_AGAIN}",
    "turn_limit": (
        "The run stopped because a module reached its turn limit before submitting an answer. "
        f"Raise Turns per module under Advanced context or start again. {_TRY_AGAIN}"
    ),
    "context_limit": (
        "The run stopped because a module's prompt exceeded the model context limit before "
        f"finishing. {_TRY_AGAIN}"
    ),
    "interrupted": f"The run was interrupted before it finished. {_TRY_AGAIN}",
    "ruling": (  # ``LivePauseInForce``: the recorded approval of paid model calls is not in place
        "The run stopped because the approval that lets the service make paid model calls was not "
        "in place for this setup. Starting it again will stop the same way until whoever runs the "
        "service puts it in place."
    ),
}
# A checker stop whose refusing check the engine listed (``run_events.CheckerReason``).
_CHECKER_REASONS: Mapping[str, str] = {
    CheckerReason.NO_AGREEMENT_CHOSEN: (
        "The run stopped at the checks: no agreement was chosen under Legal documents, and the "
        "legal and covenant review did not stop there, as it must without one. Add the executed "
        "agreement to the documents and choose it under Legal documents, or leave out the legal "
        f"and covenant review. {_TRY_AGAIN}"
    ),
}
# The scheduler's other failure reasons (``runs.outcome``, ``Scheduler``), each with the
# reader's sentence. The stored text, with its exit code, log path, file and module codes, stays
# in the run record.
_REASONS = (
    (re.compile(r"stopped at the cap"), _CAPPED),
    (re.compile(r"approval not in place"), _REJECTED),
    (re.compile(r"launcher exited -?\d+; see logs/\S+\.log"), _NO_REASON),  # -N: signal N
    (re.compile(r"not listed: .*", re.DOTALL), _NOT_LISTED),
    (re.compile(r"expected one deliveries/\*/delivery\.json, found \d+"), _DELIVERIES),
    (re.compile(r"could not be filed: .*", re.DOTALL), _NOT_FILED),
    (re.compile(r"could not be started: .*", re.DOTALL), _NOT_STARTED),
    (
        re.compile(r"stopped by the scheduler: its record could not be saved .*", re.DOTALL),
        _NOT_SAVED,
    ),
    (
        re.compile(r"no context\.json in _engine/drops/\S+; submit it again from the run page"),
        _NO_CONTEXT,
    ),
)


# The held note's rebuild failure, with the library's error in parentheses (``Scheduler``). The
# scheduler joins its held notes with "; ", so another note may follow it.
_REBUILD_NOTE = re.compile(
    r"the library could not be rebuilt \(.*?\); ended runs wait for it(?P<more>; (?P<next>.?))?",
    re.DOTALL,
)


def _in_readers_words(reason: str) -> str:
    """A failure reason or held note the scheduler wrote, as what happened and what to do; any
    other text as stored."""
    if stopped := _STOPPED.fullmatch(reason):
        return _STOPS.get(stopped["kind"], _UNCLASSIFIED)
    for pattern, text in _REASONS:
        if pattern.fullmatch(reason):
            return text
    return _REBUILD_NOTE.sub(
        lambda note: _NOT_REBUILT + (" " + note["next"].upper() if note["more"] else ""), reason
    )


def _stopped_by(reason: str) -> str:
    """The kind of stop the run's log ended on, when the scheduler stored one the page has a
    sentence for (``_STOPS``); else empty. The page words a module's stop by it: a checker stop is
    the module the checks refused."""
    stopped = _STOPPED.fullmatch(reason)
    return stopped["kind"] if stopped and stopped["kind"] in _STOPS else ""


def _shown(layout: Layout, reason: str) -> str:
    """A reason in the reader's words, and without absolute paths, from the service's own root
    folder."""
    return _plain_reason(str(layout.root.resolve()), os.sep, _in_readers_words(reason))


def _checker_sentence(directory: Path) -> str | None:
    """The sentence for the listed reason the run's log recorded with its checker stop; None for
    no log, no code, an unknown code or a later stop without one."""
    log_file = directory / EVENTS
    if directory.resolve() != directory or log_file.is_symlink():
        return None
    try:
        state = progress(e for e in read_events(log_file) if isinstance(e, dict))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        # Documented fail-open (display only): the generic checker sentence is sent instead, which
        # claims no cause.
        _LOG.warning("run %s: stop reason not read from its log: %s", directory.name, error)
        return None
    if state.stop != "checker" or state.checker_reason is None:
        return None
    return _CHECKER_REASONS.get(state.checker_reason)


def _run_reason(layout: Layout, run_id: str, reason: str) -> str:
    """A run's reason as sent: a checker stop's listed cause where its log recorded one."""
    if _stopped_by(reason) == "checker" and (
        sentence := _checker_sentence(layout.runs.resolve() / run_id)
    ):
        return sentence
    return _shown(layout, reason)


_TEXT_FIELDS = (
    "id",
    "issuer_name",
    "pathway",
    "status",
    "reason",
    "submitted_by",
    "claimed_at",
    "started_at",
    "ended_at",
)


def _texts_are_strings(record: runs.Record) -> bool:
    return all(isinstance(getattr(record, name), str) for name in _TEXT_FIELDS)


def _active_resumes(records: Sequence[runs.Record]) -> dict[str, str]:
    """Map stopped run ID -> the active (queued/running) resumed run of its resume chain."""
    chains = runs.resume_chains(records)
    active = {
        chains[item.id]: item.id
        for item in records
        if item.resumed_from and item.status in ("queued", "running")
    }
    return {
        item.id: active[chains[item.id]]
        for item in records
        if item.status in runs.RESUMABLE_STATUSES and chains[item.id] in active
    }


def _finished_resumes(records: Sequence[runs.Record]) -> frozenset[str]:
    """Return the run IDs whose resume chain holds a finished resumed run."""
    chains = runs.resume_chains(records)
    done = {chains[item.id] for item in records if item.resumed_from and item.status == "finished"}
    return frozenset(item.id for item in records if chains[item.id] in done)


def _resume_fields_for_live(record: runs.Record) -> dict[str, Any]:
    return {"resumed_from": record.resumed_from} if record.resumed_from else {}


def _resume_fields_for_ended(
    layout: Layout,
    record: runs.Record,
    active_resumes: Mapping[str, str],
    *,
    finished_resumes: frozenset[str] = frozenset(),
    manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    if record.resumed_from:
        fields["resumed_from"] = record.resumed_from
    if active := active_resumes.get(record.id):
        fields["active_resume"] = active
    elif record.id not in finished_resumes and submissions.can_resume_fast(
        layout, record, manifest=manifest
    ):
        fields["resumable"] = True
    return fields


def listing(layout: Layout) -> http_base.Reply:
    """The runs that are running or waiting, and the latest that ended without a report.

    Spend, run folders and absolute paths are not sent. A failure reason or held note the
    scheduler wrote (an exit code and log path, a library refusal, a failed library rebuild) is
    sent as a sentence for the reader; any other
    reason is sent as stored with the root prefix removed and any other absolute path cut to its
    last segment, so a file name can appear in it. The stored reason stays in the run record.
    """
    # Documented fail-open (display only): a record file that cannot be read, or whose text fields
    # are not strings, is left out of the list and counted in ``unreadable``. The scheduler skips a
    # file it cannot read (one slot, one daily start, a ``held`` note); a record whose text fields
    # are not strings it tracks like any other.
    readable, bad_files = _load_readable_cached(layout)
    saved = [item for item in readable if _texts_are_strings(item)]
    unreadable = len(bad_files) + len(readable) - len(saved)
    records = [item for item in saved if item.status in ("running", "queued")]
    every_ended = [item for item in saved if item.status in _ENDED]
    ended = sorted(
        every_ended, key=lambda item: (item.ended_at or item.claimed_at, item.id), reverse=True
    )[:_ENDED_SHOWN]
    snapshot = activity.snapshot(layout, records, now=datetime.now(UTC), held=_held(layout))
    root = layout.runs.resolve()
    by_id = {item.id: item for item in records}
    active = _active_resumes(saved)
    finished = _finished_resumes(saved)
    return http_base.Reply(
        200,
        {
            "updated": snapshot["updated"],
            "held": _shown(layout, snapshot["held"]),
            "runs": [
                {
                    "id": shown["id"],
                    "issuer_name": shown["issuer_name"],
                    "pathway": shown["pathway"],
                    "status": shown["status"],
                    "reason": _shown(layout, shown["reason"]),
                    "submitted_by": shown["submitted_by"],
                    "started_at": shown["started_at"],
                    "name_differs": shown["name_differs"],
                    "stalled": shown.get("stalled", False),
                    "files": len(shown["files"]),
                    "modules": _planned(
                        _manifest(root / shown["id"]),
                        shown.get(
                            "modules",
                            activity.module_states(
                                shown["pathway"],
                                [],
                                by_id[shown["id"]].modules,
                                pinned=by_id[shown["id"]].preset_modules,
                            ),
                        ),
                    ),
                    **_resume_fields_for_live(by_id[shown["id"]]),
                }
                for shown in snapshot["runs"]
            ],
            "ended": [
                {
                    "id": item.id,
                    "issuer_name": item.issuer_name,
                    "pathway": item.pathway,
                    "status": item.status,
                    "reason": _run_reason(layout, item.id, item.reason),
                    "ended_at": item.ended_at,
                    "submitted_by": item.submitted_by,
                    **_resume_fields_for_ended(layout, item, active, finished_resumes=finished),
                }
                for item in ended
            ],
            "ended_total": len(every_ended),
            "unreadable": unreadable,
        },
        {"Cache-Control": "no-store"},
    )


def _needs_module_source_resolution(workflow: dict[str, Any]) -> bool:
    sources = workflow.get("sources")
    retained = workflow.get("retained_handoffs")
    has_reserved = isinstance(sources, dict) and any(
        is_news_pack_reserved(name) for name in sources
    )
    return bool(has_reserved or (isinstance(retained, dict) and retained))


def _valid_sha(value: Any) -> str | None:
    return value if isinstance(value, str) and run_metadata._SHA.fullmatch(value) else None


def _retained_cpnews_sources(workflow: dict[str, Any]) -> dict[str, Any] | None:
    retained = workflow.get("retained_handoffs")
    if not isinstance(retained, dict):
        return None
    cp_news = retained.get("CP-NEWS")
    if not isinstance(cp_news, dict):
        return None
    source_hashes = cp_news.get("source_hashes")
    return source_hashes if isinstance(source_hashes, dict) else None


def _cpnews_has_view_pin(workflow: dict[str, Any]) -> bool:
    workflow_sources = workflow.get("sources")
    if isinstance(workflow_sources, dict) and (
        NEWS_PACK_SEALED_NAME in workflow_sources or NEWS_PACK_VIEW_NAME in workflow_sources
    ):
        return True
    retained_sources = _retained_cpnews_sources(workflow)
    return retained_sources is not None and NEWS_PACK_VIEW_NAME in retained_sources


def _workflow_cpnews_view_hash(workflow: dict[str, Any]) -> str | None:
    workflow_sources = workflow.get("sources")
    if isinstance(workflow_sources, dict) and NEWS_PACK_VIEW_NAME in workflow_sources:
        pinned = workflow_sources[NEWS_PACK_VIEW_NAME]
        return _valid_sha(pinned.get("sha256")) if isinstance(pinned, dict) else None
    retained_sources = _retained_cpnews_sources(workflow)
    if retained_sources is None:
        return None
    return _valid_sha(retained_sources.get(NEWS_PACK_VIEW_NAME))


def _cpnews_view_hash(
    reader: run_metadata._Reads,
    workflow: dict[str, Any],
) -> str | None:
    pinned = _workflow_cpnews_view_hash(workflow)
    try:
        disk_raw = reader.raw(f"inputs/{NEWS_PACK_VIEW_NAME}")
    except FileNotFoundError:
        return pinned
    disk_sha = run_metadata._sha(disk_raw)
    if pinned is not None and disk_sha != pinned:
        return None
    return disk_sha


def _expected_module_sources(
    reader: run_metadata._Reads, workflow: dict[str, Any], code: str, req_sources: Any
) -> dict[str, str] | None:
    if not isinstance(req_sources, dict):
        return None
    base = {
        name: digest
        for name, digest in run_metadata._source_hashes(workflow, code).items()
        if not is_news_pack_reserved(name)
    }
    run_metadata._with_cp8_changes(base, code, req_sources)
    if code == "CP-NEWS" and _cpnews_has_view_pin(workflow):
        view_hash = _cpnews_view_hash(reader, workflow)
        if view_hash is None:
            return None
        base[NEWS_PACK_VIEW_NAME] = view_hash
    return base


_SOURCE_RESOLUTION_OPTIONS = run_metadata._ProvenanceOptions(
    log=_LOG,
    expected_sources=_expected_module_sources,
    retained_dependencies=run_metadata._retained_dependencies,
    allow_module_retained_sources=True,
)


def _module_outputs(directory: Path, record: runs.Record) -> list[dict[str, str | None]] | None:
    def resolve(
        reader: run_metadata._Reads, workflow: dict[str, Any]
    ) -> list[dict[str, str | None]] | None:
        if not _needs_module_source_resolution(workflow):
            return module_outputs(directory, record)
        return run_metadata._resolve_module_outputs(reader, workflow, _SOURCE_RESOLUTION_OPTIONS)

    return run_metadata._module_outputs_with_policy(directory, record, resolve, log=_LOG)


def reply(layout: Layout, run_id: str) -> http_base.Reply:
    readable, bad_files = _load_readable_cached(layout)
    if f"{run_id}.json" in bad_files:
        # A run whose own record cannot be read is an error, not an answer: the page is told in
        # words, and the cause (the exception's class, not its text or path) goes to the log.
        try:
            runs._load(layout.state / f"{run_id}.json")
        except ValueError as error:
            cause = f"cause {type(error.__cause__ or error).__name__}"
        else:
            cause = "unreadable at the first read; readable on re-read"
        _LOG.error("run %s: its record cannot be read (%s)", run_id, cause)
        raise http_base.refuse(500, _UNREADABLE_RECORD)
    record = next((item for item in readable if item.id == run_id), None)
    if record is None:
        raise http_base.refuse(404, "unknown run")
    directory = layout.runs.resolve() / run_id
    if directory.resolve() != directory or (directory / EVENTS).is_symlink():
        raise http_base.refuse(404, "run activity is unavailable")
    snapshot = activity.snapshot(layout, [record], now=datetime.now(UTC))
    [shown] = snapshot["runs"]
    usage = _usage(directory)
    states = shown.get(
        "modules",
        activity.module_states(record.pathway, [], record.modules, pinned=record.preset_modules),
    )
    manifest = _manifest(directory)
    modules = _planned(manifest, states)
    active = _active_resumes(readable)
    finished = _finished_resumes(readable)
    resume_fields = _resume_fields_for_ended(
        layout,
        record,
        active,
        finished_resumes=finished,
        manifest=manifest,
    )
    if record.resumed_from:
        resume_fields["retained_modules"] = [
            module for module in record.retained_modules if not is_audit_id(module)
        ]
    return http_base.Reply(
        200,
        {
            "id": record.id,
            "issuer_name": record.issuer_name,
            "as_of": record.as_of,
            "pathway": record.pathway,
            "status": record.status,
            "reason": _run_reason(layout, record.id, record.reason),
            "stopped_by": _stopped_by(record.reason),
            "claimed_at": record.claimed_at,
            "started_at": record.started_at,
            "ended_at": record.ended_at,
            "submitted_by": record.submitted_by,
            "observed_at": snapshot["updated"],
            "approved_summary_limits": record.approved_summary_limits,
            "module_outputs": _module_outputs(directory, record),
            "library_admission": library_admission(layout, record),
            "execution": chain_execution(
                directory, execution(directory, record, manifest), manifest.get("run")
            ),
            "cap": _cap(manifest, shown.get("cap")),
            **usage,
            **resume_fields,
            "stalled": shown.get("stalled", False),
            # The listing's `held` (`held` here is the reserved amount, from `_usage`), for a run
            # that waits on the service: queued, or kept "running" after its log ended (a
            # library that could not be rebuilt); none for a run that is running.
            "held_reason": _shown(layout, _held(layout))
            if record.status == "queued" or (record.status == "running" and _log_ended(directory))
            else "",
            "modules": modules,
            **_event_fields(directory, {code for code, _ in modules}),
        },
        {"Cache-Control": "no-store"},
    )
