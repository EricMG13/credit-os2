"""The market backdrop: one deterministic post a day, written by code from the public CSV of FRED,
the European Central Bank (ECB Data Portal) and the Bank of England
(docs/superpowers/specs/2026-11-25-signal-issuers-filings-market.md, section 5;
docs/superpowers/specs/2026-12-02-free-market-sources.md, C2). No AI.

The source. One source of kind ``market`` (``propose``, on the command line), which the owner
approves like any other. Each series is fetched through the fetch function the ingest pass uses
(``fetch.fetch`` and its rules), one request per series, with no validators, at the address
``series_url`` builds from its stored id: a bare id is a FRED series (``SERIES_URL``),
``ECB:<FLOW>/<KEY>`` an ECB series, ``BOE:<CODE>`` a Bank of England one. An id is checked against
its provider's pattern before any address is built (``_check_series``, ``series_url``); ECB and
BoE ask for the 400 days before today (UTC). A 0-byte or header-only answer of the ECB or the Bank
of England is a series with no observation (its row says so), never zero.

When. Once a UTC day, at or after the stored hour (``hour``, default ``DEFAULT_HOUR``; a stored
value outside 0 to 23 is taken as the default, with a logged warning), the background loop's
market job makes one attempt (``run_due``). An attempt that read no series, or that raised (logged;
its check names the error's type only), records a failed check and is tried again ``RETRY_AFTER``
later, the same UTC day; so a fault never makes the loop fetch every tick. ``post_now`` (``signal
market post``) makes today's attempt now. At most one post a UTC day: two processes writing it at
once find each other's in one write transaction, and the later one writes nothing.

The arithmetic. Every value is a ``Decimal`` read from the CSV's text, never a float; "." (FRED) or
an empty cell is a missing observation, never zero, and is passed over; an observation dated after
today (UTC) is left out, with a note in its row. Per series: the latest observation and its own
date; the previous one (the latest before it); the latest on or before seven days earlier
("1W"); the latest on or before 1, 3, 6, and 12 calendar months earlier, clamped to each month's
last day ("1M", "3M", "6M", "1Y"); and the latest on or before Dec 31 of the prior year ("YTD"). A
change is latest minus earlier, exact; it is shown in basis points for a series in
Percent and as the plain difference with the unit otherwise, with its sign only, no word judging
it.

The post. Written only when some series has an observation newer than the newest one a post
carried for that series (``market_series.posted``, kept per series, so a series that failed
yesterday and is back unchanged writes nothing). Kind ``market``; title "Market backdrop: <the UTC
day it is written>"; the stored summary one compact line, "As of <the newest observation's date>,
change from the previous observation: " then each series' short name, value, its own date when
that differs, and its change from its previous observation, at most 300 characters; the full table
in ``market_posts`` (exact text, ISO dates), delivered separately. A series that could not be
fetched or read (whatever its fetch or its CSV raised) says so in its row, and the others are still
posted; each series' last outcome is kept (``market_series.problem``, ``failing_since``) and the
source's health says how many could not be read (``failing_note``). A market post is not folded,
matched to a topic or an issuer, or given to the AI pass, and no digest takes it.
"""

from __future__ import annotations

import csv
import io
import json
import logging
import re
import sqlite3
import sys
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from urllib.parse import urlsplit

from deploy_workflow.intel.windows import subtract_calendar_months
from deploy_workflow.signal import fetch, texts
from deploy_workflow.signal.feeds import SUMMARY_LIMIT
from deploy_workflow.signal.fetch import Fetched, FetchRefused
from deploy_workflow.signal.store import (
    MARKET,
    Check,
    Conflict,
    Missing,
    StoreError,
    _utc_text,
    _write_transaction,
    fresh_id,
    get_setting,
    insert_source,
    last_check,
    plain_text,
    record_check,
    set_setting,
    sources,
)

log = logging.getLogger(__name__)

SOURCE_NAME = "Market backdrop (FRED)"
SOURCE_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
SERIES_URL = SOURCE_URL + "?id={id}"
POST_LINK = "https://fred.stlouisfed.org/"
ACCEPT = "text/csv, */*;q=0.5"
BOE_HOST = "www.bankofengland.co.uk"
USER_AGENT = f"Python-urllib/{sys.version_info.major}.{sys.version_info.minor}"
DEFAULT_HOUR = 7
HOUR_KEY = "market_hour"
MAX_SERIES = 20
RETRY_AFTER = timedelta(hours=1)
PERCENT = "Percent"
LABELS = ("Previous", "1W", "1M", "3M", "6M", "YTD", "1Y")
NOTHING_READ = "no series could be read"
NO_SERIES = "the market post reads no series; add one with: signal market series add"
FRED_ID = re.compile(r"[A-Z0-9_]{1,40}")
_ECB_ID = re.compile(r"ECB:([A-Z0-9_]{1,20})/([A-Z0-9_.]{1,80})")
_BOE_DATE = re.compile(r"[0-9]{2} [A-Za-z]{3} [0-9]{4}", re.ASCII)
_BOE_ID = re.compile(r"BOE:([A-Z0-9]{1,12})")
ECB_URL = (
    "https://data-api.ecb.europa.eu/service/data/{flow}/{key}?format=csvdata&startPeriod={start}"
)
BOE_URL = (
    "https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp"
    "?csv.x=yes&Datefrom={start}&Dateto=now&SeriesCodes={code}&CSVF=TN&UsingCodes=Y"
)
LOOKBACK = timedelta(days=400)
NOT_AN_ID = "Not a series id: {id}. Use a FRED id (DGS10), ECB:<FLOW>/<KEY> or BOE:<CODE>."
BOE_SONIA_ID = "BOE:IUDSOIA"
# The attribution texts, byte for byte from docs/rulings/2026-12-02-free-market-sources.md.
BOE_SONIA_NOTICE = (
    "SONIA and/or SONIA Compounded Index data licensed under the Open Government Licence v3.0 and"
    " copyright the Governor and Company of the Bank of England. The trade marks \u201cBank of"
    " England\u201d and \u201cSONIA\u201d are registered trade marks of the Bank of England."
)
ECB_BACKDROP_NOTICE = (
    "Source: European Central Bank (ECB Data Portal, data-api.ecb.europa.eu). The changes shown"
    " are computed by Signal from the ECB's published values and are not ECB figures."
)
ICE_NOTICE = (
    "Copyright, 2023, ICE Data Indices. Reproduction of this data in any form is prohibited"
    " except with the prior written permission of ICE Data Indices."
)
_NUMBER = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_DATE_COLUMNS = ("observation_date", "date")
_MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)  # fmt: skip
_ICE = "ICE Data Indices, LLC, via FRED"
FRED_SOURCE = "FRED"
ECB_SOURCE = "European Central Bank (ECB Data Portal)"
BOE_SOURCE = "Bank of England"
_FRB = "Board of Governors of the Federal Reserve System (US), via FRED"
_TREASURY = "Market Yield on U.S. Treasury Securities at {}-Year Constant Maturity, Quoted on an"


class MarketError(ValueError):
    """A CSV that cannot be read, said in one sentence."""


@dataclass(frozen=True)
class Series:
    id: str
    title: str
    short: str
    unit: str
    source: str


DEFAULTS = (
    Series("BAMLH0A0HYM2", "ICE BofA US High Yield Index Option-Adjusted Spread", "US HY",
           PERCENT, _ICE),
    Series("BAMLH0A1HYBB", "ICE BofA BB US High Yield Index Option-Adjusted Spread", "US BB",
           PERCENT, _ICE),
    Series("BAMLH0A2HYB", "ICE BofA Single-B US High Yield Index Option-Adjusted Spread", "US B",
           PERCENT, _ICE),
    Series("BAMLH0A3HYC", "ICE BofA CCC & Lower US High Yield Index Option-Adjusted Spread",
           "US CCC", PERCENT, _ICE),
    Series("BAMLHE00EHYIOAS", "ICE BofA Euro High Yield Index Option-Adjusted Spread", "Euro HY",
           PERCENT, _ICE),
    Series("DGS2", _TREASURY.format(2) + " Investment Basis", "UST 2y", PERCENT, _FRB),
    Series("DGS10", _TREASURY.format(10) + " Investment Basis", "UST 10y", PERCENT, _FRB),
    Series("SOFR", "Secured Overnight Financing Rate", "SOFR", PERCENT,
           "Federal Reserve Bank of New York, via FRED"),
    Series("ECB:EST/B.EU000A2X2A25.WT", "Euro short-term rate (€STR)", "€STR", PERCENT,
           ECB_SOURCE),
    Series("ECB:YC/B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y",
           "Euro area AAA government bond yield, 10-year spot rate", "EUR AAA 10y", PERCENT,
           ECB_SOURCE),
    Series("BOE:IUDSOIA", "Sterling Overnight Index Average (SONIA)", "SONIA", PERCENT,
           BOE_SOURCE),
    Series(
        "T10Y2Y",
        "10-Year Treasury Constant Maturity Minus 2-Year Treasury Constant Maturity",
        "UST 10y-2y",
        PERCENT,
        "Federal Reserve Bank of St. Louis, via FRED",
    ),
)  # fmt: skip


@dataclass(frozen=True)
class Observation:
    day: date
    value: Decimal
    text: str  # as the CSV wrote it


@dataclass(frozen=True)
class Change:
    label: str
    since: date | None  # the earlier observation's date; None: there is none
    change: Decimal | None  # latest minus earlier, in the series' unit


@dataclass(frozen=True)
class Row:
    series: Series
    latest: Observation | None
    changes: tuple[Change, ...]
    problem: str | None  # why the row has no value
    note: str | None = None  # what was left out of a row that has one (a date after today)

    @property
    def said(self) -> str | None:
        """The row's delivered note: why it has no value, else what was left out."""
        return self.problem or self.note


@dataclass(frozen=True)
class Outcome:
    story_id: int | None
    reason: str
    ok: bool = True  # False: the attempt read no series (or failed), so its check failed


Fetch = Callable[[str, str | None, str | None], Fetched]


def fetch_series(url: str, etag: str | None, modified: str | None) -> Fetched:
    """Fetch one series' CSV with CSV Accept and the User-Agent its host accepts.

    FRED drops connections for User-Agents starting Mozilla/5.0, so it is asked as Python-urllib;
    the Bank of England answers HTTP 403 to Python-urllib, so it gets Signal's feed User-Agent.
    """
    agent = fetch.USER_AGENT if urlsplit(url).hostname == BOE_HOST else USER_AGENT
    return fetch.fetch(url, etag, modified, accept=ACCEPT, user_agent=agent)


# Reading FRED's CSV


def _text(body: bytes) -> str:
    try:
        return body.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise MarketError("the CSV is not UTF-8 text") from None


def _observation(cells: list[str], line: int) -> tuple[date, Observation | None]:
    """The line's day and its observation (None: no observation that day, never zero)."""
    if len(cells) != 2:
        raise MarketError(f"line {line} does not hold two cells")
    stamp, value = cells[0].strip(), cells[1].strip()
    if not _DATE.fullmatch(stamp):
        raise MarketError(f"line {line}: {stamp!r} is not a date")
    try:
        day = date.fromisoformat(stamp)
    except ValueError:
        raise MarketError(f"line {line}: {stamp!r} is not a date") from None
    if value in ("", "."):
        return day, None
    if not _NUMBER.fullmatch(value):
        raise MarketError(f"line {line}: {value!r} is not a number")
    return day, Observation(day, Decimal(value), value)


Lines = Iterator[tuple[int, date, Observation | None]]


def _fred_lines(lines: list[list[str]], series_id: str) -> Lines:
    header = [cell.strip() for cell in lines[0]] if lines else []
    if len(header) != 2 or header[0].lower() not in _DATE_COLUMNS or header[1].upper() != series_id:
        raise MarketError(f"the CSV's header is not observation_date,{series_id}")
    for line, cells in enumerate(lines[1:], start=2):
        if cells:
            yield (line, *_observation(cells, line))


def _ecb_lines(lines: list[list[str]]) -> Lines:
    """The ECB's CSV: columns by header name; no body at all is a series with no observation."""
    if not lines:
        return
    header = [cell.strip() for cell in lines[0]]
    if "TIME_PERIOD" not in header or "OBS_VALUE" not in header:
        raise MarketError("the CSV's header has no TIME_PERIOD and OBS_VALUE columns")
    at, valued = header.index("TIME_PERIOD"), header.index("OBS_VALUE")
    for line, cells in enumerate(lines[1:], start=2):
        if not cells:
            continue
        if len(cells) != len(header):
            raise MarketError(f"line {line} does not hold {len(header)} cells")
        yield (line, *_observation([cells[at], cells[valued]], line))


def _boe_day(stamp: str, line: int) -> date:
    parts = stamp.split(" ")
    months = [name[:3].lower() for name in _MONTHS]
    if not _BOE_DATE.fullmatch(stamp) or parts[1].lower() not in months:
        raise MarketError(f"line {line}: {stamp!r} is not a date")
    try:
        return date(int(parts[2]), months.index(parts[1].lower()) + 1, int(parts[0]))
    except ValueError:
        raise MarketError(f"line {line}: {stamp!r} is not a date") from None


def _boe_lines(lines: list[list[str]], code: str) -> Lines:
    """The Bank of England's CSV: header ``DATE,<code>``, dates "19 Oct 2026"."""
    if not lines:
        return
    header = [cell.strip() for cell in lines[0]]
    if len(header) != 2 or header[0].upper() != "DATE" or header[1].upper() != code:
        raise MarketError(f"the CSV's header is not DATE,{code}")
    for line, cells in enumerate(lines[1:], start=2):
        if not cells:
            continue
        if len(cells) != 2:
            raise MarketError(f"line {line} does not hold two cells")
        day, value = _boe_day(cells[0].strip(), line), cells[1].strip()
        if value == "":
            yield line, day, None
        elif _NUMBER.fullmatch(value):
            yield line, day, Observation(day, Decimal(value), value)
        else:
            raise MarketError(f"line {line}: {value!r} is not a number")


def parse_csv(body: bytes, series_id: str) -> list[Observation]:
    """The observations of the provider's CSV for `series_id` (FRED, ``ECB:`` or ``BOE:``), oldest
    first; MarketError otherwise. A 0-byte ECB or BoE body, or a header-only one, holds none."""
    lines = list(csv.reader(io.StringIO(_text(body))))
    series_id = series_id.strip().upper()  # the form checked_id stores
    if series_id.startswith("ECB:"):
        read = _ecb_lines(lines)
    elif series_id.startswith("BOE:"):
        read = _boe_lines(lines, series_id[4:])
    else:
        read = _fred_lines(lines, series_id)
    found: list[Observation] = []
    previous: date | None = None
    for line, day, held in read:
        if previous is not None and day <= previous:
            raise MarketError(f"line {line}: {day} is not after the line before")
        previous = day
        if held is not None:
            found.append(held)
    return found


# The table


def month_before(day: date) -> date:
    """The same day of the month before, clamped to that month's last day."""
    return subtract_calendar_months(day, 1)


def _on_or_before(observed: Sequence[Observation], limit: date) -> Observation | None:
    """The latest observation on or before `limit` (`observed` is oldest first)."""
    return next((one for one in reversed(observed) if one.day <= limit), None)


def table_row(series: Series, observed: Sequence[Observation]) -> Row:
    """The row of a series from its observations (oldest first)."""
    if not observed:
        return Row(series, None, (), "No observation in the data")
    latest = observed[-1]
    limits = (
        latest.day - timedelta(days=1),
        latest.day - timedelta(days=7),
        subtract_calendar_months(latest.day, 1),
        subtract_calendar_months(latest.day, 3),
        subtract_calendar_months(latest.day, 6),
        date(latest.day.year - 1, 12, 31),
        subtract_calendar_months(latest.day, 12),
    )
    changes = []
    for label, limit in zip(LABELS, limits, strict=True):
        earlier = _on_or_before(observed, limit)
        changes.append(
            Change(label, None, None)
            if earlier is None
            else Change(label, earlier.day, latest.value - earlier.value)
        )
    return Row(series, latest, tuple(changes), None)


def _until(observed: list[Observation], today: date | None) -> tuple[list[Observation], str | None]:
    """The observations dated today (UTC) or earlier, and a note on those left out."""
    if today is None or not observed or observed[-1].day <= today:
        return observed, None
    kept = [one for one in observed if one.day <= today]
    later = len(observed) - len(kept)
    first = next(one.day for one in observed if one.day > today)
    if later == 1:
        return kept, f"An observation dated {first.isoformat()}, after today (UTC), was left out"
    return (
        kept,
        f"{later} observations dated after today (UTC), from {first.isoformat()}, were left out",
    )


def row_of(series: Series, body: bytes, today: date | None = None) -> Row:
    """The row of a series from its CSV bytes; a CSV that cannot be read is said in the row, and
    an observation dated after `today` (UTC; None: no such check) is left out with a note. Any
    failure to read the CSV is this series' row only: the other series still post."""
    try:
        observed, note = _until(parse_csv(body, series.id), today)
        row = table_row(series, observed)  # its date arithmetic can leave the calendar (year 1)
    except MarketError as error:
        return Row(series, None, (), f"Could not be read: {error}")
    except (csv.Error, ValueError, ArithmeticError) as error:  # one series' failure, in its row
        return Row(
            series,
            None,
            (),
            f"Could not be read: the CSV could not be parsed ({type(error).__name__})",
        )
    return replace(row, note=note)


def _plain(amount: Decimal) -> str:
    text = format(amount, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def change_text(change: Decimal, unit: str) -> str:
    """ "+4 bp", "-3.5 bp", "0 bp" for a series in Percent; "-1.5 Index" for any other unit."""
    amount = change * 100 if unit == PERCENT else change
    suffix = "bp" if unit == PERCENT else unit
    if amount == 0:
        return f"0 {suffix}"
    return f"{'+' if amount > 0 else '-'}{_plain(abs(amount))} {suffix}"


def value_text(text: str, unit: str) -> str:
    return f"{text}%" if unit == PERCENT else f"{text} {unit}"


def short_date(day: date, newest: date) -> str:
    """ "21 Nov"; with its year ("2 Sep 2025") when that differs from `newest`'s."""
    text = f"{day.day} {_MONTHS[day.month - 1][:3]}"
    return text if day.year == newest.year else f"{text} {day.year}"


def _entry(row: Row, newest: date) -> str:
    if row.latest is None:
        return f"{row.series.short} not available"
    head = f"{row.series.short} {value_text(row.latest.text, row.series.unit)}"
    first = row.changes[0]
    said = [] if row.latest.day == newest else [short_date(row.latest.day, newest)]
    if first.change is not None:
        said.append(change_text(first.change, row.series.unit))
    return f"{head} ({', '.join(said)})" if said else head


def summary(rows: Sequence[Row]) -> str:
    """One line: the newest observation's date, then every row (a value of another date carries
    its own; the change is from the series' previous observation), cut to whole entries within
    SUMMARY_LIMIT characters."""
    days = [row.latest.day for row in rows if row.latest is not None]
    if not days:
        return f"{len(rows)} series, none available"
    newest = max(days)
    head = f"As of {short_date(newest, newest)}, change from the previous observation: "
    entries = [_entry(row, newest) for row in rows]
    whole = head + "; ".join(entries)
    if len(whole) <= SUMMARY_LIMIT:
        return whole
    for kept in range(len(entries) - 1, 0, -1):
        line = head + "; ".join(entries[:kept]) + f"; and {len(entries) - kept} more series"
        if len(line) <= SUMMARY_LIMIT:
            return line
    return f"{len(entries)} series"


def long_date(day: date) -> str:
    return f"{day.day} {_MONTHS[day.month - 1]} {day.year}"


# Stored tables


def _stored(row: Row) -> dict[str, object]:
    latest = row.latest
    return {
        "id": row.series.id,
        "title": row.series.title,
        "short": row.series.short,
        "unit": row.series.unit,
        "source": row.series.source,
        "value": None if latest is None else latest.text,
        "date": None if latest is None else latest.day.isoformat(),
        "changes": [
            {
                "label": c.label,
                "since": None if c.since is None else c.since.isoformat(),
                "change": None if c.change is None else str(c.change),
            }
            for c in row.changes
        ],
        "problem": row.problem,
        "note": row.note,
    }


def _row(held: dict[str, object]) -> Row:
    series = Series(*(str(held[key]) for key in ("id", "title", "short", "unit", "source")))
    value, day = held["value"], held["date"]
    latest = (
        None
        if value is None or day is None
        else Observation(date.fromisoformat(str(day)), Decimal(str(value)), str(value))
    )
    changes = tuple(
        Change(
            str(c["label"]),
            None if c["since"] is None else date.fromisoformat(str(c["since"])),
            None if c["change"] is None else Decimal(str(c["change"])),
        )
        for c in held["changes"]  # type: ignore[attr-defined]
    )
    problem, note = held["problem"], held.get("note")
    return Row(
        series,
        latest,
        changes,
        None if problem is None else str(problem),
        None if note is None else str(note),
    )


def post_rows(db: sqlite3.Connection, story_id: int) -> list[Row]:
    """The stored table of a market post (empty when the story is none)."""
    row = db.execute("SELECT rows FROM market_posts WHERE story_id=?", (story_id,)).fetchone()
    return [] if row is None else [_row(held) for held in json.loads(row["rows"])]


def tables(db: sqlite3.Connection, ids: Sequence[int]) -> dict[int, tuple[date, list[Row]]]:
    """The as-of date and table of each listed story that is a market post."""
    found: dict[int, tuple[date, list[Row]]] = {}
    unique = sorted(set(ids))
    for start in range(0, len(unique), 500):
        part = unique[start : start + 500]
        rows = db.execute(
            "SELECT story_id, as_of, rows FROM market_posts WHERE story_id IN"
            f" ({', '.join('?' * len(part))})",
            part,
        ).fetchall()
        for held in rows:
            table = [_row(one) for one in json.loads(held["rows"])]
            found[int(held["story_id"])] = (date.fromisoformat(held["as_of"]), table)
    return found


# Delivered (the snapshot's format 2: a market story's ``market`` key)


def _day(day: date, now: datetime) -> str:
    return texts.day(datetime(day.year, day.month, day.day, tzinfo=UTC), now)


def notices(rows: Sequence[Row]) -> list[str]:
    """The attribution texts the rows owe, each once: the Bank of England's for a ``BOE:IUDSOIA``
    row, the ECB's for any ``ECB:`` row, ICE's for any row sourced from ICE."""
    ids = [row.series.id.strip().upper() for row in rows]
    held = [
        (BOE_SONIA_ID in ids, BOE_SONIA_NOTICE),
        (any(ident.startswith("ECB:") for ident in ids), ECB_BACKDROP_NOTICE),
        (
            any(i.startswith("BAML") for i in ids) or any(r.series.source == _ICE for r in rows),
            ICE_NOTICE,
        ),
    ]
    return [text for owed, text in held if owed]


def delivered(as_of: date, rows: Sequence[Row], now: datetime) -> dict[str, object]:
    """A market post's table as the page draws it: ``{asOf, rows, notices}``; each row ``{id, name,
    short, unit, value, date, changes: [{label, since, value}], source, note}``, every text written
    here (a value as the provider wrote it, a date as "21 Nov", a change as "+4 bp"; null where
    there is none). ``notices``: the attribution texts the rows owe (``notices()``), each once."""
    return {
        "asOf": long_date(as_of),
        "rows": [_delivered_row(row, now) for row in rows],
        "notices": notices(rows),
    }


def _delivered_row(row: Row, now: datetime) -> dict[str, object]:
    latest, unit = row.latest, row.series.unit
    return {
        "id": row.series.id,
        "name": row.series.title,
        "short": row.series.short,
        "unit": unit,
        "value": None if latest is None else latest.text,
        "date": None if latest is None else _day(latest.day, now),
        "changes": [
            {
                "label": change.label,
                "since": None if change.since is None else _day(change.since, now),
                "value": None if change.change is None else change_text(change.change, unit),
            }
            for change in row.changes
        ],
        "source": row.series.source,
        "note": row.said,
    }


# The source, the series and the hour


def source(db: sqlite3.Connection) -> sqlite3.Row | None:
    """The market source (there is at most one), whatever its state."""
    held = [row for row in sources(db) if row["kind"] == MARKET]
    return held[0] if held else None


def checked_id(given: str) -> str:
    """The series id as stored (stripped, upper-cased); StoreError when it is no FRED id, no
    ``ECB:<FLOW>/<KEY>`` and no ``BOE:<CODE>``. Every address is built from a checked id only."""
    ident = given.strip().upper()
    if ":" in ident:
        ecb, boe = _ECB_ID.fullmatch(ident), _BOE_ID.fullmatch(ident)
        if boe or (
            ecb and ".." not in ident and not ecb[2].startswith(".") and not ecb[2].endswith(".")
        ):
            return ident
        raise StoreError(NOT_AN_ID.format(id=given))
    if not FRED_ID.fullmatch(ident):
        raise StoreError("a FRED series id is 1 to 40 letters, digits or underscores")
    return ident


def publisher(given: str) -> str:
    """The publisher a series' source names, from its id: ECB or BoE by prefix, ICE for a bare
    ``BAML`` id (ICE BofA), FRED for any other bare id."""
    ident = given.strip().upper()
    if ident.startswith("ECB:"):
        return ECB_SOURCE
    if ident.startswith("BOE:"):
        return BOE_SOURCE
    return _ICE if ident.startswith("BAML") else FRED_SOURCE


def series_url(series_id: str, today: date) -> str:
    """The address of a series' CSV (the id is checked here again): FRED's ``SERIES_URL``; for ECB
    and BoE the 400 days up to `today`."""
    ident = checked_id(series_id)
    if ident.startswith("ECB:"):
        flow, key = ident[4:].split("/", 1)
        start = (today - LOOKBACK).isoformat()
        return ECB_URL.format(flow=flow, key=key, start=start)
    if ident.startswith("BOE:"):
        then = today - LOOKBACK
        start = f"{then.day:02d}/{_MONTHS[then.month - 1][:3]}/{then.year}"
        return BOE_URL.format(start=start, code=ident[4:])
    return SERIES_URL.format(id=ident)


def _check_series(one: Series) -> Series:
    ident = checked_id(one.id)
    return Series(
        ident,
        plain_text(one.title, 200, "a series title"),
        plain_text(one.short, 20, "a short name"),
        plain_text(one.unit, 60, "a unit"),
        plain_text(one.source, 200, "a source"),
    )


def _insert_series(db: sqlite3.Connection, one: Series, now: datetime) -> None:
    if db.execute("SELECT 1 FROM market_series WHERE upper(trim(id))=?", (one.id,)).fetchone():
        raise Conflict(f"{one.id} is already a series of the market post")
    if db.execute("SELECT COUNT(*) FROM market_series").fetchone()[0] >= MAX_SERIES:
        raise Conflict(f"the market post reads at most {MAX_SERIES} series; remove one first")
    top = db.execute("SELECT COALESCE(MAX(position), 0) FROM market_series").fetchone()[0]
    db.execute(
        "INSERT INTO market_series(id, title, short, unit, source, position, added_at)"
        " VALUES(?, ?, ?, ?, ?, ?, ?)",
        (one.id, one.title, one.short, one.unit, one.source, int(top) + 1, _utc_text(now)),
    )


def propose(db: sqlite3.Connection, by: str, *, series: Sequence[Series] = DEFAULTS) -> int:
    """Store the market source as proposed, with `series` when none is stored; its id. Conflict
    when the market source is stored already."""
    checked = [_check_series(one) for one in series]
    now = datetime.now(UTC)
    with _write_transaction(db):
        held = source(db)
        if held is not None:
            raise Conflict(
                f"the market source is stored already: source {held['id']}, {held['state']}"
            )
        made = insert_source(db, SOURCE_NAME, MARKET, SOURCE_URL, by)
        if db.execute("SELECT COUNT(*) FROM market_series").fetchone()[0] == 0:
            for one in checked:
                _insert_series(db, one, now)
    return made


def add_series(db: sqlite3.Connection, one: Series, now: datetime) -> None:
    checked = _check_series(one)
    with _write_transaction(db):
        _insert_series(db, checked, now)


def remove_series(db: sqlite3.Connection, series_id: str) -> None:
    ident = series_id.strip().upper()
    with _write_transaction(db):
        if db.execute("DELETE FROM market_series WHERE upper(trim(id))=?", (ident,)).rowcount == 0:
            raise Missing(f"no series {ident} in the market post")


def series(db: sqlite3.Connection) -> list[Series]:
    rows = db.execute(
        "SELECT id, title, short, unit, source FROM market_series ORDER BY position, id"
    ).fetchall()
    return [
        Series(*(str(row[key]) for key in ("id", "title", "short", "unit", "source")))
        for row in rows
    ]


def hour(db: sqlite3.Connection) -> int:
    """The stored UTC hour; a stored value that is not a whole number from 0 to 23 (a hand edit)
    is taken as DEFAULT_HOUR, with a logged warning."""
    held = get_setting(db, HOUR_KEY)
    if held is None:
        return DEFAULT_HOUR
    if held.isascii() and held.isdecimal() and 0 <= int(held) <= 23:
        return int(held)
    log.warning("the stored market hour %r is not 0 to 23; %s is used", held[:20], DEFAULT_HOUR)
    return DEFAULT_HOUR


def set_hour(db: sqlite3.Connection, value: int, now: datetime) -> None:
    if isinstance(value, bool) or not 0 <= value <= 23:
        raise StoreError("the hour is a whole number from 0 to 23 (UTC)")
    set_setting(db, HOUR_KEY, str(value), now)


# Due and posting


def _approved(db: sqlite3.Connection) -> sqlite3.Row | None:
    held = source(db)
    return held if held is not None and held["state"] == "approved" else None


def due(db: sqlite3.Connection, now: datetime) -> bool:
    """Whether the approved market source's attempt is due at `now`: from today's hour (UTC), when
    no attempt was made since then, or the last one read no series and is RETRY_AFTER old."""
    held = _approved(db)
    if held is None:
        return False
    at = now.astimezone(UTC)
    slot = at.replace(hour=hour(db), minute=0, second=0, microsecond=0)
    if at < slot:
        return False
    previous = last_check(db, held["id"], as_of=now)
    if previous is None:
        return True
    checked = datetime.fromisoformat(previous["at"])
    if checked < slot:
        return True
    return not previous["ok"] and checked <= at - RETRY_AFTER


def _today(db: sqlite3.Connection, held: sqlite3.Row, now: datetime) -> int | None:
    """Today's (UTC) market post, if one is written."""
    row = db.execute(
        "SELECT id FROM stories WHERE source_id=? AND link_key=?",
        (held["id"], _key(now)),
    ).fetchone()
    return None if row is None else int(row["id"])


def _key(now: datetime) -> str:
    return f"market:{now.astimezone(UTC).date().isoformat()}"


def _fetch_one(one: Series, fetch_fn: Fetch, today: date) -> Row:
    """One series' row: whatever its fetch or its CSV raises is that row's "Could not be read"."""
    try:
        body = fetch_fn(series_url(one.id, today), None, None).body or b""
    except (FetchRefused, StoreError) as error:
        return Row(one, None, (), f"Could not be read: {error}")
    except Exception as error:  # a bug or a fault in one fetch must not cancel the others
        log.exception("fetching the market series %s failed", one.id)
        return Row(one, None, (), f"Could not be read: unexpected error ({type(error).__name__})")
    return row_of(one, body, today)


def _fetch_rows(db: sqlite3.Connection, fetch_fn: Fetch, now: datetime) -> list[Row]:
    today = now.astimezone(UTC).date()
    return [_fetch_one(one, fetch_fn, today) for one in series(db)]


def _note_outcomes(db: sqlite3.Connection, rows: Sequence[Row], now: datetime) -> None:
    """Record each series' outcome: why it could not be read (and since when), or that it was."""
    stamp = _utc_text(now)
    with _write_transaction(db):
        for row in rows:
            db.execute(
                "UPDATE market_series SET problem=?,"
                " failing_since=CASE WHEN ? IS NULL THEN NULL ELSE COALESCE(failing_since, ?) END"
                " WHERE id=?",
                (row.problem, row.problem, stamp, row.series.id),
            )


def failing_note(db: sqlite3.Connection, source_id: int) -> str | None:
    """For the market source: how many series its last attempt could not read, each with the UTC
    day it first failed ("2 of 8 series could not be read: US BB (since 23 Nov), ..."); None when
    every series was read or `source_id` is another source."""
    if source_id != _source_id(db):
        return None
    rows = db.execute("SELECT short, failing_since FROM market_series ORDER BY position, id")
    held = [(str(r["short"]), r["failing_since"]) for r in rows.fetchall()]
    failing = [(short, since) for short, since in held if since is not None]
    if not failing:
        return None
    named = ", ".join(f"{short} (since {_since(since)})" for short, since in failing)
    return f"{len(failing)} of {len(held)} series could not be read: {named}"


def _since(stamp: str) -> str:
    day = datetime.fromisoformat(stamp).astimezone(UTC).date()
    return short_date(day, day)


def _source_id(db: sqlite3.Connection) -> int | None:
    row = db.execute("SELECT id FROM sources WHERE kind=? ORDER BY id LIMIT 1", (MARKET,))
    held = row.fetchone()
    return None if held is None else int(held["id"])


def _posted(db: sqlite3.Connection) -> dict[str, str]:
    """Each series' newest observation date a post carried, as ISO text."""
    rows = db.execute("SELECT id, posted FROM market_series WHERE posted IS NOT NULL")
    return {str(row["id"]): str(row["posted"]) for row in rows.fetchall()}


def _news(rows: Sequence[Row], posted: dict[str, str]) -> bool:
    """Whether some series has an observation newer than the newest one posted for it."""
    return any(
        row.latest is not None and row.latest.day.isoformat() > posted.get(row.series.id, "")
        for row in rows
    )


def _written_already(story: int) -> str:
    return f"today's market post is written already: story {story}"


def _write(
    db: sqlite3.Connection, held: sqlite3.Row, rows: Sequence[Row], now: datetime
) -> Outcome:
    """Store today's post, titled with the UTC day it is written; a post another process wrote
    meanwhile is found in the same write transaction, and this one is then not written."""
    as_of = max(row.latest.day for row in rows if row.latest is not None)
    stamp = _utc_text(now)
    with _write_transaction(db):
        written = _today(db, held, now)
        if written is not None:
            return Outcome(None, _written_already(written))
        story = fresh_id(db, "stories")
        db.execute(
            "INSERT INTO stories(id, source_id, title, link, link_key, title_key, published_at,"
            " fetched_at, summary) VALUES(?, ?, ?, ?, ?, '', ?, ?, ?)",
            (
                story,
                held["id"],
                f"Market backdrop: {long_date(now.astimezone(UTC).date())}",
                POST_LINK,
                _key(now),
                stamp,
                stamp,
                summary(rows),
            ),
        )
        db.execute(
            "INSERT INTO market_posts(story_id, as_of, rows) VALUES(?, ?, ?)",
            (story, as_of.isoformat(), json.dumps([_stored(row) for row in rows])),
        )
        db.executemany(
            "UPDATE market_series SET posted=? WHERE id=? AND (posted IS NULL OR posted < ?)",
            [
                (row.latest.day.isoformat(), row.series.id, row.latest.day.isoformat())
                for row in rows
                if row.latest is not None
            ],
        )
    return Outcome(story, f"posted story {story}")


def _unread(rows: Sequence[Row]) -> str:
    missing = [row.series.short for row in rows if row.latest is None]
    if not missing:
        return ""
    return f"; {len(missing)} of {len(rows)} series could not be read: {', '.join(missing)}"


def _decide(db: sqlite3.Connection, held: sqlite3.Row, now: datetime, fetch_fn: Fetch) -> Outcome:
    written = _today(db, held, now)
    if written is not None:
        return Outcome(None, _written_already(written))
    rows = _fetch_rows(db, fetch_fn, now)
    if not rows:
        return Outcome(None, NO_SERIES, ok=False)
    _note_outcomes(db, rows, now)
    if all(row.latest is None for row in rows):
        return Outcome(None, NOTHING_READ, ok=False)
    if not _news(rows, _posted(db)):
        return Outcome(None, "no new observation since the last post" + _unread(rows))
    outcome = _write(db, held, rows, now)
    return replace(outcome, reason=outcome.reason + _unread(rows))


def attempt(db: sqlite3.Connection, now: datetime, fetch_fn: Fetch) -> Outcome:
    """Today's attempt from the approved market source, recorded as the source's check: failed
    when no series could be read, or when the attempt raised (logged; the check names the error's
    type only), so the next attempt waits RETRY_AFTER either way. StoreError when no market
    source is approved."""
    held = _approved(db)
    if held is None:
        raise StoreError("no approved market source: propose it and have the owner approve it")
    try:
        outcome = _decide(db, held, now, fetch_fn)
    except Exception as error:  # the documented fail-safe: recorded, so the loop never spins
        log.exception("the market attempt failed")
        outcome = Outcome(None, f"unexpected error ({type(error).__name__}); see the log", ok=False)
    posted = int(outcome.story_id is not None)
    record_check(db, held["id"], Check(now, outcome.ok, outcome.reason, None, None, posted))
    return outcome


def run_due(db: sqlite3.Connection, now: datetime, fetch_fn: Fetch) -> Outcome | None:
    """The background loop's market job: today's attempt when it is due (None otherwise)."""
    return attempt(db, now, fetch_fn) if due(db, now) else None


def post_now(db: sqlite3.Connection, now: datetime, fetch_fn: Fetch) -> Outcome:
    """``signal market post``: today's attempt now, whatever the hour. Conflict when today's post
    is written already; StoreError when no market source is approved."""
    held = _approved(db)
    if held is None:
        raise StoreError("no approved market source: propose it and have the owner approve it")
    written = _today(db, held, now)
    if written is not None:
        raise Conflict(_written_already(written))
    return attempt(db, now, fetch_fn)
