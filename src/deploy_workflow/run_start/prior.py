"""An earlier run's inputs, read from the run records and the run's own source folder.

The service is reachable from other machines: a run ID is looked up in the run records before any
path is built from it, and a linked source folder or ``context.json`` is never read.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.inbox.runs import Record
from deploy_workflow.run_start import submissions
from deploy_workflow.run_start.submissions import Refused

log = logging.getLogger(__name__)

_DATES = ("as_of", "cutoff", "current_period", "prior_period")


def source(layout: Layout, run_id: str) -> tuple[Record, Path | None]:
    """The run's record and its source folder, or ``None`` for the folder when it is not a real
    folder holding a regular ``context.json``. ``Refused("unknown run")`` when no record matches.

    Fail closed: ``Refused`` when the run's own record file cannot be read. A bad file of another
    run does not stop this one."""
    records, unreadable = runs.load_readable(layout)
    if f"{run_id}.json" in unreadable:
        raise Refused("that run's record cannot be read")
    for record in records:
        if record.id == run_id:
            break
    else:
        raise Refused("unknown run")
    folder = layout.drops / record.id
    context = folder / "context.json"
    if folder.is_symlink() or not folder.is_dir():
        return record, None
    if context.is_symlink() or not context.is_file():
        return record, None
    return record, folder


def _read_context(folder: Path) -> dict[str, Any] | None:
    try:
        with submissions.open_regular(folder / "context.json") as handle:
            data = json.loads(handle.read().decode("utf-8"))
    except (OSError, ValueError) as error:  # Refused is a ValueError
        # Not fail-open: the answer says there is no context, and the page then asks for one.
        log.warning("earlier run context unreadable at %s (%s)", folder, error)
        return None
    if not isinstance(data, dict):
        log.warning("earlier run context at %s is not an object", folder)
        return None
    if not isinstance(data.get("run"), dict) or not isinstance(data.get("identity"), dict):
        log.warning("earlier run context at %s lacks a run or identity object", folder)
        return None
    for key in _DATES:
        data["run"][key] = ""
    return data


def _files(folder: Path) -> tuple[list[dict[str, Any]], str]:
    """The file list and, when the listing was refused, the refusal (relative names only)."""
    try:
        found = submissions.listing(folder)
    except Refused as error:
        log.warning("earlier run files not listed at %s (%s)", folder, error)
        return [], str(error)
    return [{"name": name, "size": found[name]} for name in sorted(found)], ""


def inputs(layout: Layout, run_id: str) -> dict[str, Any]:
    """What a new run can start from: the earlier run's context (dates blank) and file list.

    ``error`` is present only when the folder's listing was refused (a link or an unreadable
    folder); the page then shows it and carries nothing."""
    record, folder = source(layout, run_id)
    context = _read_context(folder) if folder else None
    files, error = _files(folder) if folder else ([], "")
    reply: dict[str, Any] = {
        "run": record.id,
        "issuer_id": record.issuer_id,
        "issuer_name": record.issuer_name,
        "pathway": record.pathway,
        "context": context,
        "files": files,
        "level": record.level,
        "modules": list(record.modules),
        "max_turns": record.max_turns,
    }
    if error:
        reply["error"] = error
    return reply


def issuer(layout: Layout, issuer_id: str) -> dict[str, Any]:
    """Completed dates for lookback, with the run count and latest run for carry-over."""
    # Documented fail-open: it only pre-fills the start form. An unreadable record file is skipped
    # here (its run may be the latest); the activity page counts the unreadable files for the
    # operator.
    records, _ = runs.load_readable(layout)
    mine = [r for r in records if r.issuer_id == issuer_id]
    if not mine:
        return {
            "runs": 0,
            "latest_as_of": "",
            "latest_run": "",
            "issuer_name": "",
            "completed_as_of_dates": [],
        }
    finished = [r for r in mine if r.status == "finished"]
    # The date and run offered come from the finished runs the count is of; with none finished
    # the issuer's latest record of any status stands (the count is then 0).
    latest = max(finished or mine, key=lambda r: (r.as_of, r.id))
    return {
        "runs": len(finished),
        "completed_as_of_dates": sorted({r.as_of for r in finished if r.as_of}),
        "latest_as_of": latest.as_of,
        "latest_run": latest.id,
        "issuer_name": max(mine, key=lambda r: (r.as_of, r.id)).issuer_name,
    }
