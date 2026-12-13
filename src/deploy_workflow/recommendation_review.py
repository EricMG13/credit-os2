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

MODULES = ("CP-2", "CP-2D", "CP-3C")
FACTORS = ("Liquidity", "Maturity profile")
_LOG = logging.getLogger(__name__)
_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_DATE = r"\d{4}-\d{2}-\d{2}"
_MEMO = re.compile(
    r"(?i)\b(?:memos?|memorandums?|memorandas?|(?:sub)?totals?|aggregates?"
    r"|combined|undrawn|unused|unutili[sz]ed|commitments?)\b"
)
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
        return "proposed · to review" if self.contradictions else "proposed"

    @property
    def note(self) -> str:
        return "\n".join(figure for item in self.contradictions for figure in item.figures)


class _Unread(ValueError):
    """The handoff does not establish the result of a check."""


def _rows(text: str, ident: str, *names: str) -> list[tuple[str, ...]]:
    if isinstance(table := ms.register_table(text, ident), str):
        raise _Unread(table)
    if isinstance(columns := ms._columns(table, names, ident), str):
        raise _Unread(columns)
    return [tuple(row[i] for i in columns.values()) for row in table[1]]


def _item(text: str, ident: str, name: str, *columns: str) -> tuple[str, ...]:
    hits = [row[1:] for row in _rows(text, ident, *columns) if row[0].casefold() == name.casefold()]
    if len(hits) != 1:
        raise _Unread(f"{ident} has {len(hits)} {name} rows")
    return hits[0]


def _amount(cell: str, currency: str | None, scale: str | None) -> Decimal | None:
    codes = ms._CODE.findall(cell)
    if "$" in codes and currency not in codes:
        return None
    different_currency = any(ms.currency_of(code) != currency for code in codes if code != "$")
    if different_currency or ms.scale_of(cell) not in (None, scale):
        return None
    text = ms.bare(cell).replace("−", "-")
    text = f"-{text[1:-1]}" if re.fullmatch(rf"\({_NUMBER}\)", text) else text
    return Decimal(text.replace(",", "")) if re.fullmatch(rf"-?{_NUMBER}", text) else None


def _placement(text: str, name: str, start: date, end: date) -> bool | None:
    """True within the window, False uncertain, None outside."""
    if not re.fullmatch(rf"(?i){_DATE}(?:(?:\s+(?:to|-)\s+|-|\s*[–—]\s*){_DATE})?", text):
        return False
    try:
        first, last = date.fromisoformat(text[:10]), date.fromisoformat(text[-10:])
    except ValueError:
        return False
    if end < first <= last:
        return None
    return start <= first <= last <= end and not _MEMO.search(name)


def _row_debt(row: tuple[str, ...], currency: str) -> tuple[str | None, str | None, Decimal | None]:
    _, cell, row_currency, row_scale, _ = row
    code, unit = ms.currency_of(row_currency), ms.scale_of(row_scale)
    if code == currency and unit and (amount := _amount(cell, currency, unit)) is not None:
        return code, unit, amount.scaleb(_POWERS[unit])
    return code, unit, None


def _possible_totals(amounts: list[Decimal | None]) -> set[int]:
    totals: set[int] = set()
    indexed = list(enumerate(amounts))
    for ordered in (indexed, reversed(indexed)):
        prefixes: set[Decimal] = set()
        prior = cumulative = Decimal(0)
        for index, amount in ordered:
            if amount is None:
                prefixes.clear()
                prior = cumulative = Decimal(0)
            elif amount > 0:
                # A difference of prefixes is an adjacent sum. An equal neighbor is one row.
                if amount != prior and cumulative - amount in prefixes:
                    totals.add(index)
                prefixes.add(cumulative)
                prior, cumulative = amount, cumulative + amount
    return totals


def _maturities(
    handoff: str, as_of: date, currency: str, scale: str, liquidity: Decimal
) -> str | None:
    rows = _rows(handoff, "T3D.2", "Instrument", "Amount", "Currency", "Scale", "Maturity Date")
    if not rows:
        raise _Unread("T3D.2 has no maturity rows")
    parsed = [_row_debt(row, currency) for row in rows]
    totals = _possible_totals([amount for _, _, amount in parsed])
    end = add_months(as_of, 24)
    due = Decimal("0E9")  # retain the written precision when summing scaled amounts
    negative = positive = Decimal(0)
    scales: set[str] = set()
    uncertain = gap = ""
    for index, (name, cell, _, _, when) in enumerate(rows):
        placement = _placement(when, name, as_of, end)
        if placement is None:
            continue
        text = ms._plain(cell).casefold()
        blank = text.startswith(ms.GAP_WORDS) or ms._NULL_EXPLAINED.match(text)
        if blank or ms.said_none(cell) or not re.search(r"\d", cell):
            gap = f"{name}: amount is not supplied"
            continue
        code, unit, amount = parsed[index]
        if code and code != currency:
            raise _Unread(f"{name}: maturity and liquidity currencies differ")
        if unit is None or amount is None:
            raise _Unread(f"{name or 'Unnamed instrument'}: amount or unit is unreadable")
        if placement and amount > 0 and index not in totals:
            due += amount
            scales.add(unit)
        elif amount:
            negative += min(amount, Decimal(0))
            positive += max(amount, Decimal(0))
            uncertain = name or "unnamed instrument"
    if due + negative > liquidity:
        shown = next(iter(scales)) if len(scales) == 1 else scale
        return f"{due.scaleb(-_POWERS[shown]):,f} {currency} {shown}"
    if gap or due + positive > liquidity:
        raise _Unread(gap or f"{uncertain}: maturity bounds straddle liquidity")
    return None


def _runway(level: int, handoffs: Mapping[str, str], _as_of: date) -> Contradiction | None:
    (cell,) = _item(handoffs["CP-2D"], "T2E.6", "Months to Empty", "Calculation", "Result")
    if cell.casefold() == "not calculable":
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
    amount = _amount(cell, currency, scale)
    if currency is None or scale is None or amount is None:
        raise _Unread("beginning accessible liquidity amount or unit is unreadable")
    wall = handoffs["CP-3C"]
    with localcontext(prec=len(wall) + len(cell) + 16):
        debt = _maturities(wall, as_of, currency, scale, amount.scaleb(_POWERS[scale]))
    if debt is None:
        return None
    score = f"Maturity profile scored {level} of 5; dated debt due within 24 months {debt}"
    source = "from the Refinancing & LME module"
    written = f"{start} {ms.bare(cell)} {currency} {scale}, from the Liquidity module"
    return Contradiction("Maturity profile", level, (f"{score}, {source}", written))


def _result(found: tuple[Contradiction, ...], skipped: tuple[str, ...], reason: str) -> Review:
    if skipped:
        _LOG.warning("recommendation review did not run (%s): %s", ", ".join(skipped), reason)
    return Review(found, skipped, reason)


def review(handoffs: Mapping[str, str], as_of: date) -> Review:
    if absent := [m for m in MODULES if m not in handoffs]:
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
        if (level := levels[factor]) is not None and level <= 2:
            try:
                if hit := check(level, handoffs, as_of):
                    found.append(hit)
            except _Unread as error:
                skipped[factor] = str(error)
    return _result(tuple(found), tuple(skipped), "; ".join(skipped.values()))


def review_handoffs(handoffs: Mapping[str, bytes], as_of: str) -> Review:
    """Review the D666 inputs from a verified run."""
    try:
        day = date.fromisoformat(as_of)
        texts = {module: handoffs[module].decode() for module in MODULES if module in handoffs}
        return review(texts, day)
    except ValueError as error:
        return _result((), FACTORS, f"could not use the run's handoffs and as-of date ({error})")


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
        as_of = li.run_identity(run)["as_of"]
        handoffs = {}
        for module in MODULES:
            if not isinstance(pin := pins.get(module), dict) or not isinstance(
                pin.get("path"), str
            ):
                raise li.Refused(f"the delivery does not pin {module}'s handoff")
            handoffs[module] = li.read_pinned(run_folder, pin["path"], pin.get("sha256"))
    except (ValueError, OSError) as error:
        return _result((), FACTORS, f"the run's handoffs or as-of date cannot be read ({error})")
    return review_handoffs(handoffs, as_of)
