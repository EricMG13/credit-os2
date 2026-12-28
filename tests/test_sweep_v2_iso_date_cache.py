"""iso_date parses each distinct string once (V2-O02)."""

from datetime import date

import pytest

from deploy_vii.model import dates


def _clear() -> None:
    getattr(dates.iso_date, "cache_clear", lambda: None)()


class _Counting:
    def __init__(self, pattern):  # type: ignore[no-untyped-def]
        self.pattern = pattern
        self.calls = 0

    def fullmatch(self, value):  # type: ignore[no-untyped-def]
        self.calls += 1
        return self.pattern.fullmatch(value)


def test_repeated_string_is_parsed_once(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear()
    counter = _Counting(dates._ISO_DATE)
    monkeypatch.setattr(dates, "_ISO_DATE", counter)
    try:
        for _ in range(50):
            dates.iso_date("2025-03-31")
        assert counter.calls == 1
    finally:
        _clear()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2025-03-31", date(2025, 3, 31)),
        ("2024-02-29", date(2024, 2, 29)),
        ("2025-02-30", None),
        ("2025-3-31", None),
        ("2025-03-31T00:00", None),
        ("", None),
        (None, None),
    ],
)
def test_values(text: str | None, expected: date | None) -> None:
    assert dates.iso_date(text) == expected
    assert dates.iso_date(text) == expected


def test_repeat_equals_fresh_date() -> None:
    assert dates.iso_date("2025-03-31") == date(2025, 3, 31)
    assert dates.iso_date("2025-03-31") == date(2025, 3, 31)
