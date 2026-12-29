"""Offline macro release history, with separate release and workspace cutoffs."""

import csv
import hashlib
import io
import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal, localcontext
from sqlite3 import Connection
from typing import Literal

from deploy_workflow.accounts.store import Account, write_transaction
from deploy_workflow.iq.connector_observations import ConnectorObservation, record_observation
from deploy_workflow.iq.connectors import ConnectorRefused, _require_admin
from deploy_workflow.signal.feedview import read_transaction
from deploy_workflow.signal.market import _NUMBER, change_text, checked_id, value_text
from deploy_workflow.signal.store import StoreError

_DDL = """
CREATE TABLE IF NOT EXISTS macro_vintages (
    provider TEXT NOT NULL,
    series_id TEXT NOT NULL,
    observation_date TEXT NOT NULL,
    release_vintage_utc TEXT NOT NULL,
    ingestion_time_utc TEXT NOT NULL,
    precision_kind TEXT NOT NULL CHECK (precision_kind IN ('utc_instant', 'date_only')),
    value_text TEXT,
    unit TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    observation_version TEXT NOT NULL,
    PRIMARY KEY (provider, series_id, observation_date, release_vintage_utc)
)
"""


class MacroVintageError(ValueError):
    """An offline release cannot be interpreted or safely stored."""


@dataclass(frozen=True)
class MacroSeries:
    provider: str
    series_id: str
    unit: str

    def __post_init__(self) -> None:
        try:
            series_id = checked_id(self.series_id)
        except StoreError as error:
            raise MacroVintageError("invalid_series_id") from error
        provider = series_id.split(":", 1)[0].lower() if ":" in series_id else "fred"
        if self.provider != provider:
            raise MacroVintageError("invalid_provider")
        object.__setattr__(self, "series_id", series_id)


@dataclass(frozen=True)
class MacroPoint:
    day: date
    value_text: str | None

    def __post_init__(self) -> None:
        if self.value_text is not None and not _NUMBER.fullmatch(self.value_text):
            raise MacroVintageError("invalid_observation_value")


@dataclass(frozen=True)
class CurrentSnapshot:
    series: MacroSeries
    points: tuple[MacroPoint, ...]
    ingestion_time_utc: datetime
    source_ref: str
    label: str = "Current snapshot (release vintage unavailable)"


@dataclass(frozen=True)
class MacroVintage:
    series: MacroSeries
    point: MacroPoint
    release_vintage_utc: date | datetime
    ingestion_time_utc: datetime
    source_ref: str

    @property
    def precision_kind(self) -> str:
        return "utc_instant" if isinstance(self.release_vintage_utc, datetime) else "date_only"

    @property
    def observation_version(self) -> str:
        content = (
            self.series.provider,
            self.series.series_id,
            self.point.day.isoformat(),
            self.release_vintage_utc.isoformat(),
            self.precision_kind,
            self.point.value_text,
            self.series.unit,
            self.source_ref,
        )
        return hashlib.sha256(json.dumps(content, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class MacroHistory:
    known_then: MacroVintage | None
    latest: MacroVintage
    available_in_workspace_then: MacroVintage | None

    @property
    def released_by_then(self) -> MacroVintage | None:
        return self.known_then

    @property
    def ingestion_lag(self) -> bool:
        return self.known_then != self.available_in_workspace_then


@dataclass(frozen=True)
class MacroAsOf:
    status: Literal["ok", "vintage_unavailable", "intraday_precision_unavailable"]
    historical: MacroHistory | None = None
    current_snapshot: CurrentSnapshot | None = None


def init_macro_store(db: Connection) -> None:
    """Install only the offline vintage table, in a caller-owned SQLite database."""
    db.execute(_DDL)


def _utc(at: datetime) -> datetime:
    if at.utcoffset() is None:
        raise MacroVintageError("utc_instant_required")
    return at.astimezone(UTC)


def _release(text: str) -> date | datetime:
    try:
        if len(text) == 10:
            return date.fromisoformat(text)
        return _utc(datetime.fromisoformat(text))
    except ValueError as error:
        raise MacroVintageError("invalid_release_vintage") from error


def _day(at: date | datetime) -> date:
    return at.date() if isinstance(at, datetime) else at


def _point(raw_day: str, raw_value: str) -> MacroPoint:
    day = date.fromisoformat(raw_day)
    return MacroPoint(day, None if raw_value in ("", ".") else raw_value)


def compare_macro_points(
    series: MacroSeries, points: Iterable[MacroPoint]
) -> tuple[MacroPoint, MacroPoint, str] | None:
    """Compare the last two observed dates, retaining the original input strings."""
    observed: dict[date, str] = {}
    for point in points:
        if point.value_text is not None:
            previous = observed.setdefault(point.day, point.value_text)
            if previous != point.value_text:
                raise MacroVintageError("conflicting_observation_date")
    if len(observed) < 2:
        return None
    earlier, latest = sorted(observed)[-2:]
    before, after = observed[earlier], observed[latest]
    with localcontext() as ctx:
        ctx.prec = len(before) + len(after) + 3
        delta = change_text(Decimal(after) - Decimal(before), series.unit)
    return MacroPoint(earlier, before), MacroPoint(latest, after), delta


def _eligible(at: date | datetime, cutoff: date | datetime) -> bool:
    if isinstance(at, datetime) and isinstance(cutoff, datetime):
        return at <= cutoff
    return _day(at) <= _day(cutoff)


def _require_series_unit(db: Connection, series: MacroSeries) -> None:
    sql = """SELECT 1 FROM macro_vintages WHERE provider=? AND series_id=? AND unit!=?
             LIMIT 1"""
    if db.execute(sql, (series.provider, series.series_id, series.unit)).fetchone():
        raise MacroVintageError("series_unit_mismatch")


def _save(db: Connection, vintage: MacroVintage) -> None:
    release = vintage.release_vintage_utc
    ingested = vintage.ingestion_time_utc
    if not _eligible(release, ingested):
        raise MacroVintageError("ingestion_precedes_release")
    series_key = (vintage.series.provider, vintage.series.series_id, vintage.point.day.isoformat())
    precision = vintage.precision_kind
    if db.execute(
        """SELECT 1 FROM macro_vintages WHERE (provider, series_id, observation_date) = (?, ?, ?)
           AND substr(release_vintage_utc, 1, 10) = ? AND precision_kind != ?""",
        (*series_key, _day(release).isoformat(), precision),
    ).fetchone():
        raise MacroVintageError("conflicting_release_precision")
    key = (*series_key, release.isoformat())
    version = vintage.observation_version
    db.execute(
        "INSERT INTO macro_vintages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
        (
            *key,
            ingested.isoformat(),
            precision,
            vintage.point.value_text,
            vintage.series.unit,
            vintage.source_ref,
            version,
        ),
    )
    saved = db.execute(
        """SELECT observation_version FROM macro_vintages
           WHERE (provider, series_id, observation_date, release_vintage_utc) = (?, ?, ?, ?)""",
        key,
    ).fetchone()
    if saved[0] != version:
        raise MacroVintageError("conflicting_release_vintage")


def _csv_rows(body: str, series: MacroSeries) -> list[tuple[MacroPoint, str]]:
    """Read normalized archive columns or a single-series current CSV."""
    rows = csv.DictReader(io.StringIO(body), strict=True)
    canonical = ("date", "observation_date", "value_text", "release_vintage_utc")
    keys = {name: name for name in canonical}
    keys.setdefault(series.series_id.lower(), series.series_id)
    headers = [keys.get(col.strip().lower(), col) for col in rows.fieldnames or []]
    rows.fieldnames = headers
    unique = set(headers)
    day_columns = {"observation_date", "date"} & unique
    value_columns = {"value_text", series.series_id} & unique
    if len(headers) != len(unique) or len(day_columns) != 1 or len(value_columns) != 1:
        raise MacroVintageError("invalid_csv_header")
    (day_key,), (value_key,) = day_columns, value_columns
    parsed: list[tuple[MacroPoint, str]] = []
    for row in rows:
        if None in row or None in row.values():
            raise MacroVintageError("misaligned_csv_row")
        point = _point(row[day_key].strip(), row[value_key].strip())
        parsed.append((point, row.get("release_vintage_utc", "").strip()))
    return parsed


def ingest_macro_csv(
    db: Connection, series: MacroSeries, body: str, *, ingested_at: datetime, source_ref: str
) -> CurrentSnapshot | None:
    """Store archived releases atomically or return an unstored, undated snapshot."""
    rows = _csv_rows(body, series)
    ingested = _utc(ingested_at)
    if not any(release for _, release in rows):
        return CurrentSnapshot(series, tuple(point for point, _ in rows), ingested, source_ref)
    with write_transaction(db):
        _require_series_unit(db, series)
        for point, release in rows:
            _save(db, MacroVintage(series, point, _release(release), ingested, source_ref))
    return None


def _read(db: Connection, series: MacroSeries, day: date) -> list[MacroVintage]:
    with read_transaction(db):
        _require_series_unit(db, series)
        rows = db.execute(
            """SELECT release_vintage_utc, ingestion_time_utc, value_text, source_ref
               FROM macro_vintages
               WHERE provider=? AND series_id=? AND observation_date=?
               ORDER BY release_vintage_utc DESC""",
            (series.provider, series.series_id, day.isoformat()),
        )
        return [
            MacroVintage(
                series,
                MacroPoint(day, raw_value),
                _release(release),
                _utc(datetime.fromisoformat(ingested)),
                source_ref,
            )
            for release, ingested, raw_value, source_ref in rows
        ]


def query_macro_as_of(
    db: Connection,
    series: MacroSeries,
    observation_date: date,
    *,
    cutoff: date | datetime,
    current_snapshot: CurrentSnapshot | None = None,
) -> MacroAsOf:
    """For an instant use inclusive UTC; for a date use the whole UTC calendar day."""
    as_of = _utc(cutoff) if isinstance(cutoff, datetime) else cutoff
    vintages = _read(db, series, observation_date)
    if not vintages:
        snapshot = current_snapshot
        if snapshot is not None and snapshot.series != series:
            snapshot = None
        return MacroAsOf("vintage_unavailable", current_snapshot=snapshot)
    released = [vintage for vintage in vintages if _eligible(vintage.release_vintage_utc, as_of)]
    known = next(iter(released), None)
    available = next((v for v in released if _eligible(v.ingestion_time_utc, as_of)), None)
    # A selected date-only release from the cutoff day may fall after the cutoff.
    day = _day(as_of)
    if isinstance(as_of, datetime) and any(
        v is not None and v.release_vintage_utc == day for v in (known, available)
    ):
        return MacroAsOf("intraday_precision_unavailable")
    history = MacroHistory(known, vintages[0], available)
    return MacroAsOf("vintage_unavailable" if known is None else "ok", history)


@dataclass(frozen=True)
class MacroConnectorField:
    """A connector field registered with the canonical provider:series_id as its field ID."""

    connector_id: str
    descriptor_version: int
    field_id: str
    issuer_id: str
    definition: str


def _macro_definition(host: Connection, field: MacroConnectorField, series: MacroSeries) -> str:
    if field.field_id != f"{series.provider}:{series.series_id}":
        raise ConnectorRefused("incompatible_macro_field")
    sql = """SELECT v.source_class, f.unit, f.scale, f.currency,
                    f.value_kind, f.definition
             FROM field_descriptors f JOIN connector_versions v
             ON (v.connector_id, v.version) = (f.connector_id, f.descriptor_version)
             WHERE (f.connector_id, f.descriptor_version, f.field_id) = (?, ?, ?)"""
    row = host.execute(
        sql, (field.connector_id, field.descriptor_version, field.field_id)
    ).fetchone()
    expected = ("macro", series.unit, "1", None, "decimal")
    if row is None or tuple(row)[:5] != expected:
        raise ConnectorRefused("incompatible_macro_field")
    definition: str = row[5]
    return definition


def record_macro_observation(
    host: Connection,
    result: MacroAsOf,
    *,
    actor: Account,
    field: MacroConnectorField,
    now: datetime,
) -> ConnectorObservation:
    """Stage only the workspace-known historical release for the existing Notes pin service."""
    if result.status != "ok":
        raise ConnectorRefused(result.status)
    history = result.historical
    vintage = history.available_in_workspace_then if history is not None else None
    if vintage is None:
        raise ConnectorRefused("vintage_unavailable")
    _require_admin(actor)
    definition = _macro_definition(host, field, vintage.series)
    day, value = vintage.point.day, vintage.point.value_text
    release = vintage.release_vintage_utc
    # First ingestion and the end of the release day both bound a date-only release.
    instant = (
        release
        if isinstance(release, datetime)
        else min(datetime.combine(release, time.max, UTC), vintage.ingestion_time_utc)
    )
    basis = f"Release vintage: {release.isoformat()} ({vintage.precision_kind})"
    key = (field.issuer_id, field.field_id, vintage.series.series_id, str(day), release.isoformat())
    observation_id = hashlib.sha256(json.dumps(key).encode()).hexdigest()
    observation = ConnectorObservation(
        connector_id=field.connector_id,
        descriptor_version=field.descriptor_version,
        observation_id=observation_id,
        field_id=field.field_id,
        issuer_id=field.issuer_id,
        raw_issuer=field.issuer_id,
        perimeter="macro",
        period=day.isoformat(),
        source_locator=f"{field.field_id} | {vintage.source_ref}",
        value_text=value,
        display_text=None if value is None else value_text(value, vintage.series.unit),
        unit=vintage.series.unit,
        scale="1",
        currency=None,
        definition=definition,
        limitations=basis,
        observation_time=datetime.combine(day, time.min, tzinfo=UTC),
        publication_time=instant,
        release_vintage=instant,
        ingestion_time=vintage.ingestion_time_utc,
    )
    return record_observation(host, actor=actor, observation=observation, now=now)
