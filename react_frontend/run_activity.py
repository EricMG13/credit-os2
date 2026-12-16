"""Project RBOT-HTML's run records and recorded milestones for the React activity pages."""

from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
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
from deploy_workflow.owners.cpos import request_fingerprint
from deploy_workflow.owners.cpos_launch import METHODS
from deploy_workflow.run_events import EVENTS, CheckerReason, progress, read_events
from deploy_workflow.run_start import submissions

from . import run_metadata
from .library_cards import response_assessment
from .run_metadata import execution, library_admission, module_outputs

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
    readable, bad_files = runs.load_readable(layout)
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
                                shown["pathway"], [], by_id[shown["id"]].modules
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
    if code == "CP-8":
        extra = req_sources.get("changes.json")
        if isinstance(extra, str) and run_metadata._SHA.fullmatch(extra):
            base["changes.json"] = extra
    if code == "CP-NEWS" and _cpnews_has_view_pin(workflow):
        view_hash = _cpnews_view_hash(reader, workflow)
        if view_hash is None:
            return None
        base[NEWS_PACK_VIEW_NAME] = view_hash
    return base


def _origin_for_module(
    request: dict[str, Any],
    workflow: dict[str, Any],
    code: str,
    digest: str,
    expected_sources: dict[str, str],
) -> str:
    if "retained_response_sha256" not in request:
        raise Refused("response provenance not recorded")
    retained = workflow.get("retained_handoffs", {})
    if not isinstance(retained, dict):
        raise Refused("retained response pins invalid")
    pin = retained.get(code)
    recorded = request["retained_response_sha256"]
    if pin is None and recorded is None:
        return "new-response"
    if not isinstance(pin, dict) or recorded != digest or pin.get("sha256") != digest:
        raise Refused("retained response identity differs")
    if pin.get("upstream") != request["handoffs"]:
        raise Refused("retained upstream identities differ")
    pin_sources = pin.get("source_hashes")
    valid_sources = (
        expected_sources,
        run_metadata._source_hashes(workflow, "CP-8"),
        run_metadata._source_hashes(workflow, code),
    )
    if pin_sources not in valid_sources:
        raise Refused("retained source identities differ")
    return "retained-response"


def _validate_module_request(
    reader: run_metadata._Reads,
    path: str,
    workflow: dict[str, Any],
    code: str,
    upstream: dict[str, str],
) -> tuple[dict[str, Any], dict[str, str], str]:
    match = run_metadata._RESPONSE.fullmatch(path)
    if match is None:
        raise Refused("response is not in a module request folder")
    mod, fingerprint, attempt = match.groups()
    stem = path.removesuffix(".response.md")
    request = reader.object(f"{stem}.request.json")
    inputs = {key: value for key, value in request.items() if key not in {"attempt", "feedback"}}
    if type(request.get("attempt")) is not int or request["attempt"] != int(attempt):
        raise Refused("request attempt differs")
    if request_fingerprint(inputs) != fingerprint:
        raise Refused("request fingerprint differs")
    if request.get("module_id") != code or mod != code or request.get("run") != workflow["run"]:
        raise Refused("request names another run or module")
    instructions = request.get("instructions")
    instr_pin = workflow["instructions"].get(code)
    if not isinstance(instructions, str) or not isinstance(instr_pin, dict):
        raise Refused("request instructions unavailable")
    if run_metadata._sha(instructions.encode()) != instr_pin.get("sha256"):
        raise Refused("request instructions differ from workflow")
    expected_sources = _expected_module_sources(reader, workflow, code, request.get("sources"))
    if (
        expected_sources is None
        or request.get("sources") != expected_sources
        or request.get("handoffs") != upstream
    ):
        raise Refused("request source or upstream identities differ")
    return request, expected_sources, stem


def _checked_module_response(
    reader: run_metadata._Reads,
    path: str,
    workflow: dict[str, Any],
    code: str,
    upstream: dict[str, str],
) -> dict[str, str | None]:
    request, expected_sources, stem = _validate_module_request(
        reader, path, workflow, code, upstream
    )
    raw = reader.raw(path)
    digest = run_metadata._sha(raw)
    review = reader.object(f"{stem}.review.json")
    if review.get("response_sha256") != digest or review.get("issues") != []:
        raise Refused("response was not accepted by its recorded review")
    return {
        "module": code,
        "assessment": response_assessment(raw),
        "provenance": _origin_for_module(request, workflow, code, digest, expected_sources),
        "response_sha256": digest,
    }


def _one_module_output(
    reader: run_metadata._Reads,
    workflow: dict[str, Any],
    code: str,
    context: dict[str, Any],
) -> dict[str, str | None]:
    unknown: dict[str, str | None] = {
        "module": code,
        "assessment": None,
        "provenance": None,
        "response_sha256": None,
    }
    try:
        audit_hash = context["audit_hashes"].get(code)
        latest = context["latest"].get(code)
        if audit_hash is None and latest in {"module_started", "draft_rejected"}:
            return unknown
        upstream = {module: context["hashes"][module] for module in context["producers"][code]}
        pin = context["selected"].get(code)
        paths = [pin["path"]] if pin else run_metadata._paths(reader, code)
        checked = []
        for path in paths:
            try:
                value = _checked_module_response(reader, path, workflow, code, upstream)
            except (Refused, OSError, ValueError, RecursionError):
                continue
            digest = value["response_sha256"]
            expected = pin.get("sha256") if pin else audit_hash or digest
            if digest == expected:
                checked.append(value)
        return checked[0] if len(checked) == 1 else unknown
    except (Refused, OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        _LOG.warning("response identity of %s unknown: %s: %s", code, type(error).__name__, error)
        return unknown


def _module_outputs_with_sources(
    reader: run_metadata._Reads, workflow: dict[str, Any]
) -> list[dict[str, str | None]] | None:
    selected = run_metadata._selection(reader, workflow)
    events = run_metadata._events(reader)
    if events is None and not selected:
        return None
    states = progress(events or []).modules
    accepted = {code for code, state in states.items() if state == "done"}
    accepted.update(code for code in selected if code not in states)
    order, producers = run_metadata._output_graph(workflow)
    audit_hashes = run_metadata._unlogged_audit_hashes(reader, selected, producers, states)
    ordered = tuple(code for code in order if code in accepted or code in audit_hashes)
    context: dict[str, Any] = {
        "selected": selected,
        "hashes": {},
        "audit_hashes": audit_hashes,
        "producers": producers,
        "latest": {
            event["module"]: event["event"]
            for event in events or []
            if event.get("event") in {"module_started", "module_accepted", "draft_rejected"}
            and isinstance(event.get("module"), str)
        },
    }
    result: list[dict[str, str | None]] = []
    for code in ordered:
        value = _one_module_output(reader, workflow, code, context)
        if value["response_sha256"] is not None:
            context["hashes"][code] = value["response_sha256"]
        if not is_audit_id(code):
            result.append(value)
    return result


def _module_outputs(directory: Path, record: runs.Record) -> list[dict[str, str | None]] | None:
    if not os.path.lexists(directory / "workflow.json"):
        return None
    reader = run_metadata._Reads(directory)
    try:
        workflow = run_metadata._workflow(reader, record)
        if not _needs_module_source_resolution(workflow):
            return module_outputs(directory, record)
        return _module_outputs_with_sources(reader, workflow)
    except (Refused, OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        _LOG.warning(
            "run %s module outputs unavailable: %s: %s",
            record.id,
            type(error).__name__,
            error,
        )
        return None


def reply(layout: Layout, run_id: str) -> http_base.Reply:
    readable, bad_files = runs.load_readable(layout)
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
    states = shown.get("modules", activity.module_states(record.pathway, [], record.modules))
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
        resume_fields["retained_modules"] = list(record.retained_modules)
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
