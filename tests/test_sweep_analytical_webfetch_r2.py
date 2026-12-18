"""Security-review round 2 (Q-050-r2, Q-050-r3, Q-031-r2): web fetch text decoding and scanning."""

import time
from datetime import date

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
    body = b"<body><p hidden>a\nPublished: 2027-01-05\n"
    assert webfetch.locate_published(HTML, body) == (None, None)
