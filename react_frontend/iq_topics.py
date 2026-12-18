"""Sector and industry membership from the desk RV book, and the one issuer-list resolver."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from deploy_workflow import rv_matching as rvm
from deploy_workflow.credit_os import store
from deploy_workflow.iq import inputs, topic_keys
from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.rv_book import (
    TAB_KIND_LEGACY_ISSUER,
    TAB_KIND_LOANS,
    TAB_KIND_UNIVERSE,
    RvRow,
)
from deploy_workflow.sector_taxonomy import classify_row
from deploy_workflow.signal.store import StoreError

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


def _admitted_publication(
    publication: Mapping[str, Any], issuers: Mapping[str, inputs.Issuer]
) -> dict[str, Any]:
    """PD-26 step 0: a new mapping holding only the admitted runs' records and entries, with the
    Library's key and terms built again over the admitted runs alone (S3C-10). Writes nothing."""
    recorded = {
        run.folder: (run.name, run.issuer_id) for one in issuers.values() for run in one.runs
    }
    groups, _ = store.issuer_groups(recorded)
    runs: dict[str, dict[str, Any]] = {}
    for run_key, record in publication["workspace"]["runs"].items():
        folder = record["folder"]
        if folder not in groups:
            continue
        kept: dict[str, Any] = {"folder": folder}
        if "issuer" in record:
            kept["issuer"] = record["issuer"]
        kept["issuerKey"] = groups[folder]["issuerKey"]
        kept["issuerTerms"] = groups[folder]["issuerTerms"]
        runs[run_key] = kept
    real = [entry for entry in publication["catalogue"]["real"] if entry["id"] in groups]
    return {"workspace": {"runs": runs}, "catalogue": {"real": real}}


def _folder_keys(admitted: Mapping[str, Any]) -> dict[str, str]:
    """The key `market.issuer_identities` gives each folder that holds an entry and a record."""
    by_folder = {record["folder"]: record for record in admitted["workspace"]["runs"].values()}
    keys: dict[str, str] = {}
    for entry in admitted["catalogue"]["real"]:
        record = by_folder.get(entry["id"])
        if record is not None:
            keys.setdefault(entry["id"], record.get("issuerKey") or record["folder"])
    return keys


def _place(
    issuers: Mapping[str, inputs.Issuer],
    admitted: Mapping[str, Any],
    snap: market.Snapshot,
    kept: Mapping[str, frozenset[str]],
) -> tuple[dict[str, frozenset[str]], frozenset[str]]:
    """PD-26 step 3: each issuer's kept FIGIs, and the issuers that cannot be placed. A key counts
    only where a stored inputs row exists (S3C-11); an unplaceable issuer gets no FIGI (M1)."""
    folder_keys = _folder_keys(admitted)
    stored: dict[str, frozenset[str]] = {}
    unplaceable: set[str] = set()
    for key, one in issuers.items():
        if any(run.folder not in folder_keys for run in one.runs):
            unplaceable.add(key)
            continue
        held: set[str] = set()
        for run in one.runs:
            bound = snap.bound.get(folder_keys[run.folder])
            if bound is not None and bound.inputs is not None:
                held |= kept.get(folder_keys[run.folder], frozenset())
        if held:
            stored[key] = frozenset(held)
    return stored, frozenset(unplaceable)


def members(
    issuers: Mapping[str, inputs.Issuer],
    desk: market.Desk | None,
    publication: Mapping[str, Any] | None,
    signal_root: Path | None,
) -> Membership:
    """Read at request time, never stored: all admitted issuers go through one match call.

    A stored FIGI binding comes first, read admitted-only (PD-26, D1504): the identities are
    built from a publication filtered to the admitted runs, and a binding counts only while they
    reproduce its stored name inputs. `stale` is the snapshot's flag, or a kept (earlier-read) tab
    among the tabs that hold a matched row, the rule `market_match` applies to a matched tab."""
    snap = _snapshot(desk)
    if snap is None or snap.book is None or publication is None:
        return _UNAVAILABLE
    book = snap.book
    admitted = _admitted_publication(publication, issuers)
    try:
        identities = market.issuer_identities(admitted, signal_root)
    except (sqlite3.Error, OSError, StoreError) as error:
        _LOG.warning("Market identities unavailable for IQ membership: %s", type(error).__name__)
        return _UNAVAILABLE
    stored, unplaceable = _place(issuers, admitted, snap, market.bound_figis(snap, identities))
    rows = tuple(r for tab in book.tabs if tab.tab_kind in _ELIGIBLE for r in tab.rows)
    found = rvm.match_issuers(
        rows, _rv_issuers(issuers), snap.aliases, snap.mapping, stored
    ).issuers
    by_topic: dict[str, list[str]] = {}
    unclassified: list[str] = []
    matched_tabs: set[str] = set()
    for key in issuers:
        match = found.get(key)
        if key in unplaceable or match is None or match.matched_by is None or not match.rows:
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
