"""Review CP-2's Liquidity and Maturity profile scores under D666."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from itertools import combinations
from pathlib import Path
from typing import Literal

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
_MAX_TOTAL_PARTS = 12
_READ_KINDS = ("drawn", "adjustment")
_Window = Literal["inside", "uncertain", "later"]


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
    if "$" in codes and (currency != "USD" or "USD" not in codes):
        return None
    different_currency = any(ms.currency_of(code) != currency for code in codes if code != "$")
    if different_currency or ms.scale_of(cell) not in (None, scale):
        return None
    text = ms.bare(cell).replace("−", "-")
    text = f"-{text[1:-1]}" if re.fullmatch(rf"\({_NUMBER}\)", text) else text
    return Decimal(text.replace(",", "")) if re.fullmatch(rf"-?{_NUMBER}", text) else None


@dataclass(frozen=True)
class _Debt:
    amount: Decimal
    scale: str
    window: _Window
    drawn: bool
    debt: bool = True  # False: the row's stated kind is an adjustment, not debt

    @property
    def half_place(self) -> Decimal:
        return Decimal("0.5").scaleb(int(self.amount.as_tuple().exponent))


def _window(text: str, start: date, end: date) -> _Window:
    if not re.fullmatch(rf"(?i){_DATE}(?:(?:\s+(?:to|-)\s+|-|\s*[–—]\s*){_DATE})?", text):
        return "uncertain"
    try:
        first, last = date.fromisoformat(text[:10]), date.fromisoformat(text[-10:])
    except ValueError:
        return "uncertain"
    if end < first <= last:
        return "later"
    return "inside" if start <= first <= last <= end else "uncertain"


def _read_debt(row: tuple[str, ...], currency: str, window: _Window) -> _Debt | None:
    name, cell, row_currency, row_scale, _, kind = row
    code, unit = ms.currency_of(row_currency), ms.scale_of(row_scale)
    if code == currency and unit and (amount := _amount(cell, currency, unit)) is not None:
        # A zero cannot turn one matching facility into a sum of two.
        # D954: a stated kind replaces the reading of the name.
        named = kind == "drawn" if kind else not _MEMO.search(name)
        drawn = window == "inside" and amount > 0 and named
        debt = kind in ("", "drawn")
        return _Debt(amount.scaleb(_POWERS[unit]), unit, window, drawn, debt) if amount else None
    if window == "later":
        return None
    if code and code != currency:
        raise _Unread(f"{name}: maturity and liquidity currencies differ")
    raise _Unread(f"{name or 'Unnamed instrument'}: amount or unit is unreadable")


def _looks_like_total(target: _Debt, pool: list[_Debt]) -> bool:
    # Beyond 12 other rows, assume a possible total and skip the exponential search.
    if len(pool) > _MAX_TOTAL_PARTS + 1:
        return True
    others = [(row.amount, row.half_place) for row in pool if row is not target]
    target_half = target.half_place
    return any(
        abs(target.amount - sum(amount for amount, _ in parts))
        <= target_half + sum(half for _, half in parts)
        for size in range(2, len(others) + 1)
        for parts in combinations(others, size)
    )


def _read_wall(rows: list[tuple[str, ...]], as_of: date, currency: str) -> tuple[list[_Debt], str]:
    end = add_months(as_of, 24)
    debts: list[_Debt] = []
    gap = ""
    for row in rows:
        name, cell, _, _, when, kind = row
        window = _window(when, as_of, end)
        text = ms._plain(cell).casefold()
        blank = text.startswith(ms.GAP_WORDS) or ms._NULL_EXPLAINED.match(text)
        if blank or ms.said_none(cell) or not re.search(r"\d", cell):
            if window != "later":
                gap = f"{name or 'Unnamed instrument'}: amount is not supplied"
                if kind == "adjustment":  # its size could take the debt below liquidity
                    raise _Unread(gap)
        elif debt := _read_debt(row, currency, window):
            debts.append(debt)
    return debts, gap


def _kinds(handoff: str) -> list[str] | None:
    """T3D.2's `Row kind` of each row (D954), or None for a table without the column."""
    table = ms.register_table(handoff, "T3D.2")
    header = [] if isinstance(table, str) else [ms._label(cell) for cell in table[0]]
    if isinstance(table, str) or "row kind" not in header:
        return None
    kinds = [ms._label(row[header.index("row kind")]).rstrip(". :") for row in table[1]]
    name_at = header.index("instrument") if "instrument" in header else 0
    for row, kind in zip(table[1], kinds, strict=True):
        if kind not in ms.ROW_KINDS:
            raise _Unread(f"T3D.2 `{row[name_at]}` has Row kind `{kind}`, not one of the six")
    return kinds


def _wall_rows(handoff: str) -> tuple[list[tuple[str, ...]], bool]:
    """The T3D.2 rows to read, each with its kind (empty without the column), and whether the
    table states kinds. Only drawn principal and adjustments are read: no other kind is due."""
    rows = _rows(handoff, "T3D.2", "Instrument", "Amount", "Currency", "Scale", "Maturity Date")
    if not rows:
        raise _Unread("T3D.2 has no maturity rows")
    if (kinds := _kinds(handoff)) is None:
        return [(*row, "") for row in rows], False
    return [(*r, k) for r, k in zip(rows, kinds, strict=True) if k in _READ_KINDS], True


def _maturities(
    handoff: str, as_of: date, currency: str, scale: str, liquidity: Decimal
) -> str | None:
    rows, stated = _wall_rows(handoff)
    debts, gap = _read_wall(rows, as_of, currency)
    possible = [row for row in debts if row.window != "later"]
    if not gap and sum(row.amount for row in possible if row.amount > 0 and row.debt) <= liquidity:
        return None
    # Above 13 rows, later maturities make chance matches for near-term debt too likely.
    pool = debts if len(debts) <= _MAX_TOTAL_PARTS + 1 else possible
    drawn = [row for row in possible if row.drawn]
    kept = drawn if stated else [row for row in drawn if not _looks_like_total(row, pool)]
    if gap and not stated:  # The missing amount may be part of any remaining row.
        kept = sorted(kept, key=lambda row: row.amount)[-1:]
    due = sum((row.amount for row in kept), Decimal("0E9"))  # Preserve written precision.
    adjustments = sum(row.amount for row in possible if row.amount < 0)
    if not kept or due + adjustments <= liquidity:
        raise _Unread(
            gap or "T3D.2: possible maturities exceed liquidity, but dated debt is inconclusive"
        )
    scales = {row.scale for row in kept}
    shown = next(iter(scales)) if len(scales) == 1 else scale
    # Stated kinds: a drawn row with an unclear date may be due too, so the figure is a floor.
    undated = stated and any(row.debt and row.amount > 0 and not row.drawn for row in possible)
    lower_bound = "at least " if gap or len(kept) < len(drawn) or undated else ""
    return f"{lower_bound}{due.scaleb(-_POWERS[shown]):,f} {currency} {shown}"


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
        # Refusal text is run-relative; an OSError holds absolute paths, so keep only its kind.
        why = type(error).__name__ if isinstance(error, OSError) else error
        return _result((), FACTORS, f"the run's handoffs or as-of date cannot be read ({why})")
    return review_handoffs(handoffs, as_of)
