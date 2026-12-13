"""Check replay sources against the pinned request that produced the retained answer."""

import hashlib
import json
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import TypeAdapter

from deploy_vii.contracts import Hash
from deploy_workflow.changes import PACK_NAME, PRIOR_PREFIX
from deploy_workflow.handoff_contract import SignalAuthorityRevoked
from deploy_workflow.handoff_delivery import HandoffInput
from deploy_workflow.intel.news_pack import NEWS_PACK_VIEW_NAME, module_sources

if TYPE_CHECKING:
    from deploy_workflow.owners.cpos import RetainedHandoff


_SOURCE_HASHES = TypeAdapter(dict[str, Hash])


def pin_location(base: Path, rel: str) -> Path:
    """Return the absolute pin path with parent components collapsed lexically."""
    return Path(os.path.normpath(os.path.join(os.path.abspath(base), rel)))


def _origin_sources(
    base: Path,
    module_id: str,
    answer: "RetainedHandoff",
    read_pin: Callable[[Path, HandoffInput, str], bytes],
) -> dict[str, str]:
    error = f"cpos_retained_origin: {module_id}"
    pin = answer.origin_request
    if pin is None:
        raise ValueError(error)
    try:
        record = json.loads(read_pin(base, pin, module_id))
    except (OSError, ValueError, RecursionError, SignalAuthorityRevoked) as exc:
        raise ValueError(f"{error}: invalid request pin or JSON") from exc
    if not isinstance(record, dict) or record.get("module_id") != module_id:
        raise ValueError(f"{error}: request module does not match")
    if record.get("handoffs") != answer.upstream:
        raise ValueError(f"{error}: request handoffs differ")
    try:
        return _SOURCE_HASHES.validate_python(record.get("sources"), strict=True)
    except ValueError as exc:
        raise ValueError(f"{error}: sources must map names to SHA-256 hashes") from exc


def _compare_sources(module_id: str, origin: Mapping[str, str], current: Mapping[str, str]) -> None:
    if origin != current:
        names = sorted(
            name for name in origin.keys() | current.keys() if origin.get(name) != current.get(name)
        )
        raise ValueError(f"cpos_retained_sources: {module_id}: {', '.join(names)}")


def refuse_self_sources(
    source_pins: Mapping[str, HandoffInput], answers: Mapping[str, HandoffInput]
) -> None:
    source_hashes = {
        pin.sha256 for name, pin in source_pins.items() if not name.startswith(PRIOR_PREFIX)
    }
    for module_id, answer in answers.items():
        if answer.sha256 in source_hashes:
            raise ValueError(f"cpos_retained_self_source: {module_id}")


def _static_origin(module_id: str, origin: dict[str, str]) -> dict[str, str]:
    if module_id == "CP-8":
        return {
            name: digest
            for name, digest in origin.items()
            if not name.startswith(PRIOR_PREFIX) and name != PACK_NAME
        }
    if module_id == "CP-NEWS":
        return {name: digest for name, digest in origin.items() if name != NEWS_PACK_VIEW_NAME}
    return origin


def verify_origins(
    base: Path,
    source_pins: Mapping[str, HandoffInput],
    retained: Mapping[str, "RetainedHandoff"],
    read_pin: Callable[[Path, HandoffInput, str], bytes],
) -> dict[str, dict[str, str]]:
    """Check the pinned sources before dispatch and keep each complete origin for dispatch."""
    refuse_self_sources(source_pins, retained)
    non_prior = {
        name: pin.sha256 for name, pin in source_pins.items() if not name.startswith(PRIOR_PREFIX)
    }

    origins = {}
    for module_id, answer in retained.items():
        origin = _origin_sources(base, module_id, answer, read_pin)
        current = module_sources(non_prior, module_id)
        _compare_sources(
            module_id, _static_origin(module_id, origin), _static_origin(module_id, current)
        )
        origins[module_id] = origin
    return origins


def verify_dispatch_sources(
    module_id: str, origin: Mapping[str, str], sources: Mapping[str, bytes]
) -> None:
    """Compare replay sources, including any generated comparison pack or News Pack view."""
    current = {name: hashlib.sha256(raw).hexdigest() for name, raw in sources.items()}
    _compare_sources(module_id, origin, current)


def retained_compaction(
    base: Path,
    module_id: str,
    answer: "RetainedHandoff",
    read_pin: Callable[[Path, HandoffInput, str], bytes],
) -> bytes | None:
    """Read the pinned note before recording a replay attempt."""
    error = f"cpos_retained_compaction: {module_id}"
    pin = answer.compaction
    if pin is None:
        origin = answer.origin_request
        suffix = ".request.json"
        if origin is not None and (path := pin_location(base, origin.path)).name.lower().endswith(
            suffix
        ):
            sibling = path.with_name(path.name[: -len(suffix)] + ".compaction.json")
            if os.path.lexists(sibling):
                raise ValueError(f"{error}: origin note not pinned")
        return None
    try:
        raw = read_pin(base, pin, f"{module_id} compaction")
    except (OSError, SignalAuthorityRevoked) as exc:
        raise ValueError(f"{error}: unreadable") from exc
    if len(raw) > 4096:
        raise ValueError(f"{error}: note too large")
    try:
        note = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"{error}: invalid note") from exc
    if not isinstance(note, dict) or "tokens_before" not in note:
        raise ValueError(f"{error}: invalid note")
    tokens = note["tokens_before"]
    if tokens is not None and (type(tokens) is not int or tokens < 0):
        raise ValueError(f"{error}: invalid note")
    return raw
