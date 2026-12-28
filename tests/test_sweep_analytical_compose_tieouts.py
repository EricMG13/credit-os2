"""Q-018: statement_compose tie-outs are exact, and outflow_magnitude cells read negative."""

from decimal import Decimal

from deploy_vii.statement_extract import ExtractedLine, ExtractedTable
from deploy_workflow import statement_compose as sc

S, O = "signed", "outflow_magnitude"


def _comp(kind, spec):
    rows = tuple(
        ExtractedLine(
            "page:1",
            i,
            label,
            (v,),
            (Decimal(v.strip("()")) * (-1 if v.startswith("(") else 1),),
            0,
            None,
        )
        for i, (label, v, *_) in enumerate(spec, 1)
    )
    rmap = {i: sc.RowJudgment(x, item, k, sg) for i, (_, _, x, item, k, sg) in enumerate(spec, 1)}
    tbl = ExtractedTable("page:1", ("December 31, 2024",), rows, source_id="S1")
    return sc.compose_unit(
        tbl,
        source_id="S1",
        source_sha256="a" * 64,
        unit_locator="page:1",
        kind=kind,
        column_periods=("FY_2024",),
        row_map=rmap,
        declared_periods={"FY_2024"},
        ocr=False,
        ocr_verified=True,
    )


def _bs(total_le, equity="39"):
    return _comp(
        "BS",
        [
            ("Cash", "100", "c", "cash", "detail", S),
            ("Total assets", "100", "a", sc.TOTAL_ASSETS, "total", S),
            ("Total liabilities", "60", "l", sc.TOTAL_LIABILITIES, "total", S),
            ("Total equity", equity, "e", sc.TOTAL_EQUITY, "total", S),
            (
                "Total liabilities and equity",
                total_le,
                "le",
                sc.TOTAL_LIABILITIES_AND_EQUITY,
                "total",
                S,
            ),
        ],
    )


def _cfs(investing="80", net="10"):
    return _comp(
        "CFS",
        [
            ("Net cash from operating", "100", "o", sc.OPERATING, "total", S),
            ("Net cash used in investing", investing, "i", sc.INVESTING, "total", O),
            ("Net cash used in financing", "10", "f", sc.FINANCING, "total", O),
            ("Net change in cash", net, "n", sc.NET_CHANGE, "total", S),
        ],
    )


def test_balance_sheet_off_by_one_is_an_issue():
    r = _bs("99")
    got = [(i.check, i.lhs, i.rhs) for i in r.issues]
    assert ("bs_assets_eq_liabilities_plus_equity", Decimal(100), Decimal(99)) in got
    assert len(r.lines) == 0


def test_balance_sheet_exact_ties():
    r = _bs("100", equity="40")
    assert r.issues == ()
    assert len(r.lines) > 0


def test_cfs_outflow_magnitude_ties_when_signed_correctly():
    r = _cfs()  # 100 - 80 - 10 = 10
    assert r.issues == ()
    assert len(r.lines) > 0


def test_cfs_net_change_off_by_one_is_one_issue():
    r = _cfs(net="11")
    assert len(r.issues) == 1
    assert r.issues[0].check == "cfs_sections_eq_net_change"


def test_cfs_outflow_magnitude_printed_negative_still_reads_negative():
    r = _cfs(investing="(80)")
    assert r.issues == ()
    assert len(r.lines) > 0
