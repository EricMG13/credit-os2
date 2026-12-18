"""Sector and industry membership from the desk RV book, and the one issuer-list resolver."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from deploy_workflow import rv_matching as rvm
from deploy_workflow.iq import inputs, topic_keys
from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.rv_book import (
    TAB_KIND_LEGACY_ISSUER,
    TAB_KIND_LOANS,
    TAB_KIND_UNIVERSE,
    RvRow,
)
from deploy_workflow.sector_taxonomy import classify_row

from . import market

_LOG = logging.getLogger(__name__)
_ELIGIBLE = (TAB_KIND_LOANS, TAB_KIND_UNIVERSE, TAB_KIND_LEGACY_ISSUER)


@dataclass(frozen=True)
class Membership:
    by_topic: Mapping[str, tuple[str, ...]]
    unclassified: tuple[str, ...]
    catalogue: topic_keys.Catalogue
    status: Literal["ready", "unavailable"]
    stale: bool


@dataclass(frozen=True)
class Resolved:
    key: str
    name: str
    label: Literal["public", "private"]


class NamesRefused(Exception):
    """An issuer list holds a key that is not an admitted issuer; the keys ride on `.keys` only."""

    def __init__(self, keys: tuple[str, ...]) -> None:
        super().__init__("unknown_issuer")
        self.code = "unknown_issuer"
        self.keys = keys


_UNAVAILABLE = Membership({}, (), topic_keys.Catalogue((), ()), "unavailable", False)


def _snapshot(desk: market.Desk | None) -> market.Snapshot | None:
    if desk is None:
        return None
    try:
        return desk.snapshot()
    except (sqlite3.Error, OSError, market.MarketStoreCorrupt) as error:
        _LOG.warning("Market book unavailable for IQ membership: %s", type(error).__name__)
        return None


def _rv_issuers(issuers: Mapping[str, inputs.Issuer]) -> tuple[rvm.RvIssuer, ...]:
    """Names to match on: the runs' recorded names, plus the issuer's own only when a run
    records one. A folder name is never a matching name."""
    identities: list[MarketIssuer] = []
    for key, issuer in issuers.items():
        recorded = tuple(dict.fromkeys(run.name for run in issuer.runs if run.name))
        if recorded:
            identities.append(MarketIssuer(key, issuer.name, aliases=recorded))
        else:
            identities.append(MarketIssuer(key, ""))
    return market.rv_issuers(identities)


def _topics(rows: Sequence[RvRow]) -> tuple[str, ...] | None:
    """The topic keys of one issuer's matched rows, or None when it belongs to none."""
    seen = {
        (c.l1, c.l2) if c.taxonomy == "bloomberg_industry" else None
        for c in (classify_row(row) for row in rows)
    }
    if len(seen) != 1 or None in seen:
        return None
    only = next(iter(seen))
    if only is None:
        return None
    industry, sector = only
    try:
        keys = [topic_keys.key_for("industry", industry)]
        if sector is not None:
            keys.append(topic_keys.key_for("sector", sector))
    except ValueError:
        # S3C-3: topic_keys has no public validator; text it refuses (a control character) leaves
        # the issuer unclassified. Nothing is logged: the text is desk data.
        return None
    return tuple(keys)


def members(issuers: Mapping[str, inputs.Issuer], desk: market.Desk | None) -> Membership:
    """Read at request time, never stored: all admitted issuers go through one match call.

    `stale` is the snapshot's flag, or a kept (earlier-read) tab among the tabs that hold a
    matched row, the same rule `market_match` applies to a matched tab."""
    snap = _snapshot(desk)
    if snap is None or snap.book is None:
        return _UNAVAILABLE
    book = snap.book
    rows = tuple(r for tab in book.tabs if tab.tab_kind in _ELIGIBLE for r in tab.rows)
    found = rvm.match_issuers(rows, _rv_issuers(issuers), snap.aliases, snap.mapping).issuers
    by_topic: dict[str, list[str]] = {}
    unclassified: list[str] = []
    matched_tabs: set[str] = set()
    for key in issuers:
        match = found.get(key)
        if match is None or match.matched_by is None or not match.rows:
            continue
        matched_tabs.update(row.tab for row in match.rows)
        topics = _topics(match.rows)
        if topics is None:
            unclassified.append(key)
        for topic in topics or ():
            by_topic.setdefault(topic, []).append(key)
    stale = snap.stale or any(tab.kept and tab.tab in matched_tabs for tab in book.tabs)
    return Membership(
        {topic: tuple(keys) for topic, keys in by_topic.items()},
        tuple(unclassified),
        topic_keys.catalogue(rows),
        "ready",
        stale,
    )


def resolve_names(
    keys: Sequence[str], issuers: Mapping[str, inputs.Issuer]
) -> tuple[Resolved, ...]:
    """The one re-resolution of an issuer list (PD-12): exact keys only, a label that only rises."""
    unknown = tuple(key for key in keys if key not in issuers)
    if unknown:
        raise NamesRefused(unknown)
    if any(not issuers[key].runs for key in keys):
        raise ValueError("issuer_without_runs")
    return tuple(
        Resolved(
            key,
            issuers[key].name,
            "public" if all(run.label == "public" for run in issuers[key].runs) else "private",
        )
        for key in keys
    )
