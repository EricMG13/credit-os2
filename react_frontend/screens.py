"""Saved screens in the live application: membership, notifications and the `/connected/...` routes.

Docs: docs/superpowers/specs/2026-11-30-redo-redesign.md 6.3, 6.6, 6.7; ruling D-16, D-17.

`members(screen, reply, news)` applies a screen's filters to the `/connected/coverage` reply with
the page's rules, in Python on exact decimals: an issuer with no figure for a range or trend filter
is not a member; a figure is the one non-gap period-series fact of the issuer for the field in the
screen's period group (the group the reply opens on when the screen names none); two different
figures, or none, is no figure. Nothing here calls a provider or sends anything out of the
application.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
import os
import re
import sqlite3
import stat
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, Protocol, TypedDict, Unpack, cast
from urllib.parse import SplitResult

from deploy_workflow import http_base
from deploy_workflow.accounts import screens as store_mod
from deploy_workflow.accounts import screens_v2
from deploy_workflow.accounts import store as account_store
from deploy_workflow.accounts.watchlists import ConfirmTarget, SaveInput, WatchlistStore
from deploy_workflow.accounts.watchlists import RevisionConflict as SaveConflict
from deploy_workflow.coverage_vocabulary import fields
from deploy_workflow.cp2_scorecard import FACTORS
from deploy_workflow.credit_os import library_store
from deploy_workflow.credit_os.handoff_fields import PLAIN_AMOUNT
from deploy_workflow.iq import app_store
from deploy_workflow.iq.selections import SelectionStore
from deploy_workflow.signal import issuer_view, issuers
from deploy_workflow.signal import store as signal_store
from deploy_workflow.signal.store import StoreError
from deploy_workflow.storage_core.external_authority import (
    AUTHORITY_ENV,
    AuthorityUnavailableError,
    read_authority,
)
from deploy_workflow.storage_core.host_private import (
    HOST_PRIVATE_FILE,
    iq_workspace_flags,
    open_host_private,
)
from deploy_workflow.storage_core.protocols import StoreError as StorageError

from . import coverage_typed
from .coverage_engine import screens_v2_eval, statements
from .coverage_engine.authz import AuthzDenied, Principal
from .failure_streak import FailureStreak
from .market import MarketStoreCorrupt
from .screen_periods import change_label

if TYPE_CHECKING:
    from .market import Desk

_LOGGER = logging.getLogger(__name__)

PREFIX = "/connected/screens"
NOTIFICATIONS = "/connected/notifications"
READ = "/connected/notifications/read"
LINKS = "/connected/signal-links"
LINKED = "/connected/signal-linked"
_Links = TypedDict("_Links", {"on_link_change": Callable[[], object] | None}, total=False)


class _ScreenRequest(NamedTuple):
    account: account_store.Account
    v2: bool


_MAX_BODY = 64 * 1024
_V2_LEVEL_FIELDS = {
    "rating.rank",
    "rec.credit_score",
    "rec.valuation_score",
    "cp1.ratio.net_leverage",
    *(f"cp1.ratio.{key}" for key in statements.RATIO_METRICS),
    *(spec.id for spec in fields() if spec.periodic and spec.v1_column),
    *(f"cp2.factor.{name}" for name in FACTORS),
}
MARKET_MEASURES = ("dm", "spread", "yield")
_AGENCY = {"moodys": "Moody's", "sp": "S&P", "fitch": "Fitch"}

# The ruled better/worse table, copied by hand from web/src/pages/connected/coverage/direction.ts:
# exactly these fields and no cash.
DIRECTION: Mapping[str, str] = {
    "cp-1/leverage/total-debt-ebitda": "lower",
    "cp-1/leverage/net-debt-ebitda": "lower",
    "cp-1/interest-cover/ebitda-cash-interest": "higher",
    "cp-1/liquidity/undrawn-committed-facilities": "higher",
    "cp-1/revenue-and-ebitda/revenue": "higher",
    "cp-1/revenue-and-ebitda/adjusted-ebitda": "higher",
    "cp-3c/refinancing-need/committed-resources": "higher",
}
# Typed fields, keyed by module then base name, exactly as `coverage/direction.ts` TYPED_DIRECTION
# (R15-29): a module writes its own scale, so CP-2 levels and CP-2A stressed figures have none.
# tests/test_screens_membership_cases.py fails on any difference between the two tables.
TYPED_DIRECTION: Mapping[str, Mapping[str, str]] = {
    "cp-1": {
        "net leverage": "lower",
        "gross leverage": "lower",
        "interest cover": "higher",
        "undrawn committed facilities": "higher",
        "revenue": "higher",
        "EBITDA adjusted": "higher",
    },
    "cp-4": {"tightest test headroom": "higher"},
    "cp-2h": {"notches to next trigger": "higher"},
}
# The fields that carry the endpoint rule (spec 2026-11-30 section 1.9.2, "The direction rule"):
# with an endpoint below zero they have no better or worse. The same ids as the
# `endpointRule` rows of `web/src/pages/connected/directionRule.ts`: the three
# multiples (total and net leverage, EBITDA / cash interest).
ENDPOINT_RULE_FIELDS = frozenset(
    {
        "cp-1/leverage/total-debt-ebitda",
        "cp-1/coverage-data/gross-leverage",
        "cp-1/leverage/net-debt-ebitda",
        "cp-1/coverage-data/net-leverage",
        "cp-1/interest-cover/ebitda-cash-interest",
        "cp-1/coverage-data/interest-cover",
    }
)
_SLUG = re.compile(r"[^a-z0-9]+")
# A bare base name ("net leverage") resolves in any module, so it carries the endpoint rule when
# its slug is the tail of an endpoint-rule typed id, as `ruleOfField` (section 1.9.2).
_ENDPOINT_BARE_SLUGS = frozenset(
    f.split("/", 2)[2] for f in ENDPOINT_RULE_FIELDS if "/coverage-data/" in f
)
TENOR_3Y = "3 to 5 years"
# S4 cut-over (P-7, amended C-S4-P7a/b/e): a baseline written while the market was the flat file
# has no `feed` mark. A screen that reads the market keeps that baseline's levels and stories. An
# issuer's first matched read is silent (`_first_reads`) only while it is in the store's
# `pending` (the publication at the cut-over) and not yet in its `matched` record (C-S4-P7e); a
# feed-less baseline is silent for every matched issuer in `pending` (A1). Unknown is per input
# (C-S4-P7d).
FEED = "rv-book"
_SENIORITY = ("1l", "2l", "secured", "unsecured")
LIQUIDITY = "liquidity"
_CASH = "cp-1/coverage-data/cash"
_UNDRAWN = "cp-1/coverage-data/undrawn-committed-facilities"

# ---------------------------------------------------------------- reading the reply


def _number(text: object) -> Decimal | None:
    """An exact figure from written text (the service's plain-amount form), else None. One leading
    `+` is the same positive number, as `coverage_typed.number` reads it (R15-33)."""
    if not isinstance(text, str) or not text.isascii():
        return None
    plain = text[1:] if text.startswith("+") and not text.startswith("+-") else text
    if PLAIN_AMOUNT.fullmatch(plain) is None:
        return None
    return Decimal(plain.replace(",", ""))


class _Reply:
    """The reply indexed for one screen: figures by (field, issuer) in one period group."""

    def __init__(self, reply: Mapping[str, Any], group: str | None) -> None:
        self.reply = reply
        groups = (reply.get("periodGroups") or {}).get("groups") or []
        self.group = group if group is not None else (reply.get("periodGroups") or {}).get("opens")
        self.periods: dict[tuple[str, str], str] = {
            (m["issuer"], g["id"]): str(m["period"]) for g in groups for m in g.get("members", [])
        }
        self.labels = {f["id"]: f for f in reply.get("fields", [])}
        self.facts: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
        for fact in reply.get("facts", []):
            if (
                fact.get("row") is None
                and not fact.get("gap")
                and _number(fact.get("text")) is not None  # a written 0 is a figure
            ):
                self.facts.setdefault((fact["field"], fact["issuer"]), []).append(fact)
        market = reply.get("market") or {}
        self.market_issuers: Mapping[str, Any] = market.get("issuers") or {}
        self.instruments: list[Mapping[str, Any]] = market.get("instruments") or []
        # The classification is read only with a market read (rules 2 and 5 of C9s).
        self.sectors: Mapping[str, Any] = {} if _no_market(reply) else market.get("sectors") or {}

    def _in(self, facts: Sequence[Mapping[str, Any]], group: str | None) -> list[Mapping[str, Any]]:
        return [f for f in facts if group is None or f.get("group") == group]

    def figure(self, field: str, issuer: str) -> Decimal | None:
        """The issuer's one figure for the field in the group; None when none or two disagree."""
        return _number(self.figure_text(field, issuer))

    def figure_text(self, field: str, issuer: str) -> str | None:
        found = {f["text"] for f in self._in(self.facts.get((field, issuer), []), self.group)}
        figures = {_number(t) for t in found}
        return min(found) if len(figures) == 1 else None

    def cell(self, field: str, issuer: str) -> tuple[Decimal, str] | None:
        """The issuer's one figure for the field in the group, with its stated unit."""
        found = {
            (number, str(f.get("unit") or ""))
            for f in self._in(self.facts.get((field, issuer), []), self.group)
            if (number := _number(f["text"])) is not None
        }
        return found.pop() if len(found) == 1 else None

    def liquidity(self, issuer: str) -> tuple[Decimal, str] | None:
        """Cash plus undrawn committed facilities in the group (R16-4, R17-22), summed exactly,
        with their unit; None where either is missing or their stated units differ."""
        cash, undrawn = self.cell(_CASH, issuer), self.cell(_UNDRAWN, issuer)
        if cash is None or undrawn is None or cash[1] != undrawn[1]:
            return None
        return cash[0] + undrawn[0], cash[1]

    def alert_cell(self, field: str, issuer: str) -> tuple[Decimal, str] | None:
        if (field := field.removeprefix("legacy:")) in MARKET_MEASURES:
            measure = (self.three_year(issuer) or {}).get(field) or {}
            value = _market_number(measure)
            return (value, str(measure.get("unit") or "")) if value is not None else None
        return self.liquidity(issuer) if field == LIQUIDITY else self.cell(field, issuer)

    def three_year(self, issuer: str) -> Mapping[str, Any] | None:
        """The issuer's 3Y instrument (R16-1): within its most senior seniority, the instrument in
        the `3 to 5 years` bucket (larger size, then book order); None where there is none."""
        held = [
            (place, one)
            for place, one in enumerate(self.instruments)
            if one.get("issuer") == issuer
        ]
        if not held:
            return None
        top = _rank(min(held, key=_senior)[1])
        same = [
            (place, one)
            for place, one in held
            if _rank(one) == top and one.get("tenor") == TENOR_3Y
        ]
        return min(same, key=_senior, default=(0, None))[1]

    @staticmethod
    def direction(field: str) -> str | None:
        """The ruled direction of a field, as `direction.ts` `directionOf`: the chart table by id;
        a typed id (`<module>/coverage-data/<slug>`) by its module's own table; a bare base name
        in any module's."""
        if field in DIRECTION:
            return DIRECTION[field]
        parts = field.split("/")
        if len(parts) == 3 and parts[1] == "coverage-data":
            table = TYPED_DIRECTION.get(parts[0], {})
            return next(
                (
                    w
                    for n, w in table.items()
                    if _SLUG.sub("-", n.casefold()).strip("-") == parts[2]
                ),
                None,
            )
        return next((t[field] for t in TYPED_DIRECTION.values() if field in t), None)

    def trend_word(self, field: str, issuer: str, span: str) -> str | None:
        """better, worse or no change between the group's figure and the one a year (YoY) or a
        quarter (QoQ) earlier, read from the written period labels (`change_label`); None when
        either is not one figure or no period of the issuer stands in that relation."""
        now_label = self.periods.get((issuer, self.group or ""))
        current = self.figure(field, issuer)
        now = self.cell(field, issuer)
        if now_label is None or current is None or now is None:
            return None
        earlier = [  # every prior figure, so two for one period (a duplicate) are no trend (R17-28)
            Decimal(f["text"].replace(",", ""))
            for f in self.facts.get((field, issuer), [])
            if (label := self.periods.get((issuer, str(f.get("group"))))) is not None
            and change_label(label, now_label) == span
            and str(f.get("unit") or "") == now[1]  # a prior in another unit is no prior (R17-40)
        ]
        if len(earlier) != 1:
            return None
        before = earlier[0]
        change = current - before
        if change == 0:
            return "no change"
        wanted = self.direction(field)
        if wanted is None:
            return None
        bare = (
            "/" not in field and _SLUG.sub("-", field.casefold()).strip("-") in _ENDPOINT_BARE_SLUGS
        )
        if (field in ENDPOINT_RULE_FIELDS or bare) and (current < 0 or before < 0):
            return None  # a negative multiple or cover has no better or worse
        return "better" if (change < 0) == (wanted == "lower") else "worse"


def _in_range(value: Decimal | None, bounds: Mapping[str, str | None]) -> bool:
    if value is None:
        return False
    low, high = bounds.get("min"), bounds.get("max")
    return (low is None or value >= Decimal(low)) and (high is None or value <= Decimal(high))


def _rating_ok(view: _Reply, issuer: str, rating: Mapping[str, Any]) -> bool:
    """What the page's `ratingFilterValue` compares (R17-21): composite, the A-6 bucket (the
    composite symbol is kept as well); one agency, its rating without the watch mark (carried
    separately, R15-27), `NR` where it gives none. An issuer with no entry has no rating: `NR`,
    as on the page. A reply with no market read never reaches here (`evaluate` skips it)."""
    found = view.market_issuers.get(issuer) or {}  # no entry: no rating, NR (R17-26)
    values = set(rating["values"])
    if rating["basis"] == "composite":
        return bool({found.get("composite"), found.get("bucket")} & values) or (
            not found and "NR" in values
        )
    held = {a["agency"]: a for a in found.get("agencies", [])}.get(_AGENCY[rating["basis"]])
    if held is None:
        return "NR" in values
    written, watch = str(held["rating"]), held.get("watch")
    return (
        written[: -len(watch)].rstrip() if watch and written.endswith(watch) else written
    ) in values


def _rank(instrument: Mapping[str, Any]) -> int:
    """0 for 1L, 1 for 2L, 2 secured, 3 unsecured, 4 any other text, from the market's group."""
    text = str(instrument.get("seniorityGroup") or instrument.get("seniority") or "")
    word = text.strip().lower()
    return _SENIORITY.index(word) if word in _SENIORITY else len(_SENIORITY)


def _senior(held: tuple[int, Mapping[str, Any]]) -> tuple[int, bool, Decimal, int]:
    """More senior first, the larger size next (a missing size last), the earlier book row last.
    `held` is (place in the reply's instruments, instrument): the reply sends them in book order
    (tab, then line), and a `line` alone is not unique across tabs."""
    place, instrument = held
    size = _number((instrument.get("size") or {}).get("text"))
    return (
        _rank(instrument),
        size is None,
        -size if size is not None else Decimal(0),
        place,
    )


def _market_number(value: object) -> Decimal | None:
    """A market value as written with one trailing percent sign removed; None when missing."""
    if not isinstance(value, Mapping) or value.get("missing"):
        return None
    text = str(value.get("text") or "").strip()
    return _number(text.removesuffix("%"))


def _instrument_ok(view: _Reply, issuer: str, filters: Mapping[str, Any]) -> bool:
    """A tenor filter keeps an issuer holding an instrument in a chosen bucket; a `dm`, `spread`
    or `yield` range reads the issuer's 3Y instrument (R17-22), none being no figure."""
    ranges = {k: v for k, v in filters["ranges"].items() if k in MARKET_MEASURES}
    if filters["tenor"] and not any(
        one.get("issuer") == issuer and one.get("tenor") in filters["tenor"]
        for one in view.instruments
    ):
        return False
    if not ranges:
        return True
    held = view.three_year(issuer)
    return held is not None and all(
        _in_range(_market_number(held.get(m)), b) for m, b in ranges.items()
    )


def _range_figure(
    view: _Reply, issuer: str, field: str, bounds: Mapping[str, str | None]
) -> Decimal | None:
    """The figure a range compares. A range with a `unit` (R17-27) takes only a figure stated in
    exactly that unit; another unit is no figure. Without one, any unit."""
    unit = bounds.get("unit")
    if field == LIQUIDITY:
        cell = view.liquidity(issuer)
    elif unit is None:
        return view.figure(field, issuer)
    else:
        cell = view.cell(field, issuer)
    return cell[0] if cell is not None and (unit is None or cell[1] == unit) else None


def _level_ok(view: _Reply, issuer: str, level: str, wanted: Sequence[str]) -> bool:
    """A sector level list keeps an issuer only when the read's `sectors` has its entry and the
    entry's level (`l1` or `l2`, null being in no list), case folded, is in the list. An empty list
    filters nothing."""
    if not wanted:
        return True
    value = (view.sectors.get(issuer) or {}).get(level)
    return isinstance(value, str) and value.casefold() in {w.casefold() for w in wanted}


def _issuer_ok(
    view: _Reply, issuer: Mapping[str, Any], filters: Mapping[str, Any], news: Mapping[str, Any]
) -> bool:
    key = str(issuer["key"])
    latest = (issuer.get("runs") or [{}])[0]
    sectors = {s.casefold() for s in filters["sector"]}
    checks = (
        # A record stored before sector levels existed has neither key: that is the only default.
        _level_ok(view, key, "l1", filters.get("sectorL1", [])),
        _level_ok(view, key, "l2", filters.get("sectorL2", [])),
        filters["rating"] is None or _rating_ok(view, key, filters["rating"]),
        not sectors or (issuer.get("sector") or "").casefold() in sectors,
        not filters["pathway"] or latest.get("pathway") in filters["pathway"],
        not filters["state"] or latest.get("state") in filters["state"],
        not filters["news7d"] or (news.get(key) or {}).get("count7d", 0) >= 1,
        _instrument_ok(view, key, filters),
        all(
            _in_range(_range_figure(view, key, field, bounds), bounds)
            for field, bounds in filters["ranges"].items()
            if field not in MARKET_MEASURES
        ),
        filters["trend"] is None
        or view.trend_word(filters["trend"]["field"], key, filters["trend"]["span"])
        == filters["trend"]["word"],
    )
    return all(checks)


def members(
    screen: Mapping[str, Any], reply: Mapping[str, Any], news: Mapping[str, Any] | None
) -> set[str]:
    """The issuer keys the screen's filters keep, applied to the coverage reply (and the News
    by Library key). The reply is a plain dict, so either reply shape works."""
    view = _Reply(reply, screen.get("periodGroup"))
    filters = screen["filters"]
    return {
        str(issuer["key"])
        for issuer in reply.get("issuers", [])
        if _issuer_ok(view, issuer, filters, news or {})
    }


# ---------------------------------------------------------------- notifications


def _side(op: str, value: Decimal, level: Decimal) -> bool:
    return value < level if op == "below" else value > level


def _reads_first(filters: Mapping[str, Any]) -> bool:
    """True when the screen has a rating, a tenor or a market range: only then is an issuer's
    first matched read silent (C-S4-P7e, rule 9 of C9s)."""
    return bool(
        filters["rating"] or filters["tenor"] or set(filters["ranges"]) & set(MARKET_MEASURES)
    )


def _needs_market(filters: Mapping[str, Any]) -> bool:
    # A record stored before sector levels existed has neither key (rule 1 of C9s).
    return _reads_first(filters) or bool(filters.get("sectorL1", []) or filters.get("sectorL2", []))


def _no_market(reply: Mapping[str, Any]) -> bool:
    """True when the reply carries no market read: absent, or present with `readAt` null."""
    market = reply.get("market")
    return not market or market.get("readAt") is None


def _published(text: object) -> datetime | None:
    try:
        when = datetime.fromisoformat(str(text))
    except ValueError:
        _LOGGER.warning("A Signal story has an unreadable date %r; it is not told as new.", text)
        return None
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def _recent_ids(item: Mapping[str, Any]) -> list[int]:
    return [s["id"] for s in item.get("recent", item.get("stories", []))]


def _new_stories(
    item: Mapping[str, Any], old: Sequence[int], since: datetime | None
) -> list[Mapping[str, Any]]:
    """The item's stories not in the baseline's window ids and published inside the window the
    baseline held (its time less seven days): a story that is only newly linked, or older, is not
    new, and one that arrived late is."""
    if since is None:
        return []
    return [
        s
        for s in item.get("recent", item.get("stories", []))
        if s["id"] not in old and (when := _published(s.get("date"))) is not None and when >= since
    ]


def evaluate(  # noqa: PLR0913 - the store-wide market marks a market screen is measured against
    screen: Mapping[str, Any],
    reply: Mapping[str, Any],
    news: Mapping[str, Any] | None,
    baseline: Mapping[str, Any] | None,
    now: datetime | None = None,
    marks: store_mod.MarketMarks | None = None,
) -> tuple[dict[str, Any], list[dict[str, str]]] | None:
    """(new baseline, notifications) for one screen, or None when its inputs are not available
    (a market-dependent screen with no market read, a news-dependent one with no Signal): nothing
    is recorded then, so a gap in a source never reads as every issuer leaving. No baseline
    (first evaluation, or after an edit) records one and notifies nothing. The baseline holds the
    time, the members with their names, the level figures with their stated units and the story
    ids of each issuer's seven-day window."""
    filters, notify = screen["filters"], screen["notify"]
    if (_needs_market(filters) and _no_market(reply)) or (
        (filters["news7d"] or notify["news"]) and news is None
    ):
        return None
    at = now if now is not None else datetime.now(UTC)
    view = _Reply(reply, screen.get("periodGroup"))
    names = {str(i["key"]): str(i["name"]) for i in reply.get("issuers", [])}
    now_members = members(screen, reply, news)
    values = {
        level["field"]: {k: t for k in names if (t := view.figure_text(level["field"], k))}
        for level in notify["levels"]
    }
    units = {
        field: {k: cell[1] for k in found if (cell := view.cell(field, k)) is not None}
        for field, found in values.items()
    }
    state = {
        "at": at.isoformat(),
        "group": view.group,
        "members": sorted(now_members),
        "names": {k: names[k] for k in sorted(now_members)},
        "values": values,
        "units": units,
        "stories": {key: _recent_ids(item) for key, item in (news or {}).items()},
        "feed": FEED,
    }
    before = set(baseline["members"]) if baseline is not None else set()
    first_known: set[str] = set()
    if _needs_market(filters):
        now_members = _market_members(
            now_members, names, _MarketPass(screen, reply, news, baseline)
        )
        # A sector-only screen takes no silent read, so it has no `left_pending` to keep (rule 9).
        if baseline is not None and _reads_first(filters):
            first_known, state["left_pending"] = _first_reads(
                names, baseline, reply, marks, before - now_members
            )
        state["members"] = sorted(now_members)
        state["names"] = {k: names[k] for k in sorted(now_members)}
    if baseline is None:
        return state, []
    notes: list[dict[str, str]] = []

    def note(kind: str, issuer: str, message: str) -> None:
        said = names.get(issuer) or baseline.get("names", {}).get(issuer) or issuer
        notes.append({"kind": kind, "issuer": issuer, "issuerName": said, "message": message})

    if notify["membership"]:
        for key in sorted(now_members - before - first_known):
            note("entered", key, f"{names[key]} entered {screen['name']}")
        for key in sorted(before - now_members - first_known):
            gone = names.get(key) or baseline.get("names", {}).get(key) or key
            note("left", key, f"{gone} left {screen['name']}")
    if baseline.get("group") == view.group:  # a different period is not a crossing
        seen = now_members | before
        for key, message in _crossings(notify["levels"], view, state, baseline, seen):
            note("level", key, message)
    if notify["news"]:
        since = _published(baseline.get("at"))
        for key in sorted(now_members):
            old = baseline["stories"].get(key)
            fresh = (
                _new_stories((news or {}).get(key, {}), old, since - timedelta(days=7))
                if old is not None and since is not None
                else []
            )
            if fresh:
                note("story", key, f"{names[key]} has a new Signal story: {fresh[0]['headline']}")
    return state, notes


def _known_now(
    names: Mapping[str, str], filters: Mapping[str, Any], reply: Mapping[str, Any]
) -> set[str]:
    """The issuers whose membership of the screen is known this pass (C-S4-P7d, unknown is per
    input). Tenor, dm, yield and a rating whose `source` is the market are market-only inputs:
    known only for an issuer a read has matched (`market.matched`; a reply with no such list
    matches nobody). A rating whose `source` is anything else (entered at run start) is known
    whether or not the issuer is matched, and is diffed normally. A sector level list is known
    for every issuer the read classifies (`market.sectors`), matched or not. Spread is known for
    nobody, matched or not: the RV book writes none (C-S4-T5b-L3), so a screen with a spread
    range has no known issuer. A member must pass every filter, so an issuer's membership is
    known when every filter the screen applies has a known input for it; otherwise it is unknown
    and keeps its last known membership, `_market_members` re-checking it on the inputs that are
    known for it (a spread is never one of them)."""
    market = reply.get("market") or {}
    matched = _matched(reply, names)
    issuers = market.get("issuers") or {}
    ranges = set(filters["ranges"]) & set(MARKET_MEASURES)
    market_only = bool(filters["tenor"] or ranges - {"spread"})
    # A record stored before sector levels existed has neither key: that is the only default.
    levels = bool(filters.get("sectorL1", []) or filters.get("sectorL2", []))
    known = set(names)
    applied = False
    if "spread" in ranges:  # the RV book writes no spread: nobody's spread is known (C-S4-T5b-L3)
        known, applied = set(), True
    if market_only:
        known, applied = known & matched, True
    elif filters["rating"]:
        known &= matched | {
            key for key in names if (issuers.get(key) or {}).get("source") not in (None, "market")
        }
        applied = True
    if levels:  # known for every issuer the read classifies, matched or not (C3-Q1 (a))
        known, applied = known & _classified(reply, names), True
    return known if applied else matched


def _classified(reply: Mapping[str, Any], names: Mapping[str, str] | set[str]) -> set[str]:
    """The listed issuers the read's `market.sectors` has an entry for; nobody without a read."""
    if _no_market(reply):
        return set()
    return set(reply["market"].get("sectors") or ()) & set(names)


def _matched(reply: Mapping[str, Any], names: Mapping[str, str] | set[str]) -> set[str]:
    """The listed issuers this reply's market read has matched; nobody without a read or without
    a `matched` list (C-S4-T5b-F)."""
    if _no_market(reply):
        return set()
    return set(reply["market"].get("matched") or ()) & set(names)


@dataclasses.dataclass(frozen=True, slots=True)
class _MarketPass:
    """One pass's screen, reply, news and baseline for holding unknown market members."""

    screen: Mapping[str, Any]
    reply: Mapping[str, Any]
    news: Mapping[str, Any] | None
    baseline: Mapping[str, Any] | None


def _market_members(computed: set[str], names: Mapping[str, str], ctx: _MarketPass) -> set[str]:
    """The members of a screen that reads the market. An issuer
    whose inputs for this screen are not known now (`_known_now`) keeps the baseline's membership
    of it only while it passes every filter whose input is known for it (C-S4-P7f): a known filter
    that fails, such as a leverage range, takes it out with a normal "left". An unknown issuer
    that was not a member stays out."""
    screen, reply, news, baseline = ctx.screen, ctx.reply, ctx.news, ctx.baseline
    filters = screen["filters"]
    known_now = _known_now(names, filters, reply)
    before = set(baseline["members"]) if baseline is not None else set()
    held = {key for key in names if key not in known_now} & before
    view = _Reply(reply, screen.get("periodGroup"))
    market_issuers = (reply.get("market") or {}).get("issuers") or {}
    classified = _classified(reply, names)
    matched = _matched(reply, names)
    kept = set()
    for issuer in reply.get("issuers", []):
        key = str(issuer["key"])
        if key not in held:
            continue
        # Unknown is per input: a matched issuer's tenor, dm, yield and market rating are known
        # (C-S4-P7d); spread is known for nobody (C-S4-T5b-L3), so it is never re-checked.
        is_matched = key in matched
        rating_known = is_matched or (market_issuers.get(key) or {}).get("source") not in (
            None,
            "market",
        )
        has_entry = key in classified
        known = {
            **filters,
            "sectorL1": filters.get("sectorL1", []) if has_entry else [],
            "sectorL2": filters.get("sectorL2", []) if has_entry else [],
            "tenor": filters["tenor"] if is_matched else [],
            "ranges": {
                f: b
                for f, b in filters["ranges"].items()
                if f not in MARKET_MEASURES or (is_matched and f != "spread")
            },
            "rating": filters["rating"] if rating_known else None,
        }
        if _issuer_ok(view, issuer, known, news or {}):
            kept.add(key)
    return (computed & known_now) | kept


def _first_reads(
    names: Mapping[str, str],
    baseline: Mapping[str, Any],
    reply: Mapping[str, Any],
    marks: store_mod.MarketMarks | None,
    left: set[str],
) -> tuple[set[str], list[str]]:
    """(the issuers whose first matched read is silent (C-S4-P7e), the screen's new
    `left_pending`). `left` is every issuer that was a member and is not now. One that is still
    pending and was not itself a silent first read is on the list (C-S4-P7f-M1b), told "left"
    whatever the route (a failed known filter, a known run-start rating, leaving the
    publication): its first matched read on this screen is diffed normally, and it leaves the
    list then, or when it is no longer pending (a screen skipped on that pass). A baseline
    written as `p7f_left` is read as `left_pending`; one with neither reads as empty."""
    if marks is None:
        raise TypeError("a market screen with a baseline is measured against the market marks")
    pending = marks.pending if marks.pending is not None else frozenset(names)
    if baseline.get("feed") == FEED:
        pending = pending - marks.matched
    first = _matched(reply, names) & pending
    told = set(baseline.get("left_pending", baseline.get("p7f_left", ())))
    return first - told, sorted(((told | left) - first) & pending)


def _unit_suffix(unit: str) -> str:
    """How a figure's stated unit follows its number: x and % tight, MULTIPLE read as x, any other
    unit as written after a space, none as nothing."""
    if unit in ("x", "%"):
        return unit
    if unit == "MULTIPLE":
        return "x"
    return f" {unit}" if unit else ""


def _crossings(
    levels: Sequence[Mapping[str, str]],
    view: _Reply,
    state: Mapping[str, Any],
    baseline: Mapping[str, Any],
    issuers_seen: set[str],
) -> Iterator[tuple[str, str]]:
    """(issuer, message) for each issuer that was a member before or is now, whose figure moved
    from not-on-the-side to the chosen side of a level; the figure at the boundary, or a missing
    one, is not on either side. A prior in another unit is no prior, as for the trend (R17-40);
    nor is one whose unit is not recorded (two stated units, or a baseline written before units
    were kept). The message names the figure now and the level, in the figure's stated unit:
    "interest cover 1.95x, crossed below 2.00x"."""
    for level in levels:
        field, op, line = level["field"], level["op"], Decimal(level["level"])
        label = view.labels.get(field, {}).get("label", field)
        values, before = state["values"][field], baseline["values"].get(field, {})
        units, priors = state["units"][field], baseline.get("units", {}).get(field, {})
        for key in sorted(issuers_seen):
            new, old = values.get(key), before.get(key)
            if new is None or old is None:
                continue  # a missing figure is not a side
            unit = units.get(key)
            if unit is None or priors.get(key) != unit:
                continue  # figures not known to be in one unit are not compared
            if _side(op, Decimal(new.replace(",", "")), line) and not _side(
                op, Decimal(old.replace(",", "")), line
            ):
                suffix = _unit_suffix(unit)
                yield key, f"{label} {new}{suffix}, crossed {op} {level['level']}{suffix}"


def evaluate_all(
    store: store_mod.Store,
    reply: Mapping[str, Any] | None,
    news: Mapping[str, Any] | None,
    now: datetime,
    *,
    only_new: bool = False,
) -> int:
    """Evaluate every screen with a notification switched on; the notifications stored. Nothing
    when nothing is published (`reply` is None). `only_new` leaves a screen that has a baseline
    as it is, state and `at` included. A screen that fails is logged and skipped, as in
    `_evaluate_pass`, which also reports whether any screen failed."""
    return _evaluate_pass(store, reply, news, now, only_new, {})[0]


def _evaluate_pass(  # noqa: PLR0913 - one shared pass, its streaks and its two modes
    store: store_mod.Store,
    reply: Mapping[str, Any] | None,
    news: Mapping[str, Any] | None,
    now: datetime,
    only_new: bool,
    streaks: dict[str, FailureStreak],
    skipped: dict[str, str] | None = None,
) -> tuple[int, bool]:
    """The notifications stored, and whether any screen failed.

    One screen's failure must not stop the others: an exception evaluating or storing a screen
    is logged with the screen's id through that screen's own streak in `streaks` (data errors
    at WARNING as `Evaluator._run` does, others at ERROR) and the loop goes on to the next
    screen. That screen keeps its stored state. This is a documented, logged fail-open. A
    screen's recovery is logged only when that screen itself was evaluated; a screen left alone
    (`only_new` with a baseline) is neither failed nor recovered. `streaks` is pruned to the
    screens listed now. A screen skipped for want of an input is logged once per reason in `skipped`
    (logged again only when the reason changes or after the screen has evaluated), in full and
    `only_new` passes alike."""
    if reply is None:
        return 0, False
    listed, marks = store.evaluation_inputs()
    names = {str(i["key"]) for i in reply.get("issuers", [])}
    adds = store_mod.MarketMarks(
        frozenset(names) if marks.pending is None and not _no_market(reply) else None,
        frozenset(_matched(reply, names)),
    )
    told = {} if skipped is None else skipped  # each screen's last logged skip reason
    listed_ids = {item["screen"]["id"] for item in listed}
    for gone in set(streaks) - listed_ids:
        del streaks[gone]
    for gone in set(told) - listed_ids:
        del told[gone]
    stored = 0
    failed = False
    for item in listed:
        if only_new and item["baseline"] is not None:
            continue
        screen_id = item["screen"]["id"]
        if "filters" not in item["screen"]:
            _log_v2_only(screen_id, told)
            continue
        streak = streaks.setdefault(screen_id, FailureStreak(_LOGGER))
        try:
            found = evaluate(item["screen"], reply, news, item["baseline"], now, marks)
            if found is None:
                _log_skip(screen_id, item["screen"], reply, news, told)
            else:
                told.pop(screen_id, None)
                state, notes = found
                if store.record_evaluation(screen_id, item["revision"], state, notes, now, adds):
                    stored += len(notes)
                    _log_cut_over(screen_id, item["screen"], item["baseline"])
                streak.succeeded(f"Screen {screen_id} evaluated again")
        except Exception as error:  # noqa: BLE001 - one screen's failure is logged, the rest go on
            failed = True
            data = isinstance(error, (OSError, sqlite3.Error, ValueError))
            level = logging.WARNING if data else logging.ERROR
            streak.failed(error, f"Screen {screen_id} could not be evaluated", level=level)
    return stored, failed


_V2_ONLY_REASON = "v2 screens are not evaluated until the v2 evaluator ships"


def _log_v2_only(screen_id: str, told: dict[str, str]) -> None:
    """Leave a v2-only screen (no v1 `filters`) alone, as a documented skip: not a failure, its
    baseline untouched. Logged once per screen id in `told` (kept for the evaluator's lifetime)."""
    if told.get(screen_id) != _V2_ONLY_REASON:
        told[screen_id] = _V2_ONLY_REASON
        _LOGGER.info("Screen %s was not evaluated: %s.", screen_id, _V2_ONLY_REASON)


def _log_cut_over(
    screen_id: str, screen: Mapping[str, Any], baseline: Mapping[str, Any] | None
) -> None:
    """Say, once the new baseline is stored, what the old one could not be compared on: level
    figures with no recorded unit, and a market screen's membership, reset per issuer at the RV
    book cut-over (logged after the commit, so a lost write does not log it twice: the stored
    baseline now carries the units and the `feed` mark)."""
    if baseline is not None and screen["notify"]["levels"] and "units" not in baseline:
        _LOGGER.info(
            "Screen %s: its baseline records no units for its level figures; no level crossing "
            "is measured against it.",
            screen_id,
        )
    if baseline is not None and _needs_market(screen["filters"]) and baseline.get("feed") != FEED:
        _LOGGER.info(
            "Screen %s: its baseline was written before the RV book cut-over; each issuer's "
            "membership is measured from its first known read, without a notification.",
            screen_id,
        )


def _log_skip(
    screen_id: str,
    screen: Mapping[str, Any],
    reply: Mapping[str, Any],
    news: Mapping[str, Any] | None,
    told: dict[str, str] | None = None,
) -> None:
    """Log why `evaluate` left a screen alone: its market or Signal input is not available. A
    skip is not a failure (no streak entry, the pass stays clean). WARNING when the market store
    could not be read; INFO when an input is simply not there yet (no market read, no Signal
    news). With `told` (screen id -> the last reason logged), a reason already logged for the
    screen is not logged again."""
    filters, notify = screen["filters"], screen["notify"]
    reasons = []
    level = logging.INFO
    if _needs_market(filters) and _no_market(reply):
        if reply.get("marketError"):
            level = logging.WARNING
            # A Signal outage also stops the market read (its identities need Signal): then the
            # market store is not the cause, so the reason does not blame it.
            reasons.append(
                "it needs market data; market data could not be read"
                if reply.get("newsError")
                else "it needs market data; the market store could not be read"
            )
        else:
            reasons.append("it needs market data; no market read is available")
    if (filters["news7d"] or notify["news"]) and news is None:
        if reply.get("newsError"):
            level = logging.WARNING
            reasons.append("it needs Signal news; the Signal store could not be read")
        else:
            reasons.append("it needs Signal news; none is available")
    reason = "; ".join(reasons)
    if told is not None:
        if told.get(screen_id) == reason:
            return
        told[screen_id] = reason
    _LOGGER.log(level, "Screen %s was not evaluated: %s.", screen_id, reason)


def _evaluate_legacy_item(
    item: Mapping[str, Any],
    tick: screens_v2_eval._Tick,
    told: dict[str, str],
    projection: Mapping[str, Any] | None = None,
) -> screens_v2_eval.Result | None:
    screen = screens_v2.project_v1(item["screen"])
    if group := screen.get("periodGroup"):
        screen["periodGroup"] = group.replace(":", "/", 1)
    reply, news = tick.legacy()
    if reply is None:
        return None
    if projection is not None:
        news = {k: dict(v, recent=screens_v2_eval._stories(v)) for k, v in projection.items()}
    found = evaluate(screen, reply, news, item["baseline"], tick.now, tick.marks)
    if found is None:
        _log_skip(screen["id"], screen, reply, news, told)
        return None
    names = {str(i["key"]) for i in reply.get("issuers", [])}
    pending = frozenset(names) if tick.marks.pending is None and not _no_market(reply) else None
    return *found, store_mod.MarketMarks(pending, frozenset(_matched(reply, names)))


class Evaluator:
    """Evaluates after the inputs change: after a market read, a publication or a new Signal
    story. `probe` is a cheap fingerprint of those three; `build` makes the reply and the News.
    Both run on this thread, every `period` seconds."""

    def __init__(
        self,
        store: store_mod.Store,
        probe: Callable[[], str],
        build: Callable[[], tuple[dict[str, Any] | None, dict[str, Any] | None]],
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        **options: Unpack[screens_v2_eval.Options],
    ) -> None:
        self._store, self._probe, self._build, self._clock = store, probe, build, clock
        self._seen: str | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._worker: threading.Thread | None = None
        self._failures = FailureStreak(_LOGGER)  # the loop's passes
        self._screen_failures: dict[str, FailureStreak] = {}  # one per screen id
        self._skips: dict[str, str] = {}  # each screen's last logged skip reason
        self._v2 = None
        if (service := options.get("v2_service")) is not None:
            if (lookup := options.get("account_lookup")) is None:
                raise ValueError("v2_service requires account_lookup")
            self._v2 = screens_v2_eval.EvaluationPass(service, lookup, options.get("local_user_id"))

    def tick(self) -> int:
        """Evaluate when the fingerprint changed since the last clean pass; the notifications
        stored. On an unchanged fingerprint, a screen with no baseline yet (new or edited) still
        gets one, so the next input change is measured against its state when it was saved. A
        pass in which any screen failed forgets the fingerprint, so the next tick runs the full
        pass again, even if the inputs have reverted to those of the last clean pass (a screen
        already evaluated at the same inputs stores nothing new); while a screen keeps failing
        that costs one build per tick, and every other screen's baseline row is rewritten each tick
        (no notification changes)."""
        with self._lock:
            fingerprint = self._probe()
            if (v2 := self._v2) is not None:
                if fingerprint != self._seen:
                    v2._v2_checked.clear()
                    v2.attempts.clear()
                self._seen = fingerprint
                args = self._store, self._build, self._clock(), self._screen_failures, self._skips
                return v2.run(*args)
            if fingerprint == self._seen:
                if all(
                    item["baseline"] is not None or "filters" not in item["screen"]
                    for item in self._store.to_evaluate()
                ):
                    return 0
                reply, news = self._build()
                return _evaluate_pass(
                    self._store,
                    reply,
                    news,
                    self._clock(),
                    True,
                    self._screen_failures,
                    self._skips,
                )[0]
            reply, news = self._build()
            stored, failed = _evaluate_pass(
                self._store, reply, news, self._clock(), False, self._screen_failures, self._skips
            )
            self._seen = None if failed else fingerprint
            return stored

    def _run(self, period: float) -> None:
        while not self._stop.wait(period):
            try:
                self.tick()
            except (KeyError, TypeError) as error:  # a programming error, not a data error
                self._failures.failed(error, "Screen notifications could not be evaluated")
            except (OSError, sqlite3.Error, ValueError) as error:
                # Fails closed, logged: a pass that cannot read its inputs notifies nothing and
                # is retried at the next tick; the baselines are untouched.
                self._failures.failed(
                    error, "Screen notifications could not be evaluated", level=logging.WARNING
                )
            except Exception as error:  # noqa: BLE001 - the loop's documented, logged fail-open
                # The loop's fail-open, logged: any other error (AttributeError, IndexError,
                # decimal.InvalidOperation, ...) must not end the thread, or notifications stop
                # for good. The pass is retried at the next tick; KeyboardInterrupt and
                # SystemExit are not Exception and still end it.
                self._failures.failed(error, "Screen notifications could not be evaluated")
            else:
                self._failures.succeeded("Screen notifications evaluated again")

    def start(self, period: float = 30.0) -> None:
        self._worker = threading.Thread(
            target=self._run, args=(period,), daemon=True, name="screen-notifications"
        )
        self._worker.start()

    def close(self) -> None:
        self._stop.set()
        if self._worker is not None:
            self._worker.join(timeout=1)


def fingerprint(*parts: object, links: object = None, hour: str = "") -> str:
    """A digest of the inputs: the parts, the Signal issuers' links, and the current hour (so
    the seven-day ageing of stories re-evaluates hourly)."""
    body = json.dumps([parts, links, hour], sort_keys=True, default=str)
    return hashlib.sha256(body.encode()).hexdigest()


class CoverageReader(Protocol):
    """`react_frontend.coverage.coverage`, as the evaluator calls it."""

    def __call__(
        self, scope: Any, /, *, desk: Desk | None, signal_root: Path | None
    ) -> dict[str, Any] | None: ...


@dataclasses.dataclass(frozen=True)
class Sources:
    """What the evaluator reads, as callables the application wires: the admitted scope, the
    Library's issuer identities, the coverage reply built from a scope, the market's last read
    time, the market desk (None in preview), the Signal root (None where Signal holds no store)
    and the published library file."""

    scope: Callable[[], Any]
    library: Callable[[], list[issuers.LibraryIssuer]]
    coverage: CoverageReader
    desk: Desk | None
    read_at: Callable[[], str | None]
    signal_root: Path | None
    publication: Path
    watchlists: WatchlistStore | None = None
    portfolios: Callable[[], object] | None = None
    signal_projection_path: Path | None = None
    admitted_folders: Callable[[], list[str] | None] | None = None


def inputs(sources: Sources) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """The coverage reply and the News by Library key, as a signed-in page reads them. When its
    own Signal read fails, News is None and, if the reply is not None, `newsError`
    (`coverage.NEWS_UNAVAILABLE`) is added to a copy of the reply; `_log_skip` relies on this for
    its WARNING wording. The failure is logged through the desk's `news_failures` streak, or at
    DEBUG with no desk."""
    news: dict[str, Any] | None
    news_unread = False
    library = sources.library()
    try:
        news = signal_news(sources.signal_root, library, datetime.now(UTC))
    except (sqlite3.Error, OSError, StoreError) as error:
        news, news_unread = None, True
        _news_unreadable(sources, error)
    reply = sources.coverage(sources.scope(), desk=sources.desk, signal_root=sources.signal_root)
    if news_unread and reply is not None:
        from . import coverage  # deferred: coverage imports this module

        reply = {**reply, "newsError": coverage.NEWS_UNAVAILABLE}
    return reply, news


def _news_unreadable(sources: Sources, error: BaseException) -> None:
    """Log a Signal store that could not be read for the News (a documented fail-open: the pass
    runs with no News and the screens that need it are skipped, stated). With a desk the failure
    goes through the desk's `news_failures` streak, the one `coverage` uses, so a store that
    keeps failing logs one traceback; without one (preview) it is logged at DEBUG."""
    if sources.desk is None:
        _LOGGER.debug("The Signal store could not be read for News: %r", error)
        return
    from . import coverage  # deferred: coverage imports this module

    coverage._streak(sources.desk, "news_failures").failed(
        error, "Screens: the Signal store could not be read for News"
    )


SIGNAL_UNREADABLE = "signal store unreadable"  # a stated fingerprint value: not None, not a count
MARKET_UNREADABLE = "market store unreadable"  # a stated fingerprint value: not None, not a time
LIBRARY_UNREADABLE = "library publication unreadable"


def _market_read_at(sources: Sources) -> str | None:
    """The market's last read time, or `MARKET_UNREADABLE` when the store cannot be read (the
    errors `coverage._market` fail-opens on). The outage is then a fingerprint value, so the
    pass still runs: screens needing no market data are evaluated, market ones are skipped, and
    the fingerprint changes again on recovery. The failure itself is logged by the coverage
    read the pass makes, once per failure streak."""
    try:
        return sources.read_at()
    except (sqlite3.Error, OSError, StoreError, MarketStoreCorrupt) as error:
        _LOGGER.debug("The market read time could not be read: %r", error)
        return MARKET_UNREADABLE


def _catalog_version(sources: Sources) -> int | str | None:
    """The desk's `catalog_version` (an alias, mapping or binding edit raises it), None without a
    desk, `MARKET_UNREADABLE` when the store cannot be read: the same documented fail-open as
    `_market_read_at`, whose read of the failure is the pass's own coverage read."""
    if sources.desk is None:
        return None
    try:
        return sources.desk.snapshot().catalog_version
    except (sqlite3.Error, OSError, StoreError, MarketStoreCorrupt) as error:
        _LOGGER.debug("The market catalogue version could not be read: %r", error)
        return MARKET_UNREADABLE


def _scope_folders(sources: Sources) -> list[str] | None:
    scope = sources.scope()
    return [run["id"] for run in scope["catalogue"]["real"]] if scope else None


def _publication_inputs(sources: Sources) -> tuple[str | None, list[str] | None]:
    library_dir = sources.publication.parent
    if not os.path.lexists(library_store.db_path(library_dir)):
        published = _scope_folders(sources)
        raw = http_base.read_regular(sources.publication)
        return (None if raw is None else hashlib.sha256(raw).hexdigest()), published
    try:
        with closing(library_store.open_db(library_dir, read_only=True)) as db:
            db.execute("BEGIN")
            pub_digest = library_store.get_publication_state(db).digest
            extra = dict(
                db.execute(
                    "SELECT key, value FROM meta"
                    " WHERE key IN ('models_json', 'publisher_code_digest')"
                )
            )
        digest = hashlib.sha256(
            json.dumps(
                [pub_digest, extra.get("models_json", ""), extra.get("publisher_code_digest", "")]
            ).encode()
        ).hexdigest()
        folders = sources.admitted_folders
        return digest, folders() if folders is not None else _scope_folders(sources)
    except (library_store.LibraryStoreError, sqlite3.Error, OSError) as error:
        # Let the rest of the probe run and change its fingerprint again on recovery.
        _LOGGER.debug("The library publication could not be read for the fingerprint: %r", error)
        return LIBRARY_UNREADABLE, None


def _library_links(sources: Sources) -> list[Any]:
    try:
        return [dataclasses.astuple(one) for one in sources.library()]
    except (library_store.LibraryStoreError, sqlite3.Error, OSError) as error:
        # Documented fail-open: outage is reflected via LIBRARY_UNREADABLE and recovery changes it.
        _LOGGER.debug("The library issuers could not be read for the fingerprint: %r", error)
        return []


def probe(sources: Sources) -> str:
    """Changes when a publication is admitted, the market is read or its catalogue (aliases,
    mapping, bindings) is edited, Signal stores a story or its links change (an issuer or Library
    identity edited), and each hour (stories age out of the seven-day window)."""
    digest, published = _publication_inputs(sources)
    stories: int | str | None = None
    links: list[Any] = []
    if sources.signal_root is not None and (sources.signal_root / "signal" / "signal.db").is_file():
        try:
            with closing(signal_store.open_db(sources.signal_root)) as db:
                stories = db.execute("SELECT MAX(id) FROM stories").fetchone()[0]
                links = [dataclasses.astuple(one) for one in issuers.every(db)]
        except (sqlite3.Error, OSError, StoreError) as error:
            # Documented fail-open: the outage is a fingerprint value, so the pass still runs and
            # recovery changes it. The pass's own read logs the failure once per streak.
            _LOGGER.debug("The Signal store could not be read for the fingerprint: %r", error)
            stories, links = SIGNAL_UNREADABLE, []
    library = _library_links(sources)
    projection: str | tuple[int, int, int] = "missing"
    if (path := sources.signal_projection_path) is not None:
        try:
            info = path.lstat()
            if not stat.S_ISLNK(info.st_mode):
                projection = info.st_mtime_ns, info.st_size, info.st_ino
        except OSError as error:
            if not isinstance(error, (FileNotFoundError, NotADirectoryError)):
                _LOGGER.debug("The Signal projection could not be stated: %r", error)
                projection = "unreadable"
    return fingerprint(
        digest,
        published,
        _market_read_at(sources),
        _catalog_version(sources),
        stories,
        sources.watchlists.revision() if sources.watchlists is not None else None,
        sources.portfolios() if sources.portfolios is not None else None,
        projection,
        links=[links, library],
        hour=datetime.now(UTC).strftime("%Y%m%d%H"),
    )


@contextmanager
def notifications(
    store: store_mod.Store, sources: Sources, **options: Unpack[screens_v2_eval.Options]
) -> Iterator[Evaluator]:
    """Run the evaluator on its own thread for the length of the block."""
    evaluator = Evaluator(store, lambda: probe(sources), lambda: inputs(sources), **options)
    evaluator.start()
    try:
        yield evaluator
    finally:
        evaluator.close()


# ---------------------------------------------------------------- HTTP


def _signed_in(account: account_store.Account | None) -> account_store.Account:
    if account is None or account.disabled:
        raise http_base.refuse(401, "Sign in first.")
    return account


def _guard(call: Callable[[], Any], context: str) -> Any:
    try:
        return call()
    except store_mod.AccessUnavailable:
        _LOGGER.warning("screen access check unavailable: %s", context)
        raise http_base.refuse(503, "Screen access could not be checked; try again.") from None
    except store_mod.ScreenError as error:
        raise http_base.refuse(400, str(error)) from None
    except store_mod.Forbidden as error:
        raise http_base.refuse(403, str(error)) from None
    except store_mod.Missing as error:
        raise http_base.refuse(404, str(error)) from None
    except store_mod.V2SchemaRequired:
        raise http_base.refuse(409, "v2_screen_requires_schema_2") from None
    except store_mod.RevisionConflict as error:
        raise http_base.refuse(409, str(error)) from None


def _now() -> datetime:
    return datetime.now(UTC)


def level_fields() -> frozenset[str]:
    """The ids a notification level may name (R17-2, R17-23): the typed Coverage data fields that
    hold a number. Not `dm`, `spread` or `yield` (market measures, which no level reads), not a
    text or date field and not a chart id."""
    return frozenset(
        coverage_typed.field_id(module, base)
        for module, fields in coverage_typed.MODULE_FIELDS.items()
        for base, family in fields.items()
        if family not in coverage_typed.TEXT_UNITS
    )


def _project_v1(screen: Mapping[str, Any]) -> dict[str, Any]:
    projected = screens_v2.project_v1(screen)
    if screen.get("schemaVersion") == 2:
        notify = projected.get("notify")
        levels = notify.get("levels", []) if isinstance(notify, Mapping) else []
        if any(level.get("field") not in level_fields() for level in levels):
            raise store_mod.ScreenError("v2_screen_requires_schema_2")
    return projected


def _check_levels(body: Any) -> None:
    """400 for a level on an id that is not a numeric typed field; other faults are the store's."""
    levels = _guard(lambda: store_mod.validate(body), "validate screen")["notify"]["levels"]
    allowed = level_fields()
    for level in levels:
        if level["field"] not in allowed:
            raise http_base.refuse(400, "a level takes a numeric Coverage data field id")


def _spec_error(status: int, code: str, message: str) -> http_base.Reply:
    """The Coverage workbench error envelope (spec 2026-12-05-coverage-workbench.md)."""
    return http_base.Reply(status, {"error": code, "message": message})


def _authorize_query(
    store: store_mod.Store,
    account: account_store.Account,
    selectors: tuple[Mapping[str, Any], Mapping[str, Any]],
) -> None:
    scope, reference = selectors
    try:
        store.authorize_query(account.id, scope, reference)
    except store_mod.AccessUnavailable:
        _LOGGER.warning("screen query access check unavailable for account %s", account.id)
        raise http_base.refuse(503, "Screen access could not be checked; try again.") from None
    except AuthzDenied as error:
        message = "no such screen" if error.status == 404 else error.message
        raise http_base.refuse(error.status, message) from None


def _spec_guard(call: Callable[[], Any], context: str) -> Any:
    """Translate schema-2 validation and Store failures to the workbench error envelope."""
    try:
        return call()
    except store_mod.AccessUnavailable:
        _LOGGER.warning("screen access check unavailable: %s", context)
        raise _spec_error(
            503, "access_unavailable", "Screen access could not be checked; try again."
        ) from None
    except AuthzDenied as error:
        code = "not_found" if error.status == 404 else "forbidden"
        raise _spec_error(error.status, code, error.message) from None
    except store_mod.ScreenError as error:
        raise _spec_error(400, "invalid_screen", str(error)) from None
    except store_mod.Forbidden as error:
        raise _spec_error(403, "forbidden", str(error)) from None
    except store_mod.Missing as error:
        raise _spec_error(404, "not_found", str(error)) from None
    except store_mod.RevisionConflict as error:
        reply = _spec_error(409, "revision_conflict", str(error))
        if error.current is not None:
            reply.body["currentRevision"] = error.current
        raise reply from None


def _check_v2_levels(body: Mapping[str, Any]) -> None:
    """Accept native alert measures and numeric legacy ids; the store checks the shape."""
    notify = body.get("notify")
    levels = notify.get("levels") if isinstance(notify, Mapping) else None
    if not isinstance(levels, list):
        return
    allowed = level_fields()
    for level in levels:
        field = level.get("field") if isinstance(level, Mapping) else None
        if not isinstance(field, str) or field in _V2_LEVEL_FIELDS:
            continue
        try:
            valid = screens_v2.legacy_field(field) in allowed
        except store_mod.ScreenError:
            valid = False  # No usable legacy field to evaluate a level against.
        if not valid:
            raise _spec_error(
                400, "invalid_screen", "a level takes a numeric Coverage data field id"
            )


_LEGACY_SAVE_CREATE_KEYS = frozenset(
    {"createOperationId", "copiedFromId", "copiedFromRevisionToken", "displayedView"}
)


def _put_v2(
    handler: http_base.Handler,
    store: store_mod.Store,
    account: account_store.Account,
    screen_id: str,
) -> http_base.Reply:
    body, save = _save_body(handler, create=False)
    _spec_guard(lambda: _check_v2_levels(body), "check levels")
    if save is None:
        record = {key: value for key, value in body.items() if key != "revision"}
        expected_revision: Any = body.get("revision")
    else:
        record, expected_revision = body, None
    done = _spec_guard(
        lambda: store.update(
            account.id,
            admin=account.profile_type == "admin",
            screen_id=screen_id,
            record=record,
            now=_now(),
            schema=2,
            expected_revision=expected_revision,
            save=save,
        ),
        f"PUT screens/{screen_id} (schema 2)",
    )
    _confirm_save(handler, store, screen_id, save)
    return http_base.Reply(200, done)


def _schema_2(handler: http_base.Handler, url: SplitResult) -> bool:
    """Negotiate v2 for collection GET/POST and individual GET/PUT routes."""
    screen_route = url.path == PREFIX or url.path.startswith(PREFIX + "/")
    if not screen_route:
        if url.query or url.fragment:
            raise http_base.refuse(400, "Invalid request.")
        return False
    raw_headers = getattr(handler, "headers", None)
    get_all = getattr(raw_headers, "get_all", None)
    if callable(get_all):
        headers = get_all("X-Coverage-Schema") or []
    elif isinstance(raw_headers, Mapping):
        headers = [
            value for key, value in raw_headers.items() if key.lower() == "x-coverage-schema"
        ]
    else:
        headers = []
    if url.fragment or url.query not in ("", "schema=2") or headers not in ([], ["2"]):
        raise http_base.refuse(400, "Invalid request.")
    negotiated = bool(url.query) or bool(headers)
    allowed = {"GET", "POST"} if url.path == PREFIX else {"GET", "PUT", "DELETE"}
    if negotiated and handler.command not in allowed:
        raise http_base.refuse(400, "Invalid request.")
    return negotiated


def _selectors(screen: Mapping[str, Any]) -> tuple[Mapping[str, Any], Mapping[str, Any]]:
    if screen.get("schemaVersion") == 2:
        return screen["scope"], screen["recommendationReference"]
    return {"kind": "all"}, {"kind": "none"}


def _v1_listing(
    store: store_mod.Store,
    account: account_store.Account,
) -> tuple[list[dict[str, Any]], int]:
    return store.listing_v1_with_omitted(account.id, project_v1=_project_v1)


def _collection_reply(
    handler: http_base.Handler, store: store_mod.Store, request: _ScreenRequest
) -> http_base.Reply:
    if handler.command == "GET":
        if request.v2:
            listed = []
            for screen in store.listing_v2(request.account.id):
                try:
                    _authorize_query(store, request.account, _selectors(screen))
                except http_base.Reply as error:
                    if error.status in (403, 404):
                        continue
                    if error.status == 503:
                        raise _spec_error(
                            503,
                            "access_unavailable",
                            "Screen access could not be checked; try again.",
                        ) from None
                    raise
                listed.append(screen)
            _selection_capabilities(handler, store, request.account.id, listed)
            reply_body: dict[str, Any] = {"screens": listed}
            if AUTHORITY_ENV in os.environ:
                reply_body["saveAuthority"] = True
            return http_base.Reply(200, reply_body)
        screens, omitted = _v1_listing(store, request.account)
        _selection_capabilities(handler, store, request.account.id, screens)
        body: dict[str, Any] = {"screens": screens}
        if omitted:
            body["omittedV2Only"] = omitted
        if AUTHORITY_ENV in os.environ:
            body["saveAuthority"] = True
        return http_base.Reply(200, body)
    if handler.command == "POST":
        return _create_screen(handler, store, request)
    raise http_base.Reply(405, {"error": "Method not allowed."}, {"Allow": "GET, POST"})


def _selection_capabilities(
    handler: http_base.Handler, store: store_mod.Store, actor: int, listed: list[dict[str, Any]]
) -> None:
    routes = getattr(handler, "_routes", None)
    folder = getattr(routes, "host_private_dir", None)
    eligible = [screen for screen in listed if "revisionToken" in screen]
    if not isinstance(folder, Path) or not eligible or not (folder / HOST_PRIVATE_FILE).exists():
        return
    try:
        root = getattr(getattr(handler, "_layout", None), "root", None)
        catalog = getattr(routes, "shared_catalog_dir", None)
        outside = tuple(
            p for p in (store.save_journal.folder, folder, root, catalog) if isinstance(p, Path)
        )
        with closing(open_host_private(folder, shared_root=root)) as db:
            if not iq_workspace_flags(db, actor)[2]:
                return
            auth = read_authority(outside=outside)
            selections = SelectionStore(db, auth, lambda *_: None)
            issued = selections.capabilities(actor, "create", [screen["id"] for screen in eligible])
            for screen in eligible:
                screen["selectionCreateOperationId"] = issued[screen["id"]]
    except (StorageError, OSError, sqlite3.Error):
        raise _spec_error(
            409, "library_unavailable", "The library cannot be read right now."
        ) from None


def _save_body(
    handler: http_base.Handler, *, create: bool
) -> tuple[dict[str, Any], SaveInput | None]:
    body = handler.json_body(_MAX_BODY)
    if not isinstance(body, dict):
        raise _spec_error(400, "invalid_screen", "Send a JSON object.")
    if AUTHORITY_ENV in os.environ:
        return SaveInput.split(body, create=create)
    if create:
        if _LEGACY_SAVE_CREATE_KEYS & body.keys():
            return SaveInput.split(body, create=True)
        return body, None
    if "expectedSourceRevision" in body:
        return SaveInput.split(body, create=False)
    return body, None


def _create_screen(
    handler: http_base.Handler, store: store_mod.Store, request: _ScreenRequest
) -> http_base.Reply:
    account = request.account
    body, save = _save_body(handler, create=True)
    if request.v2:
        _spec_guard(lambda: _check_v2_levels(body), "check levels")
        created = _spec_guard(
            lambda: store.create(
                account.id,
                admin=account.profile_type == "admin",
                record=body,
                now=_now(),
                schema=2,
                save=save,
            ),
            "POST screens (schema 2)",
        )
        _confirm_save(handler, store, created["id"], save)
        return http_base.Reply(200, created)
    _check_levels(body)
    created = _guard(
        lambda: store.create(
            account.id, admin=account.profile_type == "admin", record=body, now=_now(), save=save
        ),
        "POST screens",
    )
    _confirm_save(handler, store, created["id"], save)
    return http_base.Reply(200, created)


def _attached_app(
    handler: http_base.Handler,
    store: store_mod.Store,
    actor: account_store.Account,
    screen_id: str,
    expected_owner: int,
) -> dict[str, object] | None:
    unavailable: dict[str, object] = {"status": "unavailable"}
    try:
        if store.get_app_ref(screen_id) is None:
            return None
        routes = getattr(handler, "_routes", None)
        host = getattr(routes, "host_private_dir", None)
        if not isinstance(host, Path) or getattr(routes, "preview", False):
            return unavailable
        root = getattr(getattr(handler, "_layout", None), "root", None)
        catalog = getattr(routes, "shared_catalog_dir", None)
        outside = tuple(
            p for p in (store.save_journal.folder, host, root, catalog) if isinstance(p, Path)
        )
        authority = read_authority(outside=outside)
        with closing(open_host_private(host, shared_root=root, read_only=True)) as db:
            return app_store.resolve_screen_app_ref(
                db,
                store,
                screen_id,
                expected_owner=expected_owner,
                accounts_dir=store.save_journal.folder,
                actor=actor,
                authority=authority,
                now=authority.now,
            )
    except (app_store.AppError, StorageError, sqlite3.Error, OSError) as error:
        _LOGGER.warning("Screen app attachment unavailable (%s)", type(error).__name__)
        return unavailable


def _individual_reply(
    handler: http_base.Handler,
    store: store_mod.Store,
    request: _ScreenRequest,
    screen_id: str,
) -> http_base.Reply:
    account = request.account
    admin = account.profile_type == "admin"
    if not screen_id.isalnum() or len(screen_id) > 64:
        raise http_base.refuse(404, "no such screen")
    if handler.command == "GET":
        found = _get_screen(store, request, screen_id)
        attachment = _attached_app(handler, store, account, screen_id, found["owner"])
        if attachment is not None:
            found["attachedApp"] = attachment
        return http_base.Reply(200, found)
    if handler.command == "PUT":
        updated = _update_screen(handler, store, request, screen_id, admin)
        return http_base.Reply(200, updated)
    if handler.command == "DELETE":
        _guard(lambda: store.delete(account.id, screen_id), f"DELETE screens/{screen_id}")
        return http_base.Reply(200, {"deleted": screen_id})
    raise http_base.Reply(405, {"error": "Method not allowed."}, {"Allow": "GET, PUT, DELETE"})


def _get_screen(store: store_mod.Store, request: _ScreenRequest, screen_id: str) -> dict[str, Any]:
    account = request.account
    if request.v2:
        found = _guard(
            lambda: store.get(account.id, screen_id, schema=2),
            f"GET screens/{screen_id} (schema 2)",
        )
        _authorize_query(store, account, _selectors(found))
        return cast(dict[str, Any], found)
    return cast(
        dict[str, Any],
        _guard(
            lambda: store.get(account.id, screen_id, project_v1=_project_v1),
            f"GET screens/{screen_id}",
        ),
    )


def _update_screen(
    handler: http_base.Handler,
    store: store_mod.Store,
    request: _ScreenRequest,
    screen_id: str,
    admin: bool,
) -> dict[str, Any]:
    account = request.account
    if request.v2:
        return cast(dict[str, Any], _put_v2(handler, store, account, screen_id).body)
    body, save = _save_body(handler, create=False)
    _check_levels(body)
    updated = cast(
        dict[str, Any],
        _guard(
            lambda: store.update(
                account.id,
                admin=admin,
                screen_id=screen_id,
                record=body,
                now=_now(),
                project_v1=_project_v1,
                save=save,
            ),
            f"PUT screens/{screen_id}",
        ),
    )

    _confirm_save(handler, store, screen_id, save)
    return updated


def _confirm_save(
    handler: http_base.Handler, store: store_mod.Store, key: str, save: SaveInput | None
) -> None:
    if save is None:
        return
    routes = getattr(handler, "_routes", None)
    folder = getattr(routes, "host_private_dir", None)
    root = getattr(getattr(handler, "_layout", None), "root", None)
    catalog = getattr(routes, "shared_catalog_dir", None)
    outside = (catalog,) if isinstance(catalog, Path) else ()
    target = ConfirmTarget(folder, root, outside)
    store.save_journal.confirm(store._write, target, key, save.operation)


def _screens_reply(
    handler: http_base.Handler,
    path: str,
    store: store_mod.Store,
    request: _ScreenRequest,
) -> http_base.Reply:
    if path == PREFIX:
        return _collection_reply(handler, store, request)
    if path == PREFIX + "/save-capability":
        if handler.command != "POST":
            raise http_base.Reply(405, {"error": "Method not allowed."}, {"Allow": "POST"})
        return http_base.Reply(200, store.save_capability(request.account.id))
    screen_id = path[len(PREFIX) + 1 :]
    return _individual_reply(handler, store, request, screen_id)


def _read_ids(body: Any) -> list[int] | None:
    if not isinstance(body, dict) or set(body) not in ({"ids"}, {"all"}):
        raise http_base.refuse(400, 'Send {"ids": [...]} or {"all": true}.')
    if "all" in body:
        if body["all"] is not True:
            raise http_base.refuse(400, 'Send {"all": true}.')
        return None
    ids = body["ids"]
    if not isinstance(ids, list) or len(ids) > 500 or any(type(i) is not int for i in ids):
        raise http_base.refuse(400, "ids must be a list of at most 500 integers.")
    return ids


def reply(
    handler: http_base.Handler,
    url: SplitResult,
    store: store_mod.Store | None,
    account: account_store.Account | Principal | None,
) -> http_base.Reply | None:
    """The saved-screen and notification routes; None for any other path."""
    path = url.path
    mine = path == PREFIX or path.startswith(PREFIX + "/") or path in (NOTIFICATIONS, READ)
    if not mine:
        return None
    if store is None:
        raise http_base.refuse(404, "Saved screens are unavailable here.")
    principal = account if isinstance(account, Principal) else None
    person = _signed_in(
        principal.account
        if principal
        else account
        if isinstance(account, account_store.Account)
        else None
    )
    v2 = _schema_2(handler, url)
    if path == NOTIFICATIONS:
        if handler.command != "GET":
            raise http_base.Reply(405, {"error": "Method not allowed."}, {"Allow": "GET"})
        held = store.notifications(person.id)
        return http_base.Reply(
            200, {"notifications": held, "unread": sum(not n["read"] for n in held)}
        )
    if path == READ:
        if handler.command != "POST":
            raise http_base.Reply(405, {"error": "Method not allowed."}, {"Allow": "POST"})
        changed = store.mark_read(person.id, _read_ids(handler.json_body(_MAX_BODY)))
        return http_base.Reply(200, {"marked": changed})
    request = _ScreenRequest(person, v2)
    try:
        return _screens_reply(handler, path, store, request)
    except SaveConflict as error:
        raise _spec_error(409, "revision_conflict", str(error)) from None
    except AuthorityUnavailableError as error:
        raise _spec_error(409, "library_unavailable", str(error)) from None


# ---------------------------------------------------------------- Signal links (admin)


def library_issuers(
    identities: Sequence[Any],
    details: Mapping[str, str] | None = None,
    runs: Mapping[str, tuple[str, str]] | None = None,
) -> list[issuers.LibraryIssuer]:
    """Library issuers for linking from `market.issuer_identities(publication, None)`; `details`
    (`library_details`) says by key which run each stands for, and `runs` (`library_runs`) the
    same run's pathway id and date apart."""
    return [
        issuers.LibraryIssuer(
            i.key,
            i.name,
            i.cik,
            i.ticker,
            tuple(i.aliases),
            (details or {}).get(i.key, ""),
            *(runs or {}).get(i.key, ("", "")),
        )
        for i in identities
    ]


def library_runs(publication: Mapping[str, Any] | None) -> dict[str, tuple[str, str]]:
    """For each Library key, the (pathway id, as-of date) of its latest published run; the date
    is empty where the catalogue has none, and the pathway reads "pathway not recorded"."""
    if publication is None:
        return {}
    by_folder = {row["folder"]: row for row in publication["workspace"]["runs"].values()}
    latest: dict[str, tuple[str, str]] = {}
    for entry in publication["catalogue"]["real"]:
        record = by_folder.get(entry["id"])
        if record is None:
            continue
        key = record.get("issuerKey") or record["folder"]
        date = str(entry.get("date") or "")
        if key not in latest or date > latest[key][0]:
            latest[key] = (date, str(record.get("pathway") or "pathway not recorded"))
    return {key: (pathway, date) for key, (date, pathway) in latest.items()}


def library_details(publication: Mapping[str, Any] | None) -> dict[str, str]:
    """For each Library key, `pathway, as of date` of its latest published run: what tells two
    issuers of one name apart in the Admin's link choices."""
    return {
        key: f"{pathway}, as of {date}" if date else pathway
        for key, (pathway, date) in library_runs(publication).items()
    }


def library_choices(held: Sequence[issuers.LibraryIssuer]) -> list[dict[str, str]]:
    """The Admin's Library issuers to link to, by name; two of one name carry their key and run
    detail so they can be told apart."""
    names = [one.name.casefold() for one in held]
    return [
        {"key": one.key, "name": one.name}
        | ({"pathway": one.pathway} if one.pathway else {})
        | ({"asOf": one.as_of} if one.as_of else {})
        | (
            {"detail": ", ".join(p for p in (one.key, one.detail) if p)}
            if names.count(one.name.casefold()) > 1
            else {}
        )
        for one in sorted(held, key=lambda one: one.name.casefold())
    ]


def signal_news(
    signal_root: Path | None, library: Sequence[issuers.LibraryIssuer], now: datetime
) -> dict[str, Any] | None:
    """News by Library key from Signal's store; None where Signal holds no store (preview)."""
    if signal_root is None or not (signal_root / "signal" / "signal.db").is_file():
        return None
    with closing(signal_store.open_db(signal_root)) as db:
        return issuer_view.news_by_library_key(db, now, library)


def links_reply(
    handler: http_base.Handler,
    url: SplitResult,
    account: account_store.Account | None,
    signal_root: Path | None,
    library: Callable[[], Sequence[issuers.LibraryIssuer]],
    **options: Unpack[_Links],
) -> http_base.Reply | None:
    """`/connected/signal-links`: GET the linked and unmatched Signal issuers (Admin); POST
    ``{"issuer": id, "libraryKey": key | null}`` to link or unlink one."""
    if url.path not in (LINKS, LINKED):
        return None
    if signal_root is None or not (signal_root / "signal" / "signal.db").is_file():
        raise http_base.refuse(404, "Signal is unavailable here.")
    person = _signed_in(account)
    if url.path == LINKED:
        return _linked_reply(handler, url, signal_root, library)
    if person.profile_type != "admin":
        raise http_base.refuse(403, "Only an Admin can link Signal issuers.")
    if url.query or url.fragment:
        raise http_base.refuse(400, "Invalid request.")
    if handler.command not in {"GET", "POST"}:
        raise http_base.Reply(405, {"error": "Method not allowed."}, {"Allow": "GET, POST"})
    held = list(library())
    with closing(signal_store.open_db(signal_root)) as db:
        if handler.command == "POST":
            _write_link(db, handler.json_body(_MAX_BODY), held)
        listed = issuers.every(db)
    if handler.command == "POST" and (refresh := options.get("on_link_change")) is not None:
        refresh()
    once = {one.key: one for one in reversed(held)}  # a key held by several runs, once
    via: dict[str, str | None] = {}
    linked = []
    for one in listed:
        key = issuers.link_key(one, held)
        if key is not None:
            how = "explicit" if one.library_key is not None else "automatic"
            linked.append({"id": one.id, "name": one.name, "libraryKey": key, "how": how})
            via[str(one.id)] = issuers.link_via(one, held)
    return http_base.Reply(
        200,
        {
            "linked": linked,
            # How each link was made, by Signal issuer id: explicit, CIK, ticker or name.
            "via": via,
            "unmatched": [
                {
                    "id": one.id,
                    "name": one.name,
                    "aliases": list(one.aliases),
                    "cik": one.cik,
                    "why": issuers.unmatched_reason(one, held),
                }
                for one in issuers.unmatched(listed, held)
            ],
            "library": library_choices(list(once.values())),
        },
    )


def _linked_reply(
    handler: http_base.Handler,
    url: SplitResult,
    signal_root: Path,
    library: Callable[[], Sequence[issuers.LibraryIssuer]],
) -> http_base.Reply:
    """`/connected/signal-linked`: any signed-in account reads which Library key each linked Signal
    issuer reaches (explicit or automatic), so Signal can show the Library's report beside it."""
    if url.query or url.fragment:
        raise http_base.refuse(400, "Invalid request.")
    if handler.command != "GET":
        raise http_base.Reply(405, {"error": "Method not allowed."}, {"Allow": "GET"})
    held = list(library())
    with closing(signal_store.open_db(signal_root)) as db:
        listed = issuers.every(db)
    found = [(one, issuers.link_key(one, held)) for one in listed]
    return http_base.Reply(
        200,
        {
            "linked": [
                {"name": one.name, "libraryKey": key} for one, key in found if key is not None
            ]
        },
    )


def _unlink(db: sqlite3.Connection, current: issuers.Issuer, held: Sequence[Any]) -> None:
    """Clear an explicit link; where an automatic link (CIK, ticker, name) would then apply, store
    the "not linked" override so it does not."""
    if current.library_key == issuers.UNLINKED:
        raise http_base.refuse(409, "This issuer is already unlinked.")
    bare = dataclasses.replace(current, library_key=None)
    if issuers.link_key(bare, held) is not None:
        issuers.unlink(db, current.id)
    elif current.library_key is not None:
        issuers.set_library_key(db, current.id, None)
    else:
        raise http_base.refuse(409, "This issuer has no link to remove.")


def _write_link(db: sqlite3.Connection, body: Any, held: Sequence[issuers.LibraryIssuer]) -> None:
    if not isinstance(body, dict) or set(body) != {"issuer", "libraryKey"}:
        raise http_base.refuse(400, 'Send {"issuer": id, "libraryKey": key or null}.')
    issuer_id, key = body["issuer"], body["libraryKey"]
    if type(issuer_id) is not int or not (key is None or isinstance(key, str)):
        raise http_base.refuse(400, "issuer must be an id and libraryKey text or null.")
    try:
        current = issuers.get(db, issuer_id)
        if key is None:
            _unlink(db, current, held)
            return
        if key not in {one.key for one in held}:
            raise http_base.refuse(400, "That is not a Library issuer.")
        issuers.set_library_key(db, issuer_id, key)
    except signal_store.Missing:
        raise http_base.refuse(404, "no such Signal issuer") from None
    except signal_store.StoreError as error:
        raise http_base.refuse(400, str(error)) from None
