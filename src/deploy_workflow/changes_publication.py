"""Check a /4 pack's projected observations against the evidence admitted with its delivery."""

from __future__ import annotations

import logging
from decimal import InvalidOperation
from pathlib import Path
from typing import Any

from deploy_workflow.changes import (
    COMPARED_AWAY,
    HISTORY_LABELS,
    decimal,
    history_observations,
    number,
)
from deploy_workflow.credit_os.source import describe as describe_error
from deploy_workflow.library_index import read_pinned

_LOG = logging.getLogger(__name__)
_IDENTITY = frozenset({"run", "as_of", "pathway"})
_OBSERVATION = (
    "label",
    "unit",
    "period",
    "definition",
    "definition_resolved",
    "definition_written",
)


def _same_custom_scope(history: list[dict[str, Any]], delivered: dict[str, Any]) -> bool:
    run = delivered["manifest"]["run"]
    if run["pathway"] != "custom":
        return True
    completed = set(delivered["handoffs"]) - COMPARED_AWAY
    phases = run.get("phase_selection", {})
    for row in history:
        modules = row.get("modules")
        if not isinstance(modules, list) or not all(isinstance(m, str) for m in modules):
            return False
        if len(set(modules)) != len(modules) or set(modules) - COMPARED_AWAY != completed:
            return False
        if row.get("phase_selection") != phases:
            return False
    return True


def _index(rows: list[Any]) -> dict[str, Any] | None:
    indexed: dict[str, Any] = {}
    for row in rows:
        key = row.get("key") if isinstance(row, dict) else None
        if not isinstance(key, str) or key not in HISTORY_LABELS or key in indexed:
            return None
        indexed[key] = row
    return indexed


def _consistent_gap(point: dict[str, Any]) -> bool:
    if "value" not in point or "reason" not in point:
        return False
    gap = point["reason"]
    if point["value"] is None:
        return isinstance(gap, str) and bool(gap.strip())
    return gap is None


def _same_observation(key: str, point: dict[str, Any], stated: object) -> bool:
    # The immediate register omits entirely absent/unusable observations. The trajectory records
    # their nullable shape. It retains source hash and written gap text separately.
    if not _consistent_gap(point):
        return False
    if stated is None:
        stated = dict.fromkeys((*_OBSERVATION, "value"))
        stated.update(label=HISTORY_LABELS[key], definition_resolved=False)
    if not isinstance(stated, dict):
        return False
    if not all(k in stated and k in point and point[k] == stated[k] for k in _OBSERVATION):
        return False
    if (
        type(point["definition_resolved"]) is not bool
        or type(stated["definition_resolved"]) is not bool
    ):
        return False
    raw = stated.get("value")
    if raw is None:
        return "value" in stated and point.get("value") is None
    return (
        isinstance(raw, str) and number(raw) == raw and point["value"] == format(decimal(raw), "f")
    )


def _immediate_measures_match(series: dict[str, Any], measures: list[Any]) -> bool:
    immediate = _index(measures)
    if immediate is None:
        return False
    for key, metric in series.items():
        observation = immediate.get(key, {})
        for side, point in zip(("prior", "current"), metric["points"][-2:], strict=True):
            if not _same_observation(key, point, observation.get(side)):
                return False
    return True


def _projected_observations(series: dict[str, Any], at: int) -> dict[str, Any]:
    return {
        key: {field: cell for field, cell in metric["points"][at].items() if field not in _IDENTITY}
        for key, metric in series.items()
    }


def _snapshot_matches(pack: dict[str, Any], series: dict[str, Any], pin: object, at: int) -> bool:
    snapshot = pin.get("snapshot") if isinstance(pin, dict) else None
    return isinstance(snapshot, dict) and (
        snapshot.get("summary") == pack["run_history"][at]
        and snapshot.get("observations") == _projected_observations(series, at)
        and snapshot.get("limitations") == pack["limitations_history"][at].get("items")
    )


def _frozen_problem(
    pack: dict[str, Any], series: dict[str, Any], delivered: dict[str, Any], folder: Path
) -> str | None:
    workflow_pin, pins = delivered["workflow_pin"], delivered["prior_runs"]
    if workflow_pin is not None and workflow_pin != delivered["workflow_sha256"]:
        return "the comparison workflow no longer matches its completion record"
    if pins is None:
        return None
    if (
        not workflow_pin
        or not isinstance(pins, list)
        or len(pins) != len(pack["run_history"]) - 1
        or delivered["overflow_count"] != pack["overflow_count"]
        or not all(_snapshot_matches(pack, series, pin, at) for at, pin in enumerate(pins))
    ):
        return "the comparison differs from the historical evidence frozen at launch"
    source = delivered["handoffs"].get("CP-1")
    texts = {}
    if source is not None:
        texts["CP-1"] = read_pinned(folder, source["path"], source["sha256"]).decode("utf-8")
    trace = {"module": "CP-1", "sha256": source["sha256"] if source else None}
    if history_observations(texts, trace) != _projected_observations(series, -1):
        return "the current figures differ from the retained financial handoff"
    return None


def evidence_problem(pack: dict[str, Any], delivered: dict[str, Any], folder: Path) -> str | None:
    """Use the verified current delivery and the frozen projections in its launcher workflow."""
    if not _same_custom_scope(pack["run_history"], delivered):
        return "contains a custom run with different completed modules or selected phases"
    series = _index(pack["measure_series"])
    if series is None or series.keys() != HISTORY_LABELS.keys():
        return "must contain each figure in the trajectory once"
    try:
        if not _immediate_measures_match(series, pack["measures"]):
            return "the trajectory figures differ from the immediate comparison"
        return _frozen_problem(pack, series, delivered, folder)
    except (ValueError, OSError, InvalidOperation) as error:
        _LOG.warning("comparison evidence of %s not verified: %s", folder, error)
        # The problem is published: an OSError's own text holds the server's path.
        why = describe_error(error) if isinstance(error, OSError) else error
        return f"the comparison evidence could not be verified ({why})"
