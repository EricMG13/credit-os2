"""Who wrote each delivered handoff, as the delivery scope names it (AK-38; D-A8 e, D-A14).

The launcher resolves each writer from the run's records before delivery formats the scope.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from deploy_workflow.model.configs import CONFIGS

HOST_CONFIG = "host"
NOT_RECORDED = "writer not recorded (replayed)"
SYNTHETIC = "synthetic test content (no model call)"
_DECLARED = "declared by the host session"
DECLARATION_SUFFIX = f" ({_DECLARED})"


def writer_text(
    config_id: str, *, replayed: bool, origin: str | None = None, host_writer: str | None = None
) -> str:
    """The writer of one module: a replayed module reads its origin's record or says none exists;
    a live one its config's model and effort; a host one what the host session declared."""
    if config_id != HOST_CONFIG and config_id not in CONFIGS:
        raise ValueError(f"handoff_writers: no run config named {config_id!r}")
    if replayed:
        return NOT_RECORDED if origin is None else f"{origin} (replayed)"
    if config_id == HOST_CONFIG:
        return f"{host_writer} ({_DECLARED})" if host_writer else f"not {_DECLARED}"
    config = CONFIGS[config_id]
    return f"{config.model} · {config.effort}"


def validate_host_writer(host_writer: str | None, *, host: bool) -> None:
    if host_writer is None:
        return
    if not host:
        raise ValueError("--host-writer requires --config host")
    if (
        not host_writer.strip()
        or len(host_writer) > 120
        or not host_writer.isprintable()
        or any(char in host_writer for char in ";()")
    ):
        raise ValueError(
            "--host-writer requires 1 to 120 printable characters without ';' or parentheses"
        )


def held_writer(held: str | None, supplied: str | None) -> str | None:
    declared = None if held is None else held.removesuffix(DECLARATION_SUFFIX)
    if supplied is not None and supplied != declared:
        raise ValueError(
            "--host-writer differs from the run's recorded declaration; choose a new --out"
        )
    return held


def writers_sentence(module_writer: Mapping[str, str], order: Iterable[str]) -> str:
    """`Handoffs written by: <writer> (<modules>); ...` with modules in `order`, grouped by writer
    in first-appearance order; empty when no module has a recorded writer."""
    groups: dict[str, list[str]] = {}
    for module in order:
        if module in module_writer:
            groups.setdefault(module_writer[module], []).append(module)
    if not groups:
        return ""
    listed = "; ".join(f"{w} ({', '.join(ms)})" for w, ms in groups.items())
    return f"Handoffs written by: {listed}."
