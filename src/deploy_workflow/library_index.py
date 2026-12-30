"""Which runs the Issuer Library lists, and what it shows for each. Reads files only.

A run folder under ``runs/`` is listed when CP-OS completed it and every module in it was answered
in this run:

- completed: a ``completed-<sha256>.json`` record named by its own hash, of the launcher's report
  kind, names a ``delivery-<sha256>.json`` manifest named by its own hash. One folder under
  ``deliveries/`` holds exactly the files its ``delivery.json`` lists, with those hashes, and its
  ``delivery.json`` has the ``delivery_sha256`` the completion record states. An earlier run
  states ``report_sha256`` instead, and its ``report.html`` has that hash. The handoffs the
  manifest names still have their hashes, and the manifest, the delivery's ``view.json`` and
  ``workflow.json`` name the same run. Nothing is rebuilt: a renderer change since the run does
  not unlist it.
- answered here: each module was answered in this run (not replayed from another run, not
  synthetic). The request record beside its accepted answer still has the fingerprint CP-OS named
  its folder by (``handoff_contract.request_fingerprint``), so it holds the instructions
  actually sent.
- methods: the method block sent is compared with the one the launcher sends that module today
  (``method_specs.method_text``). A run whose block differs (a section changed, added or dropped)
  is still listed and marked: its record carries ``method_changes``, one ``"<module>: <detail>"``
  per module, empty for a run on today's methods (owner, 2026-11-11).

Every other run folder is left out with its reason. Nothing here runs analysis, calls a provider
or writes a file.
"""

from __future__ import annotations

import errno
import functools
import hashlib
import json
import logging
import os
import re
import stat
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation, Overflow
from pathlib import Path, PurePosixPath
from typing import Any, NoReturn
from urllib.parse import quote

from deploy_vii.contracts import Run
from deploy_vii.registry import is_audit_id
from deploy_workflow.audit_marker import AUDIT_HREF, COMPACTION_START, SEVERITY_ORDER
from deploy_workflow.credit_os_chips import PATHWAY_MODULE_NAMES
from deploy_workflow.derived import derived
from deploy_workflow.model.record import CallRecord
from deploy_workflow.reader_summary import TABLES, reader_tables

_LOG = logging.getLogger(__name__)

REPORT_KIND = "cpos-markdown-delivery/1"
UNRECOGNISED_CASE_KIND = "unrecognised"
MAX_FILE_BYTES = 64 << 20  # The library's one file limit, as in its discovery contract.
ANSWERED = frozenset({"live-provider", "host-session"})
EXECUTION_WORDS = {
    "live-provider": "Model provider",
    "host-session": "Host session",
    "retained-response-replay": "Reused from an earlier run",
    "synthetic": "Synthetic test",
}
_COMPLETED = re.compile(r"^completed-([0-9a-f]{64})\.json$")
_RESPONSE = re.compile(r"^requests/([A-Z0-9-]+)/([0-9a-f]{64})/([1-9][0-9]*)\.response\.md$")
_HEADING = re.compile(r"^=== (\S+) sha256 [0-9a-f]{64} ===$", re.MULTILINE)
_SHA = re.compile(r"^[0-9a-f]{64}$")
_IDENTITY = ("run_id", "issuer_id", "issuer_name", "as_of", "pathway")

MethodText = Callable[[str], str | None]  # The current method block for a module, None if unknown.
MethodHeadings = Callable[[str], list[tuple[str, str]]]  # (section name, heading with its sha256)


class Refused(ValueError):
    """Why one run folder is not listed."""


@dataclass
class Library:
    runs: list[dict[str, Any]] = field(default_factory=list)
    excluded: list[tuple[str, str]] = field(default_factory=list)  # (run folder, reason)
    # Run id -> the delivery this build verified (folder, files, view fields). Per-build state,
    # shared read-only so later readers need not verify and parse the same delivery again; a
    # Library built by hand has none and its readers verify for themselves.
    deliveries: dict[str, dict[str, Any]] = field(default_factory=dict, repr=False)


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


_NOT_FILE_ERRNOS = frozenset({errno.ENOTDIR, errno.EISDIR, errno.ENXIO})
_MISSING_ERRNOS = frozenset(
    {errno.ENOENT, errno.ENOTDIR, errno.EILSEQ, errno.EINVAL, errno.ENAMETOOLONG}
)


def _is_symlink_at(target: Path | str, *, dir_fd: int | None = None) -> bool:
    """Disambiguate Linux ``ENOTDIR`` from ``O_DIRECTORY | O_NOFOLLOW`` on a symlink."""
    try:
        if dir_fd is None:
            mode = os.stat(target, follow_symlinks=False).st_mode
        elif os.stat in os.supports_dir_fd:
            mode = os.stat(target, dir_fd=dir_fd, follow_symlinks=False).st_mode
        else:
            return False
    except OSError as error:
        # Only disambiguates ENOTDIR; fall back to the original open error if stat fails too.
        _LOG.debug("symlink probe failed (%s)", type(error).__name__)
        return False
    return stat.S_ISLNK(mode)


def _open_error(error: OSError, relative: str) -> Refused | None:
    if error.errno == errno.ELOOP:
        return Refused(f"{relative} is a link")
    if error.errno == errno.ENOENT:
        return Refused(f"{relative} is missing")
    if error.errno in _NOT_FILE_ERRNOS:
        return Refused(f"{relative} is not a file")
    return None


def _raise_open_error(
    error: OSError,
    relative: str,
    *,
    target: Path | str | None = None,
    dir_fd: int | None = None,
) -> NoReturn:
    if (
        error.errno == errno.ENOTDIR
        and target is not None
        and _is_symlink_at(target, dir_fd=dir_fd)
    ):
        raise Refused(f"{relative} is a link") from error
    refused = _open_error(error, relative)
    if refused is not None:
        raise refused from error
    raise error


def _lstat_mode(path: Path, relative: str) -> int:
    try:
        return os.lstat(path).st_mode
    except UnicodeEncodeError as error:  # a lone surrogate has no file name
        raise Refused(f"{relative} is missing") from error
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise Refused(f"{relative} is a link") from error
        if error.errno in _MISSING_ERRNOS:
            raise Refused(f"{relative} is missing") from error
        raise


def _open_regular_inside(folder: Path, parts: list[str], relative: str) -> int:
    file_flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_BINARY", 0)
    )
    if os.open not in os.supports_dir_fd:
        try:
            return os.open(folder.joinpath(*parts), file_flags)
        except OSError as error:
            _raise_open_error(error, relative)
    dir_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        cur_fd = os.open(folder, dir_flags)
    except OSError as error:
        _raise_open_error(error, relative, target=folder)
    target = parts[-1]
    try:
        for part in parts[:-1]:
            target = part
            next_fd = os.open(part, dir_flags, dir_fd=cur_fd)
            prev_fd, cur_fd = cur_fd, next_fd
            os.close(prev_fd)
        target = parts[-1]
        return os.open(parts[-1], file_flags, dir_fd=cur_fd)
    except OSError as error:
        _raise_open_error(error, relative, target=target, dir_fd=cur_fd)
    finally:
        os.close(cur_fd)


def read_inside(folder: Path, relative: str) -> bytes:
    """A regular file at ``relative`` below ``folder``; no absolute path, ``..``, link or hidden
    name on the way, and at most ``MAX_FILE_BYTES``."""
    # Split the text itself: PurePosixPath would drop "." and empty segments before they are seen.
    parts = relative.split("/")
    hidden = any(not part or part.startswith(".") for part in parts)
    if "\\" in relative or "\x00" in relative or hidden:
        raise Refused(f"{relative!r} is not a path inside the run")
    path = folder
    if stat.S_ISLNK(_lstat_mode(folder, relative)) or folder.is_junction():
        raise Refused(f"{relative} is a link")
    for part in parts:
        path = path / part
        mode = _lstat_mode(path, relative)
        if stat.S_ISLNK(mode) or path.is_junction():
            raise Refused(f"{relative} is a link")
    if not stat.S_ISREG(mode):
        raise Refused(f"{relative} is not a file")
    fd = _open_regular_inside(folder, parts, relative)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise Refused(f"{relative} is not a file")
        if st.st_size > MAX_FILE_BYTES:
            raise Refused(f"{relative} is larger than 64 MiB")
        stream = os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise
    with stream:
        data = stream.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise Refused(f"{relative} is larger than 64 MiB")
    return data


def read_pinned(folder: Path, relative: str, digest: object) -> bytes:
    raw = read_inside(folder, relative)
    if not isinstance(digest, str) or sha256(raw) != digest:
        raise Refused(f"{relative} no longer has its recorded sha256")
    return raw


def json_object(raw: bytes, name: str) -> dict[str, Any]:
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise Refused(f"{name} is not valid JSON") from error
    if not isinstance(value, dict):
        raise Refused(f"{name} is not a JSON object")
    return value


def completion_records(folder: Path) -> list[tuple[str, dict[str, Any]]]:
    """Each ``completed-<sha256>.json`` whose content has the hash its name states."""
    records = []
    for entry in sorted(os.listdir(folder)):
        match = _COMPLETED.match(entry)
        if not match:
            continue
        raw = read_inside(folder, entry)
        if sha256(raw) != match[1]:
            raise Refused(f"{entry} does not have the sha256 its name states")
        records.append((entry, json_object(raw, entry)))
    return records


def report_completion(folder: Path) -> dict[str, Any]:
    """The one completion record of the launcher's report kind."""
    records = completion_records(folder)
    if not records:
        raise Refused("not completed: no completion record")
    reports = [record for _, record in records if record.get("kind") == REPORT_KIND]
    if not reports:
        kinds = sorted({str(record.get("kind")) for _, record in records})
        raise Refused(f"not a report run of the current launcher (completion kind {kinds})")
    if len(reports) > 1:
        raise Refused("more than one report completion record; the current one is ambiguous")
    return reports[0]


def _delivery_names(deliveries: Path, delivery_id: str | None) -> list[str]:
    if delivery_id is None:
        return sorted(os.listdir(deliveries)) if deliveries.is_dir() else []
    if (
        not isinstance(delivery_id, str)
        or not delivery_id
        or delivery_id.startswith(".")
        or "/" in delivery_id
        or "\\" in delivery_id
    ):
        raise Refused("invalid delivery_id")
    if not deliveries.is_dir():
        return []
    return [delivery_id] if delivery_id in os.listdir(deliveries) else []


def delivery_folder(
    folder: Path,
    stated: str,
    view: dict[str, bytes] | None = None,
    *,
    receipt_hash: bool = False,
    delivery_id: str | None = None,
) -> tuple[str, Mapping[str, str]]:
    """The folder under ``deliveries/`` holding exactly its listed files and the stated hash.

    The hash is that of the folder's ``delivery.json`` when ``receipt_hash`` (a run that states
    ``delivery_sha256``), otherwise that of its ``report.html`` (an earlier run).
    When ``delivery_id`` is given, only that named folder can match.

    When ``view`` is given, the verified bytes of ``view.json`` are put in it, so the caller need
    not read that file a second time."""
    for name in _delivery_names(folder / "deliveries", delivery_id):
        relative = f"deliveries/{name}"
        if name.startswith(".") or not os.path.lexists(folder / relative / "delivery.json"):
            continue  # Not a delivery: it has no receipt.
        raw_receipt = read_inside(folder, f"{relative}/delivery.json")
        receipt = json_object(raw_receipt, "delivery.json")
        files = receipt.get("files")
        if not isinstance(files, dict):
            continue
        found = sha256(raw_receipt) if receipt_hash else files.get("report.html")
        if found != stated:
            continue
        # Exactly, as CP-OS checks a publication: hidden entries count too.
        if set(os.listdir(folder / relative)) != set(files) | {"delivery.json"}:
            raise Refused(f"{relative} does not hold exactly the files its delivery.json lists")
        for entry, digest in files.items():
            raw = read_pinned(folder, f"{relative}/{entry}", digest)
            if view is not None and entry == "view.json":
                view[entry] = raw
        return relative, files
    raise Refused("no delivery folder holds the delivery the completion record names")


# What a reader of a verified delivery takes from its view.json. The file is megabytes of report
# data; these fields are the run it names and how the report qualifies itself.
VIEW_FIELDS = ("run", "mode", "analytical_qualification")


def _marker_of(module_id: str, marker: object) -> dict[str, Any] | None:
    """The delivered audit marker, or None (logged) when it is not counts by severity and a link."""
    counts = marker.get("counts") if isinstance(marker, dict) else None
    href = marker.get("href") if isinstance(marker, dict) else None
    if (
        isinstance(counts, list)
        and href == AUDIT_HREF
        and all(
            isinstance(c, list)
            and len(c) == 2
            and c[0] in SEVERITY_ORDER
            and type(c[1]) is int
            and c[1] > 0
            for c in counts
        )
    ):
        return {"counts": counts, "href": href}
    # Documented fail-open: the page draws no marker rather than a guessed one.
    _LOG.warning("view.json: %s audit_marker is not counts and href", module_id)
    return None


def module_notes(view: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """What a delivered view.json's modules state for their pages: ``auditMarker`` (the counts by
    severity and link CP-5's findings give the module) and ``compactionLine`` (the line delivery
    wrote when the module was written after its context was summarised), per module id, each only
    when stated. A view delivered before these fields existed states none."""
    modules = view.get("modules")
    notes: dict[str, dict[str, Any]] = {}
    for module in modules if isinstance(modules, list) else []:
        module_id = module.get("module_id") if isinstance(module, dict) else None
        if not isinstance(module_id, str):
            continue
        found: dict[str, Any] = {}
        if module.get("audit_marker") is not None and (
            marker := _marker_of(module_id, module["audit_marker"])
        ):
            found["auditMarker"] = marker
        limitations = module.get("limitations")
        for text in limitations if isinstance(limitations, list) else []:
            if isinstance(text, str) and text.startswith(COMPACTION_START):
                found["compactionLine"] = text
                break
        if found:
            notes[module_id] = found
    return notes


def view_fields(view: dict[str, Any]) -> dict[str, Any]:
    """The ``VIEW_FIELDS`` a parsed view.json states, and its `moduleNotes` when it states any."""
    fields = {key: view[key] for key in VIEW_FIELDS if key in view}
    if notes := module_notes(view):
        fields["moduleNotes"] = notes
    return fields


def run_identity(run: Mapping[str, Any]) -> dict[str, str]:
    """The run's identity from ``workflow.json``: each part a non-empty string."""
    for key in _IDENTITY:
        if not isinstance(run.get(key), str) or not run[key].strip():
            raise Refused(f"workflow.json does not state the run's {key}")
    return {key: run[key] for key in _IDENTITY}


def same_identity(other: object, identity: Mapping[str, str], what: str) -> None:
    if not isinstance(other, dict):
        raise Refused(f"{what} does not name its run")
    for key, value in identity.items():
        if other.get(key) != value:
            raise Refused(f"{what} names a different run ({key})")


# The files of a forecast model that hold its computed figures.
FORECAST_FIGURES = ("forecast_exact.json", "calculation.json")


def withheld_model(folder: Path, relative: str, files: Mapping[str, str]) -> str | None:
    """Why the forecast model a delivery holds is not published (D256): it was computed from a
    forecast block (CP-2G's, or CP-1's own layer-1 one) that states no `scale` over a CP-1 in
    another unit than millions. None when it is published or the delivery holds no such model. The
    delivery is read, never rewritten."""
    if not {"forecast_exact.json", "CP-1.md"} <= set(files):
        return None

    def held(name: str) -> bytes:
        return read_pinned(folder, f"{relative}/{name}", files[name])

    exact = json_object(held("forecast_exact.json"), "forecast_exact.json")
    consumed = exact.get("consumed")
    if "scale" in exact or not isinstance(consumed, dict):
        return None
    source = "CP-2G" if "CP-2G.md" in consumed else "CP-1"
    name = f"{source}.md"
    if consumed.get(name) is None or consumed[name] != files.get(name):  # Not from this block.
        return None
    cp1, block = held("CP-1.md"), held(name)
    from deploy_workflow.owners.cpos_forecast import require_stated_scale

    try:
        require_stated_scale(cp1, block, source)
    except ValueError as error:
        # Fail closed: a block that cannot be read now states no readable scale either. The model
        # is left out of what is published, with the reason logged and carried on the delivery.
        _LOG.warning("%s: forecast model not published: %s", folder.name, error)
        return str(error)
    return None


def _verified_delivery_pins(
    completion: Mapping[str, Any],
) -> tuple[str, str, bool, str | None, object]:
    manifest_sha = completion.get("delivery_manifest_sha256")
    delivery_sha = completion.get("delivery_sha256")
    report_sha = completion.get("report_sha256")
    delivery_id = completion.get("delivery_id")
    if "delivery_id" in completion and not isinstance(delivery_id, str):
        raise Refused("invalid delivery_id")
    if not isinstance(manifest_sha, str) or not _SHA.match(manifest_sha):
        raise Refused("the completion record names no delivery manifest")
    by_receipt = isinstance(delivery_sha, str) and _SHA.match(delivery_sha) is not None
    stated = delivery_sha if by_receipt else report_sha
    if not isinstance(stated, str) or not _SHA.match(stated):
        raise Refused("the completion record names no delivery receipt or report")
    return manifest_sha, stated, by_receipt, delivery_id, report_sha


def _check_report_pin(
    completion: Mapping[str, Any],
    files: Mapping[str, str],
    *,
    by_receipt: bool,
    report_sha: object,
) -> None:
    if (
        by_receipt
        and "report_sha256" in completion
        and (
            not isinstance(report_sha, str)
            or not _SHA.match(report_sha)
            or files.get("report.html") != report_sha
        )
    ):
        raise Refused("the completion record names a different report")


def verified_delivery(folder: Path, completion: Mapping[str, Any]) -> dict[str, Any]:
    """The checked delivery: its manifest, folder, receipt or report hash, handoffs, the
    ``VIEW_FIELDS`` of its view.json and the files to publish. A forecast model `withheld_model`
    refuses is not among those files, and ``forecast_withheld`` states why."""
    manifest_sha, stated, by_receipt, delivery_id, report_sha = _verified_delivery_pins(completion)
    name = f"delivery-{manifest_sha}.json"
    manifest = json_object(read_pinned(folder, name, manifest_sha), name)
    checked: dict[str, bytes] = {}
    relative, files = delivery_folder(
        folder, stated, checked, receipt_hash=by_receipt, delivery_id=delivery_id
    )
    _check_report_pin(completion, files, by_receipt=by_receipt, report_sha=report_sha)
    if "view.json" not in checked:  # The folder holds exactly its listed files, so it is missing.
        raise Refused(f"{relative}/view.json is missing")
    # The bytes have the hash the delivery lists (delivery_folder), so their fields are that hash's.
    view = derived(
        ("delivery-view", files["view.json"]),
        lambda: view_fields(json_object(checked["view.json"], "view.json")),
    )
    handoffs, modules = manifest.get("handoffs"), completion.get("modules")
    execution = completion.get("module_execution")
    if not isinstance(handoffs, dict) or not isinstance(modules, dict) or not modules:
        raise Refused("the delivery records no handoffs")
    if (
        not isinstance(execution, dict)
        or set(handoffs) != set(modules)
        or set(modules) != set(execution)
    ):
        raise Refused("the completion record and the delivery manifest name different modules")
    for module, path in modules.items():
        pin = handoffs[module]
        if not isinstance(pin, dict) or pin.get("path") != path:
            raise Refused(f"the delivery does not record {module}'s handoff")
        read_pinned(folder, str(path), pin.get("sha256"))
        if files.get(f"{module}.md") != pin["sha256"]:
            raise Refused(f"the delivery's copy of {module}'s handoff is not the one it names")
    withheld = withheld_model(folder, relative, files)
    if withheld is not None:
        files = {name: pin for name, pin in files.items() if name not in FORECAST_FIGURES}
    return {
        "forecast_withheld": withheld,
        "manifest": manifest,
        "manifest_sha256": manifest_sha,
        "view": view,
        "folder": relative,
        "files": files,
        "delivery_sha256": stated if by_receipt else None,
        "report_sha256": None if by_receipt else stated,
        "handoffs": {m: handoffs[m] for m in modules},
    }


def sent_request(
    folder: Path, module: str, response: str, identity: Mapping[str, str]
) -> dict[str, Any]:
    """The fingerprint-bound request beside a module's accepted answer.

    CP-OS named the request folder by the fingerprint of the request's inputs, and the completion
    record names the answer in that folder, so a record that still has that fingerprint is the
    request actually sent.
    """
    from deploy_workflow.handoff_contract import request_fingerprint

    match = _RESPONSE.match(response)
    if not match or match[1] != module:
        raise Refused(f"{module}: its answer is not in a CP-OS request folder")
    relative = f"requests/{module}/{match[2]}/{match[3]}.request.json"
    request = json_object(read_inside(folder, relative), relative)
    inputs = {key: value for key, value in request.items() if key not in {"attempt", "feedback"}}
    if request.get("attempt") != int(match[3]) or request_fingerprint(inputs) != match[2]:
        raise Refused(f"{relative} is not the request its folder was named for")
    if request.get("module_id") != module or request.get("retained_response_sha256") is not None:
        raise Refused(f"{relative} is not a request answered in this run")
    same_identity(request.get("run"), identity, f"the {module} request")
    return request


def sent_instructions(folder: Path, module: str, response: str, identity: Mapping[str, str]) -> str:
    """The instructions a module's accepted answer was given."""
    request = sent_request(folder, module, response, identity)
    instructions = request.get("instructions")
    if not isinstance(instructions, str):
        relative = response.removesuffix(".response.md") + ".request.json"
        raise Refused(f"{relative} records no instructions")
    return instructions


def pathway_method(
    module: str, pathway: str, phases: tuple[str, ...] = ()
) -> tuple[str, list[tuple[str, str]]] | None:
    """The method block and the section headings a pathway selects for a module in place of the
    injected one-argument lookups (plan C2: credit screening's CP-L10); None when it has none."""
    from deploy_workflow.method_specs import (
        _scoped_sections,
        method_heading,
        method_text,
    )
    from deploy_workflow.method_specs import pathway_method as selected

    if not phases and selected(module, pathway) is None:
        return None
    sections = _scoped_sections(module, pathway, phases)
    return method_text(module, pathway, phases, reduced=True), [
        (name, method_heading(name, body)) for name, body in sections
    ]


def method_difference(
    block: str,
    module: str,
    headings: MethodHeadings,
    pathway: str,
    phases: tuple[str, ...],
) -> str:
    """Which method sections differ between what was sent and what is selected today (for
    ``pathway``, when it selects a method of its own for the module)."""
    sent = set(_HEADING.findall(block))
    own = pathway_method(module, pathway, phases)
    current = headings(module) if own is None else own[1]
    changed = [name for name, heading in current if heading not in block]
    dropped = sorted(sent - {name for name, _ in current})
    parts = [f"{', '.join(changed)} changed"] if changed else []
    parts += [f"{', '.join(dropped)} no longer selected"] if dropped else []
    return "; ".join(parts) or "method text changed"


def check_methodology(
    folder: Path,
    delivered: Mapping[str, Any],
    execution: Mapping[str, Any],
    run: Mapping[str, Any],
    method: tuple[MethodText, MethodHeadings],
) -> list[str]:
    """Refuse unless every module was answered here and has a current method. Returns what changed
    in the method block of a module since it was sent ("<module>: <detail>"); empty when none."""
    from deploy_workflow.method_specs import METHOD_MARK, without_notes

    method_text, method_headings = method
    identity = run_identity(run)
    phase_selection = (
        Run.model_validate_json(json.dumps(run)).phase_selection if "phase_selection" in run else {}
    )
    changes: list[str] = []
    for module, pin in delivered["handoffs"].items():
        how = execution.get(module)
        if how not in ANSWERED:
            word = EXECUTION_WORDS.get(str(how), f"recorded as {how!r}")
            raise Refused(f"{module}: {word.lower()}; its methodology is not this run's")
        phases = phase_selection.get(module, ())
        own = pathway_method(module, identity["pathway"], phases)
        current = method_text(module) if own is None else own[0]
        if current is None:
            raise Refused(f"{module}: no current method is selected for this module")
        text = sent_instructions(folder, module, pin["path"], identity).replace("\r\n", "\n")
        _, mark, block = text.partition(METHOD_MARK)
        block = without_notes(block)  # first-pass reading notes follow the method, not part of it
        if not mark or block != current + "\n":
            detail = method_difference(block, module, method_headings, identity["pathway"], phases)
            changes.append(f"{module}: {detail}")
    return changes


def reader_summary(text: str) -> dict[str, Any] | None:
    """The handoff's own reader tables, verbatim; None when they are not in the expected form."""
    tables = reader_tables(text)
    if len(tables) < 2 or not tables[0] or not tables[1]:
        return None
    if tuple(tables[0][0]) != TABLES[0] or tuple(tables[1][0]) != TABLES[1]:
        return None
    if len(tables[0]) != 2 or any(len(row) != 3 for row in tables[0] + tables[1]):
        return None
    bottom, confidence, limitation = tables[0][1]
    findings = [{"finding": f, "impact": i, "confidence": c} for f, i, c in tables[1][1:]]
    return {
        "bottom_line": bottom,
        "confidence": confidence,
        "limitation": limitation,
        "findings": findings,
    }


def without_reader_lead(text: str) -> str:
    """The paragraph less its first-line `Lead: ` field, when text follows it."""
    lead, _, body = text.partition("\n")
    return body.lstrip() if lead.startswith("Lead: ") and body.strip() else text


def decimal_text(value: object) -> Decimal | None:
    if not isinstance(value, str):
        return None
    try:
        amount = Decimal(value)
    except InvalidOperation:
        return None
    return amount if amount.is_finite() else None


def _read_optional(folder: Path, relative: str) -> bytes | None:
    try:
        return read_inside(folder, relative)
    except Refused:
        return None
    except OSError as error:
        _LOG.warning("run %s: %s unreadable (%s)", folder.name, relative, type(error).__name__)
        return None


def _optional_json(folder: Path, relative: str, name: str) -> dict[str, Any]:
    raw = _read_optional(folder, relative)
    if raw is None:
        return {}
    try:
        return json_object(raw, name)
    except Refused:
        return {}


def call_records(folder: Path) -> list[dict[str, Any]]:
    """The run's model-call records; an unreadable line is kept as an empty record."""
    raw = _read_optional(folder, "live/calls.jsonl")
    if raw is None:
        return []
    calls = []
    for line in raw.decode("utf-8", errors="replace").splitlines():
        try:
            value = json.loads(line)
        except (json.JSONDecodeError, RecursionError):
            value = {}
        calls.append(value if isinstance(value, dict) else {})
    return calls


def execution_record(folder: Path) -> dict[str, Any]:
    """Model, effort, spend and start time, as the run's own call records state them; a charge
    too large to add (decimal.Overflow) is an unknown charge and is left out of the spend."""
    calls = call_records(folder)
    loop = _optional_json(folder, "live/loop.json", "loop.json")
    settled = [decimal_text(call.get("settled_usd")) for call in calls]
    total, unknown = Decimal(0), 0
    for amount in settled:
        try:
            total = total if amount is None else total + amount
        except Overflow:
            unknown += 1
        else:
            unknown += amount is None
    models = sorted(
        {
            f"{call.get('reported_model') or call.get('requested_model')}"
            f" · {call.get('requested_effort')}"
            for call in calls
            if call.get("reported_model") or call.get("requested_model")
        }
    )
    started = sorted(str(c["started_at"]) for c in calls if isinstance(c.get("started_at"), str))
    return {
        "config": loop.get("config") if isinstance(loop.get("config"), str) else None,
        "models": models,
        "calls": len(calls),
        "spend_usd": format(total, "f") if calls else None,
        "unknown_charges": unknown,
        "started_at": started[0] if started else None,
    }


def text_or_none(value: object) -> str | None:
    return value if isinstance(value, str) else None


def link(page_dir: Path, target: Path) -> str:
    return quote(PurePosixPath(Path(os.path.relpath(target, page_dir))).as_posix(), safe="/")


def module_titles(pathway: str | None = None) -> dict[str, str]:
    """The registry's module titles, with the reader names a pathway varies (ruling R12: CP-L10 in
    a credit screening reads "Credit screening"); for any other pathway the registry's titles."""
    from deploy_vii.registry import modules

    names = PATHWAY_MODULE_NAMES.get(pathway or "", {})
    return {m.module_id: names.get(m.module_id, m.title) for m in modules()}


def module_entries(
    folder: Path,
    page_dir: Path,
    delivered: Mapping[str, Any],
    execution: Mapping[str, Any],
    pathway: str | None = None,
) -> list[dict[str, Any]]:
    titles = module_titles(pathway)
    entries = []
    for module, pin in delivered["handoffs"].items():
        raw = read_inside(folder, pin["path"])
        entries.append(
            {
                "id": module,
                "title": titles.get(module, module),
                "execution": EXECUTION_WORDS.get(str(execution.get(module)), "Not recorded"),
                "href": link(page_dir, folder / pin["path"]),
                "sha256": pin["sha256"],
                "summary": reader_summary(raw.decode("utf-8", errors="replace")),
            }
        )
    return entries


CHANGES_PACK = "changes.json"  # `deploy_workflow.changes.PACK_NAME`, which imports this module
NO_ELIGIBLE_PRIOR = "no eligible earlier run"
FIRST_RUN_LINES = (f"changes: {NO_ELIGIBLE_PRIOR}", "changes: first run of this pathway")


def changes_record(delivered: Mapping[str, Any], completion: Mapping[str, Any]) -> dict[str, Any]:
    """What the verified delivery says about CP-8's comparison: the pack it publishes (path inside
    the run folder and hash; None when it holds none) and the reason there is no explanation
    (`note`: the manifest's `changes_note` when CP-8 was planned and not produced, else the run's
    own recorded line when it says why no comparison was made; None otherwise). A first run of the
    pathway is the run whose record is the bare first-run line; one that records nothing is not."""
    digest = delivered["files"].get(CHANGES_PACK)
    note = delivered["manifest"].get("changes_note")
    line = completion.get("changes")  # `deploy_workflow.changes.describe` and the launcher's lines
    if not isinstance(note, str) and isinstance(line, str):
        compares = line.startswith("changes: CP-8 compares with ")
        note = None if line in FIRST_RUN_LINES or compares else line
    return {
        "first_run": line in FIRST_RUN_LINES,
        "pack": {"path": f"{delivered['folder']}/{CHANGES_PACK}", "sha256": digest}
        if isinstance(digest, str)
        else None,
        "note": note if isinstance(note, str) else None,
    }


def _module_set(value: object) -> set[str] | None:
    if not isinstance(value, list) or not value:
        return None
    if any(not isinstance(code, str) or not code.strip() for code in value):
        return None
    selected = set(value)
    return selected if len(selected) == len(value) else None


def _custom_scope(
    workflow: Mapping[str, Any], required: set[str], modules: set[str], planned: set[str]
) -> str:
    """A custom run's scope (PR 7a, ruling C10): the analyst chose the modules, so an explicit
    selection that is not the preset is what a custom run is. It is `standard` when every planned
    module less CP-8 delivered and `partial` when one did not (or a test adaptation ran); a
    selection the launcher does not write is `unverified`, as for any run."""
    if workflow.get("selection") not in ("preset", "explicit"):
        return "unverified"
    if workflow.get("test_adaptations") or not (required <= modules <= planned):
        return "partial"
    return "standard"


def _preset_scope(workflow: Mapping[str, Any], asked: set[str]) -> str:
    """A preset pathway's run that delivered what it planned: `standard` when what it asked for is
    the pathway's own modules, `partial` when not; `unverified` without the recorded preset."""
    preset = _module_set(workflow.get("preset_requested_modules"))
    if workflow.get("selection") != "preset" or preset is None:
        return "unverified"
    return "standard" if asked == preset else "partial"


def assessment_scope(workflow: Mapping[str, Any], delivered: Mapping[str, Any]) -> str:
    """Compare the frozen submission plan and the receipts' verified handoff pins."""
    requested = _module_set(workflow["run"].get("requested_modules"))
    published = _module_set(delivered["manifest"]["run"].get("requested_modules"))
    if requested is None or requested != published or delivered["delivery_sha256"] is None:
        return "unverified"
    comparison = {"CP-8"}
    modules = set(delivered["handoffs"])
    if requested == comparison or modules == comparison:
        return "partial"
    instructions = workflow.get("instructions")
    if not isinstance(instructions, dict) or not requested <= instructions.keys():
        return "unverified"
    selection = workflow.get("selection")
    planned = {module for module in instructions if not is_audit_id(module)}
    required = planned - comparison
    if workflow["run"].get("pathway") == "custom":
        return _custom_scope(workflow, required, modules, planned)
    if (
        selection == "explicit"
        or workflow.get("test_adaptations")
        or not (required <= modules <= planned)
    ):  # a run with a test-only adaptation is never the standard scope
        return "partial"
    return _preset_scope(workflow, requested - comparison)


def publication_time(completion: Mapping[str, Any]) -> str | None:
    """The time CP-OS recorded in the digest-addressed completion, when available."""
    value = completion.get("published_at")
    if not isinstance(value, str) or "T" not in value:
        return None
    try:
        published = datetime.fromisoformat(value)
        return published.astimezone(UTC).isoformat() if published.tzinfo is not None else None
    except (ValueError, OverflowError):
        return None


_EXECUTION_MODES = frozenset(
    {"host-session", "retained-response-replay", "synthetic", "live-provider"}
)


def run_execution_mode(completion: Mapping[str, Any]) -> str | None:
    """Execution provenance recorded on a completion record, fail-closed for mixed runs."""
    module_execution = completion.get("module_execution")
    if isinstance(module_execution, Mapping) and any(
        value == "host-session" for value in module_execution.values()
    ):
        return "host-session"
    execution = completion.get("execution")
    return execution if isinstance(execution, str) and execution in _EXECUTION_MODES else None


def withheld_forecast(completion: Mapping[str, Any]) -> dict[str, str]:
    """``forecastWithheld``: why the run withheld a forward model it set out to publish, in its
    completion record's words; no key when the record states no withholding."""
    reason = completion.get("forecast_failure")
    if completion.get("cp_forecast_published") is False and isinstance(reason, str) and reason:
        return {"forecastWithheld": reason}
    return {}


def workflow_run(folder: Path) -> tuple[bytes, dict[str, Any], dict[str, Any]]:
    """The folder's workflow.json bytes, its object and its run object, or ``Refused``."""
    raw = read_inside(folder, "workflow.json")
    workflow = json_object(raw, "workflow.json")
    run = workflow.get("run")
    if not isinstance(run, dict):
        raise Refused("workflow.json names no run")
    return raw, workflow, run


_MAX_CALLS = 1000
_SYNTHETIC = "synthetic"


def _is_marked(call: CallRecord) -> bool:
    return _SYNTHETIC in (call.reported_model, call.request_id)


def _parse(raw_calls: bytes) -> list[CallRecord]:
    lines = raw_calls.splitlines()
    # ponytail: the cap guards a log that may hold marked calls; a tokenless (real) log of any
    # length is still parsed and validated in full on each Library build. A mark written only
    # with JSON unicode escapes is not seen by the token test and is read as not capped.
    if len(lines) > _MAX_CALLS and _SYNTHETIC.encode() in raw_calls:
        raise Refused("too many execution call records")
    return [CallRecord.model_validate_json(line) for line in lines if line.strip()]


def has_synthetic_mark(raw_calls: bytes) -> bool:
    """Whether any call in the log is marked synthetic (a malformed log raises)."""
    return any(_is_marked(call) for call in _parse(raw_calls))


def synthetic_run(
    raw_calls: bytes | None, run: Mapping[str, object], modules: Collection[str]
) -> bool:
    """True when the run's call log shows adapter calls only.

    ``raw_calls`` is ``live/calls.jsonl`` as read by the caller (None when the file is absent: a
    legacy or not-yet-started run, not synthetic). ``run`` is the pinned workflow's run identity
    and ``modules`` the workflow's planned modules. A log with no synthetic mark is not synthetic;
    a log that mixes marked and unmarked calls, or whose calls belong to another run, raises
    ``Refused`` and the caller keeps the recorded execution and logs it. No guess."""
    if raw_calls is None:
        return False
    calls = _parse(raw_calls)
    if not any(_is_marked(call) for call in calls):
        return False
    run_id, issuer, pathway, as_of = (
        run.get(key) for key in ("run_id", "issuer_id", "pathway", "as_of")
    )
    if not all(isinstance(v, str) for v in (run_id, issuer, pathway, as_of)):
        raise Refused("workflow run identity is incomplete")
    # The run id is ``<issuer>-<as-of>-<pathway>-<config>``; a run begun before the Copilot cutover
    # carries the configuration without its ``copilot-`` prefix.
    prefix = f"{issuer}-{as_of}-{pathway}-"
    config = str(run_id).removeprefix(prefix)
    # A run id without that shape (a hand-built fixture) names its own configuration.
    configs = (
        {config}
        if config == run_id or config.startswith("copilot-")
        else {config, f"copilot-{config}"}
    )
    for call in calls:
        if (
            call.reported_model != _SYNTHETIC
            or call.request_id != _SYNTHETIC
            or call.run_id != run_id
            or call.case_id != issuer
            or call.pathway != pathway
            or call.config_id not in configs
            or call.module_id not in modules
        ):
            raise Refused("synthetic adapter call provenance is inconsistent")
    return True


def _has_calls_file(run_dir: Path) -> bool:
    live = run_dir / "live"
    calls = live / "calls.jsonl"
    return not live.is_symlink() and calls.is_file() and not calls.is_symlink()


def _has_live_symlink(run_dir: Path) -> bool:
    live = run_dir / "live"
    return live.is_symlink() or (live / "calls.jsonl").is_symlink()


def _run_dir(runs_root: Path, run_id: str) -> Path | None:
    """``runs_root/run_id`` when it is a real run folder directly below ``runs_root`` (not a link,
    no linked ``live`` folder or call log), else None."""
    if not run_id:
        return None
    candidate = runs_root / run_id
    if candidate.parent != runs_root or candidate.resolve() != candidate or not candidate.is_dir():
        return None
    return None if _has_live_symlink(candidate) else candidate


def _resumed_from(folder: Path, *, recorded: bool = False) -> str:
    """The run this one was resumed from, "" when it was not.

    The only record of the link is the inbox's ``<engine>/state/<id>.json`` (no file in the run
    folder names its parent). It is read here, not through ``inbox.runs``, which sits above this
    module. A folder outside an engine ``runs`` folder, or one with no state record (a command-line
    run), is not resumed, unless ``recorded``: an ancestor with no record cannot be the chain's root
    unseen, so that raises ``Refused`` too (E-DL-08c). A record that is not this run's or names an
    odd parent raises ``Refused``.
    """
    if folder.parent.name != "runs":
        return ""
    state, name = folder.parent.resolve().parent / "state", f"{folder.name}.json"
    if not os.path.lexists(state / name):
        if recorded:
            raise Refused("an ancestor run has no inbox record")
        return ""
    record = json_object(read_inside(state, name), name)
    parent = record.get("resumed_from", "")
    if record.get("id") != folder.name or not isinstance(parent, str):
        raise Refused("the run's inbox record is not its own")
    if parent and (Path(parent).name != parent or parent.startswith(".") or parent == folder.name):
        raise Refused("the run's inbox record names a parent that is not a run id")
    return parent


def _log_execution(folder: Path, run: object, instructions: object) -> str | None:
    """``synthetic`` when the folder's call log shows adapter calls only, else ``live-provider``
    (no log, or a log with no mark). None, logged, when the log cannot be read as one or the
    other."""
    if not isinstance(run, dict):
        return None
    if not os.path.lexists(folder / "live" / "calls.jsonl"):
        return "live-provider"
    try:
        marked = synthetic_run(
            read_inside(folder, "live/calls.jsonl"),
            run,
            instructions if isinstance(instructions, dict) else (),
        )
    except (Refused, OSError, ValueError, RecursionError) as error:
        _LOG.warning(
            "run %s: call log not read as synthetic (%s)", folder.name, type(error).__name__
        )
        return None
    return "synthetic" if marked else "live-provider"


def _folder_execution(folder: Path, run: object) -> str | None:
    """One ancestor's run kind from its own files, None when they cannot be read. The ancestor must
    be the same run as ``run`` (the one being shown) whatever kind it records; a ``run`` that is
    not a mapping names no run, so no ancestor can be shown to be it."""
    try:
        _, workflow, own = workflow_run(folder)
        if not isinstance(run, dict):
            _LOG.warning("run %s: the shown run's identity is not stated", folder.name)
            return None
        same_identity(own, run_identity(run), f"{folder.name}'s workflow.json")
        mode = workflow.get("execution")
        if mode not in _EXECUTION_MODES:
            _LOG.warning("run %s: ancestor records no known execution", folder.name)
            return None
        if mode != "live-provider":
            return str(mode)
        return _log_execution(folder, own, workflow.get("instructions"))
    except (Refused, OSError, ValueError, RecursionError) as error:
        _LOG.warning("run %s: ancestor not read (%s)", folder.name, type(error).__name__)
        return None


def _ancestor_modes(folder: Path, run: object, modes: set[str]) -> set[str] | None:
    """The run kinds of every run ``folder`` was resumed from, added to ``modes``; None when the
    chain cannot be followed (a cycle, a missing or linked ancestor, an unreadable record)."""
    runs_root = folder.parent.resolve()
    seen, current = {folder.name}, _resumed_from(folder)
    while current:
        directory = _run_dir(runs_root, current)
        if current in seen or directory is None:
            _LOG.warning("run %s: resume chain not followed", folder.name)
            return None
        seen.add(current)
        parent = _resumed_from(directory, recorded=True)
        if (
            _has_calls_file(directory)
            or not parent
            or workflow_run(directory)[1].get("execution") != "live-provider"
        ):
            found = _folder_execution(directory, run)
            if found is None:
                return None
            modes.add(found)
        current = parent
    return modes


def chain_execution(folder: Path, direct: str | None, run: object) -> str | None:
    """The run kind of ``folder`` read across its resume chain, every ancestor checked.

    ``direct`` is what the folder's own files show. A run resumed from another run may have no
    call log of its own: its modules were then written by the runs it was resumed from, so it
    reads the kind they show. Ancestors that disagree (mixed) or cannot be read give None and the
    caller keeps the recorded value; each such case is logged. The one rule the app, the Library,
    the workbook and the delivered words share (E-DL-08c)."""
    if direct not in ("live-provider", "synthetic"):
        return direct
    try:
        if not _resumed_from(folder):
            return direct
        if _has_live_symlink(folder):
            return None
        modes = _ancestor_modes(folder, run, {direct} if _has_calls_file(folder) else set())
    except (Refused, OSError, ValueError, RecursionError) as error:
        _LOG.warning("run %s: resume chain not read (%s)", folder.name, type(error).__name__)
        return None
    if modes is None or len(modes) > 1:
        if modes is not None:
            _LOG.warning("run %s: resume chain mixes run kinds", folder.name)
        return None
    return next(iter(modes)) if modes else direct


_UNPROVEN = "not-recorded"  # Not a run kind: the words table has none, so readers say so.


def displayed_execution(
    folder: Path,
    workflow: Mapping[str, Any],
    execution: Mapping[str, Any],
    *,
    unproven_on_refusal: bool = False,
) -> dict[str, Any]:
    """The modules' execution as readers describe it. A run whose call log, or whose resume
    chain's call logs, show adapter calls only made no provider call: each module the files record
    as ``live-provider`` reads ``synthetic``, the one rule the app, the Library and the workbook
    share (`synthetic_run`, `chain_execution`). Nothing recorded is rewritten. A log or chain that
    is unreadable, mixed or inconsistent is logged, never guessed at, and leaves the record as it
    is, unless ``unproven_on_refusal``: the Library and the workbook then read each
    ``live-provider`` module as a value their words table does not name, so they print "Not
    recorded" (E-DL-08d). A missing log is not a refusal."""
    run = workflow.get("run")
    if not isinstance(run, dict):
        return dict(execution)
    kept = dict(execution)
    if unproven_on_refusal:
        kept = {m: _UNPROVEN if how == "live-provider" else how for m, how in execution.items()}
    direct = _log_execution(folder, run, workflow.get("instructions"))
    if direct is None:
        return kept
    shown = chain_execution(folder, direct, run)
    if shown is None:
        _LOG.warning("run %s: recorded execution kept", folder.name)
        return kept
    return {
        module: "synthetic" if shown == "synthetic" and how == "live-provider" else how
        for module, how in execution.items()
    }


def admit_run(
    folder: Path,
    page_dir: Path,
    method: tuple[MethodText, MethodHeadings],
    deliveries: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """The run's library record, or ``Refused`` with the reason it is not listed.

    When ``deliveries`` is given, the verified delivery of an admitted run is kept in it."""
    if not os.path.lexists(folder / "workflow.json"):
        raise Refused("not a CP-OS launcher run (no workflow.json)")
    workflow_raw, workflow, run = workflow_run(folder)
    identity = run_identity(run)
    completion = report_completion(folder)
    workflow_pin = completion.get("workflow_sha256")
    delivered = verified_delivery(folder, completion)
    for key, label in (("manifest", "the delivery manifest"), ("view", "the delivered report")):
        delivered_run = delivered[key].get("run")
        same_identity(delivered_run, identity, label)
        if delivered_run.get("phase_selection", {}) != run.get("phase_selection", {}):
            raise Refused(f"{label} names a different analysis scope")
    execution = completion["module_execution"]
    method_changes = check_methodology(folder, delivered, execution, run, method)
    requested = run.get("requested_modules")
    cap = completion.get("provider_cap_usd")
    withheld = delivered["forecast_withheld"]
    case_kind = run.get("case_kind")
    record = {
        **({} if withheld is None else {"forecastWithheld": withheld}),
        "id": folder.name,
        **identity,
        "case_kind": case_kind if isinstance(case_kind, str | None) else UNRECOGNISED_CASE_KIND,
        "method_version": text_or_none(run.get("method_version")),
        "requested_modules": [m for m in requested if isinstance(m, str)]
        if isinstance(requested, list)
        else [],
        "modules": module_entries(
            folder,
            page_dir,
            delivered,
            displayed_execution(folder, workflow, execution, unproven_on_refusal=True),
            identity["pathway"],
        ),
        "scope": text_or_none(completion.get("scope")) or "",
        "cap_usd": cap if decimal_text(cap) is not None else None,
        # Only an earlier run has a rendered report page; a later run's report is the library's.
        "report": {
            "href": link(page_dir, folder / delivered["folder"] / "report.html"),
            "sha256": delivered["report_sha256"],
        }
        if delivered["report_sha256"] is not None
        else None,
        "delivery_sha256": delivered["delivery_sha256"],
        "assessmentScope": assessment_scope(workflow, delivered)
        if workflow_pin == sha256(workflow_raw)
        else "unverified",
        "publishedAt": publication_time(completion) if delivered["delivery_sha256"] else None,
        "executionMode": run_execution_mode(completion),
        "execution": execution_record(folder),
        "method_changes": method_changes,
        "changes": changes_record(delivered, completion),
        **withheld_forecast(completion),
    }
    if deliveries is not None:  # Only a run that is listed is kept.
        deliveries[folder.name] = {
            **delivered,
            "workflow_sha256": sha256(workflow_raw),
            "workflow_pin": workflow_pin,
            "prior_runs": workflow.get("prior_runs"),
            "overflow_count": workflow.get("overflow_count", 0),
        }
    return record


def mark_latest(runs: list[dict[str, Any]]) -> None:
    """Flag each issuer's latest evidence date; runs sharing that date are all flagged and counted.
    A run with no as-of date is never the latest."""
    latest: dict[str, str] = {}
    for run in runs:
        as_of = run.get("as_of")
        if isinstance(as_of, str) and as_of > latest.get(run["issuer_id"], ""):
            latest[run["issuer_id"]] = as_of
    for run in runs:
        flagged = isinstance(run.get("as_of"), str) and latest.get(run["issuer_id"]) == run["as_of"]
        run["latest"] = flagged
        run["latest_shared_with"] = (
            sum(
                1
                for other in runs
                if other is not run
                and other["issuer_id"] == run["issuer_id"]
                and other.get("as_of") == run["as_of"]
            )
            if flagged
            else 0
        )


def current_method() -> tuple[MethodText, MethodHeadings]:
    """The launcher's own definition of each module's current method."""
    from deploy_workflow.method_specs import (
        METHODS,
        method_heading,
        method_sections,
        method_text,
    )

    def text(module: str) -> str | None:
        return method_text(module, reduced=True) if module in METHODS else None

    def headings(module: str) -> list[tuple[str, str]]:
        sections = method_sections(module) if module in METHODS else []
        return [(name, method_heading(name, body)) for name, body in sections]

    return text, headings


def build_library(
    workspace: Path, page_dir: Path, method: tuple[MethodText, MethodHeadings] | None = None
) -> Library:
    """Every run folder in ``workspace/runs``, listed or left out with its reason."""
    # Each run is compared with the same method texts, read once for the build.
    text, headings = method or current_method()
    method = functools.cache(text), functools.cache(headings)
    library = Library()
    runs_dir = workspace / "runs"
    names = sorted(os.listdir(runs_dir)) if runs_dir.is_dir() else []
    for name in names:
        folder = runs_dir / name
        # A name the file system could not decode is shown with replacement characters.
        shown = name.encode("utf-8", "surrogateescape").decode("utf-8", "replace")
        if name.startswith(".") or not (folder.is_symlink() or folder.is_dir()):
            continue  # Hidden entries and plain files are not run folders.
        if folder.is_symlink():
            library.excluded.append((shown, "a link to another folder; not followed"))
            continue
        try:
            library.runs.append(admit_run(folder, page_dir, method, library.deliveries))
        except Refused as error:
            library.excluded.append((shown, str(error)))
        except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
            # One unreadable folder must not stop the others from being listed.
            library.excluded.append((shown, f"unreadable run record ({type(error).__name__})"))
    mark_latest(library.runs)
    # Issuer A to Z; within an issuer the latest evidence date first, then the run folder.
    library.runs.sort(key=lambda r: r["id"])
    library.runs.sort(key=lambda r: str(r.get("as_of") or ""), reverse=True)
    library.runs.sort(key=lambda r: str(r.get("issuer_name") or ""))
    return library
