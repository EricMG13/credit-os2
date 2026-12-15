"""Read-only RV Book issuer match and taxonomy suggestion for StartRun."""

import logging
import sqlite3
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, TypedDict, Unpack
from unicodedata import category
from urllib.parse import SplitResult, parse_qs

from deploy_workflow import http_base
from deploy_workflow import rv_matching as rvm
from deploy_workflow.accounts import store as account_store
from deploy_workflow.bics_sectors import UNCLASSIFIED, TabMapping
from deploy_workflow.run_start import service
from deploy_workflow.rv_book import (
    TAB_KIND_LEGACY_ISSUER,
    TAB_KIND_LOANS,
    TAB_KIND_UNIVERSE,
    RvBookRead,
    RvRow,
    RvValue,
)
from deploy_workflow.sector_taxonomy import classify_row
from react_frontend import market
from react_frontend.coverage_market import value_token

MATCH_PATH = "/connected/market/match"


def _reply(
    state: str,
    catalog: dict[str, Any] | None = None,
    found: rvm.IssuerMatch | None = None,
    classification: dict[str, Any] | None = None,
    loans: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "matchState": state,
        "matchedBy": found.matched_by if found else None,
        "borrowerName": _borrower(found.rows) if found else None,
        "reason": found.reason if found else None,
        "classification": classification,
        "catalog": catalog or {"l1": [], "l2ByL1": {}},
        "loans": loans or [],
    }


_ABSENT = RvValue(None)


def _cell_text(row: RvRow, header: str) -> str:
    found = row.values.get(header, _ABSENT).value
    return "" if found is None else str(found).strip()


def _loans(rows: Sequence[RvRow]) -> list[dict[str, Any]]:
    """One entry per matched RV Book row, each cell as written; the parser stores the
    "Bloomberg ID" header under the `Bloomberg` key (D352). A row with neither a loan id nor a
    FIGI is not a loan, and a row repeating an earlier (id, FIGI) pair is listed once."""
    loans: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        key = (_cell_text(row, "Bloomberg"), _cell_text(row, "FIGI"))
        if key == ("", "") or key in seen:
            continue
        seen.add(key)
        loans.append(
            {
                "bloombergId": value_token(row.values.get("Bloomberg", _ABSENT)),
                "figi": value_token(row.values.get("FIGI", _ABSENT)),
                "loanType": value_token(
                    row.values.get(
                        "Loan Name" if _cell_text(row, "Loan Name") else "Loan Type", _ABSENT
                    )
                ),
                "ranking": value_token(row.values.get("Ranking", _ABSENT)),
                "maturity": value_token(row.values.get("Maturity", _ABSENT)),
                "size": value_token(row.values.get("Size", _ABSENT)),
            }
        )
    return loans


def _catalog(rows: Sequence[RvRow], mapping: TabMapping) -> dict[str, Any]:
    l2_map: dict[str, set[str]] = {}
    for row in rows:
        c = classify_row(row, mapping)
        if c.l1 != UNCLASSIFIED:
            bucket = l2_map.setdefault(c.l1, set())
            if c.l2:
                bucket.add(c.l2)
    return {"l1": sorted(l2_map), "l2ByL1": {k: sorted(l2_map[k]) for k in sorted(l2_map)}}


def _borrower(rows: Sequence[RvRow]) -> str | None:
    return next((name.strip() for row in rows if (name := rvm._text(row, "Borrower Name"))), None)


def _uniform(items: Sequence[Any], attr: str) -> Any:
    first = getattr(items[0], attr)
    return first if all(getattr(c, attr) == first for c in items[1:]) else None


def _unique(
    found: rvm.IssuerMatch,
    book: RvBookRead,
    mapping: TabMapping,
    catalog: dict[str, Any],
    stale: bool,
) -> dict[str, Any]:
    items = [classify_row(row, mapping) for row in found.rows]
    first = items[0]
    if any((c.taxonomy, c.l1, c.l2) != (first.taxonomy, first.l1, first.l2) for c in items[1:]):
        return _reply("ambiguous", catalog, replace(found, reason=rvm.SECTORS_DIFFER))
    base = "" if first.l1 == UNCLASSIFIED else first.l1
    bics = (_uniform(items, "bics_l1"), _uniform(items, "bics_l2"))
    bics_l1, bics_l2 = (None, None) if None in bics else bics
    cls = {
        "taxonomy": first.taxonomy,
        "l1": first.l1,
        "l2": first.l2,
        "l3": _uniform(items, "l3"),
        "subGroup": _uniform(items, "sub_group"),
        "deskGroup": _uniform(items, "desk_group"),
        "bicsL1": bics_l1,
        "bicsL2": bics_l2,
        "sourceField": first.source_field,
        "rvSnapshotAt": book.read_at.isoformat(),
        "suggestedSector": first.l2 if base and first.l2 else base,
    }
    return _reply(
        "stale" if stale else "unique",
        catalog,
        replace(found, reason=None),
        cls,
        _loans(found.rows),
    )


class _MatchInputs(TypedDict, total=False):
    aliases: Sequence[rvm.Alias]
    mapping: TabMapping


def match_issuer_suggestion(
    book: RvBookRead | None,
    *,
    name: str = "",
    figi: str = "",
    stale: bool = False,
    **inputs: Unpack[_MatchInputs],
) -> dict[str, Any]:
    """Match an issuer name/FIGI against coverage-eligible RV Book rows without fuzzy matching."""
    if book is None:
        return _reply("unavailable")
    mapping = inputs.get("mapping", {})
    eligible = (TAB_KIND_LOANS, TAB_KIND_UNIVERSE, TAB_KIND_LEGACY_ISSUER)
    rows = tuple(r for tab in book.tabs if tab.tab_kind in eligible for r in tab.rows)
    catalog = _catalog(rows, mapping)
    name, figi = name.strip(), figi.strip()
    if not name and not figi:
        return _reply("unmatched", catalog)
    found = rvm.match_issuers(
        rows,
        (rvm.RvIssuer("query", (name,) if name else ()),),
        inputs.get("aliases", ()),
        mapping,
        stored={"query": frozenset({figi})} if figi else {},
    ).issuers["query"]
    if found.matched_by is not None and found.reason in (None, rvm.SECTORS_DIFFER) and found.rows:
        matched_tabs = {row.tab for row in found.rows}
        stale = stale or any(tab.kept and tab.tab in matched_tabs for tab in book.tabs)
        return _unique(found, book, mapping, catalog, stale=stale)
    ambig = found.matched_by is not None or found.reason in (rvm.TWO_RV_ISSUERS, rvm.SECTORS_DIFFER)
    return _reply("ambiguous" if ambig else "unmatched", catalog, found)


def _query(raw: str) -> tuple[str, str]:
    if len(raw) > 2048:
        raise http_base.refuse(400, "Query exceeds maximum length.")
    try:
        params = parse_qs(raw, keep_blank_values=True, strict_parsing=True, errors="strict")
    except (UnicodeDecodeError, ValueError) as error:
        raise http_base.refuse(400, "Invalid query parameter.") from error
    for key, (value, *repeated) in params.items():
        if key not in {"name", "figi"} or repeated:
            raise http_base.refuse(400, "Invalid query parameter.")
        if len(value) > 200 or any(category(ch).startswith(("C", "Zl", "Zp")) for ch in value):
            raise http_base.refuse(400, "Invalid query value.")
    return params.get("name", [""])[0], params.get("figi", [""])[0]


def match_reply(
    handler: http_base.Handler,
    url: SplitResult,
    desk: market.Desk | None,
    accounts: Path | None,
    account: account_store.Account | None,
) -> http_base.Reply | None:
    """Serve the match offline, leaving StartRun usable when the optional book is unreadable."""
    if url.path != MATCH_PATH:
        return None
    if accounts is not None:
        if account is None or account.disabled:
            raise http_base.refuse(401, "Sign in first.")
        if account.profile_type not in service.PREPARERS:
            raise http_base.refuse(403, service.PREPARATION_DENIAL)
    if handler.command != "GET":
        return http_base.Reply(405, {"error": "Method not allowed."}, {"Allow": "GET"})
    if url.fragment:
        raise http_base.refuse(400, "Invalid query parameter.")
    name, figi = _query(url.query)
    try:
        snap = desk.snapshot() if desk is not None else market.Snapshot(None, False)
    except (sqlite3.Error, OSError, market.MarketStoreCorrupt):
        logging.getLogger(__name__).warning(
            "Market book unavailable for StartRun match", exc_info=True
        )
        return http_base.Reply(200, _reply("unavailable"), {"Cache-Control": "no-store"})
    inputs: _MatchInputs = {"aliases": snap.aliases, "mapping": snap.mapping}
    body = match_issuer_suggestion(snap.book, name=name, figi=figi, stale=snap.stale, **inputs)
    return http_base.Reply(200, body, {"Cache-Control": "no-store"})
