"""ENGINE-Q-010: a collapsed summary never cuts a figure or a cell."""

from __future__ import annotations

from deploy_vii import report_view as rv


def _row(cells: list[str]) -> rv.Row:
    return rv.Row(
        row_id="a",
        label="Revenue",
        cells=tuple(
            rv.Cell(text=t, prov="none", unit_class="amount", state="known") for t in cells
        ),
    )


def test_a_row_summary_ends_on_a_whole_cell():
    summary = rv._summary((), (_row(["1,234.5"] * 30),))
    assert summary is not None
    assert len(summary) <= rv._SUMMARY_LIMIT
    assert summary.endswith("…")
    body = summary.removeprefix("Revenue: ").removesuffix("…")
    assert body
    assert set(body.replace("1,234.5", "|").replace(",", "").split()) <= {"|"}


def test_a_row_summary_never_has_a_partial_cell():
    summary = rv._summary((), (_row(["1,234.5"] * 30),))
    assert summary is not None
    body = summary.removeprefix("Revenue: ").removesuffix("…").rstrip(", ")
    assert body.count("1,234.5") * len("1,234.5") + (body.count("1,234.5") - 1) * 2 == len(body)


def test_a_prose_summary_never_holds_a_proper_prefix_of_a_figure():
    line = rv.Line(
        runs=(
            rv.TextRun(text="x" * 134, kind="text"),
            rv.TextRun(text="12,345.6m", kind="fig", ref_id="C1"),
        )
    )
    summary = rv._summary((line,), ())
    assert summary is not None
    assert len(summary) <= rv._SUMMARY_LIMIT
    for end in range(1, len("12,345.6m")):
        assert "12,345.6m"[:end] not in summary.replace("x" * 134, "") or "12,345.6m" in summary


def test_a_summary_that_fits_is_unchanged():
    line = rv.Line(runs=(rv.TextRun(text="Short line", kind="text"),))
    assert rv._summary((line,), ()) == "Short line"
    assert rv._summary((), (_row(["1", "2"]),)) == "Revenue: 1, 2"
