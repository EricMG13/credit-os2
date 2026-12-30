"""Archive sealed delivery evidence and restore it to offline, isolated targets."""

from __future__ import annotations

import ctypes
import errno
import hashlib
import json
import ntpath
import os
import re
import stat
import sys
from collections.abc import Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from itertools import islice
from os.path import samestat
from pathlib import Path, PurePosixPath
from stat import S_IFDIR, S_IFMT, S_IFREG, S_ISDIR, S_ISLNK, S_ISREG
from tempfile import TemporaryDirectory
from types import MappingProxyType
from typing import Any, BinaryIO

from deploy_vii.contracts import Run
from deploy_workflow.changes import PRIOR_PREFIX, PriorRun, prior_sources
from deploy_workflow.handoff_contract import LegacySignalOrigin, SignalAuthorityRevoked
from deploy_workflow.inbox.runs import _load as _load_inbox_record
from deploy_workflow.inbox.runs import name_key
from deploy_workflow.library_index import (
    ANSWERED,
    EXECUTION_WORDS,
    MAX_FILE_BYTES,
    REPORT_KIND,
    Refused,
    _log_execution,
    _parse,
    chain_execution,
    displayed_execution,
    run_identity,
    same_identity,
    sent_request,
    verified_delivery,
)
from deploy_workflow.owners.cpos import HandoffPlan
from deploy_workflow.owners.cpos_history import (
    _handoff_attempt_authority,
    _receipt_signal_authority,
    run_signal_authority,
    verify_legacy_attempt,
)
from deploy_workflow.run_scopes import PUBLIC_S1A_MODULES
from deploy_workflow.rv_history_pin import RvSnapshotPin, verify_pinned_rv_snapshots

MANIFEST_NAME = "sealed-archive-manifest.json"
SCHEMA_VERSION = 1
_RUNS, _PORTFOLIOS = "_engine/runs", "_engine/reference_portfolios/runs"
_STATE, _CALLS = "_engine/state", "live/calls.jsonl"
_LOOP = "live/loop.json"
_PROVENANCE = "execution_provenance"
_EDITIONS, _RECEIPT = "editions", "delivery.json"
_SNAPSHOT_KIND = "cpos-handoff-snapshot/1"
_SNAPSHOT_HANDOFFS = frozenset({"CP-1", "CP-1A", "CP-2"})
_NEWS_PACK = "news_pack_sealed.json"
_RESPONSE, _REQUEST = ".response.md", ".request.json"
_REVIEW, _SIGNAL = ".review.json", ".signal_authority.json"
_METHOD_CHECK = re.compile(r"([1-9][0-9]*)\.method-checks(?:-([0-9a-f]{64}))?\.json")
_SHA = re.compile(r"[0-9a-f]{64}")
_COMPLETION = re.compile(r"completed-([0-9a-f]{64})\.json")
_NAME = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*")
_HANDOFF = re.compile(r"(requests/([A-Z0-9-]+)/[0-9a-f]{64}/[1-9][0-9]*)\.response\.md")
_MAX_GROUPS, _MAX_ENTRIES, _MAX_DEPTH, _MAX_JSON = 1_000, 10_000, 64, 16 << 20
_NOFOLLOW, _DIRECTORY = getattr(os, "O_NOFOLLOW", 0), getattr(os, "O_DIRECTORY", 0)
_DIR_FLAGS = (
    (_DIRECTORY and _NOFOLLOW and _DIRECTORY | _NOFOLLOW) if os.open in os.supports_dir_fd else 0
)
_Record = dict[str, Any]
_Receipt = tuple[str, _Record]
_FileIdentity = tuple[os.stat_result, str, int]
_GROUPS = (("runs", _RUNS, "run_folder"), ("reference_portfolios", _PORTFOLIOS, "run_id"))


class SealedArchiveError(RuntimeError):
    """Incomplete, invalid or unsafe archive."""


def _require(condition: object, message: str) -> None:
    if not condition:
        raise SealedArchiveError(message)


@contextmanager
def _archive_errors() -> Iterator[None]:
    try:
        yield
    except (OSError, ValueError, RecursionError) as error:
        raise SealedArchiveError("The sealed archive could not be read or written.") from error


def _segment(name: str, *, identifier: bool = False) -> str:
    valid = (
        isinstance(name, str)
        and name not in {"", ".", ".."}
        and not {"/", "\\", "\x00"}.intersection(name)
    )
    _require(valid and not ntpath.isreserved(name), "Invalid archive path segment.")
    _require(not identifier or (".." not in name and _NAME.fullmatch(name)), "Invalid identifier.")
    return name


def _digest(value: object) -> str:
    if not isinstance(value, str) or not _SHA.fullmatch(value):
        raise SealedArchiveError("Invalid SHA-256 digest.")
    return value


def _at(parent: int | None) -> dict[str, int]:
    return {} if parent is None else {"dir_fd": parent}


def _entry(path: Path, parent: int | None = None) -> os.stat_result | None:
    try:
        if parent is None:
            info = path.lstat()
        else:
            info = os.stat(path, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return None
    attrs = getattr(info, "st_file_attributes", 0)
    reparse = attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT or getattr(info, "st_reparse_tag", 0)
    _require(not (S_ISLNK(info.st_mode) or reparse), "Links are not accepted.")
    return info


def _directory(path: Path, *, create: bool = False) -> bool:
    _require(".." not in path.parts and len(path.parts) <= _MAX_DEPTH, "Invalid directory path.")
    for folder in (*reversed(path.parents), path):
        if (info := _entry(folder)) is None:
            if not create:
                return False
            folder.mkdir(mode=0o700)
        elif not S_ISDIR(info.st_mode):
            raise SealedArchiveError("Expected an archive directory.")
    return True


@contextmanager
def _reader(
    path: Path, parent: int | None = None, identity: os.stat_result | None = None
) -> Iterator[BinaryIO]:
    before = _entry(path, parent) if parent is not None or _directory(path.parent) else None
    if before is None or not S_ISREG(before.st_mode):
        raise SealedArchiveError("A required regular archive file is missing.")
    _require(identity is None or samestat(before, identity), "Restore file changed.")
    flags = _NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
    with open(path, "rb", opener=lambda p, m: os.open(p, m | flags, **_at(parent))) as stream:
        _require(samestat(before, os.fstat(stream.fileno())), "Archive file changed.")
        yield stream


def _writer(path: Path, dir_fd: int | None = None) -> BinaryIO:
    return open(path, "xb", opener=lambda p, f: os.open(p, f | _NOFOLLOW, 0o600, **_at(dir_fd)))


def _copy(
    reader: BinaryIO, writer: BinaryIO | None = None, limit: int | None = None
) -> tuple[str, int]:
    digest, size = hashlib.sha256(), 0
    while chunk := reader.read(1 << 20):
        size += len(chunk)
        _require(limit is None or size <= limit, "Archive file exceeds its size limit.")
        digest.update(chunk)
        if writer is not None:
            writer.write(chunk)
    return digest.hexdigest(), size


def _strict_json(pairs: list[tuple[str, Any]] | str) -> dict[str, Any]:
    if isinstance(pairs, str):
        raise SealedArchiveError("Invalid JSON constant in archive evidence.")
    result = dict(pairs)
    _require(len(result) == len(pairs), "Duplicate JSON key in archive evidence.")
    return result


def _object(value: object) -> _Record:
    if not isinstance(value, dict):
        raise SealedArchiveError("Expected a JSON object.")
    return value


def _json(path: Path, pin: str | None = None) -> dict[str, Any]:
    with _reader(path) as stream:
        raw = stream.read(_MAX_JSON + 1)
    _require(len(raw) <= _MAX_JSON, "Archive JSON exceeds its size limit.")
    _require(pin is None or hashlib.sha256(raw).hexdigest() == pin, "Archive JSON pin mismatch.")
    return _object(json.loads(raw, object_pairs_hook=_strict_json, parse_constant=_strict_json))


def _receipt_by_digest(
    receipts: Mapping[str, _Receipt], stated: str, *, by_receipt: bool
) -> tuple[str, _Receipt]:
    for folder in sorted(receipts):
        digest, pins = receipts[folder]
        if (digest if by_receipt else pins.get("report.html")) == stated:
            return folder, (digest, pins)
    raise SealedArchiveError("No archived delivery matches the completion record.")


def _completed_receipt(
    folder: str, completion: _Record, receipts: Mapping[str, _Receipt]
) -> tuple[str, _Receipt]:
    receipt_pin = (
        _digest(completion["delivery_sha256"]) if "delivery_sha256" in completion else None
    )
    report_pin = _digest(completion["report_sha256"]) if "report_sha256" in completion else None
    stated = receipt_pin if receipt_pin is not None else report_pin
    if stated is None:
        raise SealedArchiveError("Completion must name a delivery or report digest.")

    by_id = "delivery_id" in completion
    if by_id:
        delivery_id = _segment(completion["delivery_id"])
        relative = f"{folder}/deliveries/{delivery_id}"
        if relative not in receipts:
            raise SealedArchiveError("No archived delivery matches the completion delivery ID.")
        receipt = receipts[relative]
    else:
        relative, receipt = _receipt_by_digest(receipts, stated, by_receipt=receipt_pin is not None)

    receipt_sha, pins = receipt
    if receipt_pin is not None:
        _require(receipt_sha == receipt_pin, "Completion delivery ID names a different receipt.")
    if report_pin is not None:
        message = (
            "Completion delivery ID names a different receipt."
            if by_id
            else "Completion names a different report."
        )
        _require(pins.get("report.html") == report_pin, message)
    return relative, receipt


def _confined_path(value: object) -> str:
    if not isinstance(value, str):
        raise SealedArchiveError("Invalid archive relative path.")
    parts = value.split("/")
    _require(len(parts) <= _MAX_DEPTH, "Invalid archive relative path.")
    for part in parts:
        _segment(part)
    return value


def _pin_parts(entry: object) -> tuple[str, str]:
    pin = _object(entry)
    return _confined_path(pin.get("path")), _digest(pin.get("sha256"))


def _workflow_prior(workflow: _Record, sources: _Record) -> PriorRun | None:
    record = workflow.get("prior")
    prior: PriorRun | None = None
    if record is not None:
        try:
            prior = PriorRun.model_validate_json(json.dumps(record))
        except ValueError as error:
            raise SealedArchiveError("Invalid pinned prior run.") from error
    declared = {_confined_path(name) for name in sources if name.startswith(PRIOR_PREFIX)}
    wanted: set[str] = set() if prior is None else set(prior_sources(prior))
    _require(declared == wanted, "Prior source names differ from the pinned prior run.")
    return prior


def _validate_history_plan(workflow: _Record, sources: _Record, entries: list[object]) -> None:
    prior_source_pins: dict[str, dict[str, str]] = {}
    for name, entry in sources.items():
        if name.startswith(PRIOR_PREFIX):
            path, digest = _pin_parts(entry)
            prior_source_pins[name] = {"path": path, "sha256": digest}
    # The history projection needs one source to satisfy HandoffPlan's minimum.
    plan_sources = prior_source_pins or {
        "_sealed": {"path": f"inputs/{'0' * 64}", "sha256": "0" * 64}
    }
    payload = {
        "run": workflow.get("run"),
        "sources": plan_sources,
        "instructions": {},
        "execution": "retained-response-replay",
        "prior": workflow.get("prior"),
        "prior_runs": workflow.get("prior_runs", []),
        "overflow_count": workflow.get("overflow_count", 0),
        "direction_comparison": workflow.get("direction_comparison", False),
        "rv_snapshot_pins": entries,
    }
    HandoffPlan.model_validate_json(json.dumps(payload))


def _same_case_kind(run: _Record, expected: str | None, label: str) -> str | None:
    if "case_kind" not in run:
        return expected
    declared = run["case_kind"]
    if not isinstance(declared, str) or declared not in ("public", "private", "synthetic"):
        raise SealedArchiveError("Invalid run case kind.")
    _require(expected is None or declared == expected, f"{label} names a different case kind.")
    return declared


def _same_run_scope(
    other: object, run: _Record, identity: Mapping[str, str], label: str, case_kind: str | None
) -> str | None:
    try:
        same_identity(other, identity, label)
    except Refused as error:
        raise SealedArchiveError(str(error)) from error
    record = _object(other)
    _require(
        record.get("phase_selection", {}) == run.get("phase_selection", {}),
        f"{label} names a different analysis scope.",
    )
    _require(
        "case_kind" not in run or "case_kind" in record,
        f"{label} does not declare a case kind.",
    )
    return _same_case_kind(record, case_kind, label)


def _verify_run_identity(
    seal: Mapping[str, object],
    workflow: Mapping[str, object],
    view: Mapping[str, object],
    *,
    snapshot: bool,
) -> tuple[dict[str, str], str | None]:
    workflow_run, seal_run = workflow.get("run"), seal.get("run")
    if not isinstance(seal_run, dict) or not isinstance(workflow_run, dict):
        raise SealedArchiveError("Completed archive run requires run identity.")
    try:
        identity = run_identity(workflow_run)
    except Refused as error:
        raise SealedArchiveError(str(error)) from error
    case_kind = _same_case_kind(workflow_run, None, "The workflow")
    case_kind = _same_run_scope(
        seal_run, workflow_run, identity, "The delivery manifest", case_kind
    )
    if not snapshot or "run" in view:
        case_kind = _same_run_scope(
            view.get("run"), workflow_run, identity, "The delivered report", case_kind
        )
    if "phase_selection" in workflow_run:
        try:
            Run.model_validate_json(json.dumps(workflow_run))
        except ValueError as error:
            raise SealedArchiveError("Invalid run phase selection.") from error
    return identity, case_kind


def _recorded_execution(record: _Record, message: str) -> str:
    mode = record.get("execution")
    if not isinstance(mode, str) or mode not in EXECUTION_WORDS:
        raise SealedArchiveError(message)
    return mode


def _verify_completed_execution(
    folder: Path,
    completion: _Record,
    workflow: _Record,
    identity: Mapping[str, str],
    case_kind: str | None,
) -> str | None:
    execution = _object(completion.get("module_execution"))
    effective = (
        _recorded_execution(workflow, "Invalid workflow execution mode.")
        if "execution" in workflow
        else None
    )
    if "execution" in completion:
        completed = _recorded_execution(completion, "Invalid completion execution mode.")
        _require(
            effective is None or completed == effective,
            "Completion execution differs from the workflow.",
        )
        effective = completed
    run = _object(workflow.get("run"))
    for module, response in _object(completion.get("modules")).items():
        mode = execution.get(module)
        if not isinstance(mode, str) or mode not in EXECUTION_WORDS:
            raise SealedArchiveError("Invalid completed module execution mode.")
        _require(
            effective is None or mode in (effective, "retained-response-replay"),
            "Completed module execution differs from the workflow.",
        )
        request = _completed_request(folder, module, response, mode, identity)
        if "run" in request:
            case_kind = _same_run_scope(
                request["run"], run, identity, f"The {module} request", case_kind
            )
        if mode in ANSWERED:
            _verify_request_instructions(folder, module, workflow, request)
    return effective


def _completed_request(
    folder: Path, module: str, response: object, mode: str, identity: Mapping[str, str]
) -> _Record:
    if not isinstance(response, str):
        raise SealedArchiveError("Invalid completed module path.")
    if mode not in ANSWERED:
        return _json(folder / (response.removesuffix(_RESPONSE) + _REQUEST))
    try:
        return sent_request(folder, module, response, identity)
    except Refused as error:
        raise SealedArchiveError(str(error)) from error


def _verify_request_instructions(
    folder: Path, module: str, workflow: _Record, request: _Record
) -> None:
    instructions = request.get("instructions")
    if not isinstance(instructions, str):
        raise SealedArchiveError(f"The {module} request records no instructions")
    entries = workflow.get("instructions")
    if not isinstance(entries, Mapping) or module not in entries:
        return
    entry = entries[module]
    if isinstance(entry, str):
        with _reader(folder / _confined_path(entry)) as recorded:
            digest, _size = _copy(recorded, limit=MAX_FILE_BYTES)
    else:
        # The inventory has already verified this pin against the archived instruction file.
        _path, digest = _pin_parts(entry)
    _require(
        digest == hashlib.sha256(instructions.encode()).hexdigest(),
        "Archive instructions differ from the request's pinned digest.",
    )


def _loop_config(folder: Path) -> str | None:
    path = folder / _LOOP
    if _entry(path) is None:
        return None
    loop = _json(path)
    if "config" not in loop:
        return None
    config = loop["config"]
    if not isinstance(config, str) or not config.strip():
        raise SealedArchiveError("Invalid loop configuration.")
    return config


def _same_config(left: str, right: str) -> bool:
    # The Library accepts older configuration IDs that predate the Copilot prefix.
    return left.removeprefix("copilot-") == right.removeprefix("copilot-")


def _verify_call_log(folder: Path, workflow: _Record, message: str) -> str:
    workflow_run = _object(workflow.get("run"))
    instructions = workflow.get("instructions")
    config = _loop_config(folder)
    calls_path = folder / _CALLS
    if _entry(calls_path) is not None:
        with _reader(calls_path) as stream:
            raw = stream.read(MAX_FILE_BYTES + 1)
        _require(len(raw) <= MAX_FILE_BYTES, "Archive call log exceeds its size limit.")
        _require(all(line.strip() for line in raw.splitlines()), f"{message} Blank line.")
        try:
            calls = _parse(raw)
            identity = run_identity(workflow_run)
        except (ValueError, RecursionError) as error:
            raise SealedArchiveError(message) from error
        modules = instructions if isinstance(instructions, Mapping) else ()
        for call in calls:
            _require(
                call.run_id == identity["run_id"]
                and call.case_id == identity["issuer_id"]
                and call.pathway == identity["pathway"]
                and call.module_id in modules,
                message,
            )
            _require(
                config is None or _same_config(call.config_id, config),
                "Call log configuration differs from the loop configuration.",
            )
    direct = _log_execution(folder, workflow_run, instructions)
    if direct is None:
        raise SealedArchiveError(message)
    return direct


def _check_snapshot(
    workflow: _Record, seal: _Record, receipt: _Record, pins: _Record, execution: str | None
) -> None:
    run = _object(workflow.get("run"))
    sealed_run = _object(seal.get("run"))
    requested = list(PUBLIC_S1A_MODULES)
    _require(
        run.get("pathway") == "credit_snapshot"
        and run.get("case_kind") == "public"
        and run.get("requested_modules") == requested
        and sealed_run.get("requested_modules") == requested
        and execution != "live-provider",
        "Invalid snapshot run scope.",
    )
    _require(
        _object(seal.get("handoffs")).keys() == _SNAPSHOT_HANDOFFS,
        "Invalid snapshot delivered handoffs.",
    )
    _require(
        receipt.get("kind") == "manual_handoff_delivery" and "report-view.json" in pins,
        "Invalid snapshot delivery receipt.",
    )


def _check_completion_handoffs(
    completion: _Record, handoffs: _Record, pins: _Record, *, snapshot: bool
) -> _Record:
    modules = _object(completion.get("modules"))
    execution = _object(completion.get("module_execution"))
    _require(
        not snapshot or "live-provider" not in execution.values(), "Invalid snapshot run scope."
    )
    delivered, produced = handoffs.keys(), modules.keys()
    valid_modules = delivered <= produced if snapshot else delivered == produced
    _require(
        delivered and valid_modules and produced == execution.keys(),
        "Completion and delivery name different handoffs.",
    )
    for module, entry in handoffs.items():
        handoff = _object(entry)
        _require(
            modules[module] == handoff.get("path")
            and pins.get(f"{module}.md") == handoff.get("sha256"),
            "Completion handoff does not match the archived delivery.",
        )
    return {module: path for module, path in modules.items() if module not in handoffs}


def _legacy_origins(
    seal: Mapping[str, object], allowed_modules: set[str]
) -> dict[str, LegacySignalOrigin]:
    origins = _object(seal.get("legacy_signal_origins", {}))
    _require(origins.keys() <= allowed_modules, "Invalid legacy signal origins.")
    try:
        return {
            module: LegacySignalOrigin.model_validate(_object(value))
            for module, value in origins.items()
        }
    except ValueError as error:
        raise SealedArchiveError("Invalid legacy signal origin.") from error


def _verify_completion_signal(
    folder: Path, digest: str, seal: Mapping[str, object], receipt: _Record, extra: _Record
) -> None:
    try:
        sealed = "signal_authority" in seal or "signal_authority_schema" in seal
        manifest_set = _receipt_signal_authority(seal, "delivery manifest")
        manifest_items = set(manifest_set.items)
        receipt_set = _receipt_signal_authority(receipt, _RECEIPT)
        _require(not sealed or receipt_set == manifest_set, "Invalid run signal authority.")

        run_signal_authority(folder, manifest_sha=digest)
        origins = _object(seal.get("legacy_signal_origins", {}))
        handoffs = _object(seal.get("handoffs")) | {
            module: {"path": path} for module, path in extra.items()
        }
        for module in handoffs.keys() - origins.keys():
            attempt_set = _handoff_attempt_authority(folder, module, handoffs[module], sealed)
            _require(
                attempt_set.signal_store_id in (None, manifest_set.signal_store_id)
                and (not sealed or set(attempt_set.items).issubset(manifest_items)),
                "Invalid run signal authority.",
            )
    except (SignalAuthorityRevoked, ValueError) as error:
        raise SealedArchiveError("Invalid run signal authority.") from error


class _Inventory:
    def __init__(self, root: Path, stage: Path | None) -> None:
        self.root, self.stage, self.scanned = root, stage, 0
        self.entries: dict[str, _Record] = {}
        self.components: dict[tuple[tuple[str, ...], str], tuple[str, int]] = {}
        self.files: list[_Record] = []
        self.completed_runs: list[tuple[str, _Record, _Record, object]] = []

    def _register(self, relative: str, kind: int) -> None:
        parts = PurePosixPath(relative).parts
        parent: tuple[str, ...] = ()
        for index, part in enumerate(parts):
            canonical = name_key(part)
            entry = (part, kind if index == len(parts) - 1 else S_IFDIR)
            previous = self.components.setdefault((parent, canonical), entry)
            _require(previous == entry, "Archive path component collision.")
            parent += (canonical,)

    def take(self, relative: str, pin: str | None = None, source: Path | None = None) -> _Record:
        _require(
            relative not in self.entries and len(self.entries) < _MAX_ENTRIES, "Invalid inventory."
        )
        self._register(relative, S_IFREG)
        target = self.stage / relative if self.stage is not None else None
        if target is not None:
            _directory(target.parent, create=True)
        with _reader(source or self.root / relative) as reader, ExitStack() as stack:
            _require(
                os.fstat(reader.fileno()).st_size <= MAX_FILE_BYTES,
                "Archive file exceeds its size limit.",
            )
            writer = stack.enter_context(_writer(target)) if target is not None else None
            digest, size = _copy(reader, writer, MAX_FILE_BYTES)
        _require(pin is None or digest == pin, "An archive file differs from its pinned digest.")
        key_name = "file" if source is not None else "path"
        entry = {key_name: relative, "sha256": digest, "bytes": size}
        self.entries[relative] = entry
        self.files.append(entry)
        return entry

    def json(self, relative: str, pin: str | None = None) -> dict[str, Any]:
        pin = self.take(relative, pin)["sha256"]
        return _json((self.stage or self.root) / relative, pin)

    def _take_if_new(self, relative: str, pin: str | None = None) -> Path:
        existing = self.entries.get(relative)
        if existing is None:
            existing = self.take(relative, pin)
        _require(
            pin is None or existing["sha256"] == pin,
            "An archive file differs from its pinned digest.",
        )
        return (self.stage or self.root) / relative

    def _workflow_instructions(self, folder: str, workflow: _Record) -> None:
        entries = workflow.get("instructions")
        if not isinstance(entries, Mapping):
            return
        for entry in entries.values():
            if isinstance(entry, str):
                path = _confined_path(entry)
                pin = None
            else:
                path, pin = _pin_parts(entry)
            name = path.removeprefix("inputs/")
            if name != path and _SHA.fullmatch(name):
                _require(pin is None or name == pin, "Invalid content-addressed instruction pin.")
                pin = name
            self._take_if_new(f"{folder}/{path}", pin)
            if pin is not None and _entry(self.root / folder / "inputs" / pin) is not None:
                self._take_if_new(f"{folder}/inputs/{pin}", pin)

    def _content_input(self, folder: str, entry: object, *, source_name: str = "") -> None:
        pin = _object(entry)
        digest = _digest(pin.get("sha256"))
        path = pin.get("path")
        if source_name.startswith(PRIOR_PREFIX):
            _require(path == source_name, "Invalid prior handoff pin path.")
        if isinstance(path, str) and path.startswith(("inputs/", "source-text/", PRIOR_PREFIX)):
            relative = _confined_path(path)
            if relative.startswith("inputs/"):
                _require(
                    relative in (f"inputs/{digest}", f"inputs/{_NEWS_PACK}"),
                    "Invalid content-addressed input path.",
                )
            elif relative.startswith(PRIOR_PREFIX):
                name = relative.removeprefix(PRIOR_PREFIX)
                _require(name.endswith(".md"), "Invalid prior handoff pin path.")
                _segment(name.removesuffix(".md"), identifier=True)
            self._take_if_new(f"{folder}/{relative}", digest)
        self._take_if_new(f"{folder}/inputs/{digest}", digest)

    def _workflow_inputs(self, folder: str, workflow: _Record) -> None:
        source_record = workflow.get("sources")
        sources = {} if source_record is None else _object(source_record)
        prior = _workflow_prior(workflow, sources)
        for name, entry in sources.items():
            self._content_input(folder, entry, source_name=name)
        for name, entry in _object(workflow.get("source_text_pins", {})).items():
            path, digest = _pin_parts(entry)
            _require(path == f"source-text/{name}", "Invalid source text pin path.")
            self._take_if_new(f"{folder}/{path}", digest)
        for entry in _object(workflow.get("retained_handoffs", {})).values():
            self._content_input(folder, entry)
        model_record = workflow.get("model")
        model = {} if model_record is None else _object(model_record)
        for entry in _object(model.get("extra_handoffs", {})).values():
            self._content_input(folder, entry)
        if (forecast := model.get("forecast_exact")) is not None:
            self._content_input(folder, forecast)
        if (market := workflow.get("valuation_market")) is not None:
            path, digest = _pin_parts(market)
            _require(path == f"inputs/{digest}", "Invalid valuation market pin path.")
            self._take_if_new(f"{folder}/{path}", digest)
        self._news_pack(folder, sources.get(_NEWS_PACK))
        self._rv_snapshots(folder, workflow, prior, sources)

    def _rv_snapshots(
        self, folder: str, workflow: _Record, prior: PriorRun | None, sources: _Record
    ) -> None:
        entries = workflow.get("rv_snapshot_pins", [])
        if not isinstance(entries, list):
            raise SealedArchiveError("Invalid RV snapshot pins.")
        pins: list[RvSnapshotPin] = []
        for entry in entries:
            try:
                pin = RvSnapshotPin.model_validate(entry)
            except ValueError as error:
                raise SealedArchiveError("Invalid RV snapshot pin.") from error
            if pin.gap is None:
                path = _confined_path(pin.path)
                self._take_if_new(f"{folder}/{path}", _digest(pin.content_sha256))
            pins.append(pin)
        history_fields = {"prior_runs", "overflow_count", "direction_comparison"}
        if prior is None and not pins and not history_fields.intersection(workflow):
            return
        try:
            _validate_history_plan(workflow, sources, entries)
            if pins:
                verify_pinned_rv_snapshots((self.stage or self.root) / folder, pins)
        except ValueError as error:
            raise SealedArchiveError(str(error)) from error

    def _news_pack(self, folder: str, pin: object) -> None:
        relative = f"{folder}/inputs/{_NEWS_PACK}"
        if pin is not None or _entry(self.root / relative) is not None:
            digest = _digest(_object(pin).get("sha256")) if pin is not None else None
            self._take_if_new(relative, digest)

    def _changes(self, folder: str, seal: _Record, pins: _Record) -> None:
        if (changes := seal.get("changes")) is None:
            _require("changes.json" not in pins, "Delivery changes pack differs from the seal.")
            return
        path, digest = _pin_parts(changes)
        _require(pins.get("changes.json") == digest, "Delivery changes pack differs from the seal.")
        self._take_if_new(f"{folder}/{path}", digest)

    def children(self, path: Path, *, optional: bool = False, count: bool = True) -> list[Path]:
        if not _directory(path):
            _require(optional, "A required archive directory is missing.")
            return []
        limit = _MAX_ENTRIES - self.scanned if count else _MAX_ENTRIES
        with os.scandir(path) as scan:
            paths = sorted(path / _segment(entry.name) for entry in islice(scan, limit + 1))
        _require(len(paths) <= limit, "Archive traversal entry limit exceeded.")
        self.scanned += len(paths) if count else 0
        return paths

    def walk(self, path: Path, *, count: bool = True) -> Iterator[tuple[Path, int]]:
        pending = [path]
        while pending:
            for child in self.children(pending.pop(), count=count):
                if (info := _entry(child)) is None:
                    raise SealedArchiveError("Missing archive entry.")
                kind = S_IFMT(info.st_mode)
                yield child, kind
                if kind == S_IFDIR:
                    pending.append(child)

    def _receipt(self, folder: str, *, exact: bool) -> tuple[str, _Record]:
        start = len(self.files)
        pins = _object(self.json(f"{folder}/{_RECEIPT}").get("files"))
        _require(len(pins) <= _MAX_ENTRIES and _RECEIPT not in pins, "Invalid receipt inventory.")
        if exact:
            names = {p.name for p in self.children(self.root / folder)}
            _require(names == pins.keys() | {_RECEIPT}, "Delivery inventory differs from receipt.")
        for name, digest in pins.items():
            _segment(name)
            _require(not name.startswith("."), "Invalid receipt inventory.")
            self.take(f"{folder}/{name}", pin=_digest(digest))
        return self.files[start]["sha256"], pins

    def _attempt(
        self, stem: str, response_pin: str | None = None, *, selected: bool = False
    ) -> None:
        review = self.json(stem + _REVIEW)
        self.json(stem + _SIGNAL, _digest(review.get("signal_authority_sha256")))
        digest = review.get("response_sha256")
        _require(response_pin is None or digest == response_pin, "Review response pin mismatch.")
        response, request = stem + _RESPONSE, stem + _REQUEST
        required = selected or response_pin is not None
        response_exists = _entry(self.root / response) is not None
        _require(
            required or response_exists == ("response_sha256" in review),
            "Unselected attempt response and pin must occur together.",
        )
        if required or response_exists:
            self.take(response, _digest(digest))
        if required or _entry(self.root / request) is not None:
            self.json(request)

    def _method_checks(self, stem: str) -> None:
        folder, _, attempt = stem.rpartition("/")
        response_pin = self.entries[stem + _RESPONSE]["sha256"]
        for path in self.children(self.root / folder, count=False):
            match = _METHOD_CHECK.fullmatch(path.name)
            if match is None or match[1] != attempt:
                continue
            record = self.json(f"{folder}/{path.name}", match[2])
            _require(
                record.get("response_sha256") == response_pin,
                "Method-check response pin mismatch.",
            )

    def _legacy_attempt(
        self, folder: str, module: str, path: str, origin: LegacySignalOrigin
    ) -> None:
        stem = f"{folder}/requests/{module}/{origin.fingerprint}/1"
        _require(
            path == f"requests/{module}/{origin.fingerprint}/1.response.md",
            "Invalid legacy handoff path.",
        )
        _require(
            _entry(self.root / (stem + _SIGNAL)) is None,
            "Legacy attempt must not carry a signal sidecar.",
        )
        self.json(stem + _REVIEW, origin.review_sha256)
        self.take(stem + _RESPONSE, origin.response_sha256)
        self.json(stem + _REQUEST, origin.request_sha256)
        try:
            verify_legacy_attempt((self.stage or self.root) / folder, module, path, origin)
        except SignalAuthorityRevoked as error:
            raise SealedArchiveError("Invalid legacy signal origin.") from error

    def _handoffs(self, folder: str, seal: Mapping[str, object], extra: _Record) -> None:
        pins = _object(seal.get("handoffs"))
        modules = pins.keys() | extra.keys()
        _require(len(modules) <= _MAX_GROUPS, "Archive handoff limit exceeded.")
        legacy_origins = _legacy_origins(seal, modules)
        selected = set()
        for module, pin in (pins | extra).items():
            entry = _object(pin) if module in pins else {"path": pin}
            path = entry.get("path")
            if (
                not isinstance(path, str)
                or (match := _HANDOFF.fullmatch(path)) is None
                or match[2] != module
            ):
                raise SealedArchiveError("Invalid selected handoff path.")
            stem = f"{folder}/{match[1]}"
            response_pin = _digest(entry.get("sha256")) if module in pins else None
            if (origin := legacy_origins.get(module)) is not None:
                _require(
                    response_pin is None or response_pin == origin.response_sha256,
                    "Legacy response pin mismatch.",
                )
                self._legacy_attempt(folder, module, path, origin)
            else:
                self._attempt(stem, response_pin, selected=True)
            self._method_checks(stem)
            selected.add(stem)
        self._news_attempts(folder, selected)

    def _news_attempts(self, folder: str, selected: set[str]) -> None:
        news = f"{folder}/requests/CP-NEWS"
        fingerprints = self.children(self.root / news, optional=True)
        _require(fingerprints or _entry(self.root / news) is None, "Empty CP-NEWS directory.")
        for fingerprint in fingerprints:
            evidence = f"{news}/{_digest(fingerprint.name)}"
            suffixes = (_RESPONSE, _REQUEST, _REVIEW, _SIGNAL)
            names = (p.name for p in self.children(self.root / evidence))
            attempts = {name.rsplit(".", 2)[0] for name in names if name.endswith(suffixes)}
            valid = attempts and all(re.fullmatch(r"[1-9][0-9]*", name) for name in attempts)
            _require(valid, "Invalid or empty CP-NEWS attempt inventory.")
            for stem in sorted({f"{evidence}/{name}" for name in attempts} - selected):
                self._attempt(stem)

    def _run(self, name: str, digest: str) -> dict[str, Any]:
        folder, start = f"{_RUNS}/{name}", len(self.files)
        seal = self.json(f"{folder}/delivery-{digest}.json", digest)
        if _entry(self.root / folder / _RECEIPT) is not None:
            self._receipt(folder, exact=False)
        receipts: dict[str, _Receipt] = {}
        for subfolder in self.children(self.root / folder / "deliveries", optional=True):
            if (info := _entry(subfolder)) is not None and S_ISDIR(info.st_mode):
                relative = f"{folder}/deliveries/{subfolder.name}"
                receipt = self._receipt(relative, exact=True)
                if not subfolder.name.startswith("."):
                    receipts[relative] = receipt
        self._completion(folder, digest, seal, receipts)
        return {"run_folder": name, "delivery_digest": digest, "files": self.files[start:]}

    def _completion(
        self,
        folder: str,
        digest: str,
        seal: _Record,
        receipts: Mapping[str, _Receipt],
    ) -> None:
        records = [
            (entry.name, match[1])
            for entry in self.children(self.root / folder)
            if (match := _COMPLETION.fullmatch(entry.name))
        ]
        # Early evidence-only seals have no CP-OS run identity or completion.
        if not records and "run" not in seal:
            self._handoffs(folder, seal, {})
            return
        _require(len(records) == 1, "Expected one sealed run completion record.")
        [(name, pin)] = records
        completion = self.json(f"{folder}/{name}", pin)
        _require(
            completion.get("delivery_manifest_sha256") == digest,
            "Completion names a different delivery manifest.",
        )
        snapshot = seal.get("layout") is None
        kind = _SNAPSHOT_KIND if snapshot else REPORT_KIND
        _require(completion.get("kind") == kind, "Completion kind differs from the seal.")
        workflow = self.json(f"{folder}/workflow.json", _digest(completion.get("workflow_sha256")))
        relative, (receipt_sha, pins) = _completed_receipt(folder, completion, receipts)
        extra = _check_completion_handoffs(
            completion, _object(seal.get("handoffs")), pins, snapshot=snapshot
        )
        self._handoffs(folder, seal, extra)
        self._workflow_instructions(folder, workflow)
        self._workflow_inputs(folder, workflow)
        self._changes(folder, seal, pins)
        staged = self.stage or self.root
        view = _json(staged / relative / "view.json", _digest(pins.get("view.json")))
        identity, case_kind = _verify_run_identity(seal, workflow, view, snapshot=snapshot)
        execution = _verify_completed_execution(
            staged / folder, completion, workflow, identity, case_kind
        )
        receipt = _json(staged / relative / _RECEIPT, receipt_sha)
        if snapshot:
            _check_snapshot(workflow, seal, receipt, pins, execution)
        else:
            self._verify_report(staged / folder, completion)
        _verify_completion_signal(staged / folder, digest, seal, receipt, extra)
        self._take_live_files(folder)
        self.completed_runs.append(
            (PurePosixPath(folder).name, workflow, completion, seal.get("module_execution"))
        )

    @staticmethod
    def _verify_report(folder: Path, completion: _Record) -> None:
        try:
            verified_delivery(folder, completion)
        except Refused as error:
            raise SealedArchiveError(str(error)) from error

    def _take_live_files(self, folder: str) -> None:
        if (info := _entry(self.root / folder / "live")) is None:
            return
        _require(S_ISDIR(info.st_mode), "Invalid run live directory.")
        for name in (_CALLS, _LOOP):
            relative = f"{folder}/{name}"
            if _entry(self.root / relative) is not None:
                self._take_if_new(relative)

    def _resume_parent(self, current: str) -> str:
        relative = f"{_STATE}/{current}.json"
        _require(_entry(self.root / relative) is not None, "Missing ancestor inbox state record.")
        saved = self._take_if_new(relative)
        _json(saved)
        try:
            record = _load_inbox_record(saved)
        except ValueError as error:
            raise SealedArchiveError("Invalid run inbox state record.") from error
        _require(record.id == current, "Invalid run inbox state record.")
        return _segment(record.resumed_from, identifier=True) if record.resumed_from else ""

    def _take_ancestor(self, parent: str, identity: Mapping[str, str]) -> None:
        folder = f"{_RUNS}/{parent}"
        _require(_directory(self.root / folder), "Missing ancestor run directory.")
        workflow_path = self._take_if_new(f"{folder}/workflow.json")
        workflow = _json(workflow_path)
        if "execution" in workflow:
            _recorded_execution(workflow, "Invalid run execution provenance.")
        try:
            same_identity(workflow.get("run"), identity, f"{parent}'s workflow.json")
        except Refused as error:
            raise SealedArchiveError("Invalid run execution provenance.") from error
        self._take_live_files(folder)
        _verify_call_log(workflow_path.parent, workflow, "Invalid run execution provenance.")

    def _take_resume_chain(self, name: str, run: Mapping[str, Any]) -> None:
        identity = run_identity(run)
        seen = {name}
        current = name
        while parent := self._resume_parent(current):
            _require(parent not in seen and len(seen) < _MAX_GROUPS, "Invalid resume chain.")
            seen.add(parent)
            self._take_ancestor(parent, identity)
            current = parent

    def _execution_provenance(self) -> list[_Record]:
        state = _entry(self.root / _STATE) if self.completed_runs else None
        _require(state is None or S_ISDIR(state.st_mode), "Invalid run state directory.")
        start = len(self.files)
        if state is not None:
            for name, workflow, _, _ in self.completed_runs:
                if _entry(self.root / _STATE / f"{name}.json") is not None:
                    self._take_resume_chain(name, _object(workflow.get("run")))
        self._verify_displayed_execution()
        return self.files[start:]

    def _verify_displayed_execution(self) -> None:
        for name, workflow, completion, sealed_execution in self.completed_runs:
            run = _object(workflow.get("run"))
            folder = (self.stage or self.root) / _RUNS / name
            direct = _verify_call_log(folder, workflow, "Invalid run call log.")
            _require(
                chain_execution(folder, direct, run) is not None,
                "Invalid run execution provenance.",
            )
            shown = displayed_execution(folder, workflow, _object(completion["module_execution"]))
            _require(
                sealed_execution is None or shown == sealed_execution,
                "Reconstructed module execution differs from the seal.",
            )

    def _portfolio(self, run_id: str) -> dict[str, Any]:
        folder, start = Path(_PORTFOLIOS, run_id), len(self.files)
        self._register(folder.as_posix(), S_IFDIR)
        for path, kind in self.walk(self.root / folder):
            relative = path.relative_to(self.root).as_posix()
            if kind == S_IFDIR:
                self._register(relative, S_IFDIR)
            else:
                self.take(relative)
        if self.stage is not None:
            _directory(self.stage / folder, create=True)
        return {"run_id": run_id, "files": self.files[start:]}

    def _editions(self, folder: Path) -> list[_Record]:
        start = len(self.files)
        for path in self.children(folder.absolute(), count=False):
            _entry(path)
            if path.name.endswith(".html"):
                name = _segment(path.name, identifier=True)
                pin = path.stem if _SHA.fullmatch(path.stem) else None
                self.take(f"{_EDITIONS}/{name}", pin, path)
            else:
                _require(self.stage is not None, "Unexpected archived edition entry.")
        return self.files[start:]

    def collect(self, runs: Mapping[str, str], ids: Sequence[str], html: Path | None) -> _Record:
        _require(len(runs) + len(ids) <= _MAX_GROUPS, "Archive run limit exceeded.")
        for names in (runs, ids):
            unique = {_segment(name, identifier=True).casefold() for name in names}
            _require(len(unique) == len(names), "Duplicate archive run identifier.")
        runs_out = [self._run(name, _digest(runs[name])) for name in sorted(runs)]
        provenance = self._execution_provenance()
        manifest = {
            "schema_version": SCHEMA_VERSION,
            "runs": runs_out,
            "reference_portfolios": [self._portfolio(run_id) for run_id in sorted(ids)],
            "editions": [] if html is None else self._editions(html),
        }
        if provenance:
            manifest[_PROVENANCE] = provenance
        return manifest

    def check_tree(self, ids: Sequence[str]) -> None:
        files = {*map(PurePosixPath, self.entries), PurePosixPath(MANIFEST_NAME)}
        dirs = {PurePosixPath(_PORTFOLIOS, run_id) for run_id in ids}
        dirs |= {parent for path in files | dirs for parent in path.parents}
        expected = dict.fromkeys(dirs, S_IFDIR) | dict.fromkeys(files, S_IFREG)
        del expected[PurePosixPath(".")]
        for path, kind in self.walk(self.root, count=False):
            relative = PurePosixPath(path.relative_to(self.root).as_posix())
            _require(kind == expected.pop(relative, None), "Unexpected entry.")
        _require(not expected, "Missing archive entry.")


def _publish_stage(stage: Path, destination: Path) -> None:
    """Publish atomically without replacing a destination created during staging."""
    if os.name == "nt":
        try:
            stage.rename(destination)
        except FileExistsError as error:
            raise SealedArchiveError("The archive destination already exists.") from error
        return
    libc = ctypes.CDLL(None, use_errno=True)
    source, target = os.fsencode(stage), os.fsencode(destination)
    if sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        status = libc.renamex_np(source, target, ctypes.c_uint(0x4))  # RENAME_EXCL
    elif sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        status = libc.renameat2(-100, source, -100, target, ctypes.c_uint(1))  # NOREPLACE
    else:
        raise SealedArchiveError("Atomic no-replacement archive publication is unavailable.")
    if status == 0:
        return
    error_number = ctypes.get_errno()
    if error_number in (errno.EEXIST, errno.ENOTEMPTY):
        raise SealedArchiveError("The archive destination already exists.")
    raise OSError(error_number, os.strerror(error_number), destination)


@_archive_errors()
def archive_sealed_files(
    *,
    root: Path,
    destination: Path,
    runs: Mapping[str, str] = MappingProxyType({}),
    reference_portfolio_runs: Sequence[str] = (),
    editions_dir: Path | None = None,
) -> dict[str, Any]:
    """Publish the archive as one directory after all pinned artifacts are checked."""
    root, destination = root.absolute(), destination.absolute()
    _require(_directory(destination.parent) and _entry(destination) is None, "Invalid destination.")
    with TemporaryDirectory(dir=destination.parent) as temporary:
        stage = Path(temporary) / "archive"
        stage.mkdir(mode=0o700)
        manifest = _Inventory(root, stage).collect(runs, reference_portfolio_runs, editions_dir)
        raw = json.dumps(manifest, indent=2).encode()
        _require(len(raw) <= _MAX_JSON, "Archive manifest size limit exceeded.")
        with _writer(stage / MANIFEST_NAME) as writer:
            writer.write(raw)
        _publish_stage(stage, destination)
    return manifest


def _index(rows: object, key: str) -> dict[str, dict[str, Any]]:
    files = key in {"file", "path"}
    limit = _MAX_ENTRIES if files else _MAX_GROUPS
    if not isinstance(rows, list) or len(rows) > limit:
        raise SealedArchiveError("Invalid manifest collection.")
    index = {}
    for row in map(_object, rows):
        name = row.get(key)
        if not isinstance(name, str) or name in index:
            raise SealedArchiveError("Invalid or duplicate manifest entry.")
        _require(not files or type(row.get("bytes")) is int, "Invalid archive file size.")
        index[name] = row if files else {**row, "files": _index(row.get("files"), "path")}
    return index


def _inventory_index(manifest: dict[str, Any]) -> dict[str, Any]:
    groups = {group: _index(manifest.get(group), key) for group, _, key in _GROUPS}
    indexed = manifest | groups | {_EDITIONS: _index(manifest.get(_EDITIONS), "file")}
    if _PROVENANCE in manifest:
        indexed[_PROVENANCE] = _index(manifest[_PROVENANCE], "path")
    return indexed


@_archive_errors()
def verify_sealed_archive(archive_dir: Path) -> dict[str, Any]:
    """Check every manifest entry against the archive's sealed inventory and bytes."""
    archive_dir = archive_dir.absolute()
    manifest = _json(archive_dir / MANIFEST_NAME)
    version = manifest.get("schema_version")
    _require(type(version) is int and version == SCHEMA_VERSION, "Invalid manifest version.")
    declared = _inventory_index(manifest)
    runs = {name: _digest(row.get("delivery_digest")) for name, row in declared["runs"].items()}
    ids = list(declared["reference_portfolios"])
    inventory = _Inventory(archive_dir, None)
    actual = inventory.collect(runs, ids, archive_dir / _EDITIONS if declared[_EDITIONS] else None)
    _require(declared == _inventory_index(actual), "Archive contents differ from manifest.")
    inventory.check_tree(ids)
    return manifest


def _relative(path: Path, parent: int | None) -> Path:
    return path if parent is None else Path(path.name)


class _Restore:
    def __init__(self, undo: ExitStack) -> None:
        self.undo = undo
        self.chain: dict[Path, int] = {}
        self.identities: dict[Path, os.stat_result] = {}
        self.copies: dict[Path, _FileIdentity] = {}
        self.owned_groups: set[Path] = set()

    def trim(self, path: Path | None = None) -> None:
        with ExitStack() as departed:
            while self.chain and (
                path is None or not path.is_relative_to(next(reversed(self.chain)))
            ):
                departed.callback(os.close, self.chain.popitem()[1])

    def _dir(
        self, path: Path, rollback: ExitStack | None = None, *, create: bool = True
    ) -> int | None:
        _require(".." not in path.parts and len(path.parts) <= _MAX_DEPTH, "Invalid restore path.")
        parent = None
        if rollback is None:
            self.trim(path)
        for folder in (*reversed(path.parents), path):
            # Undo can reach a moved active ancestor through its original descriptor.
            if rollback is not None and folder in self.chain:
                parent = self.chain[folder]
                continue
            name = _relative(folder, parent)
            current, known = _entry(name, parent), self.identities.get(folder)
            if current is None and known is None and rollback is None and create:
                os.mkdir(name, 0o700, **_at(parent))
                current = _entry(name, parent)
                if current is not None and S_ISDIR(current.st_mode):
                    self.undo.callback(self._remove_created, folder, current)
            if current is None or not S_ISDIR(current.st_mode):
                raise SealedArchiveError("The restore directory changed.")
            matches = samestat(current, known) if known is not None else rollback is None and create
            _require(matches, "The restore directory changed.")
            self.identities[folder] = current
            if _DIR_FLAGS:
                parent = self._open_dir(folder, name, parent, rollback)
        return parent

    def _open_dir(
        self, folder: Path, name: Path, parent: int | None, rollback: ExitStack | None
    ) -> int:
        if folder in self.chain:
            return self.chain[folder]
        with ExitStack() as trial:
            fd = os.open(name, _DIR_FLAGS, dir_fd=parent)
            trial.callback(os.close, fd)
            _require(samestat(self.identities[folder], os.fstat(fd)), "Directory changed.")
            trial.pop_all()
        if rollback is None:
            self.chain[folder] = fd
        else:
            rollback.callback(os.close, fd)
        return fd

    def _remove_created(self, path: Path, identity: os.stat_result) -> None:
        with ExitStack() as opened:
            parent = self._dir(path.parent, opened)
            name = _relative(path, parent)
            current = _entry(name, parent)
            if current is not None:
                _require(samestat(identity, current), "An undo entry was replaced.")
                remove = os.rmdir if S_ISDIR(identity.st_mode) else os.unlink
                remove(name, **_at(parent))

    def _require_clean_dir(self, target: Path) -> None:
        fd = self._dir(target)
        with os.scandir(target if fd is None else fd) as scan:
            _require(next(scan, None) is None, "Restore requires clean target directories.")
        self.owned_groups.add(target)

    def group(self, archive: Path, target: Path, prefix: str, entries: list[_Record]) -> None:
        self._require_clean_dir(target)
        key = "file" if prefix == _EDITIONS else "path"
        for entry in entries:
            relative = entry[key]
            output = target / Path(relative).relative_to(prefix)
            self._copy_entry(archive / relative, output, entry)

    def provenance(
        self, archive: Path, root: Path, entries: list[_Record], restored_runs: set[str]
    ) -> None:
        checked_ancestors: set[str] = set()
        for entry in entries:
            relative = PurePosixPath(entry["path"])
            parts = relative.parts
            _require(
                len(parts) >= 3 and parts[:2] in {("_engine", "state"), ("_engine", "runs")},
                "Invalid execution provenance path.",
            )
            for part in parts[2:]:
                _segment(part)
            if parts[:2] == ("_engine", "runs"):
                ancestor = _segment(parts[2], identifier=True)
                if ancestor not in restored_runs and ancestor not in checked_ancestors:
                    self._require_clean_dir(root / _RUNS / ancestor)
                    checked_ancestors.add(ancestor)
            self._copy_entry(archive / relative, root / relative, entry)

    def check_absent_state(self, root: Path, names: Sequence[str]) -> None:
        if not names or _entry(root / "_engine") is None:
            return
        engine_fd = self._dir(root / "_engine")
        state_path = root / _STATE
        state_info = _entry(_relative(state_path, engine_fd), engine_fd)
        if state_info is None:
            return
        _require(S_ISDIR(state_info.st_mode), "Invalid restore state directory.")
        state_fd = self._dir(state_path)
        for name in names:
            record = state_path / f"{name}.json"
            _require(
                _entry(_relative(record, state_fd), state_fd) is None,
                "Restore state file already exists.",
            )

    def _copy_entry(self, source: Path, output: Path, entry: _Record) -> None:
        with _reader(source) as reader:
            parent = self._dir(output.parent)
            name = _relative(output, parent)
            _require(_entry(name, parent) is None, "Restore file already exists.")
            with _writer(name, parent) as writer:
                identity = self._register_file(writer, output, name, parent)
                _copy(reader, writer, entry["bytes"])
        self.copies[output] = (identity, entry["sha256"], entry["bytes"])
        self._verify_file(output)

    def _register_file(
        self, writer: BinaryIO, output: Path, name: Path, parent: int | None
    ) -> os.stat_result:
        try:
            identity = os.fstat(writer.fileno())
            self.undo.callback(self._remove_created, output, identity)
        except BaseException:
            writer.close()
            os.unlink(name, **_at(parent))
            raise
        return identity

    def _verify_file(self, path: Path) -> None:
        identity, digest, size = self.copies[path]
        parent = self._dir(path.parent, create=False)
        with _reader(_relative(path, parent), parent, identity) as saved:
            match = _copy(saved, limit=size) == (digest, size)
            _require(match, "Restore digest mismatch.")
        self._dir(path.parent, create=False)

    def revalidate(self) -> None:
        expected: dict[Path, set[str]] = {group: set() for group in self.owned_groups}
        for path in self.copies:
            self._verify_file(path)
            self._expect_group_path(path, expected)
        for directory, names in expected.items():
            # Scan from a fresh directory handle, including groups scanned before copying.
            self.trim(directory.parent)
            fd = self._dir(directory, create=False)
            with os.scandir(directory if fd is None else fd) as scan:
                for entry in scan:
                    _require(entry.name in names, "Restored directory contents changed.")
                    names.remove(entry.name)
            _require(not names, "Restored directory contents changed.")

    def _expect_group_path(self, path: Path, expected: dict[Path, set[str]]) -> None:
        parent = next((item for item in path.parents if item in self.owned_groups), None)
        if parent is None:
            return
        while path != parent:
            expected.setdefault(path.parent, set()).add(path.name)
            path = path.parent


def _resolved_key(path: Path) -> Path:
    return Path(*(name_key(part) for part in path.resolve().parts))


def _disjoint(left: Path, right: Path) -> bool:
    return not (left.is_relative_to(right) or right.is_relative_to(left))


def _restore_targets(root: Path, manifest: _Record) -> set[Path]:
    targets = {
        root / prefix / row[key] for group, prefix, key in _GROUPS for row in manifest[group]
    }
    for entry in manifest.get(_PROVENANCE, []):
        parts = PurePosixPath(entry["path"]).parts
        target = root / _STATE if parts[:2] == ("_engine", "state") else root.joinpath(*parts[:3])
        targets.add(target)
    return targets


def _preflight_restore(
    archive_dir: Path, root: Path, editions_dir: Path | None, manifest: _Record
) -> None:
    targets = {_resolved_key(path) for path in _restore_targets(root, manifest)}
    if editions_dir is not None:
        editions = _resolved_key(editions_dir)
        _require(
            all(_disjoint(editions, target) for target in targets),
            "Restore editions directory overlaps another restore target.",
        )
        targets.add(editions)
    archive = _resolved_key(archive_dir)
    _require(
        all(_disjoint(archive, target) for target in targets),
        "Restore target overlaps the source archive.",
    )


@_archive_errors()
def restore_sealed_archive(
    *, archive_dir: Path, root: Path, editions_dir: Path | None = None
) -> dict[str, Any]:
    """Verify before copying and roll back newly created paths on failure."""
    manifest = verify_sealed_archive(archive_dir)
    archive_dir, root = archive_dir.absolute(), root.absolute()
    editions = manifest["editions"]
    edition_target = editions_dir.absolute() if editions_dir is not None else None
    _require(not editions or edition_target is not None, "Missing restore editions directory.")
    _preflight_restore(archive_dir, root, edition_target, manifest)
    with ExitStack() as opened, ExitStack() as undo:
        restore = _Restore(undo)
        opened.callback(restore.trim)
        for group, prefix, key in _GROUPS:
            for row in manifest[group]:
                relative = f"{prefix}/{row[key]}"
                restore.group(archive_dir, root / relative, relative, row["files"])
        restored_runs: set[str] = {row["run_folder"] for row in manifest["runs"]}
        provenance: list[_Record] = manifest.get(_PROVENANCE) or []
        if provenance:
            restore.provenance(archive_dir, root, provenance, restored_runs)
        if editions and edition_target is not None:
            restore.group(archive_dir, edition_target, _EDITIONS, editions)
        provenance_paths = {entry["path"].casefold() for entry in provenance}
        absent_state = [
            name
            for name in sorted(restored_runs)
            if f"{_STATE}/{name}.json".casefold() not in provenance_paths
        ]
        restore.check_absent_state(root, absent_state)
        restore.revalidate()
        undo.pop_all()
    return manifest
