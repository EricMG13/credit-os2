"""Read handoff writers from the completed calls and retained origins."""

import logging
import os
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from deploy_workflow.handoff_writers import (
    DECLARATION_SUFFIX,
    HOST_CONFIG,
    NOT_RECORDED,
    SYNTHETIC,
    writer_text,
)
from deploy_workflow.library_index import displayed_execution, read_inside
from deploy_workflow.model.record import CallRecord
from deploy_workflow.owners.cpos_retained_origin import pin_location

if TYPE_CHECKING:
    from deploy_workflow.owners.cpos import HandoffPlan, RetainedHandoff

_LOG = logging.getLogger(__name__)
_UNKNOWN = "writer not recorded"


def _live_writers(folder: Path, run_id: str) -> dict[str, str]:
    if not os.path.lexists(folder / "live/calls.jsonl"):
        return {}
    writers = {}
    try:
        for line in read_inside(folder, "live/calls.jsonl").splitlines():
            record = CallRecord.model_validate_json(line)
            if record.run_id == run_id and record.error is None and record.error_class is None:
                writers[record.module_id] = f"{record.requested_model} · {record.requested_effort}"
    except (OSError, ValueError) as error:
        _LOG.warning("Could not read writer call records (%s)", type(error).__name__)
        return {}
    return writers


def _origin_folder(base: Path, pin: "RetainedHandoff") -> Path | None:
    for location in (pin, pin.origin_request):
        if location is not None:
            for parent in pin_location(base, location.path).parents:
                if os.path.lexists(parent / "workflow.json"):
                    return parent
    return None


def _origin_writer(base: Path, pin: "RetainedHandoff", module: str) -> str | None:
    from deploy_workflow.owners.cpos import HandoffPlan

    seen: set[Path] = set()
    for _ in range(25):
        folder = _origin_folder(base, pin)
        if folder is None or folder in seen:
            break
        seen.add(folder)
        try:
            origin = HandoffPlan.model_validate_json(read_inside(folder, "workflow.json"))
            if module not in origin.instructions:
                break
            mode = displayed_execution(
                folder,
                origin.model_dump(mode="json"),
                {module: origin.execution},
                unproven_on_refusal=True,
            )[module]
        except (OSError, ValueError, RecursionError) as error:
            _LOG.warning("Could not read %s writer origin (%s)", module, type(error).__name__)
            break
        if mode == "synthetic":
            return SYNTHETIC
        retained = origin.retained_handoffs.get(module)
        if retained is None:
            if mode == "host-session" and origin.writer is not None:
                return origin.writer.removesuffix(DECLARATION_SUFFIX) + DECLARATION_SUFFIX
            if mode == "live-provider":
                return _live_writers(folder, origin.run.run_id).get(module)
            break
        if pin.sha256 != retained.sha256:
            break
        base, pin = folder, retained
    return None


def module_writers(
    base: Path,
    folder: Path,
    request: "HandoffPlan",
    execution: Mapping[str, str],
) -> dict[str, str]:
    if request.execution == "synthetic" or "synthetic" in execution.values():
        return dict.fromkeys(execution, SYNTHETIC)
    live = (
        _live_writers(folder, request.run.run_id) if "live-provider" in execution.values() else {}
    )
    writers = {}
    for module, mode in execution.items():
        if (pin := request.retained_handoffs.get(module)) is not None:
            origin = _origin_writer(base, pin, module)
            writers[module] = f"{origin} (replayed)" if origin is not None else NOT_RECORDED
        elif mode == "host-session":
            writers[module] = writer_text(
                HOST_CONFIG,
                replayed=False,
                host_writer=None
                if request.writer is None
                else request.writer.removesuffix(DECLARATION_SUFFIX),
            )
        else:
            writers[module] = live.get(module, _UNKNOWN)
    return writers
