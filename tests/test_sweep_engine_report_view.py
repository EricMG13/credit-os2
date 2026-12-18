"""ENGINE-Q-010 (a summary never cuts a figure) and ENGINE-Q-011 (state note producers)."""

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


def _state(producers, statuses):
    from deploy_vii.registry import dependencies  # noqa: F401

    pathway = rv.pathways()[0]
    spec = rv._Spec("T", "CP-1", "dense", producers)
    return rv._honest_state(spec, statuses, pathway)


def test_a_stale_note_names_only_the_stale_producer():
    state, text = _state(("CP-2", "CP-6"), {"CP-2": "stale", "CP-6": "not_in_pathway"})
    assert state == "not_run"
    assert "CP-2 is stale" in text
    assert "CP-6 is stale" not in text
    assert "CP-2 · CP-6 is stale" not in text


def test_a_blocked_note_names_only_the_blocked_producer():
    state, text = _state(("CP-1", "CP-2"), {"CP-1": "blocked", "CP-2": "stale"})
    assert state == "blocked"
    assert "CP-1 is blocked" in text
    assert "CP-1 · CP-2 is blocked" not in text


def test_single_producer_notes_keep_their_wording():
    assert _state(("CP-1",), {"CP-1": "stale"}) == (
        "not_run",
        "Not run: CP-1 is stale and must be rerun.",
    )
    assert _state(("CP-1",), {"CP-1": "blocked"}) == (
        "blocked",
        "Blocked: CP-1 is blocked; the reasons are listed under Limitations.",
    )


def test_clip_cuts_oversized_digitless_first_piece() -> None:
    word = "abcdefghij" * 20
    out = rv._clip(word, [("", word)])
    assert out.startswith("abcdefgh")
    assert out.endswith("…")
    assert len(out) <= rv._SUMMARY_LIMIT


def test_clip_cuts_oversized_cjk_first_piece() -> None:
    text = "信用" * 100
    out = rv._clip(text, [("", text)])
    assert out.startswith("信用信用")
    assert out.endswith("…")
    assert len(out) <= rv._SUMMARY_LIMIT


def test_clip_never_cuts_oversized_figure_piece() -> None:
    fig = "1234567" * 30
    assert rv._clip(fig, [("", fig)]) == "…"


def _prose_summary(text: str) -> str:
    line = rv.Line(runs=(rv.TextRun(text=text, kind="text"),))
    summary = rv._summary((line,), ())
    assert summary is not None
    assert len(summary) <= rv._SUMMARY_LIMIT
    return summary


def test_a_prose_summary_never_ends_on_a_figure_without_its_scale_word() -> None:
    summary = _prose_summary("y" * 128 + " 1,234.5 million of debt")
    assert summary in {"y" * 128 + "…", "y" * 128 + " 1,234.5 million…"}


def test_a_prose_summary_never_ends_on_the_first_group_of_a_spaced_figure() -> None:
    summary = _prose_summary("y" * 132 + " 1 234 567 total")
    assert summary == "y" * 132 + "…"


def test_a_prose_figure_before_a_non_scale_word_still_clips_where_it_fits() -> None:
    summary = _prose_summary("y" * 100 + " 1,234.5 of debt " + "z" * 60)
    assert summary == "y" * 100 + " 1,234.5 of debt…"


def test_a_prose_summary_keeps_tn_with_its_number() -> None:
    summary = _prose_summary("y" * 134 + " 1.5 tn of debt")
    assert summary in {"y" * 134 + "…", "y" * 134 + " 1.5 tn…"}
