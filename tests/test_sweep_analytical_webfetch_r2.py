"""Security-review round 2 (Q-050-r2, Q-050-r3, Q-031-r2): web fetch text decoding and scanning."""

import time
from datetime import date

import pytest

from deploy_workflow.research import webfetch

HTML = {"Content-Type": "text/html"}


def test_unclosed_paragraphs_are_scanned_in_linear_time() -> None:
    body = b"<body>" + b"<P>text\n" * 32_000 + b"<P>\nPublished: 2027-01-05\n"
    started = time.perf_counter()
    found = webfetch.locate_published(HTML, body)
    elapsed = time.perf_counter() - started
    assert found == (date(2027, 1, 5), webfetch.SOURCE_BODY)
    assert elapsed < 3.0, f"{elapsed:.2f}s"


def test_deep_inline_stack_with_stray_end_tags_is_linear() -> None:
    body = b"<body>" + b"<b>" * 20_000 + b"</i>x" * 20_000
    started = time.perf_counter()
    webfetch.locate_published(HTML, body)
    assert time.perf_counter() - started < 3.0


def test_unclosed_hidden_paragraph_does_not_hide_the_next_visible_date() -> None:
    body = b"<body>\n<p hidden>a\n<p>\nPublished: 2027-01-05\n"
    assert webfetch.locate_published(HTML, body)[0] == date(2027, 1, 5)


def test_unclosed_hidden_item_does_not_hide_the_next_visible_date() -> None:
    body = b"<ul>\n<li style=display:none>a\n<li>\nPublished: 2027-01-05\n</ul>"
    assert webfetch.locate_published(HTML, body)[0] == date(2027, 1, 5)


def test_hidden_paragraph_still_hides_its_own_date() -> None:
    body = b"<body><p hidden>a\n<span>Published: 2027-01-05</span>\n"
    assert webfetch.locate_published(HTML, body) == (None, None)


def test_unclosed_hidden_item_before_line_start_date_still_refuses() -> None:
    body = b"<ul><li hidden>x<p>\nPublished: 2027-01-05\n"
    assert webfetch.locate_published(HTML, body)[0] == date(2027, 1, 5)


def test_script_page_line_start_date_is_returned_per_ruling() -> None:
    body = b"<body><script>\nPublished: 2027-01-05\n</script>x"
    assert webfetch.locate_published(HTML, body) == (date(2027, 1, 5), webfetch.SOURCE_BODY)


def test_the_later_of_raw_and_visible_dates_is_returned() -> None:
    body = b"<body><script>\nPublished: 2027-01-05\n</script><p>\nPublished: 2025-09-01\n"
    assert webfetch.locate_published(HTML, body)[0] == date(2027, 1, 5)
    body = b"<body><script>\nPublished: 2025-09-01\n</script><p>\nPublished: 2027-01-05\n"
    assert webfetch.locate_published(HTML, body)[0] == date(2027, 1, 5)


def test_punycode_charset_is_not_used_and_decodes_in_linear_time() -> None:
    body = b"Published: 2025-09-01\n" + b"a" * 320_000
    headers = {"Content-Type": "text/plain; charset=punycode"}
    started = time.perf_counter()
    text = webfetch._page_text(headers, body)
    elapsed = time.perf_counter() - started
    assert text == body.decode("utf-8")
    assert elapsed < 0.5, f"{elapsed:.2f}s"


def test_accepted_charset_is_still_honoured() -> None:
    headers = {"Content-Type": "text/plain; charset=windows-1252"}
    assert webfetch._page_text(headers, b"caf\xe9") == "caf\u00e9"


@pytest.mark.parametrize(
    ("opener", "item"),
    [(b"<span>", b"<p>x"), (b"<div>", b"<li>x"), (b"<div>", b"<td>x")],
)
def test_deep_open_stack_then_implied_end_is_linear(opener: bytes, item: bytes) -> None:
    body = b"<html><body>" + opener * 16_000 + item * 16_000 + b"<p>\nPublished: 2027-01-05\n"
    started = time.perf_counter()
    found = webfetch.locate_published(HTML, body)
    elapsed = time.perf_counter() - started
    assert found == (date(2027, 1, 5), webfetch.SOURCE_BODY)
    assert elapsed < 2.0, f"{elapsed:.2f}s"


@pytest.mark.parametrize("charset", ["utf-16", "utf-16-le", "utf-16-be", "utf-32"])
def test_declared_wide_charset_without_bom_or_nul_is_ignored(charset: str) -> None:
    body = b"<html><body>\n<p>\nPublished: 2027-01-05\n</p></body></html>"
    headers = {"Content-Type": f"text/html; charset={charset}"}
    assert webfetch.locate_published(headers, body) == (date(2027, 1, 5), webfetch.SOURCE_BODY)
