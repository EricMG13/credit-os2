"""Coverage's market read: instruments matched to issuers, tenor bucket, composite rating.

Docs: docs/superpowers/specs/2026-11-30-redo-redesign.md sections 6.1 and 6.5; rulings A-5, A-6,
D-11, R15-4, R15-6, R15-9, R15-11, R15-17. Every value is sent as the file wrote it; a blank cell
is missing, never zero. Unmatched rows (unlisted or ambiguous issuers) are not sent. The file's
path and read history never enter the reply."""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from deploy_workflow.market_file import MarketIssuer, MarketRow, match_market_rows
from deploy_workflow.owners.cp2h import COMBINED_SCALE

NR = "NR"
RUN_START = "entered at run start"
NO_MATURITY = "maturity not stated"
NO_READ_TIME = "read time not stated"
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")
# The agencies, the file's columns for each, and the written unit of each measure.
_AGENCIES = (
    ("Moody's", "moodys", "moodys_date"),
    ("S&P", "sp", "sp_date"),
    ("Fitch", "fitch", "fitch_date"),
)
_UNITS = {"yield": "%", "dm": "bps", "spread": "bps"}
_PLAIN = ("price", "size")
# One position is one notch; Moody's and S&P/Fitch share positions 1-21, so the S&P list names them.
_SYMBOL = {n: s for s, n in COMBINED_SCALE["S&P"].items()}
_SENIORITY = {"1l": 0, "2l": 1, "secured": 2, "unsecured": 3}
_OTHER = 4


def bucket(symbol: str) -> str:
    """The rating bucket of an S&P/Fitch symbol: its letters without `+`/`-`; CCC, CC and C are
    one bucket, SD and D another."""
    letters = symbol.rstrip("+-")
    if letters in ("CC", "C"):
        return "CCC"
    return "D" if letters == "SD" else letters


def composite(ratings: Sequence[tuple[str, str]]) -> str:
    """The composite of (agency, rating) pairs on the S&P/Fitch scale: the middle of three, the
    lower of two, the one; none (or none on a scale) is `NR`. Callers pass only mapped pairs."""
    positions = sorted(COMBINED_SCALE[agency][rating] for agency, rating in ratings)
    if not positions:
        return NR
    chosen = positions[1] if len(positions) == 3 else positions[-1]
    return _SYMBOL[chosen]


def _mapped(
    written: Iterable[tuple[str, str, str | None]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    """Each (agency, rating, date) as written, the ones left out with a reason, the composite."""
    agencies: list[dict[str, Any]] = []
    unmapped: list[dict[str, Any]] = []
    mapped: list[tuple[str, str]] = []
    for agency, rating, at in written:
        agencies.append({"agency": agency, "rating": rating, "date": at})
        if rating in COMBINED_SCALE.get(agency, {}):
            mapped.append((agency, rating))
        else:
            unmapped.append({"agency": agency, "rating": rating, "reason": "not on the scale"})
    return agencies, unmapped, composite(mapped)


def _row_ratings(values: Mapping[str, str]) -> list[tuple[str, str, str | None]]:
    return [
        (agency, values[column], values.get(date_column) or None)
        for agency, column, date_column in _AGENCIES
        if values.get(column)
    ]


def _add_years(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year + years)
    except ValueError:  # 29 February in a year without one: the day before March.
        return day.replace(year=day.year + years, day=28)


def tenor(maturity: str, read_at: str | None) -> tuple[str | None, str | None]:
    """(bucket, reason). Under 3 years: maturity before read date + 3 calendar years; 3 to 5
    years: from that date to read date + 5 years inclusive; over 5 years: after (R15-9)."""
    if not _ISO.fullmatch(maturity):
        return None, NO_MATURITY
    try:
        due = date.fromisoformat(maturity)
    except ValueError:
        return None, NO_MATURITY
    if not read_at or not _ISO.match(read_at):
        return None, NO_READ_TIME
    try:
        read = date.fromisoformat(read_at[:10])
    except ValueError:
        return None, NO_READ_TIME
    if due < _add_years(read, 3):
        return "under 3 years", None
    return ("3 to 5 years" if due <= _add_years(read, 5) else "over 5 years"), None


def _measure(values: Mapping[str, str], key: str) -> dict[str, Any]:
    text = values.get(key, "")
    found: dict[str, Any] = {"text": text} if text else {"missing": True}
    if key in _UNITS:
        found["unit"] = _UNITS[key]
    return found


def _instrument(
    key: str, row: MarketRow, read_at: str | None
) -> tuple[dict[str, Any], tuple[int, Decimal | None]]:
    values = row.values
    agencies, unmapped, combined = _mapped(_row_ratings(values))
    bucket_, why = tenor(values.get("maturity", ""), read_at)
    maturity: dict[str, Any] = {"text": values.get("maturity", "") or None}
    item: dict[str, Any] = {
        "issuer": key,
        "line": row.line,
        "instrument": values["instrument"],
        "seniority": values.get("seniority", ""),
        "currency": values.get("currency", ""),
        "maturity": maturity,
        "tenor": bucket_,
        "ratings": agencies,
        "composite": combined,
        "compositeBucket": bucket(combined) if combined != NR else NR,
        "computed": True,
    }
    if why:
        maturity["reason"] = why
    if unmapped:
        item["unmapped"] = unmapped
    for name in (*_PLAIN, *_UNITS):
        item[name] = _measure(values, name)
    try:
        parsed = Decimal(values.get("size", "").replace(",", ""))
        size: Decimal | None = parsed if parsed.is_finite() else None
    except InvalidOperation:
        size = None
    return item, (_SENIORITY.get(values.get("seniority", "").casefold(), _OTHER), size)


def _senior(
    found: list[tuple[dict[str, Any], tuple[int, Decimal | None]]],
) -> dict[str, Any] | None:
    """The most senior instrument with a mapped rating; a tie goes to the larger size, then the
    first file row (R15-6)."""
    rated = [(i, k) for i, k in found if i["composite"] != NR]
    if not rated:
        return None
    best = min(
        rated,
        key=lambda pair: (
            pair[1][0],
            -(pair[1][1] if pair[1][1] is not None else Decimal("-Infinity")),
            pair[0]["line"],
        ),
    )
    return best[0]


NOT_READ = "context not read"


def _issuer_rating(
    own: list[tuple[dict[str, Any], tuple[int, Decimal | None]]],
    entered: Sequence[Mapping[str, str]],
    unread: bool = False,
) -> dict[str, Any]:
    picked = _senior(own)
    if picked is not None:
        agencies, unmapped, combined = _mapped(
            (a["agency"], a["rating"], a["date"]) for a in picked["ratings"]
        )
        return {
            "composite": combined,
            "bucket": bucket(combined),
            "source": "market",
            "instrument": picked["instrument"],
            "agencies": agencies,
            "unmapped": unmapped,
        }
    written = [
        (r["agency"], r["rating"], r.get("as_of") or None)
        for r in entered
        if r.get("scope") == "issuer" and r.get("rating")
    ]
    agencies, unmapped, combined = _mapped(written)
    out: dict[str, Any] = {
        "composite": combined,
        "bucket": bucket(combined) if combined != NR else NR,
        "source": RUN_START if combined != NR else None,
        "instrument": None,
        "agencies": agencies,
        "unmapped": unmapped,
    }
    if unread and combined == NR:
        out["reason"] = NOT_READ  # The run's context was refused, which is not "none entered".
    return out


def run_start_bucket(entered: Sequence[Mapping[str, str]]) -> str:
    """The rating bucket of a run's entered issuer ratings alone (NR when none map)."""
    return str(_issuer_rating([], entered)["bucket"])


def market_reply(
    snapshot: Any,
    bands: Mapping[str, Sequence[float]],
    identities: Sequence[MarketIssuer],
    run_start_ratings: Mapping[str, Sequence[Mapping[str, str]]],
    unread: Collection[str] = (),
) -> dict[str, Any]:
    """The reply's `market`: matched instruments, each issuer's rating, the temperature bands.

    `snapshot` is the desk's `Snapshot`; `identities` come from `market.issuer_identities`;
    `run_start_ratings` maps an issuer key to its newest run's context `ratings` (keys `agency`,
    `scope`, `rating`, `outlook`, `as_of`; R15-20); `unread` the issuer keys whose newest
    run's pinned context was refused; those with no rating say `reason: "context not read"`."""
    matched = match_market_rows(snapshot.rows, identities)
    held: dict[str, list[tuple[dict[str, Any], tuple[int, Decimal | None]]]] = {}
    flat: list[dict[str, Any]] = []  # file order
    for item in matched:
        if item.issuer is not None:
            made = _instrument(item.issuer, item.row, snapshot.read_at)
            held.setdefault(item.issuer, []).append(made)
            flat.append(made[0])
    return {
        "readAt": snapshot.read_at,
        "stale": snapshot.stale,
        "bands": {key: list(value) for key, value in bands.items()},
        "instruments": flat,
        "issuers": {
            ident.key: _issuer_rating(
                held.get(ident.key, []), run_start_ratings.get(ident.key, ()), ident.key in unread
            )
            for ident in identities
        },
    }
