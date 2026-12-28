"""Background evaluation from one authorized, unpaged Coverage snapshot."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from functools import cache, partial
from typing import Any, TypedDict, cast

from deploy_workflow.accounts import screens as store_mod
from deploy_workflow.accounts import screens_v2
from deploy_workflow.accounts.screens import Store
from deploy_workflow.accounts.store import Account
from deploy_workflow.accounts.watchlists import Missing
from deploy_workflow.coverage_vocabulary import UnknownPeriod, period_key

from .. import screens
from ..failure_streak import FailureStreak
from . import query_engine as qe
from .authz import AuthzDenied, Principal
from .query_engine import Row
from .service import CoverageService
from .service_projections import _LEGS, project_rows
from .snapshot_store import SnapshotEntry, SnapshotExpired

_LOGGER = logging.getLogger("react_frontend.screens")
_DATA_ERRORS = (ValueError, TypeError, AttributeError, ArithmeticError, LookupError)
_ERRORS = (*_DATA_ERRORS, OSError, sqlite3.Error, RuntimeError, SnapshotExpired)
_MARKET = {"completeness.market", "maturity", "asset_class"}
_SIGNAL = {"completeness.signal", "completeness.signal_7d"}
type Pair = list[str]
type Build = Callable[[], tuple[Row | None, Row | None]]
type Streaks = dict[str, FailureStreak]
type Told = dict[str, str]
type Result = tuple[Row, list[dict[str, str]], store_mod.MarketMarks | None]
type Values = dict[str, dict[str, Pair | None]]
type Evaluation = tuple[Result | None, store_mod._EvaluationOptions]


class Options(TypedDict, total=False):
    v2_service: CoverageService | None
    account_lookup: Callable[[int], Account | None]
    local_user_id: int | None


@dataclass
class _Tick:
    legacy: Callable[[], tuple[Row | None, Row | None]]
    marks: store_mod.MarketMarks
    now: datetime
    entries: dict[Principal, str | Exception] = field(default_factory=dict)

    def entry(self, service: CoverageService, principal: Principal) -> SnapshotEntry:
        if isinstance(cached := self.entries.get(principal), Exception):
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


def _outage(screen: Row, fields: set[str], meta: Row, watchlist: Row | None) -> str | None:
    if meta.get("publicationLoaded") is False:
        return "publication unavailable"
    fields = fields | {level["field"] for level in screen["notify"]["levels"]}
    if not meta.get("rvLoaded") and (
        fields & _MARKET
        or any(f.startswith(("rv.", "rating.", "taxonomy.")) for f in fields)
        or any(f.removeprefix("legacy:") in screens.MARKET_MEASURES for f in fields)
        or screen["scope"]["kind"] == "sector"
        or "instruments" in (screen.get("subView"), (watchlist or {}).get("kind"))
    ):
        return "it needs market data and no market read is available"
    needs_news = fields & _SIGNAL or screen["notify"]["news"]
    if needs_news and meta.get("signalState") not in ("ok", "empty"):
        return "it needs Signal news and the projection is unavailable"
    return None


def _crossed(
    op: str, line: Decimal, cur: object, old: object, *, require_ratio_basis: bool = False
) -> Pair | None:
    if not isinstance(cur, (list, tuple)) or not isinstance(old, (list, tuple)):
        return None
    if len(cur) < 2 or len(old) < 2 or cur[1] != old[1]:
        return None
    if require_ratio_basis and (len(cur) != 5 or cur[2:] != old[2:]):
        return None
    if screens._side(op, Decimal(cur[0]), line) and not screens._side(op, Decimal(old[0]), line):
        return [str(cur[0]), str(cur[1])]
    return None


def _cell(row: Row, field: str, period: str | None, legacy: screens._Reply | None) -> Pair | None:
    if legacy and qe.legacy_field(field):
        return [str(c[0]), c[1]] if (c := legacy.alert_cell(field, _key(row))) else None
    value = qe._number(qe._field(row, field, period))
    unit = qe.alert_unit(row, field, period)
    if value is None or unit is None:
        return None
    pair = [str(value), unit]
    if period and field.startswith("cp1.ratio."):
        record = qe._field_record(row, field, period)
        if isinstance(record, dict) and (
            grain := qe._period_grain(record.get("cohort_key"), tuple(period.split(":")))
        ):
            # The validated grain has a string basis, unit kind and currency.
            pair.extend(cast(tuple[str, ...], grain[2:]))
    return pair


def _stories(item: Row) -> list[Row]:
    return cast(list[Row], item.get("recent", item.get("items", item.get("stories", []))))


def _advances_in_period_kind(previous: str | None, current: str | None) -> bool:
    if previous is None or current is None:
        return False
    try:
        old_kind, _, old_end = period_key(previous).partition(":")
        new_kind, _, new_end = period_key(current).partition(":")
    except UnknownPeriod:
        return False
    return old_kind == new_kind and old_end < new_end


def _engine_group(group: str) -> str:
    try:
        return period_key(group)
    except UnknownPeriod:
        return group.replace("/", ":", 1)  # retain lookup for older, free-text saved groups


def _leg_crossing(level: Row, key: str, state: Row, before: Row) -> Pair | None:
    field, op, line = level["field"], level["op"], Decimal(level["level"])
    cur = state["legValues"].get(field, {}).get(key, {})
    old = before.get("legValues", {}).get(field, {}).get(key, {})
    legs = set(before.get("matchedLegs", {}).get(key, ())) | set(state["matchedLegs"].get(key, ()))
    if field.startswith("rv."):
        # Unresolved or conflicting identifiers distinguish rows only within one read.
        legs = {leg for leg in legs if leg.startswith(("figi:", "bbg:"))}
    hits = [
        h for x in sorted(legs) if (h := _crossed(op, line, cur.get(x), old.get(x))) is not None
    ]
    return (min if op == "below" else max)(hits, key=lambda x: Decimal(x[0])) if hits else None


def _issuer_crossing(
    level: Row, key: str, state: Row, before: Row, *, advancing_ratio: bool
) -> Pair | None:
    field, op, line = level["field"], level["op"], Decimal(level["level"])
    if field.startswith("rv."):
        tranches = state.get("rvTranches", {})
        old_tranches = before.get("rvTranches", {})
        if key not in tranches or key not in old_tranches or tranches[key] != old_tranches[key]:
            return None
    spec = qe._registered(field) if not qe.legacy_field(field) else None
    alias = (
        spec.v1_column.partition(":")[2]
        if spec and spec.v1_column
        else field.removeprefix("legacy:")
    )
    values, units = before.get("values", {}), before.get("units", {})
    prior = values.get(field, values.get(alias, {})).get(key)
    if isinstance(prior, str):
        prior = [prior.replace(",", ""), units.get(field, units.get(alias, {})).get(key)]
    return _crossed(
        op, line, state["values"][field].get(key), prior, require_ratio_basis=advancing_ratio
    )


def _crossing(level: Row, key: str, state: Row, before: Row, *, latest: bool) -> str | None:
    field, op = level["field"], level["op"]
    current, group = state.get("periods", {}).get(key), before.get("group")
    default_prev = _engine_group(group) if group else current
    previous = before.get("periods", {}).get(key, default_prev)
    issuer_ratio = field.startswith("cp1.ratio.")
    advancing_ratio = issuer_ratio and current != previous
    if advancing_ratio and not (latest and _advances_in_period_kind(previous, current)):
        return None
    if qe.legacy_field(field) and state.get("group") != group:
        return None
    if (
        not issuer_ratio
        and "legValues" in state
        and ("legValues" in before or field.startswith("rv."))
    ):
        hit = _leg_crossing(level, key, state, before)
    else:
        hit = _issuer_crossing(level, key, state, before, advancing_ratio=advancing_ratio)
    if hit is None:
        return None
    suffix = screens._unit_suffix(hit[1])
    return f"{field} {hit[0]}{suffix}, crossed {op} {level['level']}{suffix}"


def _notes(screen: Row, state: Row, before: Row, news: Row) -> Iterator[dict[str, str]]:
    members, prior = set(state["members"]), set(before["members"])
    names, notify = before.get("names", {}) | state.get("names", {}), screen["notify"]
    latest = screen["period"]["mode"] == "latest"

    def note(kind: str, key: str, message: str) -> dict[str, str]:
        return {"kind": kind, "issuer": key, "issuerName": names.get(key, key), "message": message}

    if notify["membership"]:
        for kind, keys in (("entered", members - prior), ("left", prior - members)):
            for key in sorted(keys):
                yield note(kind, key, f"{names.get(key, key)} {kind} {screen['name']}")
    for key in sorted(members | prior):
        for level in notify["levels"]:
            if message := _crossing(level, key, state, before, latest=latest):
                yield note("level", key, message)
    if notify["news"]:
        old = before.get("stories", {})
        for key in sorted(members & old.keys()):
            headlines = {s["id"]: s["headline"] for s in _stories(news.get(key, {}))}
            for sid in sorted(headlines.keys() - set(old[key])):
                yield note("story", key, f"{names[key]} has a new Signal story: {headlines[sid]}")


def _key(row: Row) -> str:
    return cast(str, row.get("issuerKey", row["key"]))


def _issuer_tranches(rows: Iterable[Row], tranches: dict[str, str | None]) -> Iterator[Row]:
    for row in rows:
        if tranche := row.get("_representativeTranche"):
            tranches[row["key"]] = tranche
        elif not any(row.get(field) for field in _LEGS):
            # Explicit absence can match another read. Unresolved or older entries are missing.
            tranches[row["key"]] = None
        yield row


def _state(screen: Row, rows: Iterable[Row], news: Row, legacy: screens._Reply | None) -> Row:
    node, group = screen["filter"], _engine_group(screen["period"].get("groupId", ""))
    instruments = screen.get("subView") == "instruments"
    scope = qe._Scope(instruments=instruments)
    legacy_fields = set()
    for leaf in _leaves(node):  # the store validates the filter structure
        qe._check_leaf(leaf, leaf["op"], scope, legacy=legacy is not None)
        if qe.legacy_field(leaf["field"]):
            legacy_fields.add(leaf["field"])
    matched_vals: Values = {level["field"]: {} for level in screen["notify"]["levels"]}
    fallback_vals: Values = {metric: {} for metric in matched_vals}
    leg_vals: dict[str, Values] = {metric: {} for metric in matched_vals}
    matched_legs: dict[str, set[str]] = {}
    names, periods = {}, {}
    rv_tranches: dict[str, str | None] = {}
    if not instruments and any(metric.startswith("rv.") for metric in matched_vals):
        rows = _issuer_tranches(rows, rv_tranches)
    for row in project_rows(rows, screen["recommendationReference"], instruments):
        key, leg = _key(row), cast(str, row["key"])
        ratios = row.get("ratios") or (row.get("cp1") or {}).get("ratios") or {}
        latest = row.get("latestPeriod")
        period = group or latest or (next(reversed(ratios)) if ratios else None)
        lookup_period = period if ratios or (group and group != latest) else None
        cells = {
            f: {"value": c[0], "unit": c[1]}
            for f in legacy_fields
            if legacy and (c := legacy.alert_cell(f, key))
        }
        signal_7d = bool(news.get(key, {}).get("count7d"))
        complete = dict(row.get("completeness", {}), signal_7d=signal_7d)
        matched = qe._matches(
            dict(row, completeness=complete),
            node,
            lookup_period,
            instruments,
            legacy_cells=cells if legacy is not None else None,
        )
        if matched:
            names[key] = row["name"]
            matched_legs.setdefault(key, set()).add(leg)
        if matched or key not in names:
            periods[key] = period
        for metric in matched_vals:
            if (pair := _cell(row, metric, lookup_period, legacy)) is not None:
                if instruments:
                    leg_vals[metric].setdefault(key, {})[leg] = pair
                found = (matched_vals if matched else fallback_vals)[metric]
                found[key] = pair if found.get(key, pair) == pair else None
    for metric, fallback in fallback_vals.items():
        matched_vals[metric].update((k, v) for k, v in fallback.items() if k not in names)
    stories = {key: sorted({s["id"] for s in _stories(news[key])}) for key in news.keys() & periods}
    state: dict[str, Any] = {"names": names, "values": matched_vals, "periods": periods}
    state.update(members=sorted(names), stories=stories, group=legacy.group if legacy else None)
    if instruments and matched_vals:
        state["matchedLegs"] = {k: sorted(v) for k, v in matched_legs.items()}
        state["legValues"] = leg_vals
    if rv_tranches:
        state["rvTranches"] = rv_tranches
    return state


@dataclass
class EvaluationPass:
    service: CoverageService
    lookup: Callable[[int], Account | None]
    local_user_id: int | None
    _v2_checked: dict[str, int] = field(default_factory=dict, init=False)
    attempts: dict[str, tuple[int, int]] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        self.service = replace(self.service, ring=self.service.ring.empty_peer())

    def _evaluate(self, item: Row, tick: _Tick, told: dict[str, str]) -> Evaluation:
        screen = item["screen"]
        opts: store_mod._EvaluationOptions = {"expected_baseline": item["raw_baseline"]}
        if screen.get("schemaVersion") != 2:
            return screens._evaluate_legacy_item(item, tick, told), opts
        if (owner := self.lookup(item["owner"])) is None:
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
            return None, opts
        news = {}
        if screen["notify"]["news"] or fields & _SIGNAL:
            news = entry.payload.get("signalStories", entry.payload.get("news", {}))
        legacy_filter = bool(screen.get("trend") or any(map(qe.legacy_field, fields)))
        if legacy_filter and screens_v2.is_v1_representable(screen):
            found = screens._evaluate_legacy_item(item, tick, told, news)
        else:
            rows = self.service._rows(principal, entry, scope, watchlist)
            found = _native(item, tick, news, rows, legacy_filter)

        @contextmanager
        def commit_guard() -> Iterator[bool]:
            wl = self.service.authorizer._watchlists
            with wl._write() if wl is not None else nullcontext():
                self.service._check_live(entry)
                yield authorize() == lists

        return found, {**opts, "commit_guard": commit_guard}

    def run(self, store: Store, build: Build, now: datetime, streaks: Streaks, told: Told) -> int:
        listed, cutover = store.evaluation_inputs(native_v2=True)
        active = {item["screen"]["id"] for item in listed}
        for tracked in (streaks, told, self._v2_checked, self.attempts):
            for gone in tracked.keys() - active:
                del tracked[gone]
        tick = _Tick(cache(build), cutover, now)
        stored = 0
        for item in listed:
            sid, rev = item["screen"]["id"], item["revision"]
            prev, count = self.attempts.get(sid, (rev, 0))
            if self._v2_checked.get(sid) == rev or (rev == prev and count >= 3):
                continue
            streak = streaks.setdefault(sid, FailureStreak(_LOGGER))
            try:
                found, opts = self._evaluate(item, tick, told)
                if found is not None and store.record_evaluation(
                    sid, rev, found[0], found[1], tick.now, found[2], **opts
                ):
                    stored += len(found[1])
                    self._v2_checked[sid] = rev
                    self.attempts.pop(sid, None)
                    streak.succeeded(f"Screen {sid} evaluated again")
                    told.pop(sid, None)
            except (AuthzDenied, Missing) as error:
                _log_skip(sid, str(error), told)
            except _ERRORS as error:
                self.attempts[sid] = rev, (count if rev == prev else 0) + 1
                streak.failed(error, f"Screen {sid} could not be evaluated")
        return stored


def _native(item: Row, tick: _Tick, news: Row, rows: Iterable[Row], legacy: bool) -> Result | None:
    screen = item["screen"]
    view = None
    if legacy or any(qe.legacy_field(level["field"]) for level in screen["notify"]["levels"]):
        rows = list(rows)
        if (reply := tick.legacy()[0]) is None:
            return None
        group = screen["period"].get("groupId", "").replace(":", "/", 1)
        view = screens._Reply(reply, group or None)
        if trend := screen.get("trend"):
            field, span = trend["field"].removeprefix("legacy:"), trend["span"]
            rows = [row for row in rows if view.trend_word(field, _key(row), span) == trend["word"]]
    state = _state(screen, rows, news, view)
    before = item["baseline"]
    return state, list(_notes(screen, state, before, news)) if before is not None else [], None
