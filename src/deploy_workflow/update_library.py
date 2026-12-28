"""Publish a checked CP-OS snapshot for the connected issuer library.

    uv run python apps/issuer-library/update_library.py [--workspace FOLDER]

Reads ``FOLDER/runs`` and incrementally publishes verified runs to ``FOLDER/library/library.db``.
Changed runs receive byte-verified downloads. The legacy ``data.js`` export is optional. The
React frontend serves this publication over localhost; no static page or delivered report is
written here. Runs are never changed, no analysis is run, and no provider is called.
"""

from __future__ import annotations

import argparse
import ctypes
import errno
import hashlib
import io
import json
import logging
import os
import re
import shutil
import sqlite3
import stat
import sys
import tempfile
import time
import zipfile
from collections.abc import Iterator, Mapping
from contextlib import ExitStack, closing, contextmanager
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path
from typing import Any, NamedTuple, get_args
from urllib.parse import quote, unquote, urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PACKAGED = not (ROOT / "pyproject.toml").is_file()

import deploy_vii
from deploy_vii.contracts import PathwayId
from deploy_vii.platform_io import flags, locks
from deploy_vii.registry import is_audit_id, plan
from deploy_workflow import credit_snapshot, library_index, method_specs, public_origin
from deploy_workflow.analysis_projection import ANALYSIS_APPLICABLE, owner_hold
from deploy_workflow.changes import HISTORY_SCHEMA, MAX_HISTORY_RUNS, PACK_SCHEMAS, lead_module
from deploy_workflow.changes_check import direction_verdict, page_verdicts
from deploy_workflow.changes_publication import evidence_problem
from deploy_workflow.credit_os import library_store
from deploy_workflow.credit_os.evidence import file_type
from deploy_workflow.credit_os.library_store import (
    EvidenceDocument,
    LibraryStoreError,
    RunRow,
    RunWrite,
)
from deploy_workflow.credit_os.source import UnreadableFile, regular_chunks, strict_loads
from deploy_workflow.credit_os.store import HERE as STORE_ROOT
from deploy_workflow.credit_os.store import PublicationParts, visual_catalogue, workspace_store
from deploy_workflow.credit_os_catalogue import catalogue
from deploy_workflow.credit_os_catalogue import run_record as catalogue_record
from deploy_workflow.credit_os_chips import chips, is_file_name
from deploy_workflow.derived import reuse
from deploy_workflow.library_index import (
    Library,
    Refused,
    read_pinned,
    without_reader_lead,
)
from deploy_workflow.owners import cpos_forecast
from deploy_workflow.platform_io import logical_asset_key, runtime_asset_dir
from deploy_workflow.run_events import read_events

FILES = "/files/"
WINDOWS_PUBLICATION_WAIT = 120.0
WINDOWS_PUBLICATION_POLL = 0.05
_RENAME_SWAP = 0x00000002  # macOS RENAME_SWAP (<sys/stdio.h>)
_AT_FDCWD = -100  # Linux AT_FDCWD (<fcntl.h>)
_RENAME_EXCHANGE = 2  # Linux RENAME_EXCHANGE (<linux/fs.h>)
_UNSUPPORTED_EXCHANGE_ERRNOS = frozenset(
    {errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS, errno.EINVAL}
)


def _exchange_directories(staging: Path, target: Path) -> bool:
    """Atomically exchange two existing directories when the OS supports it."""
    if sys.platform != "darwin" and not sys.platform.startswith("linux"):
        return False
    libc = ctypes.CDLL(None, use_errno=True)
    src = os.fsencode(staging)
    dst = os.fsencode(target)
    try:
        if sys.platform == "darwin":
            fn = libc.renamex_np
            fn.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
            fn.restype = ctypes.c_int
            rc = fn(src, dst, _RENAME_SWAP)
        else:
            fn = libc.renameat2
            fn.argtypes = [
                ctypes.c_int,
                ctypes.c_char_p,
                ctypes.c_int,
                ctypes.c_char_p,
                ctypes.c_uint,
            ]
            fn.restype = ctypes.c_int
            rc = fn(_AT_FDCWD, src, _AT_FDCWD, dst, _RENAME_EXCHANGE)
    except AttributeError:
        return False
    if rc == 0:
        return True
    err = ctypes.get_errno()
    if err in _UNSUPPORTED_EXCHANGE_ERRNOS:
        return False
    raise OSError(err, os.strerror(err), str(staging), None, str(target))


def relative_href(href: str) -> str:
    """A server ``/files/...`` href as a path relative to the published workspace."""
    path = unquote(urlsplit(href).path)[len(FILES) :]
    return "../" + quote(path, safe="/")


def relocate(value: Any) -> Any:
    """``value`` with every ``/files/...`` string rewritten by ``relative_href``."""
    if isinstance(value, str):
        return relative_href(value) if value.startswith(FILES) else value
    if isinstance(value, list):
        return [relocate(item) for item in value]
    if isinstance(value, dict):
        return {key: relocate(item) for key, item in value.items()}
    return value


def embedded_json(value: object) -> str:
    """JSON that cannot end its ``<script>`` element or open a comment inside it."""
    try:
        text = json.dumps(value, ensure_ascii=True, allow_nan=False)
    except ValueError as error:
        raise Refused(
            f"Not written: the page data holds a value that is not a finite number ({error})"
        ) from error
    return text.replace("<", "\\u003c")


def run_events(
    run_dir: Path, folder: str, issues: list[str]
) -> tuple[list[dict[str, Any]], str | None]:
    """Read events or return a named failure; a missing log has no events and no failure."""
    path = run_dir / "events.jsonl"
    if not path.is_symlink() and not path.exists():
        return [], None  # A replay or a run that never started: normal.
    try:
        if path.is_symlink() or not path.is_file():
            raise ValueError("not a regular file")
        events = read_events(path)
        if any(not isinstance(event, dict) for event in events):
            raise ValueError("event is not an object")
        return events, None
    except (OSError, ValueError) as error:
        issues.append(f"{folder}: events.jsonl could not be read ({type(error).__name__})")
        return [], type(error).__name__


def run_record(run_dir: Path, folder: str, issues: list[str]) -> dict[str, Any] | None:
    """The run's requested modules in deploy_vii.registry plan order, started ones first (start
    order varies run to run, so it is not used; a started module outside the plan follows them),
    with the times its event log states. Nothing is written, and no time is made up: a module with
    no event has none."""
    try:
        raw = strict_loads(b"".join(regular_chunks(run_dir / "workflow.json", follow=False)))
        requested = tuple(raw["run"]["requested_modules"])
        order = plan(requested)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        issues.append(f"{folder}: run record could not be read ({type(error).__name__})")
        return None
    events, events_issue = run_events(run_dir, folder, issues)
    seen: dict[str, dict[str, str | None]] = {}
    for event in events:
        module, at = event.get("module"), event.get("at")
        name = event.get("event")
        kind = {"module_started": "started", "module_accepted": "accepted"}.get(str(name))
        if kind and isinstance(module, str) and isinstance(at, str) and not is_audit_id(module):
            seen.setdefault(module, {"started": None, "accepted": None})
            seen[module][kind] = seen[module][kind] or at
    started = [m for m in order if seen.get(m, {}).get("started")]
    started += [m for m, t in seen.items() if t["started"] and m not in order]
    steps = [{"module": m, **seen[m]} for m in started]
    steps += [{"module": m, "started": None, "accepted": None} for m in order if m not in started]
    record = {"steps": steps, "timed": bool(started)}
    if events_issue:
        record["eventsIssue"] = events_issue
    return record


def run_records(workspace: Path, store: dict[str, Any]) -> None:
    """Add each shown run's `record` (see run_record) to the store, reading the run folder only."""
    for run in store["runs"].values():
        record = run_record(workspace / "runs" / run["folder"], run["folder"], store["issues"])
        if record:
            run["record"] = record


def method_changes(store: dict[str, Any], library: Library) -> None:
    """Carry each listed run's ``method_changes`` (methods that changed since it ran) to its store
    run, as ``methodChanges``; empty when none."""
    changed = {run["id"]: run["method_changes"] for run in library.runs}
    for run in store["runs"].values():
        run["methodChanges"] = list(changed[run["folder"]])


_COMMITTEE_HOLD = {
    "blocked": "The committee decision was withheld because its assessment was blocked.",
    "outside_pathway": "The committee decision is outside the published pathway.",
    "not_requested": "The committee decision was outside the requested assessment scope.",
    "no_posture": "The committee decision was withheld because the handoff states no posture.",
    "unknown_posture": "The committee decision was withheld: the handoff's posture is not listed.",
}
# The states whose reason the delivery wrote itself, naming the line or the value; shown as written.
_WRITTEN_HOLD = frozenset({"no_posture", "unknown_posture"})


def committee_hold(directory: Path, delivered: dict[str, Any]) -> str | None:
    """Read the explicit committee hold from the receipt-bound ReportView."""
    if not delivered["delivery_sha256"]:
        return None
    try:
        raw = read_pinned(
            directory,
            f"{delivered['folder']}/report-view.json",
            delivered["files"].get("report-view.json"),
        )
        # Only the schema and hold strings are used. Legacy numeric fields may contain NaN.
        report = json.loads(raw)
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(report, dict) or report.get("schema_version") != "report-view/1":
        return None
    withheld = report.get("call_withheld")
    if not isinstance(withheld, str) or withheld not in _COMMITTEE_HOLD:
        return None
    reason = report.get("call_withheld_reason")
    if withheld in _WRITTEN_HOLD and isinstance(reason, str) and reason:
        return reason
    return _COMMITTEE_HOLD[withheld]


def _designated_action(
    store: dict[str, Any], key: str, run: dict[str, Any], code: str, digest: str
) -> dict[str, Any] | None:
    module = run["modules"].get(code, {})
    selected = module.get("default")
    if selected not in module.get("outputs", []):
        return None
    output = store["outputs"].get(selected)
    if output and (output["id"], output["run"], output["module"], output["sha256"]) == (
        selected,
        key,
        code,
        digest,
    ):
        return dict(output)
    return None


def action_treatment(
    directory: Path, store: dict[str, Any], key: str, delivered: dict[str, Any]
) -> dict[str, dict[str, Any]]:
    """Bind published whole-output holds to the corresponding designated handoff."""
    result = {}
    for code, scope in (("CP-6", "committee"), ("CP-3", "instrument")):
        pin = delivered["handoffs"].get(code)
        if pin is None:
            continue
        output = _designated_action(store, key, store["runs"][key], code, pin["sha256"])
        if output is None:
            continue
        declared = output.get("state", {}).get("declared")
        reason = committee_hold(directory, delivered) if code == "CP-6" else None
        if reason is None:
            reason = owner_hold(declared)
        if reason is not None:
            result[code] = {
                "output": output["id"],
                "sha256": output["sha256"],
                "state": "withheld",
                "scope": scope,
                "reason": reason,
            }
    return result


# Facts of the verified pinned context that Coverage reads to decide a deal hold.
RUN_BASIS = ("run_type", "case_kind", "contextUnverified")


def publication_fields(workspace: Path, store: dict[str, Any], library: Library) -> None:
    """Put verified publication facts on the existing run record used by both React endpoints."""
    records = {record["id"]: record for record in library.runs}
    for key, run in store["runs"].items():
        folder = run["folder"]
        record = records[folder]
        run.update(
            assessmentScope=record.get("assessmentScope"), publishedAt=record.get("publishedAt")
        )
        if record.get("executionMode") == "host-session":
            run["executionMode"] = "host-session"
        else:
            run.pop("executionMode", None)
        if "forecastWithheld" in record:
            run["forecastWithheld"] = record["forecastWithheld"]
        for name in RUN_BASIS:
            run.pop(name, None)
        run.update(credit_snapshot.run_basis(workspace / "runs" / folder))
        delivered = library.deliveries.get(folder)
        receipt_verified = False
        if delivered is not None and (digest := delivered["delivery_sha256"]):
            if run.get("publicationVerified") is True:
                run[ANALYSIS_APPLICABLE] = True
            try:
                receipt = read_pinned(
                    workspace / "runs" / folder, f"{delivered['folder']}/delivery.json", digest
                )
            except (OSError, Refused):
                store.setdefault("issues", []).append(
                    f"{folder}: delivery receipt changed before the snapshot"
                )
            else:
                receipt_verified = True
                if isinstance(scope := json.loads(receipt).get("scope"), str) and scope:
                    run["scope"] = scope
        if delivered is not None and (
            holds := action_treatment(workspace / "runs" / folder, store, key, delivered)
        ):
            run["actionTreatment"] = holds
        if delivered is not None and receipt_verified and run.get("publicationVerified") is True:
            _attach_analysis(workspace / "runs" / folder, store, run, delivered)


def _attach_analysis(
    directory: Path, store: dict[str, Any], run: dict[str, Any], delivered: dict[str, Any]
) -> None:
    try:
        analysis = credit_snapshot.delivery_analysis(directory, delivered, mark_applicable=True)
    except (OSError, Refused):
        store.setdefault("issues", []).append(
            f"{directory.name}: analysis projection inputs changed before publication"
        )
        return
    run.pop(ANALYSIS_APPLICABLE, None)
    if run.get("actionTreatment", {}).get("CP-3") is not None:
        analysis.pop("tranche_proposals", None)
    run.update(analysis)


def _history_identity(row: object) -> tuple[Any, ...] | None:
    if not isinstance(row, dict):
        return None
    return (row.get("run"), row.get("as_of"), row.get("pathway"))


def _calendar_day(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _chronological_history(history: list[dict[str, Any]], folder: str) -> bool:
    """Priors follow the discovery key. A current run may share its immediate base's date."""
    if not all(_calendar_day(row.get("as_of")) for row in history):
        return False
    seen = {folder}
    ordered: list[tuple[str, str, str]] = []
    for row in history[:-1]:
        name, started = row.get("run"), row.get("started_at")
        if not isinstance(name, str) or not name.strip() or name.startswith("."):
            return False
        if "/" in name or "\\" in name or name in seen:
            return False
        if started is not None and not isinstance(started, str):
            return False
        seen.add(name)
        ordered.append((row["as_of"], started or "", name))
    return ordered == sorted(ordered) and ordered[-1][0] <= history[-1]["as_of"]


def _matches_listing(row: dict[str, Any], listing: dict[str, Any]) -> bool:
    issuer = row.get("issuer_id")
    return (
        isinstance(issuer, str)
        and issuer.casefold() == listing["issuer_id"].casefold()
        and row.get("case_kind") == listing.get("case_kind")
        and row.get("pathway") in get_args(PathwayId)
        and (row.get("pathway") == "custom") == (listing["pathway"] == "custom")
    )


def _history_problem(pack: dict[str, Any], listing: dict[str, Any]) -> str | None:
    """A /4 history must align each figure and limitation with its own run."""
    history, overflow = pack.get("run_history"), pack.get("overflow_count")
    if not isinstance(history, list) or not 2 <= len(history) <= MAX_HISTORY_RUNS + 1:
        return "must contain the prior runs and the current run in run_history"
    if type(overflow) is not int or overflow < 0:
        return "must state a non-negative overflow_count"
    if not all(isinstance(row, dict) and _matches_listing(row, listing) for row in history):
        return "contains runs of a different issuer, case kind or pathway scope"
    if not _chronological_history(history, listing["id"]):
        return "contains invalid or repeated prior runs or dates outside chronological order"
    return _history_endpoints_problem(history, pack, listing) or _aligned_history_problem(
        pack, [_history_identity(row) for row in history]
    )


def _history_endpoints_problem(
    history: list[dict[str, Any]],
    pack: dict[str, Any],
    listing: dict[str, Any],
) -> str | None:
    end, current = history[-1], pack.get("current")
    if (
        not isinstance(current, dict)
        or end.get("run") not in (listing["id"], listing["run_id"])
        or any(
            end.get(k) != listing[k] or current.get(k) != listing[k] for k in ("as_of", "pathway")
        )
    ):
        return "names a different current run"
    if _history_identity(pack.get("prior")) != _history_identity(history[-2]):
        return "does not end its prior history at the immediate comparison base"
    return None


def _aligned_history_problem(
    pack: dict[str, Any],
    identities: list[tuple[Any, ...] | None],
) -> str | None:
    series = pack.get("measure_series")
    if not isinstance(series, list) or not all(isinstance(metric, dict) for metric in series):
        return "must contain a measure_series list"
    aligned = [pack.get("limitations_history"), *(row.get("points") for row in series)]
    for rows in aligned:
        if not isinstance(rows, list) or [_history_identity(row) for row in rows] != identities:
            return "contains figures or limitations that do not match the ordered run history"
    return None


def pack_of(
    workspace: Path, run: dict[str, Any], delivered: dict[str, Any]
) -> tuple[dict[str, Any] | None, str | None]:
    """CP-8's comparison pack as the delivery publishes it, or why it cannot be read. A pack that
    is listed and unreadable is a problem the run states, never a first run."""
    pin = run["changes"]["pack"]
    if pin is None:
        return None, None
    path = pin["path"]
    try:
        value = strict_loads(read_pinned(workspace / "runs" / run["id"], path, pin["sha256"]))
    except Refused as error:
        return None, f"{path} could not be read ({error})"
    except OSError as error:
        return None, f"{path} could not be read ({type(error).__name__})"
    except (ValueError, RecursionError):
        return None, f"{path} is not valid JSON"
    if not isinstance(value, dict):
        problem = "is not a JSON object"
    elif value.get("schema") not in PACK_SCHEMAS:
        problem = f"has schema {value.get('schema')!r}, not one of {PACK_SCHEMAS!r}"
    elif not isinstance(value.get("measures"), list):
        problem = "must contain a measures list"
    elif value.get("schema") == HISTORY_SCHEMA and (
        issue := _history_problem(value, run)
        or evidence_problem(value, delivered, workspace / "runs" / run["id"])
    ):
        problem = issue
    else:
        return value, None
    return None, f"{path} {problem}"


def cp8_verdicts(
    workspace: Path, store: dict[str, Any], run: dict[str, Any], pack: dict[str, Any]
) -> tuple[dict[str, Any] | None, str | None]:
    """(verdicts, problem) of a run whose pack is readable: what the Changes tab shows of CP-8's
    handoff, read here by the checker's own rules. None when the run holds no CP-8 output; an output
    that cannot be read (changed since the build read it, not a plain file, not UTF-8) is a problem
    the run states. An unreadable Credit Direction row in a readable handoff withholds only that
    comparison and records the reason in the build's issues."""
    default = run["modules"].get("CP-8", {}).get("default")
    if default is None:
        return None, None
    output = store["outputs"][default]
    run_dir = workspace / "runs" / run["folder"]
    label = f"{run['folder']}/{output['source']}"
    try:
        _check_contained_path(workspace, workspace / "runs", "runs")
        _check_contained_path(workspace / "runs", run_dir, run["folder"])
        _check_contained_path(run_dir, run_dir / output["source"], label)
        raw = checked_bytes(run_dir / output["source"], output["sha256"], label)
        text = raw.decode("utf-8")
    except Refused as error:
        return None, f"CP-8's handoff {output['source']} could not be read ({error})"
    except UnicodeDecodeError:
        return None, f"CP-8's handoff {output['source']} is not valid UTF-8"
    verdicts = page_verdicts(text, pack)
    direction = direction_verdict(text, pack, run=run["folder"], sha256=output["sha256"])
    if direction is not None:
        verdicts["credit_direction"] = direction
        if direction["source"]["line"] is None:
            store["issues"].append(f"{run['folder']}: {direction['reason']}")
    return verdicts, None


def _usable(store: dict[str, Any], run: dict[str, Any], code: str) -> bool:
    """Whether the module's designated output can lead, as the Overview's lead selector
    judges it (`web/src/pages/connected/reportView.ts`): it has a `### Bottom line` under
    `## Findings` (`readerPassages` takes
    any, not only the first) and is not blocked. `blocked` reads a new-format handoff (its first
    `###` under Findings is the Bottom line) by whether the Bottom line begins `Not assessable:`,
    and any other by the store's own `state.established === false`."""
    output = store["outputs"].get(run["modules"].get(code, {}).get("default"))
    if output is None:
        return False
    h3: list[dict[str, Any]] = []
    in_findings = False
    for section in store["handoffs"].get(output["sha256"], []):
        if section["level"] == 2:
            if in_findings:
                break
            in_findings = section["heading"] == "Findings"
        elif section["level"] == 3 and in_findings:
            h3.append(section)
    bottom = next((s for s in h3 if s["heading"] == "Bottom line"), None)
    if bottom is None:
        return False
    if h3[0] is not bottom:
        return output.get("state", {}).get("established") is not False
    text = next((b for b in bottom["blocks"] if b["type"] == "text"), None)
    return text is None or not without_reader_lead(text["text"]).startswith("Not assessable:")


def changes_data(workspace: Path, store: dict[str, Any], library: Library) -> None:
    """Carry each listed run's comparison to its store run, as ``changes``: the lead module of its
    pathway, the pack CP-8 was given (unchanged), the recorded reason CP-8 was not produced, the
    problem when the published pack or CP-8's handoff cannot be read (also named in the build's
    issues) and ``verdicts``, what the Changes tab shows of CP-8's registers (`cp8_verdicts`;
    null without a pack, or with a note or a problem)."""
    listed = {run["id"]: run for run in library.runs}
    for run in store["runs"].values():
        record = listed[run["folder"]]
        pack, problem = pack_of(workspace, record, library.deliveries[record["id"]])
        verdicts = None
        if pack is not None and not record["changes"]["note"]:
            verdicts, problem = cp8_verdicts(workspace, store, run, pack)
        if problem:
            store["issues"].append(f"{record['id']}: {problem}")
        run["changes"] = {
            "lead": lead_module(
                record["pathway"],
                record["requested_modules"],
                [m["id"] for m in record["modules"] if _usable(store, run, m["id"])],
            ),
            "first_run": record["changes"]["first_run"],
            "pack": pack,
            "note": record["changes"]["note"],
            "problem": problem,
            "verdicts": verdicts,
        }


def _check_contained_path(base: Path, target: Path, label: str) -> None:
    """Refuse ``target`` when it leaves ``base`` or traverses any symlink/junction below it."""
    if target.is_absolute() and not base.is_absolute():
        raise Refused(f"Not written: {label} is outside {base}")
    try:
        rel = target.relative_to(base)
    except ValueError as error:
        raise Refused(f"Not written: {label} is outside {base}") from error
    if ".." in rel.parts:
        raise Refused(f"Not written: {label} is outside {base}")
    current = base
    for part in rel.parts:
        current = current / part
        if current.is_symlink() or current.is_junction():
            raise Refused(f"Not written: {label} is not a plain file (a link)")
    try:
        resolved_target = target.resolve()
        resolved_base = base.resolve()
    except (OSError, ValueError) as error:
        raise Refused(f"Not written: {label} is outside {base}") from error
    if not resolved_target.is_relative_to(resolved_base):
        raise Refused(f"Not written: {label} is outside {base}")


def _read_regular_bytes(path: Path, label: str) -> bytes:
    """Read ``path`` without following links, raising ``Refused`` on unreadable files."""
    try:
        return b"".join(regular_chunks(path, follow=False))
    except UnreadableFile as error:  # a link, a FIFO or an oversize file is not a delivered handoff
        raise Refused(f"Not written: {label} is not a plain file ({error})") from error
    except OSError as error:  # a deleted or unreadable file ends the build with a named refusal
        raise Refused(f"Not written: {label} could not be read ({type(error).__name__})") from error


def checked_bytes(path: Path, digest: str, label: str) -> bytes:
    """The bytes of a run file, refused when they no longer have the hash the store holds."""
    raw = _read_regular_bytes(path, label)
    if hashlib.sha256(raw).hexdigest() != digest:
        raise Refused(f"Not written: {label} changed during the build")
    return raw


def write_download(root: Path, path: Path, raw: bytes) -> None:
    """Write a download, refused when its target does not resolve inside the library folder."""
    if root.resolve() not in path.resolve().parents:
        raise Refused(f"Not written: {path} is outside the library folder {root}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)


def handoff_zip(folder: Path, workspace: Path, run: dict[str, Any], store: dict[str, Any]) -> None:
    """Write the run's delivered handoffs, byte for byte, as ``downloads/<run folder>/<CODE>.md``
    (the Evidence links) and ``handoffs.zip`` (``<CODE>.md`` each), and its instruction files as
    ``downloads/<run folder>/instructions/<CODE>.md``: everything the Evidence page links to lies
    inside the library folder, so it opens from disk and when the library is served. A file that no
    longer has the bytes the store hashed is refused, not written."""
    run_dir = workspace / "runs" / run["folder"]
    _check_contained_path(workspace, workspace / "runs", "runs")
    _check_contained_path(workspace / "runs", run_dir, run["folder"])
    if run["evidence"]["zip"]:
        target = folder / unquote(run["evidence"]["zip"])
        if folder.resolve() not in target.resolve().parents:
            raise Refused(f"Not written: {target} is outside the library folder {folder}")
        target.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            for handoff in run["evidence"]["handoffs"]:
                output = store["outputs"][run["modules"][handoff["module"]]["default"]]
                source_path = run_dir / output["source"]
                label = f"{run['folder']}/{output['source']}"
                _check_contained_path(run_dir, source_path, label)
                raw = checked_bytes(source_path, output["sha256"], label)
                write_download(folder, folder / unquote(handoff["href"]), raw)
                # A fixed date makes the same handoffs give the same zip.
                archive.writestr(zipfile.ZipInfo(handoff["name"], (1980, 1, 1, 0, 0, 0)), raw)
    instructions = [row for row in run["evidence"]["record"]["instructions"] if row["href"]]
    if not instructions:
        return
    workflow_path = run_dir / "workflow.json"
    workflow_label = f"{run['folder']}/workflow.json"
    _check_contained_path(run_dir, workflow_path, workflow_label)
    recorded = strict_loads(_read_regular_bytes(workflow_path, workflow_label))
    for row in instructions:
        path = recorded["instructions"][row["module"]]["path"]
        inst_path = run_dir / path
        label = f"{run['folder']}/{path}"
        _check_contained_path(run_dir, inst_path, label)
        raw = checked_bytes(inst_path, row["sha256"], label)
        write_download(folder, folder / unquote(row["href"]), raw)


def handoff_zips(folder: Path, workspace: Path, store: dict[str, Any]) -> None:
    for run in store["runs"].values():
        handoff_zip(folder, workspace, run, store)


def build_into(folder: Path, workspace: Path, library: Library) -> None:
    cat = catalogue(workspace, library)
    published = {
        run: {module: pin["sha256"] for module, pin in delivery["handoffs"].items()}
        for run, delivery in library.deliveries.items()
    }
    store = workspace_store(workspace, cat, published=published)
    run_records(workspace, store)
    method_changes(store, library)
    publication_fields(workspace, store, library)
    changes_data(workspace, store, library)
    handoff_zips(folder, workspace, store)
    # Run activity, as data: the folders left out and why, and every issue the build recorded
    # (the store's list already holds the catalogue's; each is kept once, in order).
    activity = {
        "excluded": [[name, reason] for name, reason in library.excluded],
        "issues": list(dict.fromkeys([*cat["issues"], *store["issues"]])),
    }
    data = relocate(
        {
            "catalogue": cat,
            "workspace": store,
            "activity": activity,
            "chips": chips(workspace, store),
        }
    )
    (folder / "data.js").write_text(
        "window.CREDIT_OS_DATA=" + embedded_json(data) + ";\n", encoding="utf-8", newline="\n"
    )


def _compact(value: object) -> str:
    try:
        return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    except ValueError as error:
        raise Refused(
            f"Not written: the page data holds a value that is not a finite number ({error})"
        ) from error


def _digest(value: object) -> str:
    return hashlib.sha256(_compact(value).encode("ascii")).hexdigest()


def _method_inputs() -> tuple[library_index.MethodText, library_index.MethodHeadings]:
    text, headings = library_index.current_method()
    return cache(text), cache(headings)


def _method_digest(method: tuple[library_index.MethodText, library_index.MethodHeadings]) -> str:
    text, headings = method
    paths = {
        "src/deploy_workflow/credit_os/catalog.json": STORE_ROOT / "catalog.json",
        "src/deploy_workflow/method_specs.py": Path(method_specs.__file__),
    }
    for folder in ("docs/reuse/selected-methods", "src/deploy_vii/methods", "prompts"):
        directory = runtime_asset_dir(folder, root=ROOT)
        paths.update(
            (logical_asset_key(path, root=ROOT), path)
            for path in directory.rglob("*.md")
            if path.is_file()
        )
    files = [
        (key, hashlib.sha256(paths[key].read_bytes()).hexdigest())
        for key in sorted(paths, key=Path)
    ]
    effective = [(name, text(name), headings(name)) for name in sorted(method_specs.METHODS)]
    return _digest([files, effective])


def _publisher_digest() -> str:
    sources = (("deploy_workflow", HERE), ("deploy_vii", Path(deploy_vii.__file__).parent))
    files = [
        (
            f"{package}/{path.relative_to(root).as_posix()}",
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        for package, root in sources
        for path in sorted(root.rglob("*.py"))
    ]
    # The packaged method step files live alongside the other prompt texts.
    for path in sorted((HERE / "prompts" / "texts").glob("*.md")):
        files.append(
            (path.relative_to(HERE).as_posix(), hashlib.sha256(path.read_bytes()).hexdigest())
        )
    files.append(
        ("catalog.json", hashlib.sha256((STORE_ROOT / "catalog.json").read_bytes()).hexdigest())
    )
    methodology = Path(deploy_vii.__file__).parent / "methodology.json"
    files.append(
        ("deploy_vii/methodology.json", hashlib.sha256(methodology.read_bytes()).hexdigest())
    )
    # Include the bound rules as well as the files: an in-process caller can reload or supply
    # the forecast policy independently of the publisher module.
    rules = (
        library_index.withheld_model,
        cpos_forecast.require_stated_scale,
        cpos_forecast.require_layer1_scale,
    )
    return _digest([files, [(rule.__module__, rule.__qualname__) for rule in rules]])


def _build_digests(
    method: tuple[library_index.MethodText, library_index.MethodHeadings],
    visuals: list[dict[str, str]],
) -> dict[str, str]:
    return {
        "method_specs_digest": _method_digest(method),
        "publisher_code_digest": _publisher_digest(),
        "visuals_sha256": _digest(visuals),
    }


def _shown_name(name: str) -> str:
    return name.encode("utf-8", "surrogateescape").decode("utf-8", "replace")


def _workspace_run_entries(workspace: Path) -> dict[str, Path | None]:
    root = workspace / "runs"
    if not root.is_dir():
        return {}
    entries: dict[str, Path | None] = {}
    for folder in sorted(root.iterdir(), key=lambda path: path.name):
        name = folder.name
        if name.startswith("."):
            continue
        shown = _shown_name(name)
        if folder.is_symlink() or folder.is_junction():
            entries[shown] = None
        elif folder.is_dir():
            entries[shown] = folder
    return entries


def _excluded_marker(workspace: Path, path: Path | None) -> str:
    if path is None:
        return "link"
    try:
        return _run_fingerprint(workspace, path)
    except OSError as error:
        return f"oserror:{type(error).__name__}"


def _runs_digest_from_markers(markers: list[tuple[str, str]]) -> str:
    return _digest([[name, marker] for name, marker in markers])


def _runs_digest(workspace: Path) -> str:
    entries = _workspace_run_entries(workspace)
    return _runs_digest_from_markers(
        [(name, _excluded_marker(workspace, path)) for name, path in entries.items()]
    )


def published_by_current_inputs(workspace: Path) -> bool:
    """False when ``library.db`` was built from other publisher, method, visual or run inputs,
    or its record of them cannot be read (logged; the next publish rebuilds or refuses it)."""
    try:
        with closing(library_store.open_db(workspace / "library", read_only=True)) as db:
            meta = library_store.read_meta(db)
        runs_digest = _runs_digest(workspace)
    except (LibraryStoreError, sqlite3.DatabaseError, OSError) as error:
        logging.getLogger(__name__).warning("Could not check the library publication: %s", error)
        return False
    digests = {**_build_digests(_method_inputs(), visual_catalogue()), "runs_digest": runs_digest}
    return all(meta.get(key) == value for key, value in digests.items())


type FileStamp = tuple[int, int, int, int, int]


def _path_stamp(path: Path) -> FileStamp | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    return info.st_mode, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _tree_stamps(root: Path) -> Iterator[tuple[str, FileStamp | None]]:
    """Traverse deterministically without entering linked directories."""
    pending = [root]
    while pending:
        path = pending.pop()
        stamp = _path_stamp(path)
        yield path.relative_to(root).as_posix(), stamp
        if stamp and stat.S_ISDIR(stamp[0]) and not path.is_junction():
            pending.extend(sorted(path.iterdir(), key=lambda child: child.name, reverse=True))


def _resume_stamps(workspace: Path, run: Path) -> Iterator[tuple[str, object]]:
    seen = set()
    while run.name not in seen:
        seen.add(run.name)
        state = workspace / "state" / f"{run.name}.json"
        stamp = _path_stamp(state)
        yield state.name, stamp
        if stamp is None:
            return
        try:
            parent = library_index._resumed_from(run)
            if not parent:
                return
        except (OSError, ValueError, RecursionError):
            # Admission records/logs an unreadable chain. The state stamp still invalidates it.
            return
        run = workspace / "runs" / parent
        stamp = _path_stamp(run)
        yield parent, stamp
        if stamp is None or not stat.S_ISDIR(stamp[0]) or run.is_junction():
            return
        for name in ("workflow.json", "live", "live/calls.jsonl"):
            yield name, _path_stamp(run / name)


def _run_fingerprint(workspace: Path, run: Path) -> str:
    # The legacy file inventory lists the run tree. Other consumers read source text, model
    # figures, events, receipts, instructions, calls and CP-8 assets from the same tree.
    external = []
    try:
        origin = public_origin.run_file(workspace, run.name)
    except ValueError:
        origin = None  # This folder name cannot have public source records.
    if origin is not None:
        external = [
            _path_stamp(origin),
            list(_tree_stamps(origin.with_suffix(""))),
            list(_tree_stamps(workspace / "drops" / run.name)),
        ]
    return _digest([list(_tree_stamps(run)), list(_resume_stamps(workspace, run)), external])


class Discovered:
    def __init__(self) -> None:
        self.library: Library = Library()
        self.fingerprints: dict[str, str] = {}
        self.kept: PublicationParts = {}
        self.reused: set[str] = set()
        self.runs_digest: str = ""


def _basis_unverified(row: Mapping[str, Any]) -> bool:
    """A run published with an unverified basis is admitted again: the failed read is retried."""
    return json.loads(row["run_summary_json"]).get("contextUnverified") is True


def _admit_folder(
    workspace: Path,
    folder: Path,
    method: tuple[library_index.MethodText, library_index.MethodHeadings],
    old: PriorPublication,
    result: Discovered,
) -> dict[str, Any]:
    fingerprint = _run_fingerprint(workspace, folder)
    result.fingerprints[folder.name] = fingerprint
    prior = old.parts.get(folder.name)
    if (
        prior is not None
        and not _basis_unverified(old.rows[folder.name])
        and old.rows[folder.name]["run_fingerprint_sha256"] == fingerprint
        and _downloads_current(
            workspace / "library" / "downloads" / folder.name, prior["download_hashes"]
        )
    ):
        result.library.deliveries[folder.name] = prior["delivery"]
        result.kept[folder.name] = dict(prior)
        result.reused.add(folder.name)
        return dict(prior["listing"])
    return library_index.admit_run(folder, workspace / "library", method, result.library.deliveries)


def _discover(
    workspace: Path,
    method: tuple[library_index.MethodText, library_index.MethodHeadings],
    old: PriorPublication,
) -> Discovered:
    result = Discovered()
    markers: list[tuple[str, str]] = []
    for shown, folder in _workspace_run_entries(workspace).items():
        if folder is None:
            result.library.excluded.append((shown, "a link to another folder; not followed"))
            markers.append((shown, "link"))
            continue
        _download_directory(workspace / "library" / "downloads" / folder.name)
        marker: str | None = None
        try:
            record = _admit_folder(workspace, folder, method, old, result)
            result.library.runs.append(record)
        except Refused as error:
            result.library.excluded.append((shown, str(error)))
        except OSError as error:
            marker = result.fingerprints.get(folder.name) or f"oserror:{type(error).__name__}"
            result.library.excluded.append(
                (shown, f"unreadable run record ({type(error).__name__})")
            )
        except (ValueError, TypeError, KeyError, RecursionError) as error:
            result.library.excluded.append(
                (shown, f"unreadable run record ({type(error).__name__})")
            )
        if marker is None:
            marker = result.fingerprints.get(folder.name) or _excluded_marker(workspace, folder)
        markers.append((shown, marker))
    result.runs_digest = _runs_digest_from_markers(markers)
    runs = result.library.runs
    library_index.mark_latest(runs)
    runs.sort(key=lambda run: run["id"])
    runs.sort(key=lambda run: str(run.get("as_of") or ""), reverse=True)
    runs.sort(key=lambda run: str(run.get("issuer_name") or ""))
    return result


def _incremental_catalogue(workspace: Path, discovered: Discovered) -> dict[str, Any]:
    # Reuse the legacy envelope and clock. Each entry owns its metric source IDs and issues.
    cat = catalogue(workspace, Library())
    for run in discovered.library.runs:
        folder = run["id"]
        part = discovered.kept.setdefault(folder, {})
        if "catalogue" not in part:
            sources: dict[str, Any] = {}
            issues: list[str] = []
            entry = catalogue_record(
                workspace, run, sources, issues, discovered.library.deliveries[folder]
            )
            part.update(catalogue=entry, catalogue_sources=sources, catalogue_issues=issues)
        cat["real"].append(part["catalogue"])
        cat["sources"].update(part["catalogue_sources"])
        cat["issues"].extend(part["catalogue_issues"])
    return cat


def _published_outputs(library: Library) -> dict[str, dict[str, str]]:
    return {
        run: {module: pin["sha256"] for module, pin in delivery["handoffs"].items()}
        for run, delivery in library.deliveries.items()
    }


def _run_parts(store: dict[str, Any]) -> dict[str, dict[str, Any]]:
    parts: dict[str, dict[str, Any]] = {
        key: {"runs": {key: run}, "outputs": {}, "handoffs": {}, "inputs": {}, "issues": []}
        for key, run in store["runs"].items()
    }
    for collection in ("outputs", "inputs"):
        for name, record in store[collection].items():
            part = parts[record["run"]]
            part[collection][name] = record
            if collection == "outputs" and record["sha256"] in store["handoffs"]:
                digest = record["sha256"]
                part["handoffs"][digest] = store["handoffs"][digest]
    return parts


def _enrich_parts(
    workspace: Path,
    discovered: Discovered,
    store: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    parts = _run_parts(store)
    listings = {run["id"]: run for run in discovered.library.runs}
    found: dict[str, list[str]] = {stage: [] for stage in ("record", "changes")}
    changed: dict[str, dict[str, Any]] = {}
    for key, part in parts.items():
        run = store["runs"][key]
        folder = run["folder"]
        retained = discovered.kept[folder]
        if "record_issues" not in retained:
            one = Library(
                [listings[folder]],
                deliveries={folder: discovered.library.deliveries[folder]},
            )
            run_records(workspace, part)
            retained["record_issues"], part["issues"] = part["issues"], []
            method_changes(part, one)
            publication_fields(workspace, part, one)
            changes_data(workspace, part, one)
            retained["changes_issues"] = part["issues"]
            changed[key] = part
        else:
            part["chips"] = retained["payload"].get("chips", {})
        withheld = listings[folder].get("forecastWithheld")
        if withheld is None:
            run.pop("forecastWithheld", None)
        else:
            run["forecastWithheld"] = withheld
        for stage, issues in found.items():
            issues.extend(retained[f"{stage}_issues"])
    for issues in found.values():
        store["issues"].extend(issues)
    _enrich_chips(workspace, parts, changed)
    return parts


def _enrich_chips(
    workspace: Path, parts: dict[str, dict[str, Any]], changed: dict[str, dict[str, Any]]
) -> None:
    # Derive chips from the changed runs as one batch, then put each output back with its run.
    fields = ("runs", "outputs", "handoffs")
    batch = {
        name: {k: v for part in changed.values() for k, v in part[name].items()} for name in fields
    }
    found = chips(workspace, batch)
    for part in changed.values():
        part["chips"] = {}
    for name, value in found.items():
        output = batch["outputs"].get(name.rpartition(":")[0])
        if output is None:
            _compact(value)
            raise Refused(f"Not written: no output for source chip {name}")
        parts[output["run"]]["chips"][name] = value


def earlier_format(sections: list[dict[str, Any]]) -> bool:
    """Match the report frame's label for a held, structured handoff."""
    if not sections or (
        len(sections) == 1
        and sections[0].get("level") == 1
        and sections[0].get("heading") == "Unstructured handoff"
    ):
        return False
    findings = False
    for section in sections:
        level, heading = section.get("level"), section.get("heading")
        if findings:
            if level == 3:
                return heading != "Bottom line"
            if level in (1, 2):
                break
        elif level == 2 and heading == "Findings":
            findings = True
    return True


def _started(receipt: object) -> tuple[datetime, int | None] | None:
    if isinstance(receipt, dict) and isinstance(receipt.get("started"), str):
        try:
            started = datetime.fromisoformat(receipt["started"])
            attempt = receipt.get("attempt")
            if started.tzinfo is not None:
                return started.astimezone(UTC), attempt if type(attempt) is int else None
        except (OverflowError, ValueError):
            return None
    return None


def _history_summary(run: dict[str, Any], part: dict[str, Any]) -> dict[str, Any]:
    modules = run["modules"]
    steps = (run.get("record") or {}).get("steps", [])
    order = dict.fromkeys([step["module"] for step in steps] + list(modules))
    earlier = any(earlier_format(sections) for sections in part["handoffs"].values())
    calls = run["evidence"]["record"].get("calls") or ()
    first = min((x for raw in calls if (x := _started(raw))), key=lambda x: x[0], default=None)
    return {
        "modules": [code for code in order if modules.get(code, {}).get("outputs")],
        "earlierFormat": earlier,
        "earlierMethods": bool(run["methodChanges"]),
        **(
            {"firstModelCall": {"started": first[0].isoformat(), "attempt": first[1]}}
            if first
            else {}
        ),
    }


def _evidence_document(item: Mapping[str, Any], group: str, url: str) -> EvidenceDocument | None:
    name = item.get("name")
    if not isinstance(name, str) or name in (".", "..") or not is_file_name(name):
        return None
    origin = item.get("origin")
    provider = origin.get("provider") if isinstance(origin, Mapping) else None
    raw_dt, sha = item.get("documentDate"), item.get("sha256")
    return EvidenceDocument(
        document_name=name,
        document_type=str(item.get("type") or file_type(name) or "unknown"),
        source=provider.strip() if isinstance(provider, str) and provider.strip() else "Uploaded",
        usage="used" if group == "sources" else group,
        evidence_url=url,
        doc_date=raw_dt.strip() if isinstance(raw_dt, str) and raw_dt.strip() else None,
        read_by=[code for code in (item.get("readBy") or ()) if isinstance(code, str)],
        sha256=sha if isinstance(sha, str) and re.fullmatch(r"[0-9a-fA-F]{64}", sha) else None,
    )


def _evidence_documents(run: dict[str, Any]) -> list[EvidenceDocument]:
    url = f"/report/{quote(run['folder'], safe='')}#evidence"
    return [
        doc
        for group in ("sources", "unused", "unrecorded")
        for item in run["evidence"].get(group, ())
        if (doc := _evidence_document(item, group, url)) is not None
    ]


def _completion_hash(workspace: Path, folder: str) -> str:
    run = workspace / "runs" / folder
    for name, record in library_index.completion_records(run):
        if record.get("kind") == library_index.REPORT_KIND:
            return name.removeprefix("completed-").removesuffix(".json")
    raise Refused(f"Not written: {folder}'s completion record changed during the build")


def _run_row(part: dict[str, Any], old: Mapping[str, Any], listing: dict[str, Any]) -> RunRow:
    run, info = part["run"], part["_publisher"]
    cat = relocate(info["catalogue"])
    delivery = info["delivery"]
    issuer_key = str(run.get("issuerKey") or run["folder"])
    issuer_name = str(cat.get("name") or run.get("issuerName") or run.get("issuer") or issuer_key)
    fields = (
        "folder",
        "runId",
        "issuerHeading",
        "issuerTerms",
        "pathway",
        "asOf",
        "period",
        "publicationVerified",
        "assessmentScope",
        "publishedAt",
        "executionMode",
        "forecastWithheld",
        "revisions",
        *RUN_BASIS,
    )
    summary = {name: run[name] for name in fields if name in run}
    summary.update(
        runKey=info["selection"][0],
        issuerKey=issuer_key,
        issuerName=issuer_name,
        history=info["history"],
    )
    return RunRow(
        folder=run["folder"],
        run_key=summary["runKey"],
        run_id=run["runId"],
        issuer_key=issuer_key,
        issuer_id=listing["issuer_id"],
        issuer_name=issuer_name,
        recorded_name=listing["issuer_name"],
        sector=run["sector"],
        as_of=cat.get("date") or run["asOf"],
        pathway=run["pathway"],
        case_kind=listing["case_kind"],
        assessment_scope=run.get("assessmentScope"),
        published_at=run.get("publishedAt"),
        execution_mode=run.get("executionMode"),
        publication_verified=int(run["publicationVerified"]),
        latest=int(listing["latest"]),
        latest_shared_with=listing["latest_shared_with"],
        delivery_sha256=delivery["delivery_sha256"] or delivery["report_sha256"],
        workflow_sha256=delivery["workflow_sha256"],
        manifest_sha256=delivery["manifest_sha256"],
        completion_sha256=info["completion_sha256"],
        run_fingerprint_sha256=info["fingerprint"],
        catalogue_json=_compact(cat),
        run_summary_json=_compact(summary),
        not_assessable_json=_compact(info["not_assessable"]),
        delivered_with_gaps_json=_compact(info["delivered_with_gaps"]),
        updated_at=old.get("updated_at", "0"),
    )


def remove_folder(folder: Path) -> None:
    """Remove a leftover build folder, link or stray file; failures propagate."""
    try:
        st = os.lstat(folder)
    except FileNotFoundError:
        return
    if stat.S_ISLNK(st.st_mode):
        folder.unlink()
    elif folder.is_junction():
        os.rmdir(folder)
    elif not stat.S_ISDIR(st.st_mode):
        folder.unlink()
    else:
        shutil.rmtree(folder)


def update_library(
    workspace: Path, *, rebuild: bool = False, write_legacy_data_js: bool = False
) -> Library:
    """Publish checked runs incrementally, or reverify every byte when rebuilding."""
    with reuse():
        return publish(workspace, rebuild=rebuild, write_legacy_data_js=write_legacy_data_js)


def _open_windows_publication_lock(workspace: Path) -> int:
    marker = workspace / ".library-publishing"
    # The Windows CRT removes this exclusive marker when its last descriptor closes.
    temporary = flags("O_TEMPORARY")
    if not temporary:
        raise Refused(f"Not written: delete-on-close is unavailable for publication lock {marker}")
    options = os.O_CREAT | os.O_EXCL | os.O_RDWR | temporary
    deadline = time.monotonic() + WINDOWS_PUBLICATION_WAIT
    while True:
        try:
            return os.open(marker, options, 0o600)
        except FileExistsError as error:
            if time.monotonic() >= deadline:
                raise Refused(f"Not written: publication lock {marker} is busy") from error
            time.sleep(WINDOWS_PUBLICATION_POLL)


def publish(
    workspace: Path, *, rebuild: bool = False, write_legacy_data_js: bool = False
) -> Library:
    try:
        target = library_store.validate_local_library_dir(workspace / "library")
        workspace = target.parent
    except LibraryStoreError as error:
        target = workspace / "library"
        if str(error) == f"Invalid library publication path: {target}":
            raise Refused(f"Not written: {target} is a link or a file") from error
        raise Refused(f"Not written: {error}") from error
    if not workspace.is_dir():
        raise Refused(f"Workspace not found: {workspace}")
    windows = os.name == "nt"
    descriptor = (
        _open_windows_publication_lock(workspace)
        if windows
        else os.open(workspace, os.O_RDONLY | flags("O_DIRECTORY", "O_NOFOLLOW"))
    )
    try:
        if not windows:
            locks.flock(descriptor, locks.LOCK_EX)
        # Serialize the scan as well as installation so a later writer cannot use an old scan.
        return _publish_locked(
            workspace, rebuild=rebuild, write_legacy_data_js=write_legacy_data_js
        )
    finally:
        os.close(descriptor)


class PriorPayloadError(LibraryStoreError):
    """A reused run's stored payload needs to be rebuilt from its pinned source files."""


class PriorPublication:
    def __init__(self, db: sqlite3.Connection | None = None) -> None:
        self.db = db
        self.rows: dict[str, dict[str, Any]] = {}
        self.parts: PublicationParts = {}

    def payload(self, folder: str) -> dict[str, Any]:
        try:
            value = library_store.get_run_payload(self.db, folder) if self.db is not None else None
        except LibraryStoreError as error:
            raise PriorPayloadError(f"{folder}: {error}") from error
        if value is None or not isinstance(value.get("_publisher"), dict):
            raise PriorPayloadError(f"Missing publisher data for {folder}")
        return value


class Publication(NamedTuple):
    discovered: Discovered
    writes: list[RunWrite]
    patches: list[library_store.RunSummaryPatch]
    downloads: set[str]
    meta: dict[str, str]
    data: dict[str, Any]


def _blocked_output(output: dict[str, Any], sections: list[dict[str, Any]]) -> bool:
    state = output.get("state") or {}
    if state.get("declared") == "Blocked" or state.get("established") is False:
        return True
    parent = ""
    for section in sections:
        if section["level"] <= 2:
            parent = section["heading"] if section["level"] == 2 else ""
        if section["level"] == 3 and section["blocks"]:
            if parent == "Findings" and section["heading"] == "Bottom line":
                paragraph = next((b for b in section["blocks"] if b["type"] == "text"), None)
                return bool(
                    paragraph
                    and without_reader_lead(paragraph["text"]).startswith("Not assessable:")
                )
            break
    return False


def _assessment_lists(run: dict[str, Any], part: dict[str, Any]) -> tuple[list[str], list[str]]:
    blocked: list[str] = []
    gaps: list[str] = []
    for code, module in run["modules"].items():
        if not (output := part["outputs"].get(module["default"])):
            continue
        if output.get("parseError") or _blocked_output(output, part["handoffs"][output["sha256"]]):
            blocked.append(code)
        else:
            declared = (output.get("state") or {}).get("declared") or ""
            if output.get("chartGaps") or declared.strip().casefold() in {
                "restricted",
                "draft only",
            }:
                gaps.append(code)
    return blocked, gaps


def _download_directory(folder: Path) -> bool:
    if not os.path.lexists(folder):
        return False
    if not stat.S_ISDIR(folder.lstat().st_mode) or folder.is_junction():
        raise Refused(f"Not written: {folder} is a link or a file, not a run download folder")
    return True


def _download_hashes(folder: Path) -> dict[str, str]:
    hashes = {}
    for name, info in _tree_stamps(folder):
        path = folder / name
        if info is not None and stat.S_ISDIR(info[0]) and not path.is_junction():
            continue
        if info is None or not stat.S_ISREG(info[0]):
            raise UnreadableFile(f"Not a plain download file: {path}")
        digest = hashlib.sha256()
        for chunk in regular_chunks(path, follow=False, limit=sys.maxsize):
            digest.update(chunk)
        hashes[name] = digest.hexdigest()
    return hashes


def _downloads_current(folder: Path, expected: dict[str, str]) -> bool:
    if not _download_directory(folder):
        return False
    try:
        return _download_hashes(folder) == expected
    except OSError:
        return False  # Missing/unreadable downloads must be restaged and checked before commit.


def _pack_run(
    workspace: Path, discovered: Discovered, listing: dict[str, Any], part: dict[str, Any]
) -> dict[str, Any]:
    folder = listing["id"]
    (run,) = part["runs"].values()
    info = {
        key: value
        for key, value in discovered.kept[folder].items()
        if key not in {"payload", "download_hashes", "model_cache"}
    }
    info.update(
        listing={k: v for k, v in listing.items() if k not in {"latest", "latest_shared_with"}},
        delivery=discovered.library.deliveries[folder],
        fingerprint=discovered.fingerprints[folder],
    )
    if "completion_sha256" not in info:
        info["completion_sha256"] = _completion_hash(workspace, folder)
    if "history" not in info:
        info["history"] = _history_summary(run, part)
        info["not_assessable"], info["delivered_with_gaps"] = _assessment_lists(run, part)
    if previous := discovered.kept[folder].get("payload"):
        return {**previous, "run": relocate(run), "_publisher": info}
    return {
        **relocate(
            {
                "run": run,
                "outputs": part["outputs"],
                "handoffs": part["handoffs"],
                "inputs": part["inputs"],
                "chips": part["chips"],
                "catalogue": info["catalogue"],
            }
        ),
        "_publisher": info,
    }


def _run_projection(run: dict[str, Any]) -> dict[str, Any]:
    fields = (
        "folder",
        "runId",
        "modules",
        "sector",
        "pathway",
        "asOf",
        "period",
        "issuer",
        "issuerKey",
        "issuerName",
        "issuerHeading",
        "issuerTerms",
        "publicationVerified",
        "assessmentScope",
        "publishedAt",
        "executionMode",
        "forecastWithheld",
        "revisions",
        *RUN_BASIS,
    )
    return {key: value for key, value in run.items() if key in fields} | {
        "evidence": {"downloads": run["evidence"]["downloads"]},
    }


def _publisher_summary(payload: dict[str, Any], kept: dict[str, Any]) -> dict[str, Any]:
    fields = ("id", "run", "module", "sha256")
    return {
        **payload["_publisher"],
        "download_hashes": kept.get("download_hashes", {}),
        "model_cache": kept.get("model_cache", {}),
        "payload": {
            "run": _run_projection(payload["run"]),
            "outputs": {
                name: {key: output[key] for key in fields}
                for name, output in payload["outputs"].items()
            },
        },
    }


def _summary_patch(
    row: RunRow,
    previous: Mapping[str, Any],
) -> library_store.RunSummaryPatch | None:
    patch = library_store.RunSummaryPatch(
        row["folder"],
        row["issuer_key"],
        row["issuer_name"],
        row["latest"],
        row.get("latest_shared_with", 0),
        row["catalogue_json"],
        row["run_summary_json"],
    )
    return (
        patch
        if any(
            getattr(patch, name) != previous[name]
            for name in (
                "issuer_key",
                "issuer_name",
                "latest",
                "latest_shared_with",
                "catalogue_json",
                "run_summary_json",
            )
        )
        else None
    )


def _new_publication(
    workspace: Path,
    discovered: Discovered,
    old: PriorPublication,
    build: BuildOptions,
) -> Publication:
    cat = _incremental_catalogue(workspace, discovered)
    if build.write_legacy:
        for folder in discovered.reused:
            if folder in discovered.kept:
                discovered.kept[folder]["payload"] = old.payload(folder)
    store = workspace_store(
        workspace,
        cat,
        published=_published_outputs(discovered.library),
        kept=discovered.kept,
        visuals=build.visuals,
    )
    parts = _enrich_parts(workspace, discovered, store)
    listings = {run["id"]: run for run in discovered.library.runs}
    publication_chips = {
        name: chip for part in parts.values() for name, chip in part["chips"].items()
    }
    activity = {
        "excluded": [list(item) for item in discovered.library.excluded],
        "issues": list(dict.fromkeys([*cat["issues"], *store["issues"]])),
    }
    data = {"catalogue": cat, "workspace": store, "activity": activity, "chips": publication_chips}
    values = {
        "preview": None,
        **activity,
        "visuals": data["workspace"]["visuals"],
        "models": relocate(store["models"]),
        "pins": data["workspace"]["pins"],
        "catalogue_sources": relocate(cat["sources"]),
        "catalogue": {key: value for key, value in cat.items() if key not in {"real", "sources"}},
        "workspace_issues": store["issues"],
        "run_order": list(store["runs"]),
        "catalogue_order": list(listings),
        "unshown_catalogue": [
            relocate(entry)
            for entry in cat["real"]
            if entry["id"] not in {r["folder"] for r in store["runs"].values()}
        ],
    }
    meta = {
        **build.digests,
        "case_kind_checked_by": build.digests["publisher_code_digest"],
        **{f"{key}_json": _compact(value) for key, value in values.items()},
        "catalogue_built_at": cat["built_at"],
        "runs_digest": discovered.runs_digest,
    }
    result = Publication(discovered, [], [], set(), meta, data)
    for key, part in parts.items():
        folder = store["runs"][key]["folder"]
        payload = _pack_run(workspace, discovered, listings[folder], part)
        _record_change(result, payload, old, listings[folder])
    return result


def _record_change(
    publication: Publication,
    payload: dict[str, Any],
    old: PriorPublication,
    listing: dict[str, Any],
) -> None:
    folder = payload["run"]["folder"]
    prior = old.rows.get(folder, {})
    kept = publication.discovered.kept[folder]
    previous = old.parts.get(folder)
    projection = _publisher_summary(payload, kept)
    row = _run_row(payload, prior, listing)
    if (
        folder not in publication.discovered.reused
        or previous is None
        or projection["selection"] != previous["selection"]
    ):
        publication.downloads.add(folder)
    row["run_summary_json"] = _compact(
        {**json.loads(row["run_summary_json"]), "_publisher": projection}
    )
    if folder in publication.downloads:
        publication.writes.append(RunWrite(row, payload, _evidence_documents(payload["run"])))
    elif previous is not None and projection["payload"]["run"] != previous["payload"]["run"]:
        full = _patch_payload(payload, kept, old, folder)
        publication.writes.append(RunWrite(row, full, _evidence_documents(full["run"])))
    elif (patch := _summary_patch(row, prior)) is not None:
        publication.patches.append(patch)


def _patch_payload(
    payload: dict[str, Any], kept: dict[str, Any], old: PriorPublication, folder: str
) -> dict[str, Any]:
    if "handoffs" in kept["payload"]:  # Already loaded for data.js.
        return payload
    full = old.payload(folder)
    run = full["run"]
    updated = payload["run"]
    run.update({key: value for key, value in updated.items() if key != "evidence"})
    if "forecastWithheld" not in updated:
        run.pop("forecastWithheld", None)
    for name in RUN_BASIS:
        if name not in updated:
            run.pop(name, None)
    run["evidence"].update(updated["evidence"])
    return {**full, "_publisher": payload["_publisher"]}


def _read_prior(
    db: sqlite3.Connection, digests: dict[str, str], *, rebuild: bool
) -> tuple[PriorPublication, bool]:
    try:
        for query in (
            "SELECT 1 FROM runs LIMIT 0",
            "SELECT 1 FROM run_payloads LIMIT 0",
            "SELECT 1 FROM evidence_documents LIMIT 0",
            "SELECT 1 FROM run_cache LIMIT 0",
        ):
            db.execute(query)
        meta = library_store.read_meta(db)
        if rebuild or any(meta.get(key) != value for key, value in digests.items()):
            return PriorPublication(db), True
        prior = PriorPublication(db)
        prior.rows = {row["folder"]: row for row in library_store.list_runs(db)}
        payloads = {folder for (folder,) in db.execute("SELECT folder FROM run_payloads")}
        prior.parts = {
            folder: _read_publisher_summary(row["run_summary_json"])
            for folder, row in prior.rows.items()
            if folder in payloads
        }
    except sqlite3.DatabaseError as error:
        code = getattr(error, "sqlite_errorcode", 0) & 0xFF
        if code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise
        logging.getLogger(__name__).warning("Replacing the unreadable publication: %s", error)
        return PriorPublication(), True
    except (ValueError, KeyError, TypeError, RecursionError) as error:
        logging.getLogger(__name__).warning("Rebuilding the library publication: %s", error)
        return PriorPublication(db), True
    return prior, False


def _read_publisher_summary(raw: str) -> dict[str, Any]:
    summary = json.loads(raw)["_publisher"]
    if not isinstance(summary, dict):
        raise TypeError("Invalid publisher summary")
    hashes = summary.get("download_hashes")
    if not isinstance(hashes, dict) or not all(
        isinstance(name, str) and isinstance(digest, str) for name, digest in hashes.items()
    ):
        raise ValueError("Invalid download hashes in the publication summary")
    return summary


def _open_publication(target: Path) -> sqlite3.Connection | None:
    path = library_store.db_path(target)
    if not path.exists():
        return None
    # A leftover WAL can still serve pages even when the main file was truncated. Only an intact
    # SQLite header can be the base of the in-place publication.
    with path.open("rb") as db_file:
        if db_file.read(16) != b"SQLite format 3" + bytes(1):
            logging.getLogger(__name__).warning("Rebuilding the publication: invalid SQLite header")
            return None
    try:
        return library_store.open_db(target)
    except LibraryStoreError as error:
        cause = error.__cause__
        corrupt = isinstance(cause, sqlite3.DatabaseError) and (
            (getattr(cause, "sqlite_errorcode", 0) & 0xFF)
            in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)
            or str(cause) == "no such table: meta"
        )
        if corrupt or str(error) == "Unsupported library publication maker or schema version":
            logging.getLogger(__name__).warning("Rebuilding the library publication: %s", error)
            return None
        raise


def _write_legacy(stage: Path, data: dict[str, Any]) -> Path:
    path = stage / "data.js"
    path.write_text(
        "window.CREDIT_OS_DATA=" + embedded_json(relocate(data)) + ";\n",
        encoding="utf-8",
        newline="\n",
    )
    path.chmod(0o644)
    return path


def _checked_legacy_path(target: Path) -> Path:
    path = target / "data.js"
    stamp = _path_stamp(path)
    if stamp is not None and (not stat.S_ISREG(stamp[0]) or path.is_junction()):
        raise Refused(f"Not written: {path} is a link or is not a regular file")
    return path


def _check_download_targets(staged: Path, target: Path) -> None:
    if not _download_directory(target):
        return
    for path in staged.rglob("*"):
        live = target / path.relative_to(staged)
        if path.is_dir():
            _download_directory(live)
        elif os.path.lexists(live) and not stat.S_ISREG(live.lstat().st_mode):
            raise Refused(f"Not written: {live} is not a plain download file")


def _checked_download_tree(root: Path) -> Iterator[tuple[Path, bool]]:
    if not _download_directory(root):
        raise Refused(f"Not written: missing run download folder {root}")
    for name, stamp in _tree_stamps(root):
        relative = Path(name)
        path = root / relative
        if (
            stamp is None
            or path.is_junction()
            or not (stat.S_ISDIR(stamp[0]) or stat.S_ISREG(stamp[0]))
        ):
            raise Refused(f"Not written: {path} is not a plain download entry")
        yield relative, stat.S_ISDIR(stamp[0])


class _DownloadBackup:
    def __init__(self, existed: bool) -> None:
        self.existed = existed
        self.files: set[Path] = set()
        self.dirs: set[Path] = set()


class _DownloadInstall:
    def __init__(self) -> None:
        self.replaced_files: set[Path] = set()
        self.created_files: list[Path] = []
        self.created_dirs: list[Path] = []
        self.deleted_files: set[Path] = set()
        self.deleted_dirs: list[Path] = []


def _backup_file(source: Path, destination: Path) -> None:
    with destination.open("xb") as saved:
        for chunk in regular_chunks(source, follow=False, limit=sys.maxsize):
            saved.write(chunk)
    destination.chmod(stat.S_IMODE(source.lstat().st_mode))


def _backup_downloads(
    stage: Path, downloads: Path, folders: set[str]
) -> dict[str, _DownloadBackup]:
    backups = {}
    (stage / ".backup").mkdir()
    for name in sorted(folders):
        live = downloads / name
        backup = _DownloadBackup(_download_directory(live))
        backups[name] = backup
        if not backup.existed:
            continue
        for path, is_dir in _checked_download_tree(live):
            saved = stage / ".backup" / name / path
            if is_dir:
                saved.mkdir()
                backup.dirs.add(path)
            else:
                _backup_file(live / path, saved)
                backup.files.add(path)
    return backups


def _install_download(
    staged: Path, target: Path, backup: _DownloadBackup, installed: _DownloadInstall
) -> None:
    expected = set()
    for path, is_dir in _checked_download_tree(staged):
        expected.add(path)
        live = target / path
        if is_dir:
            if path not in backup.dirs:
                live.mkdir(mode=0o755)
                installed.created_dirs.append(path)
                live.chmod(0o755)
        else:
            os.replace(staged / path, live)
            if path in backup.files:
                installed.replaced_files.add(path)
            else:
                installed.created_files.append(path)
    for path in sorted(backup.files - expected):
        (target / path).unlink()
        installed.deleted_files.add(path)
    for path in sorted(backup.dirs - expected, key=lambda p: len(p.parts), reverse=True):
        (target / path).rmdir()
        installed.deleted_dirs.append(path)


@contextmanager
def _rollback_step(path: Path) -> Iterator[None]:
    try:
        yield
    except OSError as error:
        logging.getLogger(__name__).error("Could not restore %s: %s", path, error)


def _rollback_download(
    saved: Path, live: Path, backup: _DownloadBackup, installed: _DownloadInstall
) -> None:
    if not backup.existed:
        if installed.created_dirs:
            with _rollback_step(live):
                remove_folder(live)
        return
    for path in reversed(installed.deleted_dirs):
        with _rollback_step(live / path):
            (live / path).mkdir(mode=0o755)
            (live / path).chmod(0o755)
    for path in sorted(installed.replaced_files | installed.deleted_files):
        with _rollback_step(live / path):
            os.replace(saved / path, live / path)
    for path in installed.created_files:
        with _rollback_step(live / path):
            (live / path).unlink()
    for path in reversed(installed.created_dirs):
        with _rollback_step(live / path):
            (live / path).rmdir()


def _rollback_downloads(
    stage: Path,
    downloads: Path,
    backups: dict[str, _DownloadBackup],
    installs: dict[str, _DownloadInstall],
) -> None:
    for name, installed in reversed(installs.items()):
        _rollback_download(stage / ".backup" / name, downloads / name, backups[name], installed)


def _stage_downloads(
    stage: Path,
    workspace: Path,
    publication: Publication,
) -> None:
    store = publication.data["workspace"]
    store = {
        **store,
        "runs": {
            key: run for key, run in store["runs"].items() if run["folder"] in publication.downloads
        },
    }
    # Preserve the exact filenames and byte verification of the legacy writer.
    for run in store["runs"].values():
        ((stage / "downloads") / run["folder"]).mkdir(parents=True, exist_ok=True)
    handoff_zips(stage, workspace, store)
    downloads = stage / "downloads"
    if store["runs"]:
        for path, is_dir in _checked_download_tree(downloads):
            (downloads / path).chmod(0o755 if is_dir else 0o644)


def _commit_publication(
    db: sqlite3.Connection, publication: Publication, removed: set[str], *, rebuild: bool
) -> None:
    try:
        if rebuild:
            library_store.rebuild_atomic(db, runs=publication.writes, meta_updates=publication.meta)
        else:
            library_store.upsert_runs_atomic(
                db,
                upserts=publication.writes,
                remove_folders=removed,
                meta_updates=publication.meta,
                refresh_run_summaries=publication.patches,
            )
    except LibraryStoreError:
        raise
    except ValueError as error:
        raise Refused(
            f"Not written: the page data holds a value that is not a finite number ({error})"
        ) from error


def _stage_database(stage: Path, publication: Publication) -> None:
    with closing(library_store.open_db(stage, create=True)) as new:
        _commit_publication(new, publication, set(), rebuild=True)
        if new.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
            raise LibraryStoreError("Could not checkpoint the staged library publication")


def _install_new_database(stage: Path, target: Path) -> None:
    for suffix in ("-wal", "-shm"):
        (target / f"library.db{suffix}").unlink(missing_ok=True)
    os.replace(library_store.db_path(stage), library_store.db_path(target))


class _DbRows(NamedTuple):
    runs: list[sqlite3.Row]
    payloads: list[sqlite3.Row]
    evidence: list[sqlite3.Row]
    cache: list[sqlite3.Row]


class _DbRollbackSnapshot(NamedTuple):
    full: bool
    meta: dict[str, str]
    rows: _DbRows
    discard_folders: set[str]
    patches: list[library_store.RunSummaryPatch]


def _snapshot_run_rows(db: sqlite3.Connection, folders: set[str]) -> _DbRows:
    rows = _DbRows([], [], [], [])
    for folder in sorted(folders):
        args = (folder,)
        rows.runs.extend(db.execute("SELECT * FROM runs WHERE folder=?", args))
        rows.payloads.extend(db.execute("SELECT * FROM run_payloads WHERE folder=?", args))
        rows.evidence.extend(
            db.execute("SELECT * FROM evidence_documents WHERE run_folder=?", args)
        )
        rows.cache.extend(db.execute("SELECT * FROM run_cache WHERE folder=?", args))
    return rows


def _snapshot_summary(db: sqlite3.Connection, folder: str) -> library_store.RunSummaryPatch:
    row = db.execute(
        """SELECT folder, issuer_key, issuer_name, latest, latest_shared_with,
                  catalogue_json, run_summary_json FROM runs WHERE folder=?""",
        (folder,),
    ).fetchone()
    return library_store.RunSummaryPatch(*row)


def _snapshot_database(
    db: sqlite3.Connection,
    publication: Publication,
    existing: set[str],
    removed: set[str],
    *,
    rebuild: bool,
) -> _DbRollbackSnapshot:
    with db:
        db.execute("BEGIN")
        meta = library_store.read_meta(db)
        if rebuild:
            rows = _DbRows(
                db.execute("SELECT * FROM runs").fetchall(),
                db.execute("SELECT * FROM run_payloads").fetchall(),
                db.execute("SELECT * FROM evidence_documents").fetchall(),
                db.execute("SELECT * FROM run_cache").fetchall(),
            )
            return _DbRollbackSnapshot(True, meta, rows, set(), [])
        written = {write.row["folder"] for write in publication.writes}
        added = written - existing
        replaced = (written | removed) & existing
        patched = {patch.folder for patch in publication.patches} - replaced
        rows = _snapshot_run_rows(db, replaced)
        summaries = [_snapshot_summary(db, folder) for folder in sorted(patched)]
        return _DbRollbackSnapshot(False, meta, rows, added | replaced, summaries)


def _rollback_database(db: sqlite3.Connection, snapshot: _DbRollbackSnapshot) -> None:
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            if snapshot.full:
                db.execute("DELETE FROM runs")
            else:
                db.executemany(
                    "DELETE FROM runs WHERE folder=?",
                    ((name,) for name in snapshot.discard_folders),
                )
            # Restore the exact rows, including compressed payloads and the Evidence row IDs.
            db.executemany(library_store._RUN_UPSERT, (dict(row) for row in snapshot.rows.runs))
            db.executemany("INSERT INTO run_payloads VALUES (?, ?)", snapshot.rows.payloads)
            db.executemany(
                """INSERT INTO evidence_documents VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )""",
                snapshot.rows.evidence,
            )
            db.executemany(
                "INSERT INTO run_cache VALUES (?, ?, ?, ?, ?, ?, ?, ?)", snapshot.rows.cache
            )
            for patch in snapshot.patches:
                library_store._patch_run_summary(db, patch)
            db.execute("DELETE FROM meta")
            db.executemany("INSERT INTO meta(key, value) VALUES (?, ?)", snapshot.meta.items())
    except (sqlite3.Error, LibraryStoreError):
        logging.getLogger(__name__).exception("Could not restore the library database")


def _shared_directory(path: Path) -> None:
    try:
        path.mkdir(mode=0o755)
    except FileExistsError:
        _download_directory(path)
        return
    path.chmod(0o755)


def _backup_legacy(path: Path, stage: Path) -> Path | None:
    if _path_stamp(path) is None:
        return None
    saved = stage / ".backup-data.js"
    _backup_file(path, saved)
    return saved


def _install_legacy(path: Path, legacy: Path | None, saved: Path | None) -> bool:
    if legacy is not None:
        os.replace(legacy, path)
        return True
    if saved is not None:
        path.unlink()
        return True
    return False


def _rollback_legacy(path: Path, saved: Path | None) -> None:
    with _rollback_step(path):
        if saved is None:
            path.unlink()
        else:
            os.replace(saved, path)


def _install_publication_files(
    stage: Path,
    target: Path,
    opts: InstallOptions,
    backups: dict[str, _DownloadBackup],
    saved_legacy: Path | None,
) -> None:
    downloads = target / "downloads"
    legacy_path = target / "data.js"
    installs: dict[str, _DownloadInstall] = {}
    legacy_changed = downloads_created = False
    try:
        if not _download_directory(downloads):
            downloads.mkdir(mode=0o755)
            downloads_created = True
            downloads.chmod(0o755)
        for name, backup in backups.items():
            installed = installs[name] = _DownloadInstall()
            _install_download(stage / "downloads" / name, downloads / name, backup, installed)
        legacy_changed = _install_legacy(legacy_path, opts.legacy, saved_legacy)
        if opts.db is None:
            _install_new_database(stage, target)
    except BaseException:
        if legacy_changed:
            _rollback_legacy(legacy_path, saved_legacy)
        _rollback_downloads(stage, downloads, backups, installs)
        if downloads_created:
            with _rollback_step(downloads):
                downloads.rmdir()
        raise


def _install_publication(stage: Path, target: Path, opts: InstallOptions) -> None:
    publication, db, rebuild, _ = opts
    downloads = target / "downloads"
    active = {run["folder"] for run in publication.data["workspace"]["runs"].values()}
    indexed = set(library_store.list_run_folders(db)) if db is not None and not rebuild else set()
    on_disk = {p.name for p in downloads.iterdir()} if _download_directory(downloads) else set()
    removed = (on_disk | indexed) - active
    _pin_staged_downloads(stage, downloads, publication)
    if db is None:
        _stage_database(stage, publication)
    backups = _backup_downloads(stage, downloads, publication.downloads)
    saved_legacy = _backup_legacy(_checked_legacy_path(target), stage)
    _verify_fingerprints(target.parent, publication.discovered)
    snapshot = None
    if db is not None:
        snapshot = _snapshot_database(db, publication, indexed, removed, rebuild=rebuild)
        _commit_publication(db, publication, removed, rebuild=rebuild)
    try:
        _install_publication_files(stage, target, opts, backups, saved_legacy)
    except BaseException:
        if db is not None and snapshot is not None:
            _rollback_database(db, snapshot)
        raise
    for folder in sorted(removed):
        _clean_staging(downloads / folder)


def _read_staged_bytes(path: Path, label: str) -> bytes:
    try:
        return b"".join(regular_chunks(path, follow=False, limit=sys.maxsize))
    except OSError as error:
        raise Refused(f"Not written: could not read staged download {label} ({error})") from error


def _verify_staged_file(stage: Path, staged: Path, href: str, digest: str) -> tuple[str, bytes]:
    path = stage / unquote(href)
    _check_contained_path(staged, path, href)
    raw = _read_staged_bytes(path, href)
    if hashlib.sha256(raw).hexdigest() != digest:
        raise Refused(f"Not written: staged download {href} does not match its verified hash")
    return path.relative_to(staged).as_posix(), raw


def _verify_staged_zip(
    stage: Path, staged: Path, href: str, handoffs: list[tuple[str, bytes]]
) -> tuple[str, str]:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, raw in handoffs:
            archive.writestr(zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)), raw)
    canonical = buffer.getvalue()
    path = stage / unquote(href)
    _check_contained_path(staged, path, href)
    if _read_staged_bytes(path, href) != canonical:
        raise Refused(f"Not written: staged download {href} does not match its verified handoffs")
    return path.relative_to(staged).as_posix(), hashlib.sha256(canonical).hexdigest()


def _verify_staged_downloads(stage: Path, staged: Path, write: RunWrite) -> dict[str, str]:
    run = write.payload["run"]
    evidence = run["evidence"]
    delivery = write.payload["_publisher"]["delivery"]
    _check_contained_path(stage, staged, run["folder"])
    actual = {path.as_posix() for path, is_dir in _checked_download_tree(staged) if not is_dir}
    hashes = {}
    handoffs = []
    for handoff in evidence["handoffs"]:
        module = handoff["module"]
        output = write.payload["outputs"][run["modules"][module]["default"]]
        digest = output["sha256"]
        if delivery["handoffs"].get(module, {}).get("sha256") != digest:
            raise Refused(f"Not written: {run['folder']}/{module} disagrees with its delivery pin")
        name, raw = _verify_staged_file(stage, staged, handoff["href"], digest)
        hashes[name] = digest
        handoffs.append((handoff["name"], raw))
    if evidence["zip"]:
        name, digest = _verify_staged_zip(stage, staged, evidence["zip"], handoffs)
        hashes[name] = digest
    for row in evidence["record"]["instructions"]:
        if row["href"]:
            name, _ = _verify_staged_file(stage, staged, row["href"], row["sha256"])
            hashes[name] = row["sha256"]
    if actual != hashes.keys():
        raise Refused(f"Not written: {staged} has unexpected or missing staged downloads")
    return hashes


def _pin_staged_downloads(stage: Path, downloads: Path, publication: Publication) -> None:
    updated = str(time.time_ns())
    for write in publication.writes:
        folder = write.row["folder"]
        if folder not in publication.downloads:
            continue
        staged = stage / "downloads" / folder
        hashes = _verify_staged_downloads(stage, staged, write)
        _check_download_targets(staged, downloads / folder)
        summary = json.loads(write.row["run_summary_json"])
        summary["_publisher"]["download_hashes"] = hashes
        write.row["run_summary_json"] = _compact(summary)
        write.row["updated_at"] = updated


def _verify_fingerprints(workspace: Path, discovered: Discovered) -> None:
    for run in discovered.library.runs:
        folder = run["id"]
        if (
            _run_fingerprint(workspace, workspace / "runs" / folder)
            != discovered.fingerprints[folder]
        ):
            raise Refused(f"Not written: {folder} changed during the build")


class InstallOptions(NamedTuple):
    publication: Publication
    db: sqlite3.Connection | None
    rebuild: bool
    legacy: Path | None


def _publish_database(
    target: Path,
    workspace: Path,
    build: BuildOptions,
    existing: sqlite3.Connection | None,
) -> Library:
    old, rebuild = (
        _read_prior(existing, build.digests, rebuild=build.rebuild)
        if existing
        else (PriorPublication(), True)
    )
    if existing is not None and old.db is None:
        existing.close()  # Windows will not replace the corrupt database with this handle open.
    try:
        publication = _prepare_publication(workspace, build, old)
    except PriorPayloadError as error:
        logging.getLogger(__name__).warning("Rebuilding the library publication: %s", error)
        publication = _prepare_publication(workspace, build, PriorPublication(old.db))
        rebuild = True
    stage = Path(tempfile.mkdtemp(dir=target, prefix=".downloads-stage-"))
    with ExitStack() as cleanup:
        cleanup.callback(_clean_staging, stage)
        _stage_downloads(stage, workspace, publication)
        legacy = _write_legacy(stage, publication.data) if build.write_legacy else None
        _install_publication(stage, target, InstallOptions(publication, old.db, rebuild, legacy))
    return publication.discovered.library


def _prepare_publication(
    workspace: Path, build: BuildOptions, old: PriorPublication
) -> Publication:
    return _new_publication(workspace, _discover(workspace, build.method, old), old, build)


def _clean_staging(stage: Path) -> None:
    try:
        remove_folder(stage)
    except OSError as error:
        logging.getLogger(__name__).warning("Could not remove staging %s: %s", stage, error)


class BuildOptions(NamedTuple):
    method: tuple[library_index.MethodText, library_index.MethodHeadings]
    digests: dict[str, str]
    visuals: list[dict[str, str]]
    rebuild: bool
    write_legacy: bool


def _publish_locked(workspace: Path, *, rebuild: bool, write_legacy_data_js: bool) -> Library:
    target = workspace / "library"
    old = workspace / ".library-old"
    if (
        not os.path.lexists(target)
        and old.is_dir()
        and not old.is_symlink()
        and not old.is_junction()
    ):
        old.rename(target)
    try:
        library_store.validate_local_library_dir(target)
    except LibraryStoreError as error:
        raise Refused(f"Not written: {error}") from error
    _checked_legacy_path(target)
    _shared_directory(target)
    method = _method_inputs()
    visuals = visual_catalogue()
    digests = _build_digests(method, visuals)
    build = BuildOptions(method, digests, visuals, rebuild, write_legacy_data_js)
    try:
        existing = _open_publication(target)
        with ExitStack() as stack:
            if existing is not None:
                stack.enter_context(closing(existing))
            library = _publish_database(target, workspace, build, existing)
        _clean_staging(old)
        if rebuild:
            _remove_obsolete_library_files(target)
        for path in target.glob(".downloads-stage-*"):
            _clean_staging(path)
        return library
    except LibraryStoreError as error:
        raise Refused(f"Not written: {error}") from error


def _remove_obsolete_library_files(target: Path) -> None:
    keep = {"library.db", "library.db-wal", "library.db-shm", "downloads", "data.js"}
    for path in target.iterdir():
        if path.name not in keep and not path.name.startswith(".downloads-stage-"):
            remove_folder(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--workspace", type=Path, default=None if PACKAGED else ROOT, help="folder holding runs/"
    )
    parser.add_argument("--rebuild", action="store_true", help="verify every run again")
    parser.add_argument(
        "--legacy-data-js",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="also write the legacy data.js export",
    )
    args = parser.parse_args(argv)
    if args.workspace is None:
        parser.error("give --workspace: the folder holding runs/")
    try:
        library = update_library(
            args.workspace, rebuild=args.rebuild, write_legacy_data_js=args.legacy_data_js
        )
    except Refused as error:
        raise SystemExit(str(error)) from error
    print(f"Listed {len(library.runs)} run(s).")
    for run in library.runs:
        earlier = " (earlier methods)" if run["method_changes"] else ""
        print(f"  {run['id']}: {run['issuer_name']}, as of {run['as_of']}{earlier}")
    if library.excluded:
        print(f"Not shown: {len(library.excluded)} run folder(s).")
        for name, reason in library.excluded:
            print(f"  {name}: {reason}")
    target = args.workspace.resolve() / "library"
    print(f"Published {library_store.db_path(target)}")
    if args.legacy_data_js:
        print(f"Published {target / 'data.js'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
