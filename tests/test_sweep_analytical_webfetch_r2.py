"""Security-review round 2 (Q-050-r2, Q-050-r3, Q-031-r2): web fetch text decoding and scanning."""

import time
from collections.abc import Callable
from datetime import date

import pytest

from deploy_workflow.research import webfetch

HTML = {"Content-Type": "text/html"}


SCALE_BOUND = 8.0  # linear code measures ~4x; quadratic code ~16x


def _best(run: Callable[[], object]) -> float:
    best = float("inf")
    for _ in range(3):
        started = time.perf_counter()
        run()
        best = min(best, time.perf_counter() - started)
    return best


def _scaling_ratio(make: Callable[[int], Callable[[], object]], n: int) -> float:
    """t(4n) / t(n), each the best of three runs; inputs are built outside the timed call."""
    small, large = make(n), make(4 * n)
    return _best(large) / _best(small)


def _unclosed_paragraphs(n: int) -> bytes:
    return b"<body>" + b"<P>text\n" * n + b"<P>\nPublished: 2027-01-05\n"


def test_unclosed_paragraphs_are_scanned_in_linear_time() -> None:
    found = webfetch.locate_published(HTML, _unclosed_paragraphs(32_000))
    assert found == (date(2027, 1, 5), webfetch.SOURCE_BODY)

    def make(n: int) -> Callable[[], object]:
        body = _unclosed_paragraphs(n)
        return lambda: webfetch.locate_published(HTML, body)

    ratio = _scaling_ratio(make, 32_000)
    assert ratio < SCALE_BOUND, f"t(4n)/t(n) = {ratio:.1f}"


def test_deep_inline_stack_with_stray_end_tags_is_linear() -> None:
    def make(n: int) -> Callable[[], object]:
        body = b"<body>" + b"<b>" * n + b"</i>x" * n
        return lambda: webfetch.locate_published(HTML, body)

    ratio = _scaling_ratio(make, 20_000)
    assert ratio < SCALE_BOUND, f"t(4n)/t(n) = {ratio:.1f}"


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
    headers = {"Content-Type": "text/plain; charset=punycode"}
    body = b"Published: 2025-09-01\n" + b"a" * 320_000
    assert webfetch._page_text(headers, body) == body.decode("utf-8")

    def make(n: int) -> Callable[[], object]:
        data = b"Published: 2025-09-01\n" + b"a" * n
        return lambda: webfetch._page_text(headers, data)

    ratio = _scaling_ratio(make, 1_200_000)
    assert ratio < SCALE_BOUND, f"t(4n)/t(n) = {ratio:.1f}"


def test_accepted_charset_is_still_honoured() -> None:
    headers = {"Content-Type": "text/plain; charset=windows-1252"}
    assert webfetch._page_text(headers, b"caf\xe9") == "caf\u00e9"


@pytest.mark.parametrize(
    ("opener", "item"),
    [(b"<span>", b"<p>x"), (b"<div>", b"<li>x"), (b"<div>", b"<td>x")],
)
def test_deep_open_stack_then_implied_end_is_linear(opener: bytes, item: bytes) -> None:
    def body(n: int) -> bytes:
        return b"<html><body>" + opener * n + item * n + b"<p>\nPublished: 2027-01-05\n"

    assert webfetch.locate_published(HTML, body(16_000)) == (date(2027, 1, 5), webfetch.SOURCE_BODY)

    def make(n: int) -> Callable[[], object]:
        data = body(n)
        return lambda: webfetch.locate_published(HTML, data)

    ratio = _scaling_ratio(make, 16_000)
    assert ratio < SCALE_BOUND, f"t(4n)/t(n) = {ratio:.1f}"


@pytest.mark.parametrize("charset", ["utf-16", "utf-16-le", "utf-16-be", "utf-32"])
def test_declared_wide_charset_without_bom_or_nul_is_ignored(charset: str) -> None:
    body = b"<html><body>\n<p>\nPublished: 2027-01-05\n</p></body></html>"
    headers = {"Content-Type": f"text/html; charset={charset}"}
    assert webfetch.locate_published(headers, body) == (date(2027, 1, 5), webfetch.SOURCE_BODY)


def test_earlier_or_invalid_published_line_does_not_mask_post_cutoff_date() -> None:
    earlier_then_later = b"Published: 2025-01-10\nBody\nPublished: 2027-01-05\n"
    assert webfetch.locate_published({}, earlier_then_later) == (
        date(2027, 1, 5),
        webfetch.SOURCE_BODY,
    )
    invalid_then_later = b"Published: 2025-02-30\nBody\nPublished: 2027-01-05\n"
    assert webfetch.locate_published({}, invalid_then_later) == (
        date(2027, 1, 5),
        webfetch.SOURCE_BODY,
    )
    html_earlier_then_later = (
        b"<html><body><div>Published: 2025-01-10</div>"
        b"<div>Published: 2027-01-05</div></body></html>"
    )
    assert webfetch.locate_published(HTML, html_earlier_then_later) == (
        date(2027, 1, 5),
        webfetch.SOURCE_BODY,
    )
