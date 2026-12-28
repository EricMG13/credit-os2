import json
import logging
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Context, Decimal
from hashlib import sha256
from statistics import median
from typing import Any, Literal, NamedTuple, NotRequired, TypedDict, Unpack

from deploy_vii.inputs.portfolio_export import agency_parts, folded
from deploy_workflow import rv_book
from deploy_workflow.owners.cp2h import COMBINED_SCALE
from deploy_workflow.rv_book import RvBookRead, RvValue

_LOGGER = logging.getLogger(__name__)

HISTORY_TABLES = (
    """CREATE TABLE IF NOT EXISTS rv_history_meta (id INTEGER PRIMARY KEY CHECK (id = 1),
        retain_history INTEGER NOT NULL DEFAULT 0, market_history_revision INTEGER NOT NULL
        DEFAULT 0, last_purged_at TEXT, audit_log_json TEXT NOT NULL DEFAULT '[]')""",
    """CREATE TABLE IF NOT EXISTS rv_snapshots (workbook_as_of_date TEXT PRIMARY KEY,
        date_source TEXT NOT NULL, content_sha256 TEXT NOT NULL, read_at TEXT NOT NULL,
        schema_version TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS rv_history_instruments (
        workbook_as_of_date TEXT NOT NULL, tranche_key TEXT NOT NULL, identity_kind TEXT NOT NULL,
        borrower_name TEXT, company TEXT, currency TEXT, composite_rating TEXT,
        composite_rank INTEGER, metrics_json TEXT NOT NULL, tranche_sig TEXT NOT NULL,
        quote_date TEXT NOT NULL, seniority_rank INTEGER NOT NULL DEFAULT 99,
        PRIMARY KEY (workbook_as_of_date, tranche_key))""",
    """CREATE TABLE IF NOT EXISTS rv_history_indices (
        workbook_as_of_date TEXT NOT NULL, series_key TEXT NOT NULL, index_name TEXT NOT NULL,
        index_id TEXT, currency TEXT, conflict_reason TEXT, metrics_json TEXT NOT NULL,
        quote_date TEXT NOT NULL, PRIMARY KEY (workbook_as_of_date, series_key))""",
)
_INS_INSTR = "INSERT INTO rv_history_instruments VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
_INS_INDEX = "INSERT INTO rv_history_indices VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
_INSTRUMENT_CONFLICT = "conflicting_observations"
_OBS_INSTR = """SELECT i.*, s.date_source FROM rv_history_instruments i JOIN rv_snapshots s
    USING (workbook_as_of_date) WHERE (workbook_as_of_date = ? OR workbook_as_of_date BETWEEN ?
    AND ?) AND (? IS NULL OR tranche_key = ?) AND identity_kind != 'conflicting_observations'
    ORDER BY workbook_as_of_date DESC"""
_OBS_INDEX = """SELECT i.*, s.date_source FROM rv_history_indices i JOIN rv_snapshots s
    USING (workbook_as_of_date) WHERE (workbook_as_of_date = ? OR workbook_as_of_date BETWEEN ?
    AND ?) AND (? IS NULL OR series_key = ? OR conflict_reason IS NOT NULL)
    ORDER BY workbook_as_of_date DESC"""
_STATUS_KEYS = ("retain", "revision", "snapshot_count", "earliest_date", "latest_date")
EMPTY_STATUS = dict(zip(_STATUS_KEYS, (False, 0, 0, None, None), strict=True))
_RATINGS = {s.upper(): rank for scale in COMBINED_SCALE.values() for s, rank in scale.items()}
_RATINGS["SD/RD"] = 22
_LABELS = {rank: label for label, rank in COMBINED_SCALE["Moody's"].items()}
_LABELS.update({22: "SD/RD", 23: "D"})
_INSTRUMENT_METRICS = (*rv_book.PRICING_HEADERS, "Mid")
_GAP = "No stored RV snapshot in window"
_LOOKAHEAD = "Quote date after cutoff"
_UNREADABLE = "Unreadable quote date"
_READ_TIME = "Workbook date not stated — read-time fallback ineligible for point-in-time cutoff"
_INDEX_CONFLICT = "Ambiguous index identity — supply unique Index ID"
type _Observation = tuple[tuple[str | int | None, ...], str | None, tuple[int, ...]]
type _Days = tuple[date, date, date]
type _Row = sqlite3.Row
type RatingObservation = dict[str, Any]


class DeltaResult(NamedTuple):
    value: Decimal | None = None
    latest_date: date | None = None
    prior_date: date | None = None
    latest_value: Decimal | None = None
    prior_value: Decimal | None = None
    currency: str | None = None
    date_badge: str | None = None
    gap_reason: str | None = None
    note: str | None = None
    latest_quote_date: str | None = None
    prior_quote_date: str | None = None
    latest_date_source: str | None = None
    prior_date_source: str | None = None


class IndexPoint(NamedTuple):
    as_of: date
    value: Decimal
    date_source: str
    currency: str | None = None


class IndexConflict(NamedTuple):
    as_of: date
    index_name: str
    currency: str | None
    reason: str


class IndexHistoryResult(NamedTuple):
    series: dict[str, tuple[IndexPoint, ...]]
    conflicts: tuple[IndexConflict, ...]


class RatingTransitionsResult(NamedTuple):
    upgrades: int
    downgrades: int
    unchanged: int
    matched: int
    total: int
    prior_median_rank: int | None
    latest_median_rank: int | None
    prior_median_label: str | None
    latest_median_label: str | None
    gap_reason: str | None = None


def ensure_history_schema(db: sqlite3.Connection) -> None:
    for statement in (*HISTORY_TABLES, "INSERT OR IGNORE INTO rv_history_meta (id) VALUES (1)"):
        db.execute(statement)


def _text(row: Mapping[str, RvValue], key: str) -> str:
    cell = row.get(key)
    return cell.value.strip() if cell and cell.token is None and isinstance(cell.value, str) else ""


def _metrics(row: Mapping[str, RvValue], keys: tuple[str, ...]) -> str:
    numbers = ((key, row[key].value) for key in keys if key in row)
    return json.dumps({k: str(v) for k, v in numbers if isinstance(v, Decimal) and v.is_finite()})


def _quote(row: Mapping[str, RvValue]) -> str | None:
    cell = row.get("Quote Date", RvValue(None))
    if cell.value is None:
        return "" if (cell.token or "").strip() else None
    try:
        return date.fromisoformat(str(cell.value).strip()).isoformat()
    except ValueError:
        return ""


def _rating(row: Mapping[str, RvValue]) -> tuple[str | None, int | None]:
    from deploy_workflow.rv_dimensions import row_ratings

    from .coverage_market import _SYMBOL, _mapped

    cell = _text(row, "Composite Rating") or _text(row, "Rating")
    rank = _RATINGS.get(cell.upper())
    if rank is None and "/" in cell and len(parts := agency_parts(cell)) == 2:
        label = _mapped(row_ratings(RvValue(" / ".join(parts))))[2]
        return (label, _RATINGS[label]) if label in _RATINGS else (None, None)
    return _SYMBOL.get(rank) if rank is not None else None, rank


def _instruments(book: RvBookRead) -> list[_Observation]:
    from deploy_workflow.rv_dimensions import seniority_rank

    rows = ((row, tab.kept) for tab in book.tabs for row in tab.rows)
    identities = rv_book.assign_tranche_identities(book.rows())
    observations: dict[str, set[_Observation]] = defaultdict(set)
    for (row, kept), identity in zip(rows, identities, strict=True):
        kind = identity.kind
        if kept or kind not in (rv_book.IDENTITY_FIGI, rv_book.IDENTITY_BLOOMBERG_ID):
            continue
        values = row.values
        key = f"{'figi' if kind == rv_book.IDENTITY_FIGI else 'bbg'}:{identity.key}"
        names = tuple(_text(values, col) or None for col in ("Borrower Name", "Company"))
        ccy = _text(values, "Currency").upper() or None
        terms = (*_rating(values), _metrics(values, _INSTRUMENT_METRICS))
        fields = (key, kind, *names, ccy, *terms, json.dumps(rv_book._signature(row)))
        observations[key].add((fields, _quote(values), (seniority_rank(_text(values, "Ranking")),)))
    return [
        next(iter(group))
        if len(group) == 1
        else ((key, _INSTRUMENT_CONFLICT, None, None, None, None, None, "{}", ""), "", (99,))
        for key, group in sorted(observations.items())
    ]


def _pair(name: str, currency: str) -> str:
    return f"pair:{folded(name)}|{currency}"


def _indices(book: RvBookRead) -> list[_Observation]:
    blocks = (b for t in book.tabs if not t.kept for b in t.index_statistics)
    rows = []
    for row in (r for b in blocks for r in b.rows):
        name, identifier, ccy = (_text(row, col) for col in ("Index", "Index ID", "Currency"))
        rows.append((name, identifier, ccy.upper(), row))
    counts = Counter(_pair(name, ccy) for name, _, ccy, _ in rows)
    counts.update(f"id:{identifier}" for _, identifier, _, _ in rows if identifier)
    result: list[_Observation] = []
    for pos, (name, identifier, ccy, row) in enumerate(rows):
        key = f"id:{identifier}" if identifier else _pair(name, ccy)
        unique = counts[key] == 1 and (identifier or (name and ccy))
        key, reason = (key, None) if unique else (f"index_id_conflict:{pos}", _INDEX_CONFLICT)
        fields = (key, name, identifier or None, ccy or None, reason)
        result.append(((*fields, _metrics(row, rv_book.INDEX_METRIC_HEADERS)), _quote(row), ()))
    return result


def _log_refusal(db: sqlite3.Connection, day: str, digest: str) -> None:
    """Say why a snapshot was not stored when a later dated snapshot is the reason."""
    later = db.execute(
        "SELECT MAX(workbook_as_of_date) FROM rv_snapshots"
        " WHERE date_source != 'read_time' AND workbook_as_of_date > ?",
        (day,),
    ).fetchone()
    same = db.execute(
        "SELECT content_sha256 FROM rv_snapshots WHERE workbook_as_of_date = ?", (day,)
    ).fetchone()
    if later and later[0] and not (same and same[0] == digest):
        _LOGGER.warning(
            "An RV book dated %s was not stored: the history already holds a snapshot dated %s "
            "and history is never backfilled or rewritten before it.",
            day,
            later[0],
        )


# A dated book may carry the next business day's date (a Friday read of a Monday banner, or a
# holiday), so up to four calendar days past the read's UTC date is accepted. Later is a typo: it
# would otherwise block every later snapshot through the "never backfilled" guard.
_MAX_DATE_LEAD = timedelta(days=4)


# Only a dated (point-in-time eligible) snapshot is history: an undated read, keyed by its UTC read
# date, never blocks a correction and is never a reason to refuse an insert.
def record_snapshot(db: sqlite3.Connection, book: RvBookRead) -> bool:
    day = (book.workbook_as_of_date or book.read_at.astimezone(UTC).date()).isoformat()
    stated = book.date_source in (rv_book.DATE_SOURCE_HEADER, "workbook_cell")
    source = "workbook_cell" if book.workbook_as_of_date and stated else "read_time"
    read_day = book.read_at.astimezone(UTC).date()
    stated_day = book.workbook_as_of_date
    if source == "workbook_cell" and stated_day and stated_day - read_day > _MAX_DATE_LEAD:
        _LOGGER.warning(
            "An RV book dated %s was not stored: it is more than %d days after the read date %s.",
            day,
            _MAX_DATE_LEAD.days,
            read_day.isoformat(),
        )
        return False
    payload = (_instruments(book), _indices(book))
    # Hash the unresolved quote dates so the read date cannot alter the digest.
    digest = sha256(json.dumps((source, book.schema_version, payload)).encode()).hexdigest()
    changed = db.execute(
        """INSERT INTO rv_snapshots SELECT ?, ?, ?, ?, ?
        WHERE (? != 'read_time' OR NOT COALESCE(
            (SELECT date_source = 'read_time' AND content_sha256 = ? FROM rv_snapshots
             ORDER BY read_at DESC LIMIT 1), FALSE))
        AND NOT EXISTS (SELECT 1 FROM rv_snapshots WHERE date_source != 'read_time'
            AND workbook_as_of_date > ?)
        ON CONFLICT (workbook_as_of_date) DO UPDATE SET date_source = excluded.date_source,
        content_sha256 = excluded.content_sha256, read_at = excluded.read_at,
        schema_version = excluded.schema_version WHERE content_sha256 != excluded.content_sha256
        AND NOT (rv_snapshots.date_source = 'workbook_cell' AND excluded.date_source = 'read_time')
        AND NOT EXISTS (SELECT 1 FROM rv_snapshots WHERE date_source != 'read_time'
            AND workbook_as_of_date > ?)""",
        (day, source, digest, book.read_at.isoformat(), book.schema_version, source, digest)
        + (day, day),
    ).rowcount
    if not changed:
        _log_refusal(db, day, digest)
        return False
    db.execute("DELETE FROM rv_history_instruments WHERE workbook_as_of_date = ?", (day,))
    db.execute("DELETE FROM rv_history_indices WHERE workbook_as_of_date = ?", (day,))
    for sql, rows in zip((_INS_INSTR, _INS_INDEX), payload, strict=True):
        if rows:
            operands = [(day, *head, day if q is None else q, *tail) for head, q, tail in rows]
            db.executemany(sql, operands)
    return True


def _observations(db: sqlite3.Connection, days: _Days, key: str | None = None) -> list[_Row]:
    sql = _OBS_INDEX if key and key.startswith(("id:", "pair:")) else _OBS_INSTR
    cursor = db.execute(sql, (*(day.isoformat() for day in days), key, key))
    cursor.row_factory = sqlite3.Row
    return cursor.fetchall()


def _prior[R: (_Row, RatingObservation)](
    rows: list[R], start: str, end: str, as_of: bool = False
) -> tuple[R | None, str]:
    window = [r for r in rows if start <= r["workbook_as_of_date"] <= end]
    dated = [r for r in window if not as_of or r["date_source"] != "read_time"]
    if row := next((r for r in dated if start <= r["quote_date"] <= end), None):
        return row, ""
    quotes = {r["quote_date"] for r in dated}
    if any(q > end for q in quotes):
        return None, _LOOKAHEAD
    gap = _READ_TIME if window and not dated else _GAP
    return None, _UNREADABLE if "" in quotes else gap


def _measure(metrics: str, key: str) -> Decimal | None:
    return Decimal(value) if (value := json.loads(metrics).get(key)) is not None else None


class _DeltaTiming(TypedDict):
    window_days: int
    purpose: NotRequired[Literal["rolling", "run_as_of"]]


def stored_delta(
    db: sqlite3.Connection,
    *,
    tranche_key: str,
    measure: str,
    latest_date: date,
    target_date: date,
    **timing: Unpack[_DeltaTiming],
) -> DeltaResult:
    width = timedelta(days=timing["window_days"])
    day, start = latest_date.isoformat(), target_date - width
    rows = _observations(db, (latest_date, start, target_date), tranche_key)
    conflict = False
    if tranche_key.startswith(("id:", "pair:")):
        conflict = any(
            (r["index_id"] is not None and tranche_key == f"id:{r['index_id']}")
            or tranche_key == _pair(r["index_name"], r["currency"] or "")
            for r in rows
            if r["conflict_reason"] is not None
        )
        rows = [r for r in rows if r["conflict_reason"] is None]
    current = [r for r in rows if r["workbook_as_of_date"] == day]
    as_of = timing.get("purpose") == "run_as_of"
    latest, latest_gap = _prior(current, (latest_date - width).isoformat(), day, as_of)
    prior, gap = _prior(rows, start.isoformat(), target_date.isoformat(), as_of)
    if latest is None:
        reason = gap if as_of and not current and gap == _LOOKAHEAD else latest_gap
        return DeltaResult(gap_reason=_INDEX_CONFLICT if conflict else reason)
    a, ccy = _measure(latest["metrics_json"], measure), latest["currency"]
    if prior is None:
        gap = _INDEX_CONFLICT if conflict else gap
        return DeltaResult(
            latest_date=latest_date,
            latest_value=a,
            currency=ccy,
            gap_reason=gap,
            date_badge="Date inferred from read time"
            if latest["date_source"] == "read_time"
            else None,
        )
    b = _measure(prior["metrics_json"], measure)
    prior_day = date.fromisoformat(prior["workbook_as_of_date"])
    inferred = "read_time" in (latest["date_source"], prior["date_source"])
    same_day = "Same snapshot date" if prior_day == latest_date else None
    badge = "Date inferred from read time" if inferred else same_day
    value = None
    if not ccy or ccy != prior["currency"]:
        gap = "Currency missing or mismatched between snapshots"
    elif tranche_key.startswith("bbg:") and latest["tranche_sig"] != prior["tranche_sig"]:
        gap = "Bloomberg ID reassigned across tranches"
    elif a is None or b is None:
        gap = "Measure missing from snapshots"
    else:
        high = max(a.adjusted(), b.adjusted())
        low = min(int(a.as_tuple().exponent), int(b.as_tuple().exponent))
        value = Context(prec=high - low + 2).subtract(a, b)
    note = same_day if inferred else None
    return DeltaResult(
        value,
        latest_date,
        prior_day,
        a,
        b,
        ccy,
        badge,
        gap or None,
        note,
        latest["quote_date"],
        prior["quote_date"],
        latest["date_source"],
        prior["date_source"],
    )


def instrument_series(
    db: sqlite3.Connection,
    *,
    measure: str,
    tranche_keys: Sequence[str] | None = None,
    conflicts: set[str] | None = None,
) -> dict[str, tuple[IndexPoint, ...]]:
    keys = None if tranche_keys is None else set(tranche_keys)
    durable = {rv_book.IDENTITY_FIGI, rv_book.IDENTITY_BLOOMBERG_ID}
    series: dict[str, list[IndexPoint]] = defaultdict(list)
    sigs: dict[str, set[str]] = defaultdict(set)
    withheld: set[str] = set()
    sql = """SELECT i.workbook_as_of_date, i.tranche_key, i.identity_kind, i.currency,
        i.metrics_json, i.tranche_sig, i.quote_date, s.date_source
        FROM rv_history_instruments i JOIN rv_snapshots s USING (workbook_as_of_date)
        ORDER BY i.workbook_as_of_date, i.tranche_key"""
    for day, key, kind, ccy, metrics, sig, quote, source in db.execute(sql):
        if keys is not None and key not in keys:
            continue
        if kind == _INSTRUMENT_CONFLICT:
            if conflicts is not None:
                conflicts.add(key)
            continue
        if kind not in durable:
            continue
        if key.startswith("bbg:"):
            sigs[key].add(sig)
        value = _measure(metrics, measure) if quote and quote <= day else None
        if value is not None and value.is_finite():
            series[key].append(IndexPoint(date.fromisoformat(day), value, source, ccy))
    withheld.update(key for key, signatures in sigs.items() if len(signatures) > 1)
    if conflicts is not None:
        conflicts.update(withheld)
    return {k: tuple(v) for k, v in series.items() if k not in withheld}


def index_series(db: sqlite3.Connection, *, measure: str) -> IndexHistoryResult:
    series: dict[str, list[IndexPoint]] = defaultdict(list)
    conflicts, withheld = [], set()
    sql = """SELECT i.*, s.date_source FROM rv_history_indices i JOIN rv_snapshots s
        USING (workbook_as_of_date) ORDER BY workbook_as_of_date, series_key"""
    for day, key, name, identifier, ccy, reason, metrics, quote, source in db.execute(sql):
        if reason:
            conflicts.append(IndexConflict(date.fromisoformat(day), name, ccy, reason))
            withheld.add(f"id:{identifier}" if identifier else _pair(name, ccy or ""))
        elif quote and quote <= day and (value := _measure(metrics, measure)) is not None:
            series[key].append(IndexPoint(date.fromisoformat(day), value, source, ccy))
    clean = {k: tuple(v) for k, v in series.items() if k not in withheld}
    return IndexHistoryResult(clean, tuple(conflicts))


def rating_observations(
    db: sqlite3.Connection, keys: Sequence[str], start: date, end: date
) -> list[RatingObservation]:
    if not keys:
        return []
    sql = """SELECT i.workbook_as_of_date, i.tranche_key, i.quote_date, i.composite_rank,
        i.seniority_rank, i.tranche_sig, s.date_source FROM rv_history_instruments i
        JOIN rv_snapshots s USING (workbook_as_of_date)
        WHERE i.workbook_as_of_date BETWEEN ? AND ?
        AND i.tranche_key IN (SELECT value FROM json_each(?))
        AND i.identity_kind != 'conflicting_observations'
        ORDER BY i.workbook_as_of_date DESC, i.tranche_key"""
    rows = [
        dict(row) for row in db.execute(sql, (start.isoformat(), end.isoformat(), json.dumps(keys)))
    ]
    signatures: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        if (key := row["tranche_key"]).startswith("bbg:"):
            signatures[key].add(row["tranche_sig"])
    return [row for row in rows if len(signatures.get(row["tranche_key"], ())) <= 1]


def _rating_rows[R: (_Row, RatingObservation)](
    rows: list[R], start: date, end: date
) -> tuple[list[R], str]:
    first, last = start.isoformat(), end.isoformat()
    selected, gap = _prior(rows, first, last)
    if selected is None:
        return [], gap
    day = selected["workbook_as_of_date"]
    dated = [row for row in rows if row["workbook_as_of_date"] == day]
    eligible = [row for row in dated if first <= row["quote_date"] <= last]
    if any(row["quote_date"] > last for row in dated):
        gap = _LOOKAHEAD
    return eligible, gap


def _senior_ranks[R: (_Row, RatingObservation)](
    rows: list[R], issuer_of: Mapping[str, str] | None = None
) -> dict[str, R]:
    ranks: dict[str, list[R]] = defaultdict(list)
    for row in rows:
        issuer = (
            issuer_of.get(row["tranche_key"])
            if issuer_of is not None
            else folded(row["borrower_name"] or "") or folded(row["company"] or "")
        )
        rank = row["composite_rank"]
        if issuer and type(rank) is int and 1 <= rank <= 23:
            ranks[issuer].append(row)
    result = {}
    for issuer, candidates in ranks.items():
        best = min(row["seniority_rank"] for row in candidates)
        top = [row for row in candidates if row["seniority_rank"] == best]
        if len({row["composite_rank"] for row in top}) == 1:
            result[issuer] = top[0]
    return result


def scoped_ratings(
    rows: list[RatingObservation],
    issuer_of: Mapping[str, str],
    target: date,
    *,
    current: bool = False,
) -> tuple[dict[str, RatingObservation], str | None]:
    if current:
        rows = [row for row in rows if row["workbook_as_of_date"] == target.isoformat()]
    eligible, gap = _rating_rows(rows, target - timedelta(days=7), target)
    return _senior_ranks(eligible, issuer_of), _LOOKAHEAD if gap == _LOOKAHEAD else None


def median_rank(ranks: Sequence[int]) -> int | None:
    return int(median(ranks) + 0.5) if len(ranks) >= 3 else None


def rating_label(rank: int | None) -> str | None:
    return _LABELS.get(rank or 0)


def _issuer_ranks(rows: list[_Row], start: date, end: date) -> tuple[dict[str, int], str | None]:
    eligible, gap = _rating_rows(rows, start, end)
    ranked = _senior_ranks(eligible)
    return {issuer: row["composite_rank"] for issuer, row in ranked.items()}, gap or None


def rating_transitions(
    db: sqlite3.Connection, *, latest_date: date, target_date: date, window_days: int = 7
) -> RatingTransitionsResult:
    width = timedelta(days=window_days)
    start = target_date - width
    rows = _observations(db, (latest_date, start, target_date))
    current = [row for row in rows if row["workbook_as_of_date"] == latest_date.isoformat()]
    latest, latest_gap = _issuer_ranks(current, latest_date - width, latest_date)
    prior, prior_gap = _issuer_ranks(rows, start, target_date)
    moves = [latest[key] - prior[key] for key in latest.keys() & prior.keys()]
    old, new = (median_rank(list(r.values())) for r in (prior, latest))
    up, down = sum(move < 0 for move in moves), sum(move > 0 for move in moves)
    labels = (_LABELS.get(old or 0), _LABELS.get(new or 0))
    counts = (up, down, moves.count(0), len(moves), len(latest))
    return RatingTransitionsResult(*counts, old, new, *labels, latest_gap or prior_gap)


def require_meta(row: Any) -> Any:
    if row is None:
        raise sqlite3.DatabaseError("The market store history metadata row is missing.")
    return row


def history_status(db: sqlite3.Connection) -> dict[str, Any]:
    row = db.execute(
        """SELECT retain_history, market_history_revision, COUNT(workbook_as_of_date),
        MIN(workbook_as_of_date), MAX(workbook_as_of_date)
        FROM rv_history_meta LEFT JOIN rv_snapshots ON TRUE WHERE id = 1 GROUP BY id"""
    ).fetchone()
    retain, *status = require_meta(row)
    return dict(zip(_STATUS_KEYS, (bool(retain), *status), strict=True))


def purge_history_rows(db: sqlite3.Connection, at: datetime) -> int:
    db.execute("DELETE FROM rv_history_instruments")
    db.execute("DELETE FROM rv_history_indices")
    db.execute("DELETE FROM rv_snapshots")
    row = db.execute(
        """UPDATE rv_history_meta SET market_history_revision = market_history_revision + 1,
        last_purged_at = ?, audit_log_json = json_insert(audit_log_json, '$[#]',
          json_object('action', 'purge_history', 'at', ?, 'revision', market_history_revision + 1))
        WHERE id = 1 RETURNING market_history_revision""",
        (at.isoformat(), at.isoformat()),
    ).fetchone()
    return int(require_meta(row)[0])
