"""ENGINE-Q-008: an export with no priced position has no holdings share; it is not 0%."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from deploy_vii.inputs.portfolio_export import (
    ConstraintRow,
    Findings,
    Recomputed,
    Target,
    _named_finding,
    validate_export,
)
from tools import synthetic_portfolio_exports as synth

RUN_DATE = date(2025, 3, 31)
BID, ASK = 11, 12
TOKEN = "#N/A N/A"


def _report(spec: synth.Spec):
    return validate_export(synth.files(spec), run_date=RUN_DATE)


def _unpriced():
    spec = synth.clean()
    for row in spec.holdings:
        row[BID] = row[ASK] = TOKEN
    return _report(spec)


def _sector_rows(report):
    return [row for row in report.table if "largest sector" in row[0]]


def test_all_unpriced_export_shows_no_zero_share():
    report = _unpriced()
    assert not any("(0.00%)" in i.problem for i in report.issues)
    rows = _sector_rows(report)
    # No sector has a share, so none is ranked or named the largest: one row says so.
    assert rows == [("largest sector", "", "not computable", "")]
    assert not any(":" in row[0] for row in rows)


def test_all_unpriced_export_is_still_reported():
    problems = [i.problem for i in _unpriced().issues]
    assert any(p.startswith("Bid holds a vendor error token") for p in problems)
    assert any(p.startswith("Ask holds a vendor error token") for p in problems)


def test_clean_export_is_unchanged():
    report = _report(synth.clean())
    assert report.issues == ()
    assert [r for r in report.table if "largest" in r[0] or r[0].startswith("ten")] == [
        ("largest issuer", "Aster (29.80%)", "29.8000%", "0.0000%"),
        ("ten largest issuers", "100.00%", "100.0000%", "0.0000%"),
        ("largest sector: Software", "39.70%", "39.7000%", "0.0000%"),
        ("2nd largest sector: Healthcare", "35.10%", "35.1000%", "0.0000%"),
        ("3rd largest sector: Chemicals", "not listed", "25.20%", ""),
    ]


def test_all_unpriced_export_does_not_check_largest_sector_against_zero_share():
    spec = synth.clean()
    for row in spec.holdings:
        row[BID] = row[ASK] = TOKEN
    # No position is priced, so every sector share is undefined and no sector is "the largest":
    # a summary naming a different sector than the arbitrary first pick must not be flagged.
    synth._set(spec.exposure, "Max Single Sector", 1, "Utilities (39.70%)")
    problems = [i.problem for i in _report(spec).issues]
    assert not any("largest sector" in p and "(0.00%)" in p for p in problems)
    assert any(p.startswith("Bid holds a vendor error token") for p in problems)
    assert any(p.startswith("Ask holds a vendor error token") for p in problems)


def _unpriced_spec():
    spec = synth.clean()
    for row in spec.holdings:
        row[BID] = row[ASK] = TOKEN
    return spec


def test_all_unpriced_export_names_no_sector_as_largest():
    names = {row[0].partition(": ")[2] for row in _sector_rows(_unpriced())}
    assert names == {""}


def test_all_unpriced_export_still_checks_named_largest_issuer_is_held():
    spec = _unpriced_spec()
    synth._set(spec.exposure, "Max Single Issuer", 1, "Nowhere Corp (29.80%)")
    problems = [i.problem for i in _report(spec).issues]
    assert any("Nowhere Corp" in p for p in problems)


def test_all_unpriced_export_accepts_named_largest_issuer_that_is_held():
    spec = _unpriced_spec()
    problems = [i.problem for i in _report(spec).issues]
    assert not any("Aster" in p for p in problems)


def _unpriced_named_sector_findings(sector: str, rank: int = 2) -> list[str]:
    found = Recomputed(
        value=Decimal(0),
        sectors={"Software": Decimal(0), "Chemicals": Decimal(0), "Healthcare": Decimal(0)},
    )
    item = ConstraintRow(
        "constraints.csv",
        5,
        {"id": "C-04", "parameter": f"{rank}nd largest sector: {sector}"},
    )
    goal = Target(f"sector {sector}", Decimal(0), "%", ("sector", sector), rank)
    findings = Findings()
    _named_finding(item, goal, found, findings)
    return [issue.problem for issue in findings.ordered()]


def test_all_unpriced_export_does_not_rank_named_constraint_sector_at_zero():
    # Healthcare is held (3rd in sectors insertion order, after Software and Chemicals); when all
    # holdings are unpriced, no sector has a share so C-04 naming Healthcare as 2nd largest must
    # not report a rank mismatch at 0.00%.
    problems = _unpriced_named_sector_findings("Healthcare", rank=2)
    assert not any("2nd largest sector" in p or "(0.00%)" in p for p in problems)


def test_all_unpriced_export_still_flags_unheld_named_constraint_sector():
    problems = _unpriced_named_sector_findings("Utilities", rank=2)
    assert any("names the sector Utilities, which no holding is in" in p for p in problems)
