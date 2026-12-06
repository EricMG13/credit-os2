"""Background evaluation from one authorized, unpaged Coverage snapshot."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from functools import partial
from typing import TypedDict, cast

from deploy_workflow.accounts import screens as store_mod
from deploy_workflow.accounts import screens_v2
from deploy_workflow.accounts.store import Account
from deploy_workflow.accounts.watchlists import Missing

from .. import screens
from ..failure_streak import FailureStreak
from . import query_engine as qe
from .authz import AuthzDenied, Principal
from .query_engine import Row
from .service import CoverageService
from .service_projections import project_rows
from .snapshot_store import SnapshotEntry, SnapshotExpired

_LOGGER = logging.getLogger("react_frontend.screens")
_DATA_ERRORS = (ValueError, TypeError, AttributeError, ArithmeticError, LookupError)
_ERRORS = (*_DATA_ERRORS, OSError, sqlite3.Error, RuntimeError, SnapshotExpired)
_MARKET = {"completeness.market", "maturity", "asset_class"}
_SIGNAL = {"completeness.signal", "completeness.signal_7d"}
type Cell = tuple[Decimal, str]
type Build = Callable[[], tuple[Row | None, Row | None]]
type Result = tuple[Row, list[dict[str, str]], store_mod.MarketMarks | None]


class Options(TypedDict, total=False):
    v2_service: CoverageService | None
    account_lookup: Callable[[int], Account | None]
    local_user_id: int | None


@dataclass
class _Tick:
    legacy: Build
    marks: store_mod.MarketMarks
    now: datetime
    entries: dict[Principal, str | Exception] = field(default_factory=dict)

    def entry(self, service: CoverageService, principal: Principal) -> SnapshotEntry:
        cached = self.entries.get(principal)
        if isinstance(cached, Exception):
            raise cached
        if isinstance(cached, str) and (entry := service._live(cached)) is not None:
            return entry
        if principal not in self.entries and len(self.entries) == service.ring.max_entries:
            del self.entries[next(iter(self.entries))]
        try:
            entry = service._resolve_entry(principal, None)
        except _ERRORS as error:
            self.entries[principal] = error
            raise
        self.entries[principal] = entry.revision
        return entry


def _log_skip(screen_id: str, reason: str, told: dict[str, str]) -> None:
    if told.get(screen_id) != reason:
        _LOGGER.info("Screen %s was not evaluated: %s.", screen_id, reason)
        told[screen_id] = reason


def _leaves(node: Row) -> Iterator[Row]:
    if "field" in node:
        yield node
    for child in node.get("children", [node["child"]] if "child" in node else ()):
        yield from _leaves(child)


def _market_field(field: str) -> bool:
    name = field.removeprefix("legacy:")
    return field.startswith(("rv.", "rating.")) or name in screens.MARKET_MEASURES


def _outage(screen: Row, fields: set[str], meta: Row, watchlist: Row | None) -> str | None:
    if meta.get("publicationLoaded") is False:
        return "publication unavailable"
    fields = fields | {level["field"] for level in screen["notify"]["levels"]}
    if not meta.get("rvLoaded") and (
        fields & _MARKET
        or any(_market_field(f) or f.startswith("taxonomy.") for f in fields)
        or screen["scope"]["kind"] == "sector"
        or screen.get("subView") == "instruments"
        or (watchlist or {}).get("kind") == "instruments"
    ):
        return "it needs market data and no market read is available"
    needs_news = fields & _SIGNAL or screen["notify"]["news"]
    if needs_news and meta.get("signalState") not in ("ok", "empty"):
        return "it needs Signal news and the projection is unavailable"
    return None


def _cell(row: Row, field: str, period: str | None, legacy: screens._Reply | None) -> Cell | None:
    if legacy and qe.legacy_field(field):
        return legacy.alert_cell(field, _key(row))
    value = qe._number(qe._field(row, field, period))
    unit = qe.alert_unit(row, field, period)
    return (value, unit) if value is not None and unit is not None else None


def _stories(item: Row) -> list[Row]:
    return cast(list[Row], item.get("recent", item.get("items", item.get("stories", []))))


def _crossing(level: Row, key: str, state: Row, before: Row) -> str | None:
    field, op, line = level["field"], level["op"], Decimal(level["level"])
    alias = screens_v2._LEGACY_FIELDS.get(field, field.removeprefix("legacy:"))
    values, units = before.get("values", {}), before.get("units", {})
    value = state["values"][field].get(key)
    prior = values.get(field, values.get(alias, {})).get(key)
    if isinstance(prior, str):
        prior = prior.replace(",", ""), units.get(field, units.get(alias, {})).get(key)
    if not isinstance(prior, (list, tuple)) or len(prior) < 2:
        return None
    if value is None or prior[1] != value[1]:
        return None
    periods = before.get("periods", {})
    current = state.get("periods", {}).get(key)
    if field.startswith("cp1.ratio.") and key in periods and current != periods[key]:
        return None
    if qe.legacy_field(field) and state.get("group") != before.get("group"):
        return None
    crossed = screens._side(op, Decimal(value[0]), line)
    if crossed and not screens._side(op, Decimal(prior[0]), line):
        suffix = screens._unit_suffix(value[1])
        return f"{field} {value[0]}{suffix}, crossed {op} {level['level']}{suffix}"
    return None


def _notes(screen: Row, state: Row, before: Row, news: Row) -> Iterator[dict[str, str]]:
    members, prior = set(state["members"]), set(before["members"])
    names, notify = before.get("names", {}) | state.get("names", {}), screen["notify"]

    def note(kind: str, key: str, message: str) -> dict[str, str]:
        return {"kind": kind, "issuer": key, "issuerName": names.get(key, key), "message": message}

    if notify["membership"]:
        for kind, keys in (("entered", members - prior), ("left", prior - members)):
            for key in sorted(keys):
                yield note(kind, key, f"{names.get(key, key)} {kind} {screen['name']}")
    for key in sorted(members | prior):
        for level in notify["levels"]:
            if message := _crossing(level, key, state, before):
                yield note("level", key, message)
    if notify["news"]:
        old = before.get("stories", {})
        for key in sorted(members & old.keys()):
            stories = {s["id"]: s["headline"] for s in _stories(news.get(key, {}))}
            for story_id in sorted(stories.keys() - set(old[key])):
                message = f"{names[key]} has a new Signal story: {stories[story_id]}"
                yield note("story", key, message)


def _key(row: Row) -> str:
    return cast(str, row.get("issuerKey", row["key"]))


def _level_rows(screen: Row, rows: Iterable[Row]) -> Iterator[Row]:
    ref, instruments = screen["recommendationReference"], screen["subView"] == "instruments"
    filters = _leaves(screen["filter"])
    market_filter = any(_market_field(leaf["field"]) for leaf in filters)
    market_level = any(_market_field(level["field"]) for level in screen["notify"]["levels"])
    use_market = market_filter or market_level
    for row in rows:
        legs = row.get("instruments", row.get("tranches"))
        yield from project_rows((row,), ref, instruments or bool(legs and use_market))


def _state(screen: Row, rows: Iterable[Row], news: Row, legacy: screens._Reply | None) -> Row:
    node, group = screen["filter"], screen["period"].get("groupId", "").replace("/", ":", 1)
    if node.get("children") == []:
        node = None
    legacy_fields = set()
    if node and legacy:
        for leaf in _leaves(node):  # the stored screen schema already validates the tree
            qe._check_leaf(leaf, leaf["op"], legacy=True)
            if qe.legacy_field(leaf["field"]):
                legacy_fields.add(leaf["field"])
    else:
        qe.validate_query_spec({"filter": node})
    levels = screen["notify"]["levels"]
    values: dict[str, dict[str, list[str] | None]] = {level["field"]: {} for level in levels}
    names, periods = {}, {}
    for row in _level_rows(screen, rows):
        key = _key(row)
        ratios = row.get("ratios") or (row.get("cp1") or {}).get("ratios") or {}
        latest = row.get("latestPeriod")
        period = group or latest or (next(reversed(ratios)) if ratios else None)
        lookup_period = period if ratios or (group and group != latest) else None
        cells = {
            field: {"value": cell[0], "unit": cell[1]}
            for field in legacy_fields
            if legacy and (cell := legacy.alert_cell(field, key)) is not None
        }
        signal_7d = bool(news.get(key, {}).get("count7d"))
        complete = dict(row.get("completeness", {}), signal_7d=signal_7d)
        match_key = row["key"] if screen["subView"] == "instruments" else key
        view = dict(row, key=match_key, completeness=complete, **cells)
        periods[key] = period
        if node is None or qe._matches(view, node, lookup_period):
            names[key] = row["name"]
        elif "issuerKey" in row:
            continue
        for metric, found in values.items():
            if (cell := _cell(row, metric, lookup_period, legacy)) is not None:
                current = [str(cell[0]), cell[1]]
                found[key] = current if found.get(key, current) == current else None
    stories = {key: sorted({s["id"] for s in _stories(news[key])}) for key in news.keys() & periods}
    state = {"names": names, "values": values, "periods": periods}
    legacy_group = legacy.group if legacy else None
    return dict(state, members=sorted(names), group=legacy_group, stories=stories)


@dataclass
class EvaluationPass:
    service: CoverageService
    lookup: Callable[[int], Account | None]
    local_user_id: int | None
    _v2_checked: dict[str, int] = field(default_factory=dict, init=False)
    attempts: dict[str, tuple[int, int]] = field(default_factory=dict, init=False)

    def _evaluate(self, item: Row, tick: _Tick, told: dict[str, str]) -> Result | None:
        screen = item["screen"]
        if screen.get("schemaVersion") != 2:
            return screens._evaluate_legacy_item(item, tick, told)
        owner = self.lookup(item["owner"])
        if owner is None:
            raise AuthzDenied(403, "Alert paused: owner is missing")
        local = owner.id == self.local_user_id
        principal = Principal(owner, "local_user" if local else "account", background=True)
        scope, ref = screen["scope"], screen["recommendationReference"]
        authorize = partial(self.service.authorizer.background_watchlists, principal, scope, ref)
        lists = authorize()
        entry = tick.entry(self.service, principal)
        fields = {leaf["field"] for leaf in _leaves(screen["filter"])}
        watchlist = lists.get(scope.get("watchlistId"))
        if reason := _outage(screen, fields, entry.payload, watchlist):
            _log_skip(screen["id"], reason, told)
            return None
        news = {}
        if screen["notify"]["news"] or fields & _SIGNAL:
            news = entry.payload.get("signalStories", entry.payload.get("news", {}))
        legacy_filter = bool(screen.get("trend") or any(map(qe.legacy_field, fields)))
        if legacy_filter and screens_v2.is_v1_representable(screen):
            found = screens._evaluate_legacy_item(item, tick, told, news)
        else:
            rows = self.service._rows(principal, entry, scope, watchlist)
            found = _native(item, tick, news, rows, legacy_filter)
        if found is not None:
            if lists and authorize() != lists:
                raise AuthzDenied(403, "Alert paused: watchlist changed during evaluation")
            self.service._check_live(entry)
        return found

    def run(
        self,
        store: store_mod.Store,
        tick: _Tick,
        streaks: dict[str, FailureStreak],
        told: dict[str, str],
        listed: Iterable[Row],
    ) -> int:
        stored = 0
        for item in listed:
            screen_id, revision = item["screen"]["id"], item["revision"]
            prior_revision, count = self.attempts.get(screen_id, (revision, 0))
            count = count if revision == prior_revision else 0
            if self._v2_checked.get(screen_id) == revision or count >= 3:
                continue
            streak = streaks.setdefault(screen_id, FailureStreak(_LOGGER))
            try:
                if (found := self._evaluate(item, tick, told)) is None:
                    continue
                state, notes, marks = found
                expected = item["raw_baseline"]
                if not store.record_evaluation(
                    screen_id, revision, state, notes, tick.now, marks, expected_baseline=expected
                ):
                    continue
                stored += len(notes)
                self._v2_checked[screen_id] = revision
                self.attempts.pop(screen_id, None)
                streak.succeeded(f"Screen {screen_id} evaluated again")
                told.pop(screen_id, None)
            except (AuthzDenied, Missing) as error:
                _log_skip(screen_id, str(error), told)
            except _ERRORS as error:
                self.attempts[screen_id] = revision, count + 1
                streak.failed(error, f"Screen {screen_id} could not be evaluated")
        return stored


def _native(item: Row, tick: _Tick, news: Row, rows: Iterable[Row], legacy: bool) -> Result | None:
    screen = item["screen"]
    view = None
    legacy_level = any(qe.legacy_field(level["field"]) for level in screen["notify"]["levels"])
    if legacy or legacy_level:
        rows = list(rows)
        reply, _ = tick.legacy()
        if reply is None:
            return None
        group = screen["period"].get("groupId", "").replace(":", "/", 1)
        view = screens._Reply(reply, group or None, {_key(row) for row in rows})
        if trend := screen.get("trend"):
            field, span = trend["field"].removeprefix("legacy:"), trend["span"]
            rows = [row for row in rows if view.trend_word(field, _key(row), span) == trend["word"]]
    state = _state(screen, rows, news, view)
    before = item["baseline"]
    return state, list(_notes(screen, state, before, news)) if before is not None else [], None
