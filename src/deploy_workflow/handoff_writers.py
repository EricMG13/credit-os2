"""Who wrote each delivered handoff, as the delivery scope names it (AK-38; D-A8 e, D-A14).

The writer is only ever what the run recorded: the run config's model and effort, the host
session's own declaration, or an origin's record. Nothing here guesses a model.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from deploy_workflow.model.configs import CONFIGS

HOST_CONFIG = "host"
NOT_RECORDED = "writer not recorded (replayed)"
_DECLARED = "declared by the host session"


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


def require_host_for_writer(host_writer: str | None) -> None:
    """Refuse `--host-writer` on a run that is not `--config host` (the caller is the non-host
    path); the refusal is the launcher's normal exit 2, before any run folder exists."""
    if host_writer is not None:
        raise ValueError("--host-writer requires --config host")


def module_writers(
    run_writer: str | None, delivered: Iterable[str], replayed: Iterable[str]
) -> dict[str, str]:
    """The `module_writer` map of a delivery: the run's recorded writer for each module it wrote,
    the not-recorded text for each replayed one. Empty when the run recorded no writer (a run
    prepared before this record existed), so its delivery re-derives as it was."""
    if run_writer is None:
        return {}
    retained = set(replayed)
    return {m: NOT_RECORDED if m in retained else run_writer for m in delivered}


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
