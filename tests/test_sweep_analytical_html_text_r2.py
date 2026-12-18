"""Implied-end scan stays linear on deep open stacks (ANALYTICAL-Q-043 round 2, SR-5)."""

import time

from deploy_workflow.html_text import convert_html


def test_many_open_spans_then_paragraphs_is_linear() -> None:
    n = 16_000
    raw = ("<span>" * n + "<p>x" * n).encode()
    start = time.perf_counter()
    out = convert_html(raw).text
    elapsed = time.perf_counter() - start
    assert (out == "x\n" * n) is True
    assert elapsed < 2.0, f"{elapsed:.2f}s"


def test_small_mixed_page_text_is_unchanged() -> None:
    page = (
        "<div><span>a<p>one<p>two<span>in<p>three</span></div>"
        "<ul><li>i<li>j<ul><li>k<li>l</ul><li>m</ul>"
        '<table><tr><td>1<td>2<tr><td>3<td style="display:none">h<td>4</table>'
        '<p>x<section style="display:none">s<p>SECRET</section>y'
    )
    expected = "a\none\ntwoin\nthree\ni\nj\nk\nl\nm\n1 2\n3 4\nx\ny\n"
    assert convert_html(page.encode()).text == expected
