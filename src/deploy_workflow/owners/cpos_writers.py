"""Trace each delivered answer to its recorded writer."""

import logging
import os
from collections.abc import Callable, Mapping
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

from deploy_workflow.handoff_contract import SignalAuthorityRevoked
from deploy_workflow.handoff_delivery import HandoffInput
from deploy_workflow.handoff_writers import DECLARATION_SUFFIX, HOST_CONFIG, SYNTHETIC, writer_text
from deploy_workflow.library_index import (
    _RESPONSE,
    _parse,
    _resumed_from,
    _run_dir,
    read_inside,
    run_identity,
    same_identity,
    synthetic_run,
)
from deploy_workflow.owners.cpos_retained_origin import pin_location

if TYPE_CHECKING:
    from deploy_workflow.owners.cpos import HandoffPlan, RetainedHandoff

_LOG = logging.getLogger(__name__)
_READ_ERRORS = (SignalAuthorityRevoked, ValueError, OSError)
_ReadPin = Callable[[Path, HandoffInput, str], bytes]


def _live_writers(folder: Path, plan: "HandoffPlan") -> dict[str, str] | None:
    writers = {}
    try:
        if not os.path.lexists(folder / "live/calls.jsonl"):
            return {}
        raw = read_inside(folder, "live/calls.jsonl")
        if synthetic_run(raw, plan.run.model_dump(mode="json"), plan.instructions):
            return dict.fromkeys(plan.instructions, SYNTHETIC)
        for record in _parse(raw):
            if (
                record.run_id == plan.run.run_id
                and record.error is None
                and record.error_class is None
            ):
                writers[record.module_id] = f"{record.requested_model} · {record.requested_effort}"
    except _READ_ERRORS as error:
        _LOG.warning("Could not read writer call records (%s)", type(error).__name__)
        return None
    return writers


def _replay_origin(
    base: Path, folder: Path, module: str, pin: "RetainedHandoff", read_pin: _ReadPin
) -> tuple[Path, HandoffInput] | None:
    for location, suffix in ((pin, ".response.md"), (pin.origin_request, ".request.json")):
        if location is None or not location.path.endswith(suffix):
            continue
        path = pin_location(base, location.path)
        relative = Path(*path.parts[-4:]).as_posix().removesuffix(suffix) + ".response.md"
        match = _RESPONSE.fullmatch(relative)
        if match is None or match[1] != module or path.parents[3] == folder:
            continue
        read_pin(base, pin, module)
        if location is not pin:
            read_pin(base, location, module)
        return path.parents[3], HandoffInput(path=relative, sha256=pin.sha256)
    return None


def _resume_parent(folder: Path) -> Path | None:
    if not (parent := _resumed_from(folder)):
        return None
    directory = _run_dir(folder.parent.resolve(), parent)
    if directory is None:
        raise ValueError("writer resume parent is missing or linked")
    return directory


def _non_live_writer(mode: str, plan: "HandoffPlan", replayed: bool) -> str | None:
    if mode == "synthetic":
        return SYNTHETIC
    if mode == "host-session" and (plan.writer is not None or not replayed):
        return writer_text(
            HOST_CONFIG,
            replayed=False,
            host_writer=(plan.writer or "").removesuffix(DECLARATION_SUFFIX),
        )
    return None


def module_writers(
    initial: tuple[Path, "HandoffPlan"],
    directory: Path,
    delivered: Mapping[str, HandoffInput],
    execution: Mapping[str, str],
    read_pin: _ReadPin,
) -> dict[str, str]:
    from deploy_workflow.owners.cpos import HandoffPlan

    directory = pin_location(directory, ".")

    @cache
    def workflow(folder: Path) -> tuple[Path, HandoffPlan]:
        if folder == directory:
            return initial
        raw = read_inside(folder, "workflow.json")
        return folder, HandoffPlan.validate_historical_json(raw)

    @cache
    def live(folder: Path) -> dict[str, str] | None:
        return _live_writers(folder, workflow(folder)[1])

    def resolve(module: str, answer: HandoffInput) -> str:
        folder: Path | None = directory
        seen: set[Path] = set()
        identity: dict[str, str] | None = None
        replayed = execution[module] == "retained-response-replay"
        writer = None
        try:
            for _ in range(25):
                if folder is None or folder in seen:
                    break
                seen.add(folder)
                read_pin(folder, answer, module)
                base, plan = workflow(folder)
                if module not in plan.instructions:
                    raise ValueError("writer origin did not run the module")
                if identity is not None:
                    same_identity(plan.run.model_dump(mode="json"), identity, "resume parent")
                if (pin := plan.retained_handoffs.get(module)) is not None:
                    replayed = True
                    if pin.sha256 != answer.sha256:
                        raise ValueError("writer replay pin differs from the response")
                    origin = _replay_origin(base, folder, module, pin, read_pin)
                    if origin is None:
                        break
                    folder, answer = origin
                    identity = None
                    continue
                mode = execution[module] if folder == directory else plan.execution
                if mode != "live-provider":
                    writer = _non_live_writer(mode, plan, replayed)
                    break
                records = live(folder)
                if records is None or (writer := records.get(module)) is not None:
                    break
                folder = _resume_parent(folder)
                identity = run_identity(plan.run.model_dump(mode="json"))
        except _READ_ERRORS as error:
            _LOG.warning("Could not read %s writer origin (%s)", module, type(error).__name__)
        return (
            writer_text(HOST_CONFIG, replayed=True, origin=writer)
            if replayed
            else writer or "writer not recorded"
        )

    return {module: resolve(module, answer) for module, answer in delivered.items()}
