"""Coverage's three nearest peers per issuer and period group, computed (D-14, R15-7).

Named peers first: the entities CP-1C's peer table names that are Coverage issuers, matched
exactly (casefold name or alias, no fuzzy). The rest are filled from Coverage issuers in the same
period group with a stated net leverage, ordered by same sector, then same rating bucket, then
smallest absolute difference of net leverage, then name. Fewer than three says so."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from typing import Any

from react_frontend import coverage_typed

COUNT = 3
NET_LEVERAGE = coverage_typed.field_id("CP-1", "net leverage")
_OWN_ROWS = frozenset({"borrower", "issuer"})
_OUT = frozenset({"excluded", "not comparable"})
_OUT_MARKS = ("excluded", "not comparable")
_PLACEHOLDER_SECTOR = "unclassified"  # the store's stand-in for a run with no sector (R15-24)


def sector_stated(text: object) -> bool:
    """Whether a sector was stated: empty and the store's `Unclassified` stand-in are not."""
    return bool(text) and str(text).strip().casefold() not in ("", _PLACEHOLDER_SECTOR)


def _register_names(block: Mapping[str, Any]) -> list[str]:
    """The older CP-1C `T4.1 Peer universe register` (R15-21): names in `Entity Name`, kept as
    written; a row whose `Peer Category Label` is Borrower/Issuer, Excluded or Not Comparable is
    left out (the free-text exclusion column is not read: it qualifies peers too)."""
    heads = [str(h).strip().casefold() for h in block["headers"]]
    at = heads.index("peer category label")
    names = []
    for row in block["rows"]:
        cells = [str(c).strip() for c in row["cells"]]
        label = cells[at].casefold() if at < len(cells) else ""
        if not cells[0] or label.startswith(("borrower", "issuer")):
            continue
        if any(mark in label for mark in _OUT_MARKS):
            continue
        names.append(cells[0])
    return names


def named_peers(sections: Sequence[Mapping[str, Any]]) -> list[str]:
    """The names a CP-1C handoff's peer table writes, in row order: the first table headed
    `Peer`; the Borrower/Issuer row and any row marked Excluded or Not comparable are left out."""
    for section in sections:
        for block in section["blocks"]:
            if block["type"] != "table" or not block["headers"]:
                continue
            first = block["headers"][0].strip().casefold()
            heads = {str(h).strip().casefold() for h in block["headers"]}
            if first == "entity name" and "peer category label" in heads:
                return _register_names(block)
            if first != "peer":
                continue
            names = []
            for row in block["rows"]:
                cells = [str(c).strip() for c in row["cells"]]
                if not cells or not cells[0] or cells[0].casefold() in _OWN_ROWS:
                    continue
                if any(c.casefold() in _OUT for c in cells[1:]):
                    continue
                names.append(cells[0])
            return names
    return []


def _leverage(text: str) -> Decimal | None:
    try:
        value = Decimal(text.replace(",", ""))
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def _stated(facts: Sequence[Mapping[str, Any]]) -> dict[tuple[str, str], tuple[Decimal, str]]:
    """(group, issuer) -> the one stated net leverage as a number and as written; two different
    figures, or none, is no figure (the rule of `react_frontend.screens`)."""
    written: dict[tuple[str, str], set[str]] = {}
    for fact in facts:
        if fact.get("field") != NET_LEVERAGE or fact.get("gap") or fact.get("row") is not None:
            continue
        if group := fact.get("group"):
            written.setdefault((group, fact["issuer"]), set()).add(str(fact.get("text", "")))
    found: dict[tuple[str, str], tuple[Decimal, str]] = {}
    for key, texts in written.items():
        figures = {_leverage(text) for text in texts}
        value = figures.pop() if len(figures) == 1 else None
        if value is not None:
            found[key] = (value, min(texts))
    return found


def _fill(
    pool: list[str],
    info: Mapping[str, Mapping[str, Any]],
    focus: tuple[Any, str | None, Decimal | None],
    buckets: Mapping[str, str | None],
    levers: Mapping[str, Decimal],
) -> list[str]:
    """The pool ordered: same sector, same rating bucket, nearest net leverage, then name.
    `focus` is the issuer's (sector, rating bucket, net leverage); `levers` the pool's."""
    sector, bucket, own = focus

    def order(k: str) -> tuple[bool, bool, Decimal, str]:
        near = abs(levers[k] - own) if own is not None else Decimal("Infinity")
        return (
            not sector_stated(sector) or info[k].get("sector") != sector,
            bucket in (None, "NR") or buckets.get(k) != bucket,
            near,
            str(info[k]["name"]).casefold(),
        )

    return sorted(pool, key=order)


def peers_reply(
    issuers: Sequence[Mapping[str, Any]],
    facts: Sequence[Mapping[str, Any]],
    period_groups: Mapping[str, Any],
    buckets: Mapping[str, str | None],
    named: Mapping[str, Sequence[str]],
) -> dict[str, dict[str, dict[str, Any]]]:
    """group id -> issuer key -> its peers. `issuers` are the reply's issuer dicts, `facts` its
    facts, `period_groups` its `periodGroups`, `buckets` each issuer's rating bucket, `named` each
    issuer's CP-1C peer names; an issuer dict may carry `aliases`, its other written names."""
    by_name: dict[str, set[str]] = {}
    for issuer in issuers:
        for text in (issuer["name"], *issuer.get("aliases", ())):
            by_name.setdefault(str(text).strip().casefold(), set()).add(issuer["key"])
    info = {issuer["key"]: issuer for issuer in issuers}
    stated = _stated(facts)
    reply: dict[str, dict[str, dict[str, Any]]] = {}
    for group in period_groups["groups"]:
        gid = group["id"]
        members = {member["issuer"] for member in group["members"]}
        inside = reply.setdefault(gid, {})
        for key in sorted(members):
            own = stated.get((gid, key))
            chosen: list[tuple[str, bool]] = []
            for name in named.get(key, ()):
                hits = by_name.get(name.strip().casefold(), set())
                peer = next(iter(hits)) if len(hits) == 1 else None
                if peer is not None and peer != key and peer not in [k for k, _ in chosen]:
                    chosen.append((peer, True))
            chosen = chosen[:COUNT]
            if len(chosen) < COUNT:
                taken = {k for k, _ in chosen} | {key}
                pool = [k for k in members if k not in taken and (gid, k) in stated]
                focus = (info[key].get("sector"), buckets.get(key), own[0] if own else None)
                levers = {k: stated[(gid, k)][0] for k in pool}
                fill = _fill(pool, info, focus, buckets, levers)
                chosen += [(k, False) for k in fill[: COUNT - len(chosen)]]
            inside[key] = {
                "computed": True,
                "fewer": len(chosen) < COUNT,
                "netLeverage": own[1] if own else None,
                "peers": [
                    {
                        "issuer": k,
                        "name": info[k]["name"],
                        "named": was_named,
                        "netLeverage": stated[(gid, k)][1] if (gid, k) in stated else None,
                    }
                    for k, was_named in chosen
                ],
            }
    return reply
