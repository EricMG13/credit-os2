"""Validate monitor values without changing their precision or meaning."""

import re
from datetime import UTC, date, datetime
from decimal import Decimal

_DECIMAL = re.compile(r"-?(0|[1-9][0-9]*)(\.[0-9]+)?")


class InvalidValue(ValueError):
    def __init__(self, field: str) -> None:
        self.field = field
        super().__init__(f"Invalid value for {field}")


def decimal_text(value: object, field: str) -> str:
    if not isinstance(value, str) or len(value) > 40 or _DECIMAL.fullmatch(value) is None:
        raise InvalidValue(field)
    return value


def as_decimal(text: str) -> Decimal:
    return Decimal(decimal_text(text, "text"))


def aware_utc(at: object, field: str) -> datetime:
    if not isinstance(at, datetime):
        raise InvalidValue(field)
    try:
        if at.utcoffset() is not None:
            return at.astimezone(UTC)
    except (OverflowError, TypeError, ValueError):
        raise InvalidValue(field) from None
    raise InvalidValue(field)


def plain_date(day: object, field: str) -> date:
    if not isinstance(day, date) or isinstance(day, datetime):
        raise InvalidValue(field)
    return day


def revision(rev: object, field: str = "rev") -> int:
    if not isinstance(rev, int) or isinstance(rev, bool) or rev < 0:
        raise InvalidValue(field)
    return rev
