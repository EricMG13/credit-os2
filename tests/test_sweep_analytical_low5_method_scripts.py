"""Sweep analytical Low findings Q-036..Q-041 (method_scripts): a check is agreed, disagreed or
not checked; a register the script cannot read whole is "not checked", never "disagreed"."""

from __future__ import annotations

import pytest

from deploy_workflow import method_scripts as ms


def test_not_supplied_register_does_not_read_the_next_registers_table() -> None:
    txt = (
        "## Findings\n\n<!-- table-id: T2E.5 -->\nNot supplied: no bridge in the sources.\n\n"
        "<!-- table-id: T2E.6 -->\n| Calculation | Result |\n|---|---|\n| Months to Empty | 5 |\n"
    )
    assert isinstance(ms.register_table(txt, "T2E.5"), str)
    assert not isinstance(ms.register_table(txt, "T2E.6"), str)


def test_heading_then_own_tag_still_reads_table() -> None:
    txt = "## T2E.5 Bridge\n\n<!-- table-id: T2E.5 -->\n| A | B |\n|---|---|\n| x | 1 |\n"
    assert ms.register_table(txt, "T2E.5") == (["A", "B"], [["x", "1"]])


# --- CP-3C ---------------------------------------------------------------------------------------

_WALL_HEAD = (
    "| Instrument | Amount | Currency | Scale | Years to Maturity |\n|---|---|---|---|---|\n"
)
_FUND = (
    "\n## Findings\n\n### Funding gap\n\n"
    "| Line | Amount | Drawn | Years | Committed | Currency | Scale |\n"
    "|:---|---:|---:|---:|:---:|---|---|\n"
)
_FUND_ROWS = [
    ("Horizon", "—", "—", "2", "—", "—", "—"),
    ("Cash", "100", "—", "—", "—", "USD", "m"),
    ("Facility: RCF", "500", "100", "3", "Yes", "USD", "m"),
    ("Facility: B", "200", "0", "1", "Yes", "USD", "m"),
    ("Forecast free cash flow", "20", "—", "—", "—", "USD", "m"),
    ("Maturities due", "550", "—", "—", "—", "USD", "m"),
    ("Available liquidity", "500", "—", "—", "—", "USD", "m"),
    ("Funding gap", "30", "—", "—", "—", "USD", "m"),
]
_WALL = [("Notes A", "300", "1.5"), ("Notes B", "700", "5"), ("Term loan", "250", "1")]


def _wall(rows: list[str]) -> str:
    return "## T3D.2 Maturity wall\n\n" + _WALL_HEAD + "".join(rows)


def _row(a: str, b: str, c: str, lead: bool = True) -> str:
    cells = f"{a} | {b} | USD | m | {c} |"
    return ("| " if lead else "") + cells + "\n"


def _funding(rows: list[tuple[str, ...]] = _FUND_ROWS) -> str:
    return _FUND + "".join("| " + " | ".join(r) + " |\n" for r in rows)


def _cp3c(wall: str) -> dict[str, ms.Outcome]:
    return {o.figure: o for o in ms.run("CP-3C", wall + _funding())}


def test_base_agrees() -> None:
    # hand: horizon 2y -> Notes A (1.5y) 300 + Term loan (1y) 250 = 550; liquidity 100 + RCF 400
    # undrawn... the stated gap rows are the answer key of the probe: maturities 550 agrees.
    wall = _wall([_row(*w) for w in _WALL])
    assert _cp3c(wall)["Maturities due"].status == "agreed"


@pytest.mark.parametrize(
    "rows",
    [
        # a blank line splits the wall; the rest of the rows follow
        [_row(*_WALL[0]), _row(*_WALL[1]), "\n", _row(*_WALL[2])],
        # the last row has no leading pipe
        [_row(*_WALL[0]), _row(*_WALL[1]), _row(*_WALL[2], lead=False)],
    ],
    ids=["blank-line", "no-leading-pipe"],
)
def test_split_table_is_not_checked_never_disagreed(rows: list[str]) -> None:
    out = _cp3c(_wall(rows))
    for figure in ("Maturities due", "Funding gap"):
        assert out[figure].status == "not checked", (figure, out[figure])
    assert "continue" in (out["Maturities due"].reason or "") or "pipe" in (
        out["Maturities due"].reason or ""
    )


def test_a_second_table_after_a_blank_line_is_not_a_continuation() -> None:
    txt = "### T2F.4 Table\n\n| A | B |\n|---|---|\n| x | 1 |\n\n| C | D |\n|---|---|\n| y | 2 |\n"
    assert ms.register_table(txt, "T2F.4") == (["A", "B"], [["x", "1"]])


# --- Q-037 ---------------------------------------------------------------------------------------

_BRIDGE = [
    ("Beginning cash", "300"),
    ("Accessible revolver availability", "200"),
    ("Beginning accessible liquidity", "500"),
    ("Operating cash inflow/outflow", "100"),
    ("Working-capital impact", "-10"),
    ("Cash interest", "40"),
    ("Cash taxes", "10"),
    ("Mandatory capex", "20"),
    ("Debt amortization/maturities", "5"),
    ("Other cash uses", "0"),
    ("Committed inflows", "0"),
    ("Ending accessible liquidity", "530"),  # hand: 500+100-10-40-10-20-5 = 515, so 530 disagrees
]


def _bridge(extra: list[tuple[str, str, str]]) -> str:
    t = "## T2E.5 Liquidity bridge\n\n"
    t += "| Bridge Item | Amount | Currency and Scale |\n|---|---|---|\n"
    t += "".join(f"| {n} | {v} | USD m |\n" for n, v in _BRIDGE)
    return t + "".join(f"| {a} | {b} | {c} |\n" for a, b, c in extra)


def _ending(text: str) -> ms.Outcome:
    return next(o for o in ms.run("CP-2D", text) if o.figure == "Ending accessible liquidity")


@pytest.mark.parametrize(
    "extra",
    [
        [("", "", "")],
        [("", "", ""), ("", "", "")],
        [("**Memo items**", "", ""), ("**Memo items**", "", "")],
    ],
    ids=["spacer", "two-spacers", "two-headers"],
)
def test_empty_rows_do_not_hide_a_real_disagreement(extra: list[tuple[str, str, str]]) -> None:
    assert _ending(_bridge(extra)).status == "disagreed"


def test_a_row_with_an_amount_still_counts_as_other() -> None:
    out = _ending(_bridge([("Interest income", "3", "USD m")]))
    assert out.status == "not checked"


# --- Q-039 ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cell", "status"),
    [
        ("0", "disagreed"),
        ("1", "disagreed"),
        ("0.3", "agreed"),
        ("0.30", "agreed"),
        ("30%", "agreed"),
    ],
)
def test_decimal_share_tolerance(cell: str, status: str) -> None:
    tables = ms._loaded(ms.LIQUIDITY_BRIDGE).tables
    where = ms._Where("CP-2E", "rate_fx_sensitivity.py", "Unhedged debt percentage", "T2F.4")
    # hand: 300 / 1000 = 0.30 = 30%
    out = ms.share(ms._Claim(where, cell, 0.30, 1e-6, "", "f"), tables)
    assert out.status == status, out


def test_decimal_share_two_places_keeps_its_unit_tolerance() -> None:
    tables = ms._loaded(ms.LIQUIDITY_BRIDGE).tables
    where = ms._Where("CP-2E", "rate_fx_sensitivity.py", "Unhedged debt percentage", "T2F.4")
    assert ms.share(ms._Claim(where, "0.30", 0.304, 1e-6, "", "f"), tables).status == "agreed"
