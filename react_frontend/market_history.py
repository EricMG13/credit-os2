"""Daily RV observations stored alongside the desk's active generation."""

import json
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from decimal import Context, Decimal
from hashlib import sha256
from statistics import median
from typing import Any, Literal, NamedTuple, NotRequired, TypedDict, Unpack

from deploy_vii.inputs.portfolio_export import agency_parts, folded
from deploy_workflow import rv_book
from deploy_workflow.owners.cp2h import COMBINED_SCALE
from deploy_workflow.rv_book import RvBookRead, RvValue

HISTORY_TABLES = (
    """CREATE TABLE IF NOT EXISTS rv_history_meta (
        id INTEGER PRIMARY KEY CHECK (id = 1), retain_history INTEGER NOT NULL DEFAULT 0,
        market_history_revision INTEGER NOT NULL DEFAULT 0, last_purged_at TEXT,
        audit_log_json TEXT NOT NULL DEFAULT '[]')""",
    """CREATE TABLE IF NOT EXISTS rv_snapshots (
        workbook_as_of_date TEXT PRIMARY KEY, date_source TEXT NOT NULL,
        content_sha256 TEXT NOT NULL, read_at TEXT NOT NULL, schema_version TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS rv_history_instruments (
        workbook_as_of_date TEXT NOT NULL, tranche_key TEXT NOT NULL, identity_kind TEXT NOT NULL,
        borrower_name TEXT, company TEXT, currency TEXT, composite_rating TEXT,
        composite_rank INTEGER, metrics_json TEXT NOT NULL, tranche_sig TEXT NOT NULL,
        quote_date TEXT NOT NULL, PRIMARY KEY (workbook_as_of_date, tranche_key))""",
    """CREATE TABLE IF NOT EXISTS rv_history_indices (
        workbook_as_of_date TEXT NOT NULL, series_key TEXT NOT NULL, index_name TEXT NOT NULL,
        index_id TEXT, currency TEXT, conflict_reason TEXT, metrics_json TEXT NOT NULL,
        quote_date TEXT NOT NULL, PRIMARY KEY (workbook_as_of_date, series_key))""",
)
_STATUS_KEYS = ("retain", "revision", "snapshot_count", "earliest_date", "latest_date")
EMPTY_STATUS = dict(zip(_STATUS_KEYS, (False, 0, 0, None, None), strict=True))
_RATINGS = {
    symbol.upper(): rank for scale in COMBINED_SCALE.values() for symbol, rank in scale.items()
}
_RATINGS["SD/RD"] = 22
_LABELS = {rank: label for label, rank in COMBINED_SCALE["Moody's"].items()}
_LABELS.update({22: "SD/RD", 23: "D"})
_INSTRUMENT_METRICS = ("Mid 3Y DM", "Mid YTM", "OAS", "Z-Spread", "Bid", "Ask", "Mid")
_GAP = "No stored RV snapshot in window"
_LOOKAHEAD = "Quote date after cutoff"
_UNREADABLE = "Unreadable quote date"
_READ_TIME = "Workbook date not stated — read-time fallback ineligible for point-in-time cutoff"
_INDEX_CONFLICT = "Ambiguous index identity — supply unique Index ID"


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
    for statement in HISTORY_TABLES:
        db.execute(statement)
    db.execute("INSERT OR IGNORE INTO rv_history_meta (id) VALUES (1)")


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
    from .coverage_market import _mapped, _row_ratings

    cell = _text(row, "Composite Rating") or _text(row, "Rating")
    rank = _RATINGS.get(cell.upper())
    if rank is None and "/" in cell and len(parts := agency_parts(cell)) == 2:
        label = _mapped(_row_ratings(RvValue(" / ".join(parts))))[2]
        return (label, _RATINGS[label]) if label in _RATINGS else (None, None)
    return _LABELS.get(rank) if rank is not None else None, rank


def _instruments(book: RvBookRead) -> list[tuple[str | int | None, ...]]:
    rows = ((row, tab.kept) for tab in book.tabs for row in tab.rows)
    identities = rv_book.assign_tranche_identities(book.rows())
    observations: dict[str, set[tuple[str | int | None, ...]]] = defaultdict(set)
    for (row, kept), identity in zip(rows, identities, strict=True):
        kind = identity.kind
        if kept or kind not in (rv_book.IDENTITY_FIGI, rv_book.IDENTITY_BLOOMBERG_ID):
            continue
        values = row.values
        prefix = "figi" if kind == rv_book.IDENTITY_FIGI else "bbg"
        key = f"{prefix}:{identity.key}"
        names = tuple(_text(values, col) or None for col in ("Borrower Name", "Company"))
        ccy = _text(values, "Currency").upper() or None
        terms = (*names, ccy, *_rating(values), _metrics(values, _INSTRUMENT_METRICS))
        signature = json.dumps(rv_book._signature(row))
        observations[key].add((key, kind, *terms, signature, _quote(values)))
    return [next(iter(observations[k])) for k in sorted(observations) if len(observations[k]) == 1]


def _pair(name: str, currency: str) -> str:
    return f"pair:{folded(name)}|{currency}"


def _indices(book: RvBookRead) -> list[tuple[str | int | None, ...]]:
    blocks = (b for t in book.tabs if not t.kept for b in t.index_statistics)
    rows = []
    for row in (r for b in blocks for r in b.rows):
        name, identifier, ccy = (_text(row, col) for col in ("Index", "Index ID", "Currency"))
        rows.append((name, identifier, ccy.upper(), row))
    ids = Counter(i for _, i, _, _ in rows if i)
    pairs = Counter(_pair(n, c) for n, _, c, _ in rows)
    result: list[tuple[str | int | None, ...]] = []
    for pos, (name, identifier, ccy, row) in enumerate(rows):
        pair = _pair(name, ccy)
        unique = ids[identifier] == 1 if identifier else bool(name and ccy and pairs[pair] == 1)
        identity = f"id:{identifier}" if identifier else pair
        key, reason = (identity, None) if unique else (f"index_id_conflict:{pos}", _INDEX_CONFLICT)
        metrics = _metrics(row, rv_book.INDEX_METRIC_HEADERS)
        result.append((key, name, identifier or None, ccy or None, reason, metrics, _quote(row)))
    return result


def record_snapshot(db: sqlite3.Connection, book: RvBookRead) -> bool:
    """Write observations inside the active-generation transaction."""
    day = (book.workbook_as_of_date or book.read_at.astimezone(UTC).date()).isoformat()
    stated = book.date_source in (rv_book.DATE_SOURCE_HEADER, "workbook_cell")
    source = "workbook_cell" if book.workbook_as_of_date and stated else "read_time"
    payload = (_instruments(book), _indices(book))
    # Hash the unresolved quote dates so the read date cannot alter the digest.
    digest = sha256(json.dumps((source, book.schema_version, payload)).encode()).hexdigest()
    changed = db.execute(
        """INSERT INTO rv_snapshots SELECT ?, ?, ?, ?, ? WHERE ? != 'read_time' OR NOT COALESCE(
            (SELECT date_source = 'read_time' AND content_sha256 = ? FROM rv_snapshots
             ORDER BY read_at DESC LIMIT 1), FALSE)
        ON CONFLICT (workbook_as_of_date) DO UPDATE SET date_source = excluded.date_source,
        content_sha256 = excluded.content_sha256, read_at = excluded.read_at,
        schema_version = excluded.schema_version WHERE content_sha256 != excluded.content_sha256
        AND NOT EXISTS (
            SELECT 1 FROM rv_snapshots WHERE workbook_as_of_date > excluded.workbook_as_of_date)""",
        (day, source, digest, book.read_at.isoformat(), book.schema_version, source, digest),
    ).rowcount
    if not changed:
        return False
    for table, rows in zip(("rv_history_instruments", "rv_history_indices"), payload, strict=True):
        db.execute(f"DELETE FROM {table} WHERE workbook_as_of_date = ?", (day,))
        if rows:
            placeholders = ", ".join("?" for _ in range(1 + len(rows[0])))
            operands = ((day, *r[:-1], day if r[-1] is None else r[-1]) for r in rows)
            db.executemany(f"INSERT INTO {table} VALUES ({placeholders})", operands)
    return True


def _observations(
    db: sqlite3.Connection, latest: date, start: date, end: date, key: str | None = None
) -> list[sqlite3.Row]:
    indexes = bool(key and key.startswith(("id:", "pair:")))
    table, identity = ("indices", "series_key") if indexes else ("instruments", "tranche_key")
    cursor = db.cursor()
    cursor.row_factory = sqlite3.Row
    return cursor.execute(
        f"""SELECT i.*, s.date_source FROM rv_history_{table} i JOIN rv_snapshots s
        USING (workbook_as_of_date)
        WHERE (workbook_as_of_date = ? OR workbook_as_of_date BETWEEN ? AND ?)
        AND (? IS NULL OR {identity} = ?) ORDER BY workbook_as_of_date DESC""",
        (latest.isoformat(), start.isoformat(), end.isoformat(), key, key),
    ).fetchall()


def _prior(
    rows: list[sqlite3.Row], start: str, end: str, as_of: bool = False
) -> tuple[sqlite3.Row | None, str]:
    window = [r for r in rows if start <= r["workbook_as_of_date"] <= end]
    dated = [r for r in window if not as_of or r["date_source"] != "read_time"]
    for row in dated:
        if start <= row["quote_date"] <= end:
            return row, ""
    quotes = {r["quote_date"] for r in dated}
    if any(q > end for q in quotes):
        return None, _LOOKAHEAD
    if "" in quotes:
        return None, _UNREADABLE
    return None, _READ_TIME if window and not dated else _GAP


def _measure(metrics: str, key: str) -> Decimal | None:
    value = json.loads(metrics).get(key)
    return Decimal(value) if value is not None else None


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
    rows = _observations(db, latest_date, start, target_date, tranche_key)
    current = [r for r in rows if r["workbook_as_of_date"] == day]
    as_of = timing.get("purpose") == "run_as_of"
    latest, latest_gap = _prior(current, (latest_date - width).isoformat(), day, as_of)
    prior, gap = _prior(rows, start.isoformat(), target_date.isoformat(), as_of)
    if latest is None:
        return DeltaResult(gap_reason=latest_gap if current else gap or _GAP)
    a, ccy = _measure(latest["metrics_json"], measure), latest["currency"]
    if prior is None:
        return DeltaResult(latest_date=latest_date, currency=ccy, latest_value=a, gap_reason=gap)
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
    notes = (badge, gap or None, same_day if inferred else None)
    return DeltaResult(value, latest_date, prior_day, a, b, ccy, *notes)


def index_series(db: sqlite3.Connection, *, measure: str) -> IndexHistoryResult:
    series: dict[str, list[IndexPoint]] = defaultdict(list)
    conflicts, withheld_pairs, withheld_ids = [], set(), set()
    sql = """SELECT i.*, s.date_source FROM rv_history_indices i JOIN rv_snapshots s
        USING (workbook_as_of_date) ORDER BY workbook_as_of_date, series_key"""
    for day, key, name, identifier, ccy, reason, metrics, quote, source in db.execute(sql):
        as_of = date.fromisoformat(day)
        if reason:
            conflicts.append(IndexConflict(as_of, name, ccy, reason))
            if identifier:
                withheld_ids.add(f"id:{identifier}")
            else:
                withheld_pairs.add(_pair(name, ccy or ""))
        elif quote and quote <= day and (value := _measure(metrics, measure)) is not None:
            series[key].append(IndexPoint(as_of, value, source, ccy))
    withheld = withheld_pairs | withheld_ids
    clean = {k: tuple(v) for k, v in series.items() if k not in withheld}
    return IndexHistoryResult(clean, tuple(conflicts))


def _issuer_ranks(
    rows: list[sqlite3.Row], start: date, end: date
) -> tuple[dict[str, int], str | None]:
    first, last = start.isoformat(), end.isoformat()
    selected, gap = _prior(rows, first, last)
    if selected is None:
        return {}, gap
    day = selected["workbook_as_of_date"]
    ranks: dict[str, set[int]] = defaultdict(set)
    for row in rows:
        if row["workbook_as_of_date"] == day and first <= row["quote_date"] <= last:
            issuer = folded(row["borrower_name"] or "") or folded(row["company"] or "")
            if issuer and row["composite_rank"] is not None:
                ranks[issuer].add(row["composite_rank"])
    return {k: next(iter(v)) for k, v in ranks.items() if len(v) == 1}, None


def rating_transitions(
    db: sqlite3.Connection, *, latest_date: date, target_date: date, window_days: int = 7
) -> RatingTransitionsResult:
    width = timedelta(days=window_days)
    start = target_date - width
    rows = _observations(db, latest_date, start, target_date)
    current = [row for row in rows if row["workbook_as_of_date"] == latest_date.isoformat()]
    latest, latest_gap = _issuer_ranks(current, latest_date - width, latest_date)
    prior, prior_gap = _issuer_ranks(rows, start, target_date)
    moves = [latest[key] - prior[key] for key in latest.keys() & prior.keys()]
    old, new = (int(median(r.values()) + 0.5) if len(r) >= 3 else None for r in (prior, latest))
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
    meta = require_meta(row)
    return dict(zip(_STATUS_KEYS, (bool(meta[0]), *meta[1:]), strict=True))


def purge_history_rows(db: sqlite3.Connection, at: datetime) -> int:
    for table in ("rv_history_instruments", "rv_history_indices", "rv_snapshots"):
        db.execute(f"DELETE FROM {table}")
    row = db.execute(
        """UPDATE rv_history_meta SET market_history_revision = market_history_revision + 1,
        last_purged_at = ?, audit_log_json = json_insert(audit_log_json, '$[#]',
            json_object('action', 'purge_history', 'at', ?,
                        'revision', market_history_revision + 1))
        WHERE id = 1 RETURNING market_history_revision""",
        (at.isoformat(), at.isoformat()),
    ).fetchone()
    return int(require_meta(row)[0])
