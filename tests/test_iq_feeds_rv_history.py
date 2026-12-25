import json
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from deploy_workflow.iq.feeds import Observation, ReadFailed, ReadOk, SeriesId
from deploy_workflow.iq.values import InvalidValue
from react_frontend.market_history import ensure_history_schema, purge_history_rows

_DAY1 = date(2026, 12, 14)
_DAY2 = date(2026, 12, 15)
_DAY3 = date(2026, 12, 16)
_NOW = datetime(2026, 12, 17, 9, tzinfo=UTC)
_SERIES = SeriesId("rv_book_history", "bbg:EXAMPLE-P", "Mid 3Y DM", "bp", "USD")


@pytest.fixture
def recorded_rv_history() -> Iterator[sqlite3.Connection]:
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """
    with closing(sqlite3.connect(":memory:")) as db:
        ensure_history_schema(db)
        db.execute("UPDATE rv_history_meta SET retain_history = 1 WHERE id = 1")
        db.executemany(
            """INSERT INTO rv_snapshots
            VALUES (?, 'workbook_cell', 'initial', '2026-12-16T18:00:00+00:00', 'loans_v3')""",
            [(day.isoformat(),) for day in (_DAY3, _DAY1, _DAY2)],
        )
        db.executemany(
            """INSERT INTO rv_history_instruments (
                workbook_as_of_date, tranche_key, identity_kind, currency, metrics_json,
                tranche_sig, quote_date
            ) VALUES (?, 'bbg:EXAMPLE-P', 'bloomberg_id', 'USD', ?, 'p-original', ?)""",
            [
                ("2026-12-16", '{"Mid 3Y DM":"506.10","Bid":"99.25"}', "2026-12-16"),
                ("2026-12-14", '{"Mid 3Y DM":"1.000000000000000000000000000001"}', "2026-12-14"),
                ("2026-12-15", '{"Mid 3Y DM":"5.30","Bid":"98.75"}', "2026-12-15"),
            ],
        )
        db.commit()
        yield db


def _three_points() -> tuple[Observation, ...]:
    return (
        Observation(_SERIES, _DAY1, "1.000000000000000000000000000001"),
        Observation(_SERIES, _DAY2, "5.30"),
        Observation(_SERIES, _DAY3, "506.10"),
    )


def test_three_dates_in_order_with_exact_text_and_check_time(
    recorded_rv_history: sqlite3.Connection,
) -> None:
    from react_frontend.iq_feeds import rv_history_reading

    result = rv_history_reading(recorded_rv_history, _SERIES, _NOW)
    assert result == ReadOk(_three_points(), _NOW)
    later = datetime(2026, 12, 17, 11, tzinfo=timezone(timedelta(hours=1)))
    next_read = rv_history_reading(recorded_rv_history, _SERIES, later)
    assert next_read == ReadOk(_three_points(), datetime(2026, 12, 17, 10, tzinfo=UTC))
    assert isinstance(next_read, ReadOk)
    assert next_read.read_at.tzinfo is UTC


def test_two_measures_on_one_instrument(recorded_rv_history: sqlite3.Connection) -> None:
    from react_frontend.iq_feeds import rv_history_reading

    bid = replace(_SERIES, measure="Bid", unit="% of par")
    assert rv_history_reading(recorded_rv_history, bid, _NOW) == ReadOk(
        (Observation(bid, _DAY2, "98.75"), Observation(bid, _DAY3, "99.25")), _NOW
    )
    assert rv_history_reading(recorded_rv_history, _SERIES, _NOW) == ReadOk(_three_points(), _NOW)


def test_replaced_snapshot_returns_new_value_on_same_date(
    recorded_rv_history: sqlite3.Connection,
) -> None:
    from react_frontend.iq_feeds import rv_history_reading

    assert rv_history_reading(recorded_rv_history, _SERIES, _NOW) == ReadOk(_three_points(), _NOW)
    with recorded_rv_history:
        recorded_rv_history.execute(
            """UPDATE rv_snapshots
            SET content_sha256 = 'revised', read_at = '2026-12-17T09:30:00+00:00'
            WHERE workbook_as_of_date = '2026-12-14'"""
        )
        recorded_rv_history.execute(
            "UPDATE rv_history_instruments SET metrics_json = ? WHERE workbook_as_of_date = ?",
            ('{"Mid 3Y DM":"4.20"}', "2026-12-14"),
        )
    later = datetime(2026, 12, 17, 10, tzinfo=UTC)
    assert rv_history_reading(recorded_rv_history, _SERIES, later) == ReadOk(
        (Observation(_SERIES, _DAY1, "4.20"), *_three_points()[1:]), later
    )


@pytest.mark.parametrize("currency", ["EUR", None])
def test_currency_change_refuses_entire_reading(
    recorded_rv_history: sqlite3.Connection, currency: str | None
) -> None:
    from react_frontend.iq_feeds import rv_history_reading

    assert rv_history_reading(recorded_rv_history, _SERIES, _NOW) == ReadOk(_three_points(), _NOW)
    with recorded_rv_history:
        recorded_rv_history.execute(
            "UPDATE rv_history_instruments SET currency = ? WHERE workbook_as_of_date = ?",
            (currency, "2026-12-16"),
        )
    assert rv_history_reading(recorded_rv_history, _SERIES, _NOW) == ReadFailed(
        "currency_changed", _NOW
    )


def test_series_without_currency_refuses_usd_points(
    recorded_rv_history: sqlite3.Connection,
) -> None:
    from react_frontend.iq_feeds import rv_history_reading

    assert rv_history_reading(recorded_rv_history, _SERIES, _NOW) == ReadOk(_three_points(), _NOW)
    series = replace(_SERIES, currency=None)
    assert rv_history_reading(recorded_rv_history, series, _NOW) == ReadFailed(
        "currency_changed", _NOW
    )


def test_conflicting_date_keeps_earlier_valid_points(
    recorded_rv_history: sqlite3.Connection,
) -> None:
    from react_frontend.iq_feeds import rv_history_reading

    with recorded_rv_history:
        recorded_rv_history.execute(
            """UPDATE rv_history_instruments SET identity_kind = 'conflicting_observations'
            WHERE workbook_as_of_date = '2026-12-16'"""
        )
    assert rv_history_reading(recorded_rv_history, _SERIES, _NOW) == ReadOk(
        _three_points()[:2], _NOW
    )


def test_key_with_only_conflicting_rows(recorded_rv_history: sqlite3.Connection) -> None:
    from react_frontend.iq_feeds import rv_history_reading

    assert rv_history_reading(recorded_rv_history, _SERIES, _NOW) == ReadOk(_three_points(), _NOW)
    with recorded_rv_history:
        recorded_rv_history.execute(
            "UPDATE rv_history_instruments SET identity_kind = 'conflicting_observations'"
        )
    assert rv_history_reading(recorded_rv_history, _SERIES, _NOW) == ReadFailed("conflict", _NOW)


def test_reassigned_key(recorded_rv_history: sqlite3.Connection) -> None:
    from react_frontend.iq_feeds import rv_history_reading

    assert rv_history_reading(recorded_rv_history, _SERIES, _NOW) == ReadOk(_three_points(), _NOW)
    with recorded_rv_history:
        recorded_rv_history.execute(
            """UPDATE rv_history_instruments SET tranche_sig = 'p-reassigned'
            WHERE workbook_as_of_date = '2026-12-16'"""
        )
    assert rv_history_reading(recorded_rv_history, _SERIES, _NOW) == ReadFailed("conflict", _NOW)


def test_missing_key_and_missing_measure_are_empty_reads(
    recorded_rv_history: sqlite3.Connection,
) -> None:
    from react_frontend.iq_feeds import rv_history_reading

    assert rv_history_reading(recorded_rv_history, _SERIES, _NOW) == ReadOk(_three_points(), _NOW)
    missing_key = replace(_SERIES, instrument="bbg:EXAMPLE-Q")
    missing_measure = replace(_SERIES, measure="OAS")
    for series in (missing_key, missing_measure):
        assert rv_history_reading(recorded_rv_history, series, _NOW) == ReadOk((), _NOW)


def test_purged_history_is_an_empty_read(recorded_rv_history: sqlite3.Connection) -> None:
    from react_frontend.iq_feeds import rv_history_reading

    assert rv_history_reading(recorded_rv_history, _SERIES, _NOW) == ReadOk(_three_points(), _NOW)
    with recorded_rv_history:
        purge_history_rows(recorded_rv_history, _NOW)
    assert rv_history_reading(recorded_rv_history, _SERIES, _NOW) == ReadOk((), _NOW)


def test_retention_off_keeps_stored_points_readable(
    recorded_rv_history: sqlite3.Connection,
) -> None:
    from react_frontend.iq_feeds import rv_history_reading

    with recorded_rv_history:
        recorded_rv_history.execute("UPDATE rv_history_meta SET retain_history = 0 WHERE id = 1")
    assert rv_history_reading(recorded_rv_history, _SERIES, _NOW) == ReadOk(_three_points(), _NOW)


def test_sqlite_error_returns_source_error_and_logs_it(caplog: pytest.LogCaptureFixture) -> None:
    from react_frontend.iq_feeds import rv_history_reading

    with closing(sqlite3.connect(":memory:")) as db:
        assert rv_history_reading(db, _SERIES, _NOW) == ReadFailed("source_error", _NOW)
        assert not db.in_transaction
    assert any(
        record.name == "react_frontend.iq_feeds"
        and record.exc_info is not None
        and isinstance(record.exc_info[1], sqlite3.Error)
        for record in caplog.records
    )


def test_malformed_metrics_propagate_without_error_log(
    recorded_rv_history: sqlite3.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    from react_frontend.iq_feeds import rv_history_reading

    with recorded_rv_history:
        recorded_rv_history.execute(
            "UPDATE rv_history_instruments SET metrics_json = ? WHERE workbook_as_of_date = ?",
            ("{bad", "2026-12-16"),
        )
    with caplog.at_level(logging.ERROR), pytest.raises(json.JSONDecodeError):
        rv_history_reading(recorded_rv_history, _SERIES, _NOW)
    assert not recorded_rv_history.in_transaction
    assert all(record.levelno < logging.ERROR for record in caplog.records)


def test_one_history_query_inside_one_read_transaction(
    recorded_rv_history: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend import iq_feeds

    read_series = Mock(wraps=iq_feeds.instrument_series)
    monkeypatch.setattr(iq_feeds, "instrument_series", read_series)
    selects: list[tuple[str, bool]] = []

    def trace(statement: str) -> None:
        sql = statement.strip().upper()
        if sql.startswith("SELECT"):
            selects.append((sql, recorded_rv_history.in_transaction))

    recorded_rv_history.set_trace_callback(trace)
    assert iq_feeds.rv_history_reading(recorded_rv_history, _SERIES, _NOW) == ReadOk(
        _three_points(), _NOW
    )
    read_series.assert_called_once()
    [(select, in_transaction)] = selects
    assert in_transaction
    assert "FROM RV_HISTORY_INSTRUMENTS" in select
    assert "JOIN RV_SNAPSHOTS" in select
    assert not recorded_rv_history.in_transaction


def test_read_leaves_existing_transaction_with_caller(
    recorded_rv_history: sqlite3.Connection,
) -> None:
    from react_frontend.iq_feeds import rv_history_reading

    recorded_rv_history.execute("BEGIN")
    recorded_rv_history.execute("UPDATE rv_history_meta SET retain_history = 0 WHERE id = 1")
    assert rv_history_reading(recorded_rv_history, _SERIES, _NOW) == ReadOk(_three_points(), _NOW)
    assert recorded_rv_history.in_transaction
    recorded_rv_history.rollback()
    row = recorded_rv_history.execute("SELECT retain_history FROM rv_history_meta").fetchone()
    assert row == (1,)


def test_exponent_values_become_fixed_point_without_rounding(
    recorded_rv_history: sqlite3.Connection,
) -> None:
    from react_frontend.iq_feeds import rv_history_reading

    with recorded_rv_history:
        recorded_rv_history.executemany(
            """UPDATE rv_history_instruments SET metrics_json = json_object('Mid 3Y DM', ?)
            WHERE workbook_as_of_date = ?""",
            [("1.20E-9", "2026-12-14"), ("1.23E+4", "2026-12-15")],
        )
    assert rv_history_reading(recorded_rv_history, _SERIES, _NOW) == ReadOk(
        (
            Observation(_SERIES, _DAY1, "0.00000000120"),
            Observation(_SERIES, _DAY2, "12300"),
            Observation(_SERIES, _DAY3, "506.10"),
        ),
        _NOW,
    )


@pytest.mark.parametrize("value", ["1E+100000", "0E-100000"])
def test_unrepresentable_value_is_refused(
    recorded_rv_history: sqlite3.Connection, value: str
) -> None:
    from react_frontend.iq_feeds import rv_history_reading

    with recorded_rv_history:
        recorded_rv_history.execute(
            """UPDATE rv_history_instruments SET metrics_json = json_object('Mid 3Y DM', ?)
            WHERE workbook_as_of_date = '2026-12-14'""",
            (value,),
        )
    with pytest.raises(InvalidValue) as failure:
        rv_history_reading(recorded_rv_history, _SERIES, _NOW)
    assert failure.value.field == "value"
    assert not recorded_rv_history.in_transaction


def test_naive_check_time_is_refused(recorded_rv_history: sqlite3.Connection) -> None:
    from react_frontend.iq_feeds import rv_history_reading

    with pytest.raises(InvalidValue) as failure:
        rv_history_reading(recorded_rv_history, _SERIES, _NOW.replace(tzinfo=None))
    assert failure.value.field == "now"
    assert not recorded_rv_history.in_transaction
