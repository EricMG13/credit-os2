"""Background evaluation from one authorized, unpaged Coverage snapshot."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal, TypedDict, cast

from deploy_workflow.accounts import screens as store_mod
from deploy_workflow.accounts.store import Account

from .. import screens
from ..failure_streak import FailureStreak
from . import query_engine as qe
from .authz import AuthzDenied, Principal
from .query_engine import Row
from .service import CoverageService
from .service_projections import project_rows
from .snapshot_store import SnapshotEntry, SnapshotExpired

_LOGGER = logging.getLogger("react_frontend.screens")
_ERRORS = (OSError, sqlite3.Error, ValueError, RuntimeError, SnapshotExpired, KeyError, TypeError)
_MARKET = {"completeness.market", "maturity", "asset_class"}
_SIGNAL = {"completeness.signal", "completeness.signal_7d"}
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
    entries: dict[Principal, SnapshotEntry | Exception] = field(default_factory=dict)

    def entry(self, service: CoverageService, principal: Principal) -> SnapshotEntry:
        # A failing shared build is attempted once per tick, even with several screens.
        if principal not in self.entries:
            try:
                self.entries[principal] = service._resolve_entry(principal, None)
            except _ERRORS as error:
                self.entries[principal] = error
        entry = self.entries[principal]
        if isinstance(entry, Exception):
            raise entry
        return entry


def _log_skip(screen_id: str, reason: str, told: dict[str, str]) -> None:
    if told.get(screen_id) != reason:
        _LOGGER.info("Screen %s was not evaluated: %s.", screen_id, reason)
        told[screen_id] = reason


def _fields(node: Row) -> Iterator[str]:
    if "field" in node:
        yield node["field"]
    for child in node.get("children", [node["child"]] if "child" in node else ()):
        yield from _fields(child)


def _outage(screen: Row, fields: set[str], meta: Row, watchlist: Row | None) -> str | None:
    levels = (level["field"] for level in screen["notify"]["levels"])
    market = (
        bool(fields & _MARKET)
        or any(f.startswith(("rv.", "taxonomy.", "rating.")) for f in fields)
        or screen["scope"]["kind"] == "sector"
        or bool(watchlist and watchlist["kind"] == "instruments")
        or any(f.startswith("rv.") or f == "rating.rank" for f in levels)
    )
    if market and not meta.get("rvLoaded"):
        return "it needs market data and no market read is available"
    if (fields & _SIGNAL or screen["notify"]["news"]) and meta.get("signalState") not in (
        "ok",
        "empty",
    ):
        return "it needs Signal news and the projection is unavailable"
    return None


def _legacy_field(field: str) -> bool:
    return field.startswith("legacy:") or "/" in field


def _cell(
    row: Row, field: str, period: str | None, legacy: screens._Reply | None
) -> tuple[Decimal, str] | None:
    if legacy and _legacy_field(field):
        return legacy.cell(field.removeprefix("legacy:"), row.get("issuerKey", row["key"]))
    value = qe._number(qe._field(row, field, period))
    unit = qe.alert_unit(row, field, period)
    return (value, unit) if value is not None and unit is not None else None


def _stories(item: Row) -> list[Row]:
    return cast(list[Row], item.get("recent", item.get("items", item.get("stories", []))))


def _crossing(level: Row, key: str, state: Row, before: Row) -> str | None:
    field, op, line = level["field"], level["op"], Decimal(level["level"])
    value = state["values"][field].get(key)
    prior = before["values"].get(field, {}).get(key)
    if not isinstance(prior, list) or value is None or prior[1] != value[1]:
        return None
    if field.startswith("cp1.ratio.") and state["periods"][key] != before["periods"].get(key):
        return None
    if _legacy_field(field) and state["group"] != before.get("group"):
        return None
    if screens._side(op, Decimal(value[0]), line) and not screens._side(
        op, Decimal(prior[0]), line
    ):
        suffix = screens._unit_suffix(value[1])
        return f"{field} {value[0]}{suffix}, crossed {op} {level['level']}{suffix}"
    return None


def _notes(screen: Row, state: Row, before: Row, news: Row) -> Iterator[dict[str, str]]:
    members, prior = set(state["members"]), set(before["members"])
    names, notify = before["names"] | state["names"], screen["notify"]

    def note(kind: str, key: str, message: str) -> dict[str, str]:
        return {"kind": kind, "issuer": key, "issuerName": names[key], "message": message}

    if notify["membership"]:
        for kind, keys in (("entered", members - prior), ("left", prior - members)):
            for key in sorted(keys):
                yield note(kind, key, f"{names[key]} {kind} {screen['name']}")
    for key in sorted(members | prior):
        for level in notify["levels"]:
            if message := _crossing(level, key, state, before):
                yield note("level", key, message)
    if notify["news"]:
        for key in sorted(members & before["stories"].keys()):
            stories = {s["id"]: s["headline"] for s in _stories(news.get(key, {}))}
            for story_id in sorted(stories.keys() - set(before["stories"].get(key, ()))):
                yield note(
                    "story", key, f"{names[key]} has a new Signal story: {stories[story_id]}"
                )


def _state(screen: Row, rows: Iterable[Row], news: Row, legacy: screens._Reply | None) -> Row:
    node, group = screen["filter"], screen["period"].get("groupId", "").replace("/", ":", 1)
    qe.validate_query_spec({"filter": node})
    values: dict[str, dict[str, list[str] | None]] = {
        level["field"]: {} for level in screen["notify"]["levels"]
    }
    names, periods = {}, {}
    for row in rows:
        key = row.get("issuerKey", row["key"])
        ratios = row.get("ratios") or (row.get("cp1") or {}).get("ratios") or {}
        period = group or (row.get("latestPeriod") or next(reversed(ratios)) if ratios else None)
        complete = dict(
            row.get("completeness", {}), signal_7d=bool(news.get(key, {}).get("count7d"))
        )
        if qe._matches(dict(row, completeness=complete), node, period):
            names[key] = row["name"]
        # Multiple matching instruments have no single issuer-level value.
        for metric, found in values.items():
            if (cell := _cell(row, metric, period, legacy)) is not None:
                value, unit = cell
                current = [str(value), unit]
                found[key] = current if found.get(key, current) == current else None
        periods[key] = period
    return {
        "members": sorted(names),
        "names": names,
        "values": values,
        "periods": periods,
        "group": legacy.group if legacy else None,
        "stories": {key: sorted({s["id"] for s in _stories(news.get(key, {}))}) for key in periods},
    }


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
        mode: Literal["account", "local_user"] = (
            "local_user" if owner.id == self.local_user_id else "account"
        )
        principal = Principal(owner, mode, background=True)
        scope = screen["scope"]
        lists: dict[str, dict[str, Any]] = {}
        permitted, reason = self.service.authorizer.authorize_background_alert(
            owner,
            scope=scope,
            rec_ref=screen["recommendationReference"],
            mode=mode,
            watchlists=lists,
        )
        if not permitted:
            raise AuthzDenied(403, reason or "Alert paused")
        watchlist = lists[scope["watchlistId"]] if scope["kind"] == "watchlist" else None
        entry = tick.entry(self.service, principal)
        fields = set(_fields(screen["filter"]))
        if reason := _outage(screen, fields, entry.payload, watchlist):
            _log_skip(screen["id"], reason, told)
            return None
        news = entry.payload.get("signalStories", entry.payload.get("news", {}))
        if screen.get("trend") or any(map(_legacy_field, fields)):
            return screens._evaluate_legacy_item(item, tick, told, news)
        view = None
        if (
            any(_legacy_field(level["field"]) for level in screen["notify"]["levels"])
            and (view := screens._legacy_level_view(screen, tick)) is None
        ):
            return None
        scoped = self.service._rows(principal, entry, scope, watchlist)
        rows = project_rows(
            scoped, screen["recommendationReference"], screen["subView"] == "instruments"
        )
        state = _state(screen, rows, news, view)
        before = item["baseline"]
        notes = list(_notes(screen, state, before, news)) if before is not None else []
        self.service._check_live(entry)
        return state, notes, None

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
                if store.record_evaluation(
                    screen_id,
                    revision,
                    state,
                    notes,
                    tick.now,
                    marks=marks,
                    expected_baseline=item["raw_baseline"],
                ):
                    stored += len(notes)
                self._v2_checked[screen_id] = revision
                self.attempts.pop(screen_id, None)
                streak.succeeded(f"Screen {screen_id} evaluated again")
                told.pop(screen_id, None)
            except AuthzDenied as error:
                _log_skip(screen_id, error.message, told)
            except _ERRORS as error:
                self.attempts[screen_id] = revision, count + 1
                streak.failed(error, f"Screen {screen_id} could not be evaluated")
        return stored
