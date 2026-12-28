"""Read existing accepted-response identities for display; never execute or assess a module."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from deploy_vii.registry import (
    HybridMode,
    dependencies,
    hybrid_dependencies,
    hybrid_order,
    is_audit_id,
    is_layer_audit_id,
    plan,
)
from deploy_workflow.credit_os import library_store
from deploy_workflow.credit_os.source import regular_chunks
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.library_index import (
    Refused,
    has_synthetic_mark,
    json_object,
    run_identity,
    same_identity,
    synthetic_run,
)
from deploy_workflow.owners.cpos import request_fingerprint
from deploy_workflow.run_events import EVENTS, progress

from . import admission
from .library_cards import response_assessment

_LOG = logging.getLogger(__name__)
_SHA = re.compile(r"[0-9a-f]{64}\Z")
_RESPONSE = re.compile(r"requests/(CP-[A-Z0-9]+)/([0-9a-f]{64})/([1-3])\.response\.md\Z")
_COMPLETED = re.compile(r"completed-([0-9a-f]{64})\.json\Z")
_FILE_BYTES = 4 * 1024 * 1024
_TOTAL_BYTES = 32 * 1024 * 1024
_PUBLICATION_BYTES = 64 * 1024 * 1024
_EXECUTIONS = frozenset({"host-session", "retained-response-replay", "synthetic", "live-provider"})


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


@dataclass
class _Reads:
    root: Path
    remaining: int = _TOTAL_BYTES
    names_remaining: int = 1000

    def inside(self, relative: str) -> Path:
        """``relative`` under the root, refused when it leaves the root or passes a link."""
        parts = relative.split("/")
        if "\\" in relative or any(not part or part.startswith(".") for part in parts):
            raise Refused("metadata path is not inside the run")
        path = self.root
        if path.resolve() != path:
            raise Refused("metadata root is a link")
        for part in parts:
            path = path / part
            if path.is_symlink():
                raise Refused("metadata path is a link")
        return path

    def raw(self, relative: str, limit: int = _FILE_BYTES) -> bytes:
        path = self.inside(relative)
        raw = b"".join(regular_chunks(path, follow=False, limit=min(limit, self.remaining)))
        self.remaining -= len(raw)
        return raw

    def object(self, relative: str) -> dict[str, Any]:
        return json_object(self.raw(relative), relative)

    def names(self, relative: str) -> list[str]:
        path = self.root / relative
        if path.resolve() != path:
            raise Refused("run metadata directory is a link")
        if not path.exists():
            return []
        names = []
        with os.scandir(path) as entries:
            for entry in entries:
                self.names_remaining -= 1
                if self.names_remaining < 0:
                    raise Refused("too many run metadata entries")
                names.append(entry.name)
        return sorted(names)


def _workflow(reader: _Reads, record: runs.Record) -> dict[str, Any]:
    workflow = reader.object("workflow.json")
    if not isinstance(workflow.get("run"), dict):
        raise Refused("workflow run identity is not recorded")
    identity = run_identity(workflow.get("run", {}))
    config = runs.config_for(record.model, record.effort)
    stem = f"{record.issuer_id}-{record.as_of}-{record.pathway}-"
    # A record with no ``config`` predates the Copilot cutover, when the same model and effort
    # launched under the configuration's name without its ``copilot-`` prefix.
    earlier = stem + config.removeprefix("copilot-")
    expected = {
        "run_id": earlier if not record.config and identity["run_id"] == earlier else stem + config,
        "issuer_id": record.issuer_id,
        "issuer_name": record.issuer_name,
        "as_of": record.as_of,
        "pathway": record.pathway,
    }
    same_identity(identity, expected, "workflow")
    if reader.object("identity.json").get("run") != workflow["run"]:
        raise Refused("workflow differs from the engine's run identity")
    if not isinstance(workflow.get("instructions"), dict):
        raise Refused("workflow instructions are not recorded")
    return workflow


def _adapter_execution(reader: _Reads, record: runs.Record) -> str:
    try:
        raw = reader.raw("live/calls.jsonl")
    except FileNotFoundError:
        return "live-provider"  # A legacy or not-yet-started run retains its prepared route.
    if not has_synthetic_mark(raw):
        return "live-provider"
    workflow = _workflow(reader, record)
    if synthetic_run(raw, workflow["run"], workflow["instructions"]):
        return "synthetic"
    return "live-provider"


def execution(directory: Path, record: runs.Record, manifest: dict[str, Any]) -> str | None:
    """Prefer exact recorded adapter provenance to a plan's nominal provider route.

    Case kind describes issuer data, so it cannot classify model execution. The proof adapter
    records both model and request identity as exactly ``synthetic``; every call must agree and
    belong to the pinned workflow. Mixed, malformed or unbound evidence is an explicit unknown.
    """
    mode = manifest.get("execution")
    if not isinstance(mode, str) or mode not in _EXECUTIONS:
        return None
    if mode != "live-provider":
        return mode
    try:
        return _adapter_execution(_Reads(directory), record)
    except (Refused, OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        _LOG.warning("run %s execution unknown: %s: %s", record.id, type(error).__name__, error)
        return None


def _selection(reader: _Reads, workflow: dict[str, Any]) -> dict[str, dict[str, Any]]:
    records = []
    for name in reader.names(""):
        match = _COMPLETED.fullmatch(name)
        if match is None:
            continue
        raw = reader.raw(name)
        if _sha(raw) != match[1]:
            raise Refused("completion record identity differs")
        value = json_object(raw, name)
        if value.get("kind") == "cpos-markdown-delivery/1":
            records.append(value)
    if not records:
        return {}
    if len(records) != 1:
        raise Refused("completion selection is ambiguous")
    completion = records[0]
    digest = completion.get("delivery_manifest_sha256")
    if not isinstance(digest, str) or _SHA.fullmatch(digest) is None:
        raise Refused("completion has no pinned delivery manifest")
    raw = reader.raw(f"delivery-{digest}.json")
    if _sha(raw) != digest:
        raise Refused("delivery manifest identity differs")
    manifest = json_object(raw, "delivery manifest")
    same_identity(manifest.get("run"), run_identity(workflow["run"]), "delivery manifest")
    selected, handoffs = completion.get("modules"), manifest.get("handoffs")
    if (
        not isinstance(selected, dict)
        or not isinstance(handoffs, dict)
        or set(selected) != set(handoffs)
    ):
        raise Refused("completion and delivery selection differ")
    if len(selected) > 1000 or set(selected) - set(workflow["instructions"]):
        raise Refused("completion names an unplanned module")
    return _selected_pins(selected, handoffs)


def _selected_pins(selected: dict[str, Any], handoffs: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result = {}
    for code, path in selected.items():
        pin = handoffs[code]
        if not isinstance(pin, dict) or pin.get("path") != path:
            raise Refused("completion handoff path differs")
        result[code] = pin
    return result


def _events(reader: _Reads) -> list[dict[str, Any]] | None:
    if not (reader.root / EVENTS).exists():
        return None
    raw = reader.raw(EVENTS)
    # The bound is `_Reads.raw`'s: 4 MiB for this file and the reader's 32 MiB total.
    lines = raw.decode("utf-8").splitlines()
    events = []
    for index, line in enumerate(lines):
        try:
            event = json.loads(line)
        except ValueError:
            if index == len(lines) - 1:
                break  # The engine's reader also leaves a torn final append for the next poll.
            raise
        if not isinstance(event, dict):
            raise Refused("run event is not an object")
        events.append(event)
    return events


SourceResolver = Callable[["_Reads", dict[str, Any], str, Any], dict[str, str] | None]
RetainedDepsResolver = Callable[[dict[str, Any]], Mapping[str, Sequence[str]] | None]
WorkflowOutputResolver = Callable[["_Reads", dict[str, Any]], list[dict[str, str | None]] | None]


@dataclass(frozen=True)
class _ProvenanceOptions:
    """Mode-specific knobs separating standard metadata checks from activity source resolution."""

    log: logging.Logger = _LOG
    expected_sources: SourceResolver | None = None
    retained_dependencies: RetainedDepsResolver | None = None
    allow_module_retained_sources: bool = False


_STANDARD_OPTIONS = _ProvenanceOptions()


@dataclass(frozen=True)
class _ModuleTarget:
    """Expected identity and provenance policy for one module output check."""

    workflow: dict[str, Any]
    code: str
    upstream: dict[str, str]
    options: _ProvenanceOptions = _STANDARD_OPTIONS


def _source_hashes(workflow: dict[str, Any], code: str) -> dict[str, str]:
    pins = workflow.get("sources")
    if not isinstance(pins, dict):
        raise Refused("workflow source identities unavailable")
    result = {}
    for name, pin in pins.items():
        if code != "CP-8" and name.startswith("prior/"):
            continue
        digest = pin.get("sha256") if isinstance(pin, dict) else None
        if not isinstance(digest, str) or _SHA.fullmatch(digest) is None:
            raise Refused("workflow source identity invalid")
        result[name] = digest
    return result


def _with_cp8_changes(base: dict[str, str], code: str, req_sources: Any) -> dict[str, str]:
    if code == "CP-8" and isinstance(req_sources, dict):
        extra = req_sources.get("changes.json")
        if isinstance(extra, str) and _SHA.fullmatch(extra):
            base["changes.json"] = extra
    return base


def _check_request_instructions(
    request: dict[str, Any], workflow: dict[str, Any], code: str
) -> None:
    instructions = request.get("instructions")
    pin = workflow["instructions"].get(code)
    if not isinstance(instructions, str) or not isinstance(pin, dict):
        raise Refused("request instructions unavailable")
    if _sha(instructions.encode()) != pin.get("sha256"):
        raise Refused("request instructions differ from workflow")


def _standard_sources(
    _reader: _Reads, workflow: dict[str, Any], code: str, req_sources: Any
) -> dict[str, str]:
    return _with_cp8_changes(_source_hashes(workflow, code), code, req_sources)


def _validate_request(
    reader: _Reads, path: str, target: _ModuleTarget
) -> tuple[dict[str, Any], dict[str, str], str]:
    match = _RESPONSE.fullmatch(path)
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
    if (
        mod != target.code
        or request.get("module_id") != target.code
        or request.get("run") != target.workflow["run"]
    ):
        raise Refused("request names another run or module")
    _check_request_instructions(request, target.workflow, target.code)
    resolve_sources = target.options.expected_sources or _standard_sources
    expected_sources = resolve_sources(reader, target.workflow, target.code, request.get("sources"))
    if (
        expected_sources is None
        or request.get("sources") != expected_sources
        or request.get("handoffs") != target.upstream
    ):
        raise Refused("request source or upstream identities differ")
    return request, expected_sources, stem


def _origin(
    request: dict[str, Any],
    target: _ModuleTarget,
    digest: str,
    expected_sources: dict[str, str],
) -> str:
    if "retained_response_sha256" not in request:
        raise Refused("response provenance not recorded")
    retained = target.workflow.get("retained_handoffs", {})
    if not isinstance(retained, dict):
        raise Refused("retained response pins invalid")
    pin = retained.get(target.code)
    recorded = request["retained_response_sha256"]
    if pin is None and recorded is None:
        return "new-response"
    if not isinstance(pin, dict) or recorded != digest or pin.get("sha256") != digest:
        raise Refused("retained response identity differs")
    if pin.get("upstream") != request["handoffs"]:
        raise Refused("retained upstream identities differ")
    cp8_sources = _source_hashes(target.workflow, "CP-8")
    valid_sources: tuple[dict[str, str], ...] = (
        (expected_sources, cp8_sources, _source_hashes(target.workflow, target.code))
        if target.options.allow_module_retained_sources
        else (cp8_sources,)
    )
    if pin.get("source_hashes") not in valid_sources:
        raise Refused("retained source identities differ")
    return "retained-response"


def _checked_response(reader: _Reads, path: str, target: _ModuleTarget) -> dict[str, str | None]:
    request, expected_sources, stem = _validate_request(reader, path, target)
    raw = reader.raw(path)
    digest = _sha(raw)
    review = reader.object(f"{stem}.review.json")
    if review.get("response_sha256") != digest or review.get("issues") != []:
        raise Refused("response was not accepted by its recorded review")
    return {
        "module": target.code,
        "assessment": response_assessment(raw),
        "provenance": _origin(request, target, digest, expected_sources),
        "response_sha256": digest,
    }


def _paths(reader: _Reads, code: str) -> list[str]:
    paths = []
    for fingerprint in reader.names(f"requests/{code}"):
        if _SHA.fullmatch(fingerprint) is None:
            continue
        relative = f"requests/{code}/{fingerprint}"
        for name in reader.names(relative):
            path = f"{relative}/{name}"
            if _RESPONSE.fullmatch(path):
                paths.append(path)
    return paths


def _one_output(
    reader: _Reads,
    workflow: dict[str, Any],
    code: str,
    context: dict[str, Any],
    options: _ProvenanceOptions = _STANDARD_OPTIONS,
) -> dict[str, str | None]:
    unknown: dict[str, str | None] = {
        "module": code,
        "assessment": None,
        "provenance": None,
        "response_sha256": None,
    }
    try:
        audit_hash = context.get("audit_hashes", {}).get(code)
        latest = context["latest"].get(code)
        if audit_hash is None and latest in {"module_started", "draft_rejected"}:
            return unknown
        upstream = {module: context["hashes"][module] for module in context["producers"][code]}
        pin = context["selected"].get(code)
        paths = [pin["path"]] if pin else _paths(reader, code)
        target = _ModuleTarget(workflow=workflow, code=code, upstream=upstream, options=options)
        checked = []
        for path in paths:
            try:
                value = _checked_response(reader, path, target)
            except (Refused, OSError, ValueError, RecursionError):
                continue
            digest = value["response_sha256"]
            expected = pin.get("sha256") if pin else audit_hash or digest
            if digest == expected:
                checked.append(value)
        return checked[0] if len(checked) == 1 else unknown
    except (Refused, OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        options.log.warning(
            "response identity of %s unknown: %s: %s", code, type(error).__name__, error
        )
        return unknown  # Optional display metadata: unavailable is explicit, not a module verdict.


def _retained_dependencies(workflow: dict[str, Any]) -> dict[str, list[str]]:
    retained = workflow.get("retained_handoffs")
    if not isinstance(retained, dict):
        return {}
    return {
        code: [dep for dep in pin["upstream"] if isinstance(dep, str)]
        for code, pin in retained.items()
        if isinstance(code, str) and isinstance(pin, dict) and isinstance(pin.get("upstream"), dict)
    }


def _output_graph(
    workflow: dict[str, Any], options: _ProvenanceOptions
) -> tuple[tuple[str, ...], dict[str, set[str]]]:
    """Rebuild the execution graph so the displayed CP-5 can verify its audit inputs."""
    instructions = workflow["instructions"]
    analysts = tuple(code for code in instructions if not is_audit_id(code))
    audits = {code for code in instructions if is_audit_id(code)}
    resolve_retained = options.retained_dependencies
    if not audits:
        retained = resolve_retained(workflow) if resolve_retained is not None else None
        return plan(analysts), dependencies(analysts, retained=retained)
    pinned = (resolve_retained or _retained_dependencies)(workflow)
    analyst_pins = {
        code: [dep for dep in inputs if not is_audit_id(dep)]
        for code, inputs in (pinned or {}).items()
        if not is_audit_id(code)
    }
    order = plan(analysts, retained=analyst_pins)
    producers = dependencies(analysts, retained=analyst_pins)
    layer_audits = {code for code in audits if is_layer_audit_id(code)}
    if layer_audits and layer_audits != audits:
        raise Refused("workflow mixes CP-5 audit modes")
    mode: HybridMode = "layer" if layer_audits else "per_module"
    full_order = hybrid_order(order, mode=mode)
    if not set(full_order).issuperset(instructions):
        raise Refused("workflow names an unplanned audit or module")
    return full_order, hybrid_dependencies(producers, mode=mode)


def _unlogged_audit_hashes(
    reader: _Reads,
    selected: dict[str, dict[str, Any]],
    producers: dict[str, set[str]],
    states: Mapping[str, str],
    log: logging.Logger,
) -> dict[str, str]:
    """Find audit digests via the pinned CP-5 request, which is fully checked at CP-5."""
    path = selected.get("CP-5", {}).get("path")
    if states.get("CP-5", "done") != "done" or not isinstance(path, str):
        return {}
    audits = {m for m in producers["CP-5"] if is_audit_id(m) and states.get(m) != "done"}
    if not audits or _RESPONSE.fullmatch(path) is None:
        return {}
    try:
        hashes = reader.object(f"{path.removesuffix('.response.md')}.request.json").get("handoffs")
    except (Refused, OSError, ValueError, RecursionError) as error:
        log.warning("selected CP-5 request unavailable: %s: %s", type(error).__name__, error)
        return {}
    if not isinstance(hashes, dict):
        return {}
    return {
        code: digest
        for code in audits
        if isinstance(digest := hashes.get(code), str) and _SHA.fullmatch(digest)
    }


def _resolve_module_outputs(
    reader: _Reads,
    workflow: dict[str, Any],
    options: _ProvenanceOptions = _STANDARD_OPTIONS,
) -> list[dict[str, str | None]] | None:
    selected = _selection(reader, workflow)
    events = _events(reader)
    if events is None and not selected:
        return None
    states = progress(events or []).modules
    accepted = {code for code, state in states.items() if state == "done"}
    accepted.update(code for code in selected if code not in states)
    order, producers = _output_graph(workflow, options)
    audit_hashes = _unlogged_audit_hashes(reader, selected, producers, states, options.log)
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
        value = _one_output(reader, workflow, code, context, options)
        if value["response_sha256"] is not None:
            context["hashes"][code] = value["response_sha256"]
        if not is_audit_id(code):
            result.append(value)
    return result


def _module_outputs_with_policy(
    directory: Path,
    record: runs.Record,
    resolve_workflow: WorkflowOutputResolver,
    log: logging.Logger = _LOG,
) -> list[dict[str, str | None]] | None:
    if not os.path.lexists(directory / "workflow.json"):
        return None  # A queued run has no folder yet: expected, not a failure to log.
    reader = _Reads(directory)
    try:
        return resolve_workflow(reader, _workflow(reader, record))
    except (Refused, OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        log.warning(
            "run %s module outputs unavailable: %s: %s", record.id, type(error).__name__, error
        )
        return None  # Historical/corrupt metadata must not become a recorded empty result.


def module_outputs(directory: Path, record: runs.Record) -> list[dict[str, str | None]] | None:
    """Only accepted event states or a pinned final selection can identify a response."""
    return _module_outputs_with_policy(directory, record, _resolve_module_outputs)


def _sqlite_admission(layout: Layout, record: runs.Record) -> str | None:
    _Reads(layout.engine).inside("library/library.db")
    if admission.admitted_filter(layout).is_hidden(record.id):
        return "not-listed"
    with closing(admission.open_library_ro(layout)) as db:
        row = library_store.get_run_row(db, record.id)
    if row is None:
        return "not-listed"
    entry = json_object(row["catalogue_json"].encode("utf-8"), "library catalogue entry")
    expected = (record.pathway, record.issuer_name, record.as_of)
    summary = (row["pathway"], row["issuer_name"], row["as_of"])
    catalogue = (row["pathway"], entry.get("name"), entry.get("date"))
    return "listed" if summary == catalogue == expected else None


def _legacy_admission(layout: Layout, record: runs.Record) -> str | None:
    if not os.path.lexists(layout.engine / "library" / "data.js"):
        return None  # No publication yet: an explicit unknown, expected and not logged.
    # A linked path or a publication over the size limit is unknown. The parse is the one
    # the service keeps between requests.
    _Reads(layout.engine).inside("library/data.js")
    snapshot = admission.published(layout, limit=_PUBLICATION_BYTES)
    if snapshot is None:
        raise Refused("library publication is not a regular file")
    visible = admission.admitted(snapshot, layout)
    scoped = [run for run in visible["workspace"]["runs"].values() if run["folder"] == record.id]
    listed = [run for run in visible["catalogue"]["real"] if run["id"] == record.id]
    if len(scoped) > 1 or len(listed) > 1:
        return None
    if not scoped or not listed:
        return "not-listed"
    published = scoped[0].get("pathway"), listed[0].get("name"), listed[0].get("date")
    return "listed" if published == (record.pathway, record.issuer_name, record.as_of) else None


def library_admission(layout: Layout, record: runs.Record) -> str | None:
    """Current scoped publication membership; no claim about an admission timestamp."""
    if record.status in ("queued", "running"):
        return "not-listed"
    try:
        if admission.has_library_db(layout):
            return _sqlite_admission(layout, record)
        return _legacy_admission(layout, record)
    except (
        Refused,
        sqlite3.Error,
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        RecursionError,
    ) as error:
        _LOG.warning("run %s admission unknown: %s: %s", record.id, type(error).__name__, error)
        # A malformed optional publication is an explicit unknown, not a missing run record.
        return None
