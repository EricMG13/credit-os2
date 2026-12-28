"""ANALYTICAL-Q-031: a text page's Published line is found whatever its BOM or charset."""

from datetime import date

import pytest

from deploy_workflow.research import webfetch

LINE = "Published: 2025-09-01\nx"


@pytest.mark.parametrize(
    ("headers", "body"),
    [
        ({}, b"\xef\xbb\xbf" + LINE.encode()),
        ({}, LINE.encode("utf-16")),
        ({"Content-Type": "text/plain; charset=utf-16"}, LINE.encode("utf-16")),
        ({"Content-Type": "text/plain; charset=utf-16-le"}, LINE.encode("utf-16-le")),
        ({"Content-Type": "text/plain; charset=utf-8"}, b"\xef\xbb\xbf" + LINE.encode()),
    ],
)
def test_bom_and_charset_pages_are_dated(headers: dict[str, str], body: bytes) -> None:
    assert webfetch.locate_published(headers, body) == (date(2025, 9, 1), webfetch.SOURCE_BODY)


def test_plain_and_crlf_pages_are_unchanged() -> None:
    expect = (date(2025, 9, 1), webfetch.SOURCE_BODY)
    assert webfetch.locate_published({}, LINE.encode()) == expect
    assert webfetch.locate_published({}, b"Published: 2025-09-01\r\nx") == expect


def test_unknown_declared_charset_falls_back_to_utf8() -> None:
    headers = {"Content-Type": "text/plain; charset=no-such-codec"}
    expect = (date(2025, 9, 1), webfetch.SOURCE_BODY)
    assert webfetch.locate_published(headers, LINE.encode()) == expect
