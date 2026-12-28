"""The RV peer selector (D377, spec 2026-12-07 section 4.2). Pure: parsed `Loans` rows, the issuer's
rows and the analyst's loans in; the selection out. Exact Decimal and date arithmetic; no I/O. The
rule measures from the anchor's maturity, so the run's as-of date is not an input. Made once before
the refresh and pinned in the receipt (B2.2)."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from deploy_workflow.owners.cp2h import COMBINED_SCALE
from deploy_workflow.rv_book import RvRow, RvValue, is_error
from deploy_workflow.rv_dimensions import finite, row_ratings, seniority_group, seniority_rank
from deploy_workflow.rv_dimensions import tranche_order as d13_order

LIMIT = 30
MIN_PEERS = 3
MAX_NOTCHES = 1
MAX_YEARS = 2
BID_FLOOR = Decimal(80)
PICKED_LABEL = "picked by the analyst"
_STEPS = {1: ("Sector", "level 2"), 2: ("Industry", "level 1")}  # step: (column, label)
_MOODYS = COMBINED_SCALE["Moody's"]
_NONE = RvValue(None)

Mode = Literal["auto", "picked"]
Role = Literal["peer", "added", "picked"]


@dataclass(frozen=True)
class Peer:
    id: str
    role: Role
    step: int  # 1 or 2 for an automatic peer, 0 for an added or picked loan
    row: RvRow


@dataclass(frozen=True)
class Selection:
    anchor_id: str | None
    mode: Mode
    step: int  # 1 or 2: the ladder step the automatic peers came from; 0 when none
    label: str | None  # "same level 2 sector (<name>)", "same level 1 sector (<name>)", "picked..."
    peers: tuple[Peer, ...]
    excluded: tuple[tuple[str, int], ...]  # candidates left out, by reason
    no_anchor_reason: str | None
    insufficient: str | None
    not_selected: str | None
    absent: tuple[str, ...]  # a listed loan that is not in the workbook


def _text(row: RvRow, name: str) -> str:
    cell = row.values.get(name, _NONE)
    if cell.token is None and isinstance(cell.value, str) and not is_error(cell.value):
        return cell.value.strip()
    return ""


def _name(row: RvRow) -> str:
    return " ".join((_text(row, "Borrower Name") or _text(row, "Company")).casefold().split())


def _number(row: RvRow, name: str) -> Decimal | None:
    value = row.values.get(name, _NONE).value
    return value if finite(value) else None


def _maturity(row: RvRow) -> date | None:
    value = row.values.get("Maturity", _NONE).value
    return value if isinstance(value, date) else None


def _moodys(row: RvRow) -> int | None:
    rating = row.values.get("Rating")
    if rating is None:
        return None
    return next(
        (_MOODYS.get(t) for agency, t, _ in row_ratings(rating) if agency == "Moody's"), None
    )


def _ids(row: RvRow) -> list[str]:
    """FIGI then Bloomberg id, upper-cased, those the row states."""
    return [i for c in ("FIGI", "Bloomberg") if (i := _text(row, c).upper())]


def _loan_id(row: RvRow) -> str:
    return next(iter(_ids(row)), "")


def _shifted(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year + years)
    except ValueError:  # 29 February in a year without one
        return day.replace(year=day.year + years, day=28)


def _rep_key(row: RvRow) -> tuple[tuple[Decimal, int, str], str, int]:
    """The D-13 representative order, then the sheet position so the order is total."""
    order = d13_order(_number(row, "Size"), seniority_rank(_text(row, "Ranking")), _loan_id(row))
    return order, row.tab, row.line


def _anchor(issuer_rows: Sequence[RvRow]) -> tuple[RvRow | None, str | None]:
    if not issuer_rows:
        return None, "No issuer row in the RV workbook"
    row = min(issuer_rows, key=_rep_key)
    if _moodys(row) is None:
        return row, "The anchor loan has no Moody's rating on the scale"
    if _maturity(row) is None:
        return row, "The anchor loan has no readable maturity"
    if not _text(row, "Industry"):
        return row, "The anchor loan has no level 1 sector"
    return row, None


def _limits(row: RvRow, anchor: RvRow, window: tuple[date, date]) -> str | None:
    """The first of D361's limits (step 3) `row` fails against a checked anchor, else None."""
    moodys, maturity, anchor_moodys = _moodys(row), _maturity(row), _moodys(anchor)
    if moodys is None or anchor_moodys is None:
        return "no Moody's rating"
    if maturity is None:
        return "no readable maturity"
    if abs(moodys - anchor_moodys) > MAX_NOTCHES:
        return "rating"
    if not window[0] <= maturity <= window[1]:
        return "maturity"
    return None


def _filters(row: RvRow, anchor: RvRow) -> str | None:
    """The first of step 4's filters `row` fails, else None."""
    if seniority_group(_text(row, "Ranking")) != seniority_group(_text(anchor, "Ranking")):
        return "seniority"
    if _number(row, "Mid 3Y DM") is None:
        return "no measure"
    base, anchor_base = _text(row, "Base Rate").casefold(), _text(anchor, "Base Rate").casefold()
    if base and anchor_base and base != anchor_base:
        return "base rate"
    bid, ask, anchor_bid = _number(row, "Bid"), _number(row, "Ask"), _number(anchor, "Bid")
    if bid is None or ask is None:
        return "no bid or ask"
    if anchor_bid is not None and anchor_bid >= BID_FLOOR and bid < BID_FLOOR:
        return "bid under 80"
    return None


def _reason(row: RvRow, anchor: RvRow, window: tuple[date, date]) -> str | None:
    return _limits(row, anchor, window) or _filters(row, anchor)


def _step_of(row: RvRow, anchor: RvRow) -> int:
    """1 for the anchor's level 2 sector, 2 for its level 1, else 0 (PA-10, as written)."""
    for step, (column, _) in _STEPS.items():
        wanted = _text(anchor, column).casefold()
        if wanted and _text(row, column).casefold() == wanted:
            return step
    return 0


def _candidates(
    loans: Sequence[RvRow], issuer_rows: Sequence[RvRow], anchor: RvRow, skip: frozenset[str]
) -> tuple[list[tuple[int, RvRow]], Counter[str]]:
    """One tranche per qualifying peer issuer with its ladder step, and the counts of candidates
    left out by reason (steps 2 to 5)."""
    carriers: dict[str, set[str]] = defaultdict(set)
    for row in loans:
        if bloomberg := _text(row, "Bloomberg").upper():
            carriers[bloomberg].add(_name(row))
    own_names = {_name(row) for row in issuer_rows}
    own_rows = {(row.tab, row.line) for row in issuer_rows}
    day = _maturity(anchor)
    if day is None:
        raise ValueError("the anchor's maturity was not checked")
    window = (_shifted(day, -MAX_YEARS), _shifted(day, MAX_YEARS))
    excluded: Counter[str] = Counter()
    passing: dict[str, list[RvRow]] = defaultdict(list)
    for row in loans:
        if (row.tab, row.line) in own_rows:
            continue  # an issuer row is the anchor's side, not a candidate (step 2)
        if _name(row) in own_names:
            excluded["own"] += 1
        elif not (_text(row, "FIGI") or len(carriers[_text(row, "Bloomberg").upper()]) == 1):
            excluded["no durable identity"] += 1
        elif skip.intersection(_ids(row)):
            excluded["added by the analyst"] += 1
        elif reason := _reason(row, anchor, window):
            excluded[reason] += 1
        else:
            passing[_name(row)].append(row)
    reps = [min(rows, key=_rep_key) for rows in passing.values()]
    excluded["other tranche of the same issuer"] = sum(map(len, passing.values())) - len(reps)
    tagged = [(_step_of(row, anchor), row) for row in reps]
    excluded["other sector"] = sum(1 for step, _ in tagged if not step)
    return [t for t in tagged if t[0]], +excluded


def _ordered(anchor: RvRow, tagged: list[tuple[int, RvRow]]) -> list[tuple[int, RvRow]]:
    """Step 7: ladder step, notch distance, maturity distance in days, Size descending, id."""
    anchor_moodys, anchor_day = _moodys(anchor), _maturity(anchor)
    if anchor_moodys is None:
        raise ValueError("the anchor's Moody's rating was not checked")
    if anchor_day is None:
        raise ValueError("the anchor's maturity was not checked")

    def key(item: tuple[int, RvRow]) -> tuple[object, ...]:
        step, row = item
        moodys, day = _moodys(row), _maturity(row)
        if moodys is None:
            raise ValueError("a candidate's Moody's rating was not checked")
        if day is None:
            raise ValueError("a candidate's maturity was not checked")
        size = d13_order(_number(row, "Size"), 0, "")[0]
        return (
            *(step, abs(moodys - anchor_moodys), abs((day - anchor_day).days), size),
            *(_text(row, "Bloomberg").upper(), row.tab, row.line),
        )

    return sorted(tagged, key=key)


def _analyst_rows(
    loans: Sequence[RvRow], issuer_rows: Sequence[RvRow], wanted: Sequence[str]
) -> tuple[list[RvRow], list[str]]:
    """The listed loans found in the workbook (first LIMIT, in the order listed, none the
    issuer's own) and the ids not found. An issuer loan in the list is skipped; the `market_peers`
    contract (B2c) refuses such a loan upstream."""
    by_id: dict[str, RvRow] = {}
    for book_row in sorted(loans, key=lambda r: (r.tab, r.line)):
        for i in _ids(book_row):
            by_id.setdefault(i, book_row)
    own = {i for row in issuer_rows for i in _ids(row)}
    found: list[RvRow] = []
    absent: list[str] = []
    for loan in dict.fromkeys(w.strip().upper() for w in wanted if w.strip()):
        row = by_id.get(loan)
        if loan in own:
            continue
        if row is None:
            absent.append(loan)
        elif row not in found:
            found.append(row)
    return found[:LIMIT], absent


def select_peers(
    loans: Sequence[RvRow],
    issuer_rows: Sequence[RvRow],
    mode: Mode,
    analyst_loans: Sequence[str] = (),
) -> Selection:
    """The D377 selection. `analyst_loans` are loan ids (FIGI or Bloomberg): the added loans in
    `auto` mode (first, unfiltered, in the order added), the whole set in `picked` mode."""
    anchor, no_anchor = _anchor(issuer_rows)
    chosen, absent = _analyst_rows(loans, issuer_rows, analyst_loans)
    anchor_id = _loan_id(anchor) if anchor else None
    fixed_role: Role = "picked" if mode == "picked" else "added"
    fixed = tuple(Peer(_loan_id(row), fixed_role, 0, row) for row in chosen)
    if mode == "picked":
        return Selection(
            *(anchor_id, mode, 0, PICKED_LABEL, fixed, (), None, None, None, tuple(absent))
        )
    if anchor is None or no_anchor:
        return Selection(
            *(anchor_id, mode, 0, None, fixed, (), no_anchor, None, None, tuple(absent))
        )
    skip = frozenset(i for row in chosen for i in _ids(row))
    tagged, excluded = _candidates(loans, issuer_rows, anchor, skip)
    step = 1 if sum(1 for s, _ in tagged if s == 1) >= MIN_PEERS else 2
    qualifying = [t for t in tagged if t[0] == 1] if step == 1 else tagged
    insufficient = None
    if len(qualifying) < MIN_PEERS:
        insufficient = f"Insufficient peers: {len(qualifying)} peer issuers found, three are needed"
        qualifying, step = [], 0
    ordered = _ordered(anchor, qualifying)
    room = LIMIT - len(fixed)
    peers = tuple(Peer(_loan_id(row), "peer", s, row) for s, row in ordered[:room])
    more = len(ordered) - room
    return Selection(
        anchor_id,
        mode,
        step,
        f"same {_STEPS[step][1]} sector ({_text(anchor, _STEPS[step][0])})" if step else None,
        fixed + peers,
        tuple(sorted(excluded.items())),
        None,
        insufficient,
        f"{more} qualifying issuers not selected (limit {LIMIT})" if more > 0 else None,
        tuple(absent),
    )
