"""Implied-end scan stays linear on deep open stacks (ANALYTICAL-Q-043 round 2, SR-5)."""

import time
from collections.abc import Callable

from deploy_workflow.html_text import convert_html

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


def test_many_open_spans_then_paragraphs_is_linear() -> None:
    n = 16_000
    assert convert_html(("<span>" * n + "<p>x" * n).encode()).text == "x\n" * n

    def make(size: int) -> Callable[[], object]:
        raw = ("<span>" * size + "<p>x" * size).encode()
        return lambda: convert_html(raw).text

    ratio = _scaling_ratio(make, n)
    assert ratio < SCALE_BOUND, f"t(4n)/t(n) = {ratio:.1f}"


def test_small_mixed_page_text_is_unchanged() -> None:
    page = (
        "<div><span>a<p>one<p>two<span>in<p>three</span></div>"
        "<ul><li>i<li>j<ul><li>k<li>l</ul><li>m</ul>"
        '<table><tr><td>1<td>2<tr><td>3<td style="display:none">h<td>4</table>'
        '<p>x<section style="display:none">s<p>SECRET</section>y'
    )
    expected = "a\none\ntwoin\nthree\ni\nj\nk\nl\nm\n1 2\n3 4\nx\ny\n"
    assert convert_html(page.encode()).text == expected
