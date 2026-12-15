"""Publish a checked CP-OS snapshot for the connected issuer library.

    uv run python apps/issuer-library/update_library.py [--workspace FOLDER]

Reads ``FOLDER/runs`` and atomically replaces only ``FOLDER/library/`` with ``data.js`` and
``downloads/<run>/`` files copied byte for byte after their recorded hashes are verified. The
React frontend serves this publication over localhost; no static page or delivered report is
written here. Runs are never changed, no analysis is run, and no provider is called.
"""

from __future__ import annotations

import argparse
import ctypes
import errno
import hashlib
import json
import logging
import os
import shutil
import stat
import sys
import tempfile
import time
import zipfile
from datetime import date
from pathlib import Path
from typing import Any, get_args
from urllib.parse import quote, unquote, urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PACKAGED = not (ROOT / "pyproject.toml").is_file()

from deploy_vii.contracts import PathwayId
from deploy_vii.platform_io import flags, locks
from deploy_vii.registry import is_audit_id, plan
from deploy_workflow.changes import HISTORY_SCHEMA, MAX_HISTORY_RUNS, PACK_SCHEMAS, lead_module
from deploy_workflow.changes_check import direction_verdict, page_verdicts
from deploy_workflow.changes_publication import evidence_problem
from deploy_workflow.credit_os.source import UnreadableFile, regular_chunks, strict_loads
from deploy_workflow.credit_os.store import workspace_store
from deploy_workflow.credit_os_catalogue import catalogue
from deploy_workflow.credit_os_chips import chips
from deploy_workflow.derived import reuse
from deploy_workflow.library_index import (
    Library,
    Refused,
    build_library,
    read_pinned,
)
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
_OWNER_HOLD = {
    "blocked": "The owner marked this output blocked.",
    "draft only": "The owner limited this output to draft use.",
    "insufficient information": "The owner reported insufficient information for a decision.",
    "prohibited": "The owner prohibited decision use of this output.",
    "requires more work": "The owner recorded that more work is required for a decision.",
    "restricted": "The owner restricted this output and field-specific clearance is unavailable.",
}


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
        if reason is None and isinstance(declared, str):
            reason = _OWNER_HOLD.get(declared.strip().casefold())
        if reason is not None:
            result[code] = {
                "output": output["id"],
                "sha256": output["sha256"],
                "state": "withheld",
                "scope": scope,
                "reason": reason,
            }
    return result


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
        delivered = library.deliveries.get(folder)
        if delivered is not None and (digest := delivered["delivery_sha256"]):
            try:
                receipt = read_pinned(
                    workspace / "runs" / folder, f"{delivered['folder']}/delivery.json", digest
                )
            except (OSError, Refused):
                store.setdefault("issues", []).append(
                    f"{folder}: delivery receipt changed before the snapshot"
                )
            else:
                if isinstance(scope := json.loads(receipt).get("scope"), str) and scope:
                    run["scope"] = scope
        if delivered is not None and (
            holds := action_treatment(workspace / "runs" / folder, store, key, delivered)
        ):
            run["actionTreatment"] = holds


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


def _without_reader_lead(text: str) -> str:
    lead, _, body = text.partition("\n")
    return body.lstrip() if lead.startswith("Lead: ") and body.strip() else text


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
    return text is None or not _without_reader_lead(text["text"]).startswith("Not assessable:")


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


def update_library(workspace: Path) -> Library:
    """Rebuild ``workspace/library`` whole: built beside it, then swapped in.

    Every file is read and every recorded hash checked at each call. What was parsed from bytes
    with a given sha256 is kept for the process's later calls (``deploy_workflow.derived``), so a
    run that has not changed is read and checked again, not parsed again.

    Raises ``library_index.Refused`` (a ValueError) when the workspace or ``library`` cannot be
    used; only ``main`` turns that into an exit."""
    with reuse():
        return publish(workspace)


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


def publish(workspace: Path) -> Library:
    workspace = workspace.resolve()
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
        return _publish_locked(workspace)
    finally:
        os.close(descriptor)


def _publish_locked(workspace: Path) -> Library:
    target = workspace / "library"
    if target.is_symlink() or target.is_junction() or (target.exists() and not target.is_dir()):
        raise Refused(f"Not written: {target} is a link or a file, not the library folder")
    old = workspace / ".library-old"
    # A process can exit after moving the current publication aside but before installing its
    # replacement. Restore the last publication before attempting another build.
    if not target.exists() and old.is_dir() and not old.is_symlink() and not old.is_junction():
        old.rename(target)
    library = build_library(workspace, target)
    staging = Path(tempfile.mkdtemp(dir=workspace, prefix=".library-new-"))
    succeeded = False
    try:
        build_into(staging, workspace, library)
        staging.chmod(0o755)  # mkdtemp makes it owner-only; the publication is shared.
        remove_folder(old)
        if target.exists():
            if not _exchange_directories(staging, target):
                target.rename(old)
                try:
                    staging.rename(target)
                except OSError:
                    # The previous library stays if the new one cannot be placed.
                    old.rename(target)
                    raise
                remove_folder(old)
        else:
            staging.rename(target)
        succeeded = True
    finally:
        if succeeded:
            remove_folder(staging)
        else:
            try:
                remove_folder(staging)
            except OSError as error:
                logging.getLogger(__name__).warning(
                    "Could not remove staging %s: %s", staging, error
                )
    return library


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--workspace", type=Path, default=None if PACKAGED else ROOT, help="folder holding runs/"
    )
    args = parser.parse_args(argv)
    if args.workspace is None:
        parser.error("give --workspace: the folder holding runs/")
    try:
        library = update_library(args.workspace)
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
    print(f"Published {args.workspace.resolve() / 'library' / 'data.js'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
