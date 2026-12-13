"""Review CP-2's Liquidity and Maturity profile scores under D666."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from pathlib import Path

from deploy_workflow import library_index as li
from deploy_workflow import method_scripts as ms
from deploy_workflow.cp2_scorecard import ScorecardError, parse_scorecard
from deploy_workflow.owners.period_basis import add_months

LABEL = "proposed"
REVIEW_LABEL = "proposed · to review"
MODULES = ("CP-2", "CP-2D", "CP-3C")
FACTORS = ("Liquidity", "Maturity profile")
_LOG = logging.getLogger(__name__)
_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_DATE = r"\d{4}-\d{2}-\d{2}"
_MEMO = re.compile(r"\b(?:memo|total|subtotal|undrawn|commitment)\b", re.IGNORECASE)
_POWERS = {"units": 0, "k": 3, "m": 6, "bn": 9}


@dataclass(frozen=True)
class Contradiction:
    factor: str
    level: int
    figures: tuple[str, str]


@dataclass(frozen=True)
class Review:
    contradictions: tuple[Contradiction, ...]
    not_run: tuple[str, ...]
    reason: str

    @property
    def ran(self) -> bool:
        return not self.not_run

    @property
    def label(self) -> str:
        return REVIEW_LABEL if self.contradictions else LABEL


class _Unread(ValueError):
    """The handoff does not establish the result of a check."""


def _rows(text: str, ident: str, *names: str) -> list[tuple[str, ...]]:
    table = ms.register_table(text, ident)
    if isinstance(table, str):
        raise _Unread(table)
    if isinstance(columns := ms._columns(table, names, ident), str):
        raise _Unread(columns)
    return [tuple(row[i] for i in columns.values()) for row in table[1]]


def _item(text: str, ident: str, name: str, *columns: str) -> tuple[str, ...]:
    hits = [row[1:] for row in _rows(text, ident, *columns) if row[0].casefold() == name.casefold()]
    if len(hits) != 1:
        raise _Unread(f"{ident} has {len(hits)} {name} rows")
    return hits[0]


def _amount(cell: str, currency: str | None) -> Decimal | None:
    text = ms.bare(cell)
    if ms._CODE.search(cell) and ms.currency_of(cell) != currency:
        return None
    if re.fullmatch(rf"\({_NUMBER}\)", text):
        text = f"-{text[1:-1]}"
    return Decimal(text.replace(",", "")) if re.fullmatch(rf"-?{_NUMBER}", text) else None


def _placement(text: str, name: str, start: date, end: date) -> bool | None:
    """True within the window, False uncertain, None outside."""
    if not re.fullmatch(rf"{_DATE}(?:\s+to\s+{_DATE})?", text, re.IGNORECASE):
        return False
    try:
        first, last = date.fromisoformat(text[:10]), date.fromisoformat(text[-10:])
    except ValueError:
        return False
    if end < first <= last:
        return None
    return start <= first <= last <= end and not _MEMO.search(name)


def _maturities(
    handoff: str, as_of: date, currency: str, scale: str, liquidity: Decimal
) -> str | None:
    rows = _rows(handoff, "T3D.2", "Instrument", "Amount", "Currency", "Scale", "Maturity Date")
    if not rows:
        raise _Unread("T3D.2 has no maturity rows")
    end = date.max if as_of.year > 9997 else add_months(as_of, 24)
    due = Decimal("0E9")  # retain the written precision when summing scaled amounts
    negative = positive = Decimal(0)
    scales: set[str] = set()
    uncertain = unread = ""
    for name, cell, row_currency, row_scale, when in rows:
        placement = _placement(when, name, as_of, end)
        if placement is None:
            continue
        code, unit = ms.currency_of(row_currency), ms.scale_of(row_scale)
        if code and code != currency:
            raise _Unread(f"{name}: maturity and liquidity currencies differ")
        amount = _amount(cell, code) if code else None
        if unit is None or amount is None:
            unread = f"{name or 'Unnamed instrument'}: amount or unit is unreadable"
            continue
        amount = amount.scaleb(_POWERS[unit])
        if placement:
            due += amount
            scales.add(unit)
        else:
            negative += min(amount, Decimal(0))
            positive += max(amount, Decimal(0))
            uncertain = name or "unnamed instrument"
    if due + negative > liquidity:
        shown = next(iter(scales)) if len(scales) == 1 else scale
        return f"{due.scaleb(-_POWERS[shown]):,f} {currency} {shown}"
    if unread or due + positive > liquidity:
        raise _Unread(unread or f"{uncertain}: maturity bounds straddle liquidity")
    return None


def _runway(level: int, handoffs: Mapping[str, str], _as_of: date) -> Contradiction | None:
    (cell,) = _item(handoffs["CP-2D"], "T2E.6", "Months to Empty", "Calculation", "Result")
    if ms.said_none(cell):
        return None
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(?:\s+months?)?", cell, re.IGNORECASE)
    if not match:
        raise _Unread("T2E.6 Months to Empty is unreadable")
    if (months := Decimal(match[1])) >= 12:
        return None
    unit = "month" if months == 1 else "months"
    runway = f"{match[1]} {unit} to empty, from the Liquidity module"
    return Contradiction("Liquidity", level, (f"Liquidity scored {level} of 5", runway))


def _maturity(level: int, handoffs: Mapping[str, str], as_of: date) -> Contradiction | None:
    start = "Beginning accessible liquidity"
    columns = ("Bridge Item", "Amount", "Currency and Scale")
    cell, unit = _item(handoffs["CP-2D"], "T2E.5", start, *columns)
    currency, scale = ms.currency_of(unit), ms.scale_of(unit)
    amount = _amount(cell, currency)
    if currency is None or scale is None or amount is None:
        raise _Unread("beginning accessible liquidity amount or unit is unreadable")
    wall = handoffs["CP-3C"]
    with localcontext(prec=len(wall) + len(cell) + 16):
        debt = _maturities(wall, as_of, currency, scale, amount.scaleb(_POWERS[scale]))
    if debt is None:
        return None
    score = f"Maturity profile scored {level} of 5; debt due within 24 months {debt}"
    source = "from the Refinancing & LME module"
    written = f"{start} {cell} {unit}, from the Liquidity module"
    return Contradiction("Maturity profile", level, (f"{score}, {source}", written))


def _result(found: tuple[Contradiction, ...], skipped: tuple[str, ...], reason: str) -> Review:
    if skipped:
        _LOG.warning("recommendation review did not run (%s): %s", ", ".join(skipped), reason)
    return Review(found, skipped, reason)


def review(handoffs: Mapping[str, str], as_of: date) -> Review:
    absent = [m for m in MODULES if m not in handoffs]
    if absent:
        return _result((), FACTORS, f"the {', '.join(absent)} handoff is absent")
    try:
        card = parse_scorecard(handoffs["CP-2"])
    except ScorecardError as error:
        return _result((), FACTORS, f"CP-2: malformed scorecard ({error})")
    if card is None:
        return _result((), FACTORS, "CP-2: the handoff has no scorecard")
    levels = {f.factor: f.level for f in card.factors}
    found, skipped = [], {}
    for factor, check in zip(FACTORS, (_runway, _maturity), strict=True):
        level = levels[factor]
        if level is not None and level <= 2:
            try:
                if hit := check(level, handoffs, as_of):
                    found.append(hit)
            except _Unread as error:
                skipped[factor] = str(error)
    return _result(tuple(found), tuple(skipped), "; ".join(skipped.values()))


def review_run(run_folder: Path) -> Review:
    try:
        digest = li.report_completion(run_folder).get("delivery_manifest_sha256")
        if not isinstance(digest, str) or not li._SHA.fullmatch(digest):
            raise li.Refused("the completion record names no delivery manifest")
        name = f"delivery-{digest}.json"
        manifest = li.json_object(li.read_pinned(run_folder, name, digest), name)
        run, pins = manifest.get("run"), manifest.get("handoffs")
        if not isinstance(run, dict) or not isinstance(pins, dict):
            raise li.Refused("the delivery manifest does not record the run and handoffs")
        as_of = date.fromisoformat(li.run_identity(run)["as_of"])
        handoffs = {}
        for module in MODULES:
            if not isinstance(pin := pins.get(module), dict) or not isinstance(
                pin.get("path"), str
            ):
                raise li.Refused(f"the delivery does not pin {module}'s handoff")
            handoffs[module] = li.read_pinned(run_folder, pin["path"], pin.get("sha256")).decode()
    except (ValueError, OSError) as error:
        return _result((), FACTORS, f"the run's handoffs or as-of date cannot be read ({error})")
    return review(handoffs, as_of)
