"""Sector and industry membership from the desk RV book, and the one issuer-list resolver."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal, NotRequired, ReadOnly, TypedDict

from deploy_workflow import rv_matching as rvm
from deploy_workflow.accounts.store import Account
from deploy_workflow.accounts.watchlists import WatchlistStore, origin_cause
from deploy_workflow.accounts.watchlists import _public as watchlist_payload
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
from deploy_workflow.signal import issuers as signal_issuers
from deploy_workflow.signal import store as signal_store
from deploy_workflow.signal.store import StoreError
from deploy_workflow.storage_core.external_authority import Authority, issuer_grant_key

from . import market

_LOG = logging.getLogger(__name__)
_ELIGIBLE = (TAB_KIND_LOANS, TAB_KIND_UNIVERSE, TAB_KIND_LEGACY_ISSUER)
_ISSUERS_SCHEMA_VERSION = 7  # _MIGRATION_7 adds the `issuers` table.


class _CatalogueEntry(TypedDict):
    id: ReadOnly[str]
    name: ReadOnly[NotRequired[str | None]]
    cik: ReadOnly[NotRequired[str | None]]
    ticker: ReadOnly[NotRequired[str | None]]


class _InputRunRecord(TypedDict):
    folder: ReadOnly[str]
    issuer: ReadOnly[NotRequired[object]]
    issuerKey: ReadOnly[NotRequired[str | None]]
    issuerTerms: ReadOnly[NotRequired[Sequence[str]]]


class _InputWorkspace(TypedDict):
    runs: ReadOnly[Mapping[str, _InputRunRecord]]


class _InputCatalogue(TypedDict):
    real: ReadOnly[Sequence[_CatalogueEntry]]


class Publication(TypedDict):
    """Library publication projection consumed by IQ membership."""

    workspace: ReadOnly[_InputWorkspace]
    catalogue: ReadOnly[_InputCatalogue]


class _AdmittedRunRecord(TypedDict):
    folder: str
    issuer: NotRequired[object]
    issuerKey: str | None
    issuerTerms: list[str]


class _AdmittedWorkspace(TypedDict):
    runs: dict[str, _AdmittedRunRecord]


class _AdmittedCatalogue(TypedDict):
    real: list[_CatalogueEntry]


class AdmittedPublication(TypedDict):
    """Admitted-only projection of a Library publication passed to identity resolution."""

    workspace: _AdmittedWorkspace
    catalogue: _AdmittedCatalogue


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


def entitled_issuers(
    runs: Sequence[inputs.RunRef], actor: int, auth: Authority
) -> dict[str, inputs.Issuer]:
    revoked = auth.revoked_issuers(actor)
    return {
        key: issuer
        for key, issuer in inputs.issuers(runs).items()
        if issuer_grant_key(key) not in revoked
    }


def neutral_watchlists(
    watches: WatchlistStore, account: Account, runs: Sequence[inputs.RunRef], auth: Authority
) -> list[dict[str, Any]]:
    """Resolve whole neutral lists on a single snapshot of the owning store."""
    index: dict[str, set[str]] = {}
    allowed = entitled_issuers(runs, account.id, auth)
    for key, issuer in inputs.issuers(runs).items():
        for token in {key, key.removeprefix("id:"), issuer.name}:
            index.setdefault(token, set()).add(key)
    result = []
    with watches._db() as db:
        for row in db.execute(
            "SELECT * FROM watchlists WHERE owner = ? OR shared = 1 ORDER BY id", (account.id,)
        ):
            if origin_cause(row, desk=False) != "independent" or not row["revision_id"]:
                continue
            value = watchlist_payload(row, auth.generation)
            hits = [index.get(item, set()) for item in value["items"]]
            if all(len(hit) == 1 and hit <= allowed.keys() for hit in hits):
                value["issuerKeys"] = tuple(next(iter(hit)) for hit in hits)
                result.append(value)
    return result


_UNAVAILABLE = Membership(
    MappingProxyType({}), (), topic_keys.Catalogue((), ()), "unavailable", False
)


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


def _valid_topic_texts(kind: str, texts: tuple[str, ...]) -> tuple[str, ...]:
    kept: list[str] = []
    for text in texts:
        try:
            topic_keys.key_for(kind, text)
        except ValueError:
            # S3C-3: drop desk-book text with control characters or empty text; never log it.
            continue
        kept.append(text)
    return tuple(kept)


def _safe_catalogue(rows: Sequence[RvRow]) -> topic_keys.Catalogue:
    raw = topic_keys.catalogue(rows)
    return topic_keys.Catalogue(
        _valid_topic_texts("industry", raw.industries),
        _valid_topic_texts("sector", raw.sectors),
    )


def _admitted_publication(
    publication: Publication, issuers: Mapping[str, inputs.Issuer]
) -> AdmittedPublication:
    """PD-26 step 0: a new mapping holding only the admitted runs' records and entries, with the
    Library's key and terms built again over the admitted runs alone (S3C-10). Writes nothing."""
    recorded = {
        run.folder: (run.name, run.issuer_id) for one in issuers.values() for run in one.runs
    }
    groups, _ = store.issuer_groups(recorded)
    runs: dict[str, _AdmittedRunRecord] = {}
    for run_key, record in publication["workspace"]["runs"].items():
        folder = record["folder"]
        if folder not in groups:
            continue
        group = groups[folder]
        kept: _AdmittedRunRecord = {
            "folder": folder,
            "issuerKey": group["issuerKey"],
            "issuerTerms": group["issuerTerms"],
        }
        if "issuer" in record:
            kept["issuer"] = record["issuer"]
        runs[run_key] = kept
    # Shallow aliasing of catalogue['real'] entries is intentional per PD-26/R-72.
    real: list[_CatalogueEntry] = [
        entry for entry in publication["catalogue"]["real"] if entry["id"] in groups
    ]
    return {"workspace": {"runs": runs}, "catalogue": {"real": real}}


def _folder_keys(admitted: AdmittedPublication) -> dict[str, str]:
    """The key `market.issuer_identities` gives each folder that holds an entry and a record.

    Assumes each run folder appears at most once in `admitted["workspace"]["runs"]`.
    """
    by_folder = {record["folder"]: record for record in admitted["workspace"]["runs"].values()}
    keys: dict[str, str] = {}
    for entry in admitted["catalogue"]["real"]:
        entry_id = entry["id"]
        record = by_folder.get(entry_id)
        if record is not None:
            keys.setdefault(entry_id, record.get("issuerKey") or record["folder"])
    return keys


def _place(
    issuers: Mapping[str, inputs.Issuer],
    admitted: AdmittedPublication,
    snap: market.Snapshot,
    kept: Mapping[str, frozenset[str]],
) -> tuple[dict[str, frozenset[str]], frozenset[str]]:
    """PD-26 step 3: each issuer's kept FIGIs, and the issuers that cannot be placed. A key counts
    only where a stored inputs row exists (S3C-11); an unplaceable issuer gets no FIGI (M1)."""
    folder_keys = _folder_keys(admitted)
    stored: dict[str, frozenset[str]] = {}
    unplaceable: set[str] = set()
    for key, one in issuers.items():
        if not one.runs or any(run.folder not in folder_keys for run in one.runs):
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


def _pinned_signal_identities(signal_root: Path) -> tuple[MarketIssuer, ...]:
    """Read explicit Signal links strictly read-only without mkdir, WAL switch, or migrations.

    Pre-v7 stores predate the ``issuers`` table (added in ``_MIGRATION_7``) and hold zero links.
    """
    with closing(signal_store.open_db(signal_root, read_only=True)) as db:
        row = db.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        if row is not None and int(row[0]) < _ISSUERS_SCHEMA_VERSION:
            return ()
        return tuple(
            MarketIssuer(
                linked.library_key,
                linked.name,
                linked.cik or "",
                aliases=linked.aliases,
            )
            for linked in signal_issuers.every(db)
            if linked.library_key is not None and linked.library_key != signal_issuers.UNLINKED
        )


def read_signal_issuers(
    signal_root: Path | None, groups: Mapping[str, inputs.Issuer]
) -> tuple[dict[str, tuple[str | None, tuple[str, ...]]], list[signal_issuers.Issuer]]:
    """Read pinned Signal metadata and unlinked Signal issuers strictly read-only."""
    if signal_root is None or not (signal_root / "signal" / "signal.db").is_file():
        return {}, []
    try:
        pins = _pinned_signal_identities(signal_root)
        pmap = {p.key: (p.ticker or None, p.aliases) for p in pins}
        with closing(signal_store.open_db(signal_root, read_only=True)) as sdb:
            r = sdb.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
            old = r is not None and int(r[0]) < _ISSUERS_SCHEMA_VERSION
            s_all = [] if old else list(signal_issuers.every(sdb))
        seen = {x.name.casefold() for x in groups.values()}
        unlinked: list[signal_issuers.Issuer] = []
        for iss in sorted(s_all, key=lambda x: x.name.casefold()):
            linked = bool(iss.library_key and iss.library_key in groups)
            if not linked and iss.name.casefold() not in seen:
                seen.add(iss.name.casefold())
                unlinked.append(iss)
        return pmap, unlinked
    except (sqlite3.Error, OSError, StoreError) as err:
        _LOG.warning("Signal identities unavailable (%s).", type(err).__name__)
        return {}, []


def _read_identities(
    admitted: AdmittedPublication, signal_root: Path | None
) -> tuple[MarketIssuer, ...] | None:
    """Resolve admitted identities; read Signal links strictly read-only when present."""
    try:
        pinned = (
            _pinned_signal_identities(signal_root)
            if signal_root is not None and (signal_root / "signal" / "signal.db").is_file()
            else ()
        )
        return market.issuer_identities(admitted, None, pinned=pinned)
    except (sqlite3.Error, OSError, StoreError) as error:
        _LOG.warning("Market identities unavailable for IQ membership: %s", type(error).__name__)
        return None


def _collect_membership(
    issuers: Mapping[str, inputs.Issuer],
    found: Mapping[str, rvm.IssuerMatch],
    unplaceable: frozenset[str],
) -> tuple[MappingProxyType[str, tuple[str, ...]], tuple[str, ...], set[str]]:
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
            continue
        for topic in topics:
            by_topic.setdefault(topic, []).append(key)
    frozen = MappingProxyType({topic: tuple(keys) for topic, keys in by_topic.items()})
    return frozen, tuple(unclassified), matched_tabs


def members(
    issuers: Mapping[str, inputs.Issuer],
    desk: market.Desk | None,
    publication: Publication | None,
    signal_root: Path | None,
) -> Membership:
    """Read at request time, never stored: all admitted issuers go through one match call.

    A stored FIGI binding comes first, read admitted-only (PD-26, D1504): the identities are
    built from a publication filtered to the admitted runs, and a binding counts only while they
    reproduce its stored name inputs. When `signal_root` holds `signal/signal.db`, links are read
    strictly read-only (no mkdir, WAL switch, or migrations). `stale` is the snapshot's flag, or a
    kept (earlier-read) tab among the tabs that hold a matched row, the rule `market_match`
    applies to a matched tab."""
    snap = _snapshot(desk)
    if snap is None or snap.book is None or publication is None:
        return _UNAVAILABLE
    book = snap.book
    admitted = _admitted_publication(publication, issuers)
    identities = _read_identities(admitted, signal_root)
    if identities is None:
        return _UNAVAILABLE
    stored, unplaceable = _place(issuers, admitted, snap, market.bound_figis(snap, identities))
    rows = tuple(r for tab in book.tabs if tab.tab_kind in _ELIGIBLE for r in tab.rows)
    found = rvm.match_issuers(
        rows, _rv_issuers(issuers), snap.aliases, snap.mapping, stored
    ).issuers
    by_topic, unclassified, matched_tabs = _collect_membership(issuers, found, unplaceable)
    stale = snap.stale or any(tab.kept and tab.tab in matched_tabs for tab in book.tabs)
    return Membership(by_topic, unclassified, _safe_catalogue(rows), "ready", stale)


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
