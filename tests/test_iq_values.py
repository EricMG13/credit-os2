from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal

import pytest


def test_v1_decimal_text_accepted_exactly() -> None:
    from deploy_workflow.iq.values import as_decimal, decimal_text

    for value in ("5", "-0.25", "5.30", "1.000000000000000000000000000001"):
        assert decimal_text(value, "threshold") == value
        assert str(as_decimal(value)) == value
        assert isinstance(as_decimal(value), Decimal)
        assert as_decimal(value) == Decimal(value)


def test_v2_decimal_text_refused() -> None:
    from deploy_workflow.iq.values import InvalidValue, decimal_text

    invalid = (5.0, Decimal(5), True, None, "NaN", "Infinity", "1e3", " 5", "+5", "5.", ".5", "")
    for value in invalid:
        with pytest.raises(InvalidValue) as refusal:
            decimal_text(value, "threshold")
        message = str(refusal.value)
        assert refusal.value.field == "threshold"
        assert "threshold" in message
        assert repr(value) not in message
        if str(value):
            assert str(value) not in message


def test_v3_times_and_dates() -> None:
    from deploy_workflow.iq.values import InvalidValue, aware_utc, plain_date

    with pytest.raises(InvalidValue) as naive:
        aware_utc(datetime(2026, 12, 14, 9), "read_at")
    assert naive.value.field == "read_at"

    local = datetime(2026, 12, 14, 9, tzinfo=timezone(timedelta(hours=1)))
    normalised = aware_utc(local, "read_at")
    assert normalised == datetime(2026, 12, 14, 8, tzinfo=UTC)
    assert normalised.tzinfo is UTC

    with pytest.raises(InvalidValue) as not_date:
        plain_date(normalised, "as_of")
    assert not_date.value.field == "as_of"
    assert plain_date(date(2026, 12, 14), "as_of") == date(2026, 12, 14)


def test_revision_refuses_bool_and_negative() -> None:
    from deploy_workflow.iq.values import InvalidValue, revision

    assert revision(0) == 0
    assert revision(1) == 1
    for value in (True, False, -1):
        with pytest.raises(InvalidValue) as refusal:
            revision(value)
        assert refusal.value.field == "rev"
