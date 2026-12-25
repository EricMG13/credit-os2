"""How long each pathway usually takes and how deep it is (spec 6.1A, D424, D425).

Neither carries a cost, so every role reads them in the context reply. Duration comes from the
run records already kept: a ``finished`` run's ``ended_at`` minus ``started_at``."""

from __future__ import annotations

import logging
import statistics
from collections.abc import Iterable
from datetime import UTC, datetime

from deploy_vii.contracts import DEACTIVATED_PATHWAYS, PATHWAY_MODULES
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.inbox.runs import FORECAST_CODE
from deploy_workflow.storage_core.caps import new_run_caps_map

log = logging.getLogger(__name__)

MIN_RUNS = 5  # fewer finished runs than this show the module count instead of a time
LEVELS = 5
CUSTOM = "custom"


def depth(count: int, counts: Iterable[int]) -> int:
    """1-5: ``1 + floor(5 * fewer / N)``, ``fewer`` the pathways with strictly fewer modules."""
    sizes = list(counts)
    return 1 + LEVELS * sum(1 for size in sizes if size < count) // len(sizes)


def _minutes(record: runs.Record) -> float | None:
    try:
        began = datetime.fromisoformat(record.started_at)
        ended = datetime.fromisoformat(record.ended_at)
    except ValueError:
        log.warning("run %s: start or end time cannot be read; not timed", record.id)
        return None
    began, ended = (t if t.tzinfo else t.replace(tzinfo=UTC) for t in (began, ended))
    return (ended - began).total_seconds() / 60


def typical_minutes(durations: list[float]) -> int | None:
    """The median in whole minutes (halves round up); None below ``MIN_RUNS`` runs or when it
    rounds to 0 (a zero would read as no time at all)."""
    if len(durations) < MIN_RUNS:
        return None
    return int(statistics.median(durations) + 0.5) or None


def _whole(record: runs.Record, pathway_modules: tuple[str, ...]) -> bool:
    """D443: a start-page run may narrow its modules; only one that ran the whole pathway is timed.

    ``modules`` empty is the pathway's modules. Otherwise the set must equal the approved preset
    (``preset_modules``) or, on a record without one, the pathway's list. CP-MODEL publishes the
    forecast with no model call, so it is left out of both sides of the comparison."""
    if not record.modules:
        return True
    whole = record.preset_modules
    if whole is None:
        whole = pathway_modules
    return {m for m in record.modules if m != FORECAST_CODE} == {
        m for m in whole if m != FORECAST_CODE
    }


def profiles(layout: Layout) -> dict[str, dict[str, int | None]]:
    """``{pathway: {"typical_minutes": int | None, "depth": 1-5}}`` for the offered pathways."""
    caps = new_run_caps_map()
    offered = {
        pathway: modules
        for pathway, modules in PATHWAY_MODULES.items()
        if pathway in caps and pathway != CUSTOM and pathway not in DEACTIVATED_PATHWAYS
    }
    found: dict[str, list[float]] = {pathway: [] for pathway in offered}
    records, _unreadable = runs.load_readable(layout)
    for record in records:
        # D443: a resumed run times only the tail it re-ran, so it is not a whole run.
        if (
            record.status == "finished"
            and record.pathway in offered
            and not record.resumed_from
            and _whole(record, offered[record.pathway])
        ):
            minutes = _minutes(record)
            if minutes is not None and minutes >= 0:
                found[record.pathway].append(minutes)
    return {
        pathway: {
            "typical_minutes": typical_minutes(found[pathway]),
            "depth": depth(len(modules), [len(m) for m in offered.values()]),
        }
        for pathway, modules in offered.items()
    }
