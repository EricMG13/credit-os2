"""D911 workbook answer key for the synthetic Northbridge case."""

from __future__ import annotations

from dataclasses import replace
from io import BytesIO

import credit_snapshot_case as cs
import pytest
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from test_qa_s7_recommendation_review import LOGGER, _handoffs

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer
from react_frontend.deliverables import _run_fingerprint

REVIEW_FORMULAS = (
    (
        '=IF(Snapshot!$AC$6="","",IF(Snapshot!$AC$6="n/a","",'
        'IF(Snapshot!$AR$6<>"","confirmed","proposed · to review")))'
    ),
    '=IF(Snapshot!$AO$27="","",IF(Snapshot!$AU$27<>"","confirmed","proposed · to review"))',
)
ORIGINAL_FORMULAS = (
    (
        '=IF(Snapshot!$AC$6="","",IF(Snapshot!$AC$6="n/a","",'
        'IF(Snapshot!$AR$6<>"","confirmed","proposed")))'
    ),
    '=IF(Snapshot!$AO$27="","",IF(Snapshot!$AU$27<>"","confirmed","proposed"))',
)
STATUS = ("AG6", "AG7", "AG8", "AS27", "AS28", "AS29", "AS30", "AS31")


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    root = tmp_path_factory.mktemp("d911")
    handoffs = dict(cs.ALL_MODULES)
    for module, text in _handoffs(liquidity=2, runway="11").items():
        path = root / f"{module}.md"
        path.write_text(text, encoding="utf-8")
        handoffs[module] = path
    built = cs.build_case(root, replace(cs.CASES["full"], handoffs=handoffs))
    return snap.load_run(built.folder, built.stores.both())


def _workbook(snapshot):
    return load_workbook(BytesIO(writer.workbook_bytes(snapshot)))


@pytest.fixture(scope="module")
def disputed(run):
    return _workbook(snap.gather(run))


def _formulas(book):
    return tuple(book["Snapshot"][address].value for address in ("AG6", "AS27"))


def test_d911_disputed_status_branches(disputed):
    portfolio, facility = _formulas(disputed)
    assert (portfolio, facility) == REVIEW_FORMULAS
    blank, unavailable, confirmed, proposed = (portfolio.split('"')[i] for i in (3, 7, 11, 13))
    assert (blank, unavailable, proposed, confirmed) == (
        "",
        "",
        "proposed · to review",
        "confirmed",
    )
    # Only a portfolio proposal can emit n/a. A facility proposal emits a recommendation or blank.
    blank, confirmed, proposed = (facility.split('"')[i] for i in (3, 7, 9))
    assert (blank, proposed, confirmed) == ("", "proposed · to review", "confirmed")


def test_d911_disputed_status_fits_two_lines(disputed):
    sheet = disputed["Snapshot"]
    assert len("proposed · to review") == 20
    for address in STATUS:
        cell = sheet[address]
        region = next(r for r in sheet.merged_cells.ranges if address in r)
        widths = [
            sheet.column_dimensions[get_column_letter(col)].width
            for col in range(region.min_col, region.max_col + 1)
        ]
        height = sum(
            sheet.row_dimensions[row].height or sheet.sheet_format.defaultRowHeight
            for row in range(region.min_row, region.max_row + 1)
        )
        assert widths == [4.5, 4.5]
        assert (cell.font.name, cell.font.sz, cell.font.bold) == ("Arial", 9, False)
        assert cell.alignment.wrap_text is True
        assert height >= 27, (address, height)


def _twelve_months(run):
    handoffs = dict(run.handoffs)
    handoffs["CP-2D"] = handoffs["CP-2D"].replace(
        b"| Months to Empty | 11 |", b"| Months to Empty | 12 |"
    )
    return replace(run, handoffs=handoffs)


@pytest.mark.parametrize("case", ["twelve months", "no liquidity handoff", "fair score"])
def test_d911_original_formula_when_no_contradiction(run, case, caplog):
    if case == "no liquidity handoff":
        run = replace(run, handoffs={m: raw for m, raw in run.handoffs.items() if m != "CP-2D"})
    elif case == "fair score":
        handoffs = dict(run.handoffs)
        handoffs["CP-2"] = _handoffs(liquidity=3, runway="11")["CP-2"].encode()
        run = replace(run, handoffs=handoffs)
    else:
        run = _twelve_months(run)
    assert _formulas(_workbook(snap.gather(run))) == ORIGINAL_FORMULAS
    review_logs = [r.getMessage() for r in caplog.records if r.name == LOGGER]
    if case == "no liquidity handoff":
        assert len(review_logs) == 1
        assert "did not run" in review_logs[0] and "CP-2D" in review_logs[0]
    else:
        assert not review_logs


@pytest.mark.parametrize("damage", ["bad as-of date", "invalid UTF-8"])
def test_d911_unreadable_review_inputs_keep_original_formula(run, damage, caplog):
    if damage == "bad as-of date":
        run = replace(run, as_of="invalid")
    else:
        run = replace(run, handoffs=run.handoffs | {"CP-2D": b"\xff"})
    assert _formulas(_workbook(snap.gather(run))) == ORIGINAL_FORMULAS
    review_logs = [r.getMessage() for r in caplog.records if r.name == LOGGER]
    assert len(review_logs) == 1
    assert "did not run" in review_logs[0]


def test_d911_cache_fingerprint_includes_liquidity_handoff(run):
    twelve = _twelve_months(run)
    assert twelve.handoffs["CP-2D"] != run.handoffs["CP-2D"]
    assert _run_fingerprint(run) != _run_fingerprint(twelve)
