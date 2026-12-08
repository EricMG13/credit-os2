"""How long each pathway usually takes and how deep it is (spec 6.1A, D424, D425).

Neither carries a cost, so every role reads them in the context reply. Duration comes from the
run records already kept: a ``finished`` run's ``ended_at`` minus ``started_at``."""

from __future__ import annotations

import logging
import statistics
from collections.abc import Iterable
from datetime import UTC, datetime

from deploy_vii.contracts import DEACTIVATED_PATHWAYS, PATHWAY_CAP_USD, PATHWAY_MODULES
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout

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


def profiles(layout: Layout) -> dict[str, dict[str, int | None]]:
    """``{pathway: {"typical_minutes": int | None, "depth": 1-5}}`` for the offered pathways."""
    offered = {
        pathway: len(modules)
        for pathway, modules in PATHWAY_MODULES.items()
        if pathway in PATHWAY_CAP_USD and pathway != CUSTOM and pathway not in DEACTIVATED_PATHWAYS
    }
    found: dict[str, list[float]] = {pathway: [] for pathway in offered}
    records, _unreadable = runs.load_readable(layout)
    for record in records:
        # D443: a resumed run times only the tail it re-ran, so it is not a whole run.
        if record.status == "finished" and record.pathway in offered and not record.resumed_from:
            minutes = _minutes(record)
            if minutes is not None and minutes >= 0:
                found[record.pathway].append(minutes)
    return {
        pathway: {
            "typical_minutes": typical_minutes(found[pathway]),
            "depth": depth(count, offered.values()),
        }
        for pathway, count in offered.items()
    }
