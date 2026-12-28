"""A pubDate zone written as a name plus an offset ("UTC+2", "GMT+2") is not a zone the parser
knows: the entry stays undated rather than reading the clock as UTC (SIGNAL-Q-009)."""

from datetime import UTC, datetime

import pytest

from deploy_workflow.signal.feeds import parse_feed


def _published(stamp: str) -> datetime | None:
    body = (
        "<rss version='2.0'><channel><item><title>Story here</title>"
        f"<link>https://e.org/1</link><pubDate>{stamp}</pubDate></item></channel></rss>"
    ).encode()
    return parse_feed(body)[0].published


@pytest.mark.parametrize(
    "stamp",
    [
        "Fri, 01 Jan 2027 00:30:00 UTC+2",
        "Fri, 01 Jan 2027 00:30:00 GMT+2",
        "Fri, 01 Jan 2027 00:30:00 UTC-5",
    ],
)
def test_a_name_with_an_offset_leaves_the_entry_undated(stamp: str) -> None:
    assert _published(stamp) is None


def test_numeric_offset_and_plain_gmt_are_unchanged() -> None:
    assert _published("Fri, 01 Jan 2027 00:30:00 +0200") == datetime(
        2026, 12, 31, 22, 30, tzinfo=UTC
    )
    assert _published("Fri, 01 Jan 2027 00:30:00 GMT") == datetime(2027, 1, 1, 0, 30, tzinfo=UTC)
