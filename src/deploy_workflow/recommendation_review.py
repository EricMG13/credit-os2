"""The D666 cross-check of a proposed recommendation: CP-2's Liquidity and Maturity profile levels
against CP-2D's runway and liquidity and CP-3C's maturities. It reads the handoffs as written,
changes no score and recomputes no recommendation; a contradiction only labels the proposal
`proposed · to review` and shows both figures."""

from __future__ import annotations

import calendar
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Literal

from deploy_workflow import library_index as li
from deploy_workflow.cp2_scorecard import ScorecardError, parse_scorecard
from deploy_workflow.method_scripts import bare, currency_of, register_table, scale_of

LABEL = "proposed"
REVIEW_LABEL = "proposed · to review"
MODULES = ("CP-2", "CP-2D", "CP-3C")
_LOG = logging.getLogger(__name__)
_STRONG_OR_GOOD = (1, 2)  # the first two `recommendation.SCORE_NAMES` levels
_RUNWAY_MONTHS = 12
_WINDOW_MONTHS = 24
_NUMBER = re.compile(r"\d+(?:\.\d+)?")


@dataclass(frozen=True)
class Contradiction:
    factor: Literal["Liquidity", "Maturity profile"]
    level: int
    figures: tuple[str, str]


@dataclass(frozen=True)
class Review:
    ran: bool
    contradictions: tuple[Contradiction, ...]
    reason: str

    @property
    def label(self) -> str:
        return REVIEW_LABEL if self.contradictions else LABEL


class _Unread(ValueError):
    """The handoff does not state what the check needs; the sentence says what is missing."""


class _Skipped(ValueError):
    """One factor's check cannot run; the others still do."""


def _cell(row: list[str], head: list[str], name: str) -> str:
    try:
        return row[head.index(name)].strip()
    except (ValueError, IndexError):
        raise _Unread(f"a register has no {name} column") from None


def _table(handoff: str, ident: str, module: str) -> tuple[list[str], list[list[str]]]:
    table = register_table(handoff, ident)
    if isinstance(table, str):
        raise _Unread(f"{module}: {table}")
    return table


def _amount(cell: str) -> tuple[Decimal, int]:
    """The exact amount a cell writes and its decimal places; a gap or a non-number raises."""
    text = bare(cell).replace(",", "")
    if not _NUMBER.fullmatch(text):
        raise _Skipped(f"`{cell}` is not a plain amount")
    return Decimal(text), len(text.partition(".")[2])


def _levels(handoff: str) -> dict[str, int | None]:
    try:
        card = parse_scorecard(handoff)
    except ScorecardError as error:
        raise _Unread(f"CP-2: the scorecard is malformed ({error})") from error
    if card is None:
        raise _Unread("CP-2: the handoff has no scorecard")
    return {f.factor: f.level for f in card.factors}


def _runway(handoff: str) -> tuple[Decimal, str] | None:
    """CP-2D's Months to Empty result and its text; None when it is not a number."""
    head, rows = _table(handoff, "T2E.6", "CP-2D")
    hits = [r for r in rows if r and bare(r[0]).casefold() == "months to empty"]
    if len(hits) != 1:
        raise _Unread(f"CP-2D: T2E.6 has {len(hits)} Months to Empty rows")
    text = bare(_cell(hits[0], head, "Result"))
    return (Decimal(text), text) if _NUMBER.fullmatch(text) else None


def _liquidity(handoff: str) -> tuple[Decimal, str]:
    head, rows = _table(handoff, "T2E.5", "CP-2D")
    hits = [r for r in rows if r and bare(r[0]).casefold() == "beginning accessible liquidity"]
    if len(hits) != 1:
        raise _Unread(f"CP-2D: T2E.5 has {len(hits)} Beginning accessible liquidity rows")
    amount = _cell(hits[0], head, "Amount")
    unit = _cell(hits[0], head, "Currency and Scale")
    try:
        value, _ = _amount(amount)
    except _Skipped as error:
        raise _Unread(
            f"CP-2D: the beginning accessible liquidity is unreadable ({error})"
        ) from None
    return value, f"{amount} {unit}"


def _plus_months(start: date, months: int) -> date:
    index = start.month - 1 + months
    year, month = start.year + index // 12, index % 12 + 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def _unit(text: str) -> str | None:
    """`GBP m` for a text that states one currency and one scale, else None."""
    currency, scale = currency_of(text), scale_of(text)
    return f"{currency} {scale}" if currency and scale else None


def _maturities(handoff: str, as_of: date) -> tuple[Decimal, int, str | None]:
    """The sum of CP-3C's amounts maturing from ``as_of`` to 24 months on, their decimal places and
    their one unit (None when no row is counted); it raises `_Skipped` when a counted row's unit,
    amount or date is not readable or the units differ."""
    head, rows = _table(handoff, "T3D.2", "CP-3C")
    end = _plus_months(as_of, _WINDOW_MONTHS)
    total, places, units = Decimal(0), 0, set()
    for row in rows:
        try:
            due = date.fromisoformat(bare(_cell(row, head, "Maturity Date")))
        except ValueError:
            raise _Skipped("a CP-3C maturity date is unreadable") from None
        if not as_of <= due <= end:
            continue
        unit = _unit(f"{_cell(row, head, 'Currency')} {_cell(row, head, 'Scale')}")
        if unit is None:
            raise _Skipped("a counted CP-3C row states no currency and scale")
        amount, digits = _amount(_cell(row, head, "Amount"))
        total, places = total + amount, max(places, digits)
        units.add(unit)
    if len(units) > 1:
        raise _Skipped("the counted CP-3C rows state different currencies or scales")
    return total, places, next(iter(units), None)


def _liquidity_check(levels: Mapping[str, int | None], cp2d: str) -> Contradiction | None:
    level = levels.get("Liquidity")
    if level not in _STRONG_OR_GOOD:
        return None
    runway = _runway(cp2d)
    if runway is None or runway[0] >= _RUNWAY_MONTHS:
        return None
    return Contradiction(
        "Liquidity", level, (f"CP-2 Liquidity level {level}", f"CP-2D Months to Empty {runway[1]}")
    )


def _maturity_check(
    levels: Mapping[str, int | None], handoffs: Mapping[str, str], as_of: date
) -> Contradiction | None:
    level = levels.get("Maturity profile")
    if level not in _STRONG_OR_GOOD:
        return None
    liquidity, written = _liquidity(handoffs["CP-2D"])
    total, places, sum_unit = _maturities(handoffs["CP-3C"], as_of)
    if sum_unit is None:
        return None
    if sum_unit != _unit(written.split(" ", 1)[1]):
        raise _Skipped("CP-3C's currency and scale differ from CP-2D's liquidity")
    if total <= liquidity:
        return None
    return Contradiction(
        "Maturity profile",
        level,
        (
            f"CP-3C maturities within 24 months {total:,.{places}f} {sum_unit}",
            f"CP-2D beginning accessible liquidity {written}",
        ),
    )


def _not_run(reason: str) -> Review:
    _LOG.warning("recommendation review did not run: %s", reason)
    return Review(False, (), reason)


def review(handoffs: Mapping[str, str], as_of: date) -> Review:
    """The D666 contradictions between CP-2's scores and CP-2D's and CP-3C's figures."""
    absent = [m for m in MODULES if m not in handoffs]
    if absent:
        return _not_run(f"the {', '.join(absent)} handoff is absent")
    found: list[Contradiction] = []
    skipped: list[str] = []
    try:
        levels = _levels(handoffs["CP-2"])
        for name, check in (
            ("Liquidity", partial(_liquidity_check, levels, handoffs["CP-2D"])),
            ("Maturity profile", partial(_maturity_check, levels, handoffs, as_of)),
        ):
            try:
                hit = check()
            except (_Skipped, _Unread) as error:
                skipped.append(f"{name}: {error}")
            else:
                found.extend([hit] if hit else [])
    except _Unread as error:
        return _not_run(str(error))
    if skipped:
        _LOG.warning("recommendation review did not run a check: %s", "; ".join(skipped))
    return Review(True, tuple(found), "")


def review_run(run_folder: Path) -> Review:
    """The review of a finished run, from its hash-verified handoffs and its as-of date."""
    try:
        completion = li.report_completion(run_folder)
        delivered = li.verified_delivery(run_folder, completion)
        run = delivered["manifest"].get("run")
        if not isinstance(run, dict):
            raise li.Refused("the delivery manifest does not name its run")
        as_of = date.fromisoformat(li.run_identity(run)["as_of"])
        handoffs: dict[str, str] = {}
        for module in MODULES:
            pin = delivered["handoffs"].get(module)
            if pin is not None:
                handoffs[module] = li.read_pinned(run_folder, pin["path"], pin["sha256"]).decode()
    except (ValueError, OSError) as reason:
        return _not_run(f"the run's handoffs or as-of date cannot be read ({reason})")
    return review(handoffs, as_of)
