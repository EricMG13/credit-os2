"""Adapt stored RV book history to an IQ feed reading."""

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal

from deploy_workflow.iq.feeds import Observation, ReadFailed, ReadOk, SeriesId
from deploy_workflow.iq.values import InvalidValue, aware_utc

from .market_history import instrument_series

RV_BOOK_HISTORY = "rv_book_history"
_LOGGER = logging.getLogger(__name__)


@contextmanager
def _read_transaction(db: sqlite3.Connection) -> Iterator[None]:
    if db.in_transaction:
        yield
        return
    db.execute("BEGIN")
    try:
        yield
    finally:
        if db.in_transaction:
            db.execute("ROLLBACK")


def _fixed_point(value: Decimal) -> str:
    exponent = value.as_tuple().exponent
    # Reject oversized expansions before formatting. Observation validates the final text.
    if not isinstance(exponent, int) or exponent < -38 or (value and value.adjusted() >= 40):
        raise InvalidValue("value")
    return format(value, "f")


def rv_history_reading(
    db: sqlite3.Connection, series: SeriesId, now: datetime
) -> ReadOk | ReadFailed:
    """Read the retained points for one series.

    An identical book re-read does not move the stored read_at. Report now as the check
    time and never infer delivery from the stored read_at.
    """
    at = aware_utc(now, "now")
    found: set[str] = set()
    try:
        with _read_transaction(db):
            readings = instrument_series(
                db, measure=series.measure, tranche_keys=[series.instrument], conflicts=found
            )
    except sqlite3.Error:
        _LOGGER.exception("Could not read IQ RV book history")
        return ReadFailed("source_error", at)

    points = readings.get(series.instrument)
    if points is not None:
        if any(point.currency != series.currency for point in points):
            return ReadFailed("currency_changed", at)
        return ReadOk(
            tuple(Observation(series, point.as_of, _fixed_point(point.value)) for point in points),
            at,
        )
    if series.instrument in found:
        return ReadFailed("conflict", at)
    return ReadOk((), at)
