"""Q-050: an HTML page's Published statement is found in its visible text."""

from datetime import date

import pytest

from deploy_workflow.research import webfetch

HTML = {"Content-Type": "text/html; charset=utf-8"}
DATED = (date(2025, 9, 1), webfetch.SOURCE_BODY)


@pytest.mark.parametrize(
    "page",
    [
        "<html><body><p>Published: 2025-09-01</p><p>Revenue 5</p></body></html>",
        "<html><body><div><span>Published: 2025-09-01</span></div></body></html>",
        "<html><body>\n    Published: 2025-09-01\n<p>x</p></body></html>",
        "<html><body><p>Published:&nbsp;2025-09-01</p></body></html>",
    ],
)
def test_html_visible_published_statement_dates_the_page(page: str) -> None:
    assert webfetch.locate_published(HTML, page.encode()) == DATED


@pytest.mark.parametrize(
    "page",
    [
        "<html><body><div hidden><p>Published: 2025-09-01</p></div></body></html>",
        '<html><body><div style="display:none"><p>Published: 2025-09-01</p></div></body></html>',
        "<html><body><!-- Published: 2025-09-01 --></body></html>",
    ],
)
def test_hidden_or_script_published_statement_does_not_count(page: str) -> None:
    assert webfetch.locate_published(HTML, page.encode()) == (None, None)


@pytest.mark.parametrize(
    "page",
    [
        "<html><body><script>\nPublished: 2025-09-01\n</script></body></html>",
        "<html><head><style>\nPublished: 2025-09-01\n</style></head><body>x</body></html>",
    ],
)
def test_script_or_style_line_start_statement_is_still_located(page: str) -> None:
    # expectation corrected per ruling 2026-11-13: a located date can only refuse
    assert webfetch.locate_published(HTML, page.encode()) == DATED


def test_hidden_section_closing_restores_visible_text() -> None:
    page = "<body><div hidden><p>x</p></div><p>Published: 2025-09-01</p></body>"
    assert webfetch.locate_published(HTML, page.encode()) == DATED


def test_indented_text_line_is_dated() -> None:
    assert webfetch.locate_published({}, b"  Published: 2025-09-01\nx") == DATED
