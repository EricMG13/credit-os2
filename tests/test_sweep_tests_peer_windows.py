"""TESTS-Q-008: the peer minimum and the age windows hold at their ruled boundaries.

Oracles (numbers written here as literals, not read from production):
- docs/design/2026-11-10-context-form-proposal.md: "The automatic basis needs 3 admitted peers
  (at most 12 months old) or 3 precedents (at most 36 months)".
- CP-1C method: "median 3" and "Stale multiples (more than 12 months old) must be labelled".
- src/deploy_vii/methods/cp1c.md, rule 7: the module states a limitation whenever fewer than five
  peers are included.
Each test runs the real path from a run context to the selection or the limitations.
"""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from deploy_vii.context import RunContext, load_context
from deploy_vii.contracts import Citation, Fact
from deploy_workflow.owners import cp1c

ROOT = Path(__file__).resolve().parents[1]
AS_OF = "2026-10-31"
THIN = "Medians over fewer than five peers move with a single peer."


def _context(**valuation: object) -> RunContext:
    raw = json.loads((ROOT / "cases/context/research-minimal.json").read_bytes())
    raw["run"]["as_of"] = AS_OF
    raw["valuation"].update(valuation)
    return load_context(json.dumps(raw).encode())


def _peer(name: str, figures_date: str, ev: str) -> dict[str, str]:
    return {
        "name": name,
        "ticker": "",
        "ev_m": ev,
        "ebitda_m": "100",
        "as_of": figures_date,
        "source": "desk",
    }


def _precedent(target: str, deal_date: str, ev: str) -> dict[str, str]:
    return {
        "target": target,
        "acquirer": "Buyer",
        "date": deal_date,
        "ev_m": ev,
        "ebitda_m": "100",
        "source": "desk",
    }


def _plan(context: RunContext) -> cp1c._EvPlan:
    ebitda = Fact(
        fact_id="ebitda",
        label="LTM adjusted EBITDA",
        amount=Decimal(100),
        unit="MILLIONS",
        period="LTM",
    )
    overall = cp1c.Overall(
        rationale="r",
        category="Analyst Interpretation",
        confidence="Low",
        limitation="l",
        evidence=(),
    )
    inputs = cp1c.PeerBenchmarkInputs(
        issuer_name="Issuer",
        sources=(),
        cp1_metrics={},
        submission=cp1c.PeerBenchmarkSubmission(assessments=(), overall=overall, gaps=()),
        as_of=date.fromisoformat(AS_OF),
        context=context,
        cp1_ebitda=ebitda,
    )
    return cp1c._ev_plan(inputs)


def _peers_context(dates: list[str], basis: str = "public_comps") -> RunContext:
    # EV/EBITDA of 8, 10, 12, ... so the median of three is 10.
    peers = [_peer(f"Peer{n}", d, str(800 + 200 * n)) for n, d in enumerate(dates)]
    return _context(peer_source="user_comps", basis=basis, peers=peers)


def test_the_peer_median_needs_three_values_not_two() -> None:
    assert cp1c.peer_median([Decimal(8), Decimal(12)]) is None
    assert cp1c.peer_median([Decimal(8), Decimal(10), Decimal(12)]) == Decimal(10)


def test_two_admitted_peers_select_no_multiple_and_three_select_the_median() -> None:
    two = _plan(_peers_context(["2026-09-30", "2026-08-31"])).selection
    assert two.multiple is None
    assert "2 admitted of 3 required" in two.reason
    three = _plan(_peers_context(["2026-09-30", "2026-08-31", "2026-07-31"])).selection
    assert three.multiple == Decimal("10.00")
    assert three.selected_basis == "public_comps"


def test_a_peer_figure_exactly_twelve_months_old_counts_and_one_day_older_does_not() -> None:
    fresh = ["2026-09-30", "2026-08-31"]
    edge = _plan(_peers_context([*fresh, "2025-10-31"]))
    assert edge.selection.multiple == Decimal("10.00")
    assert edge.public.stats.n_admitted == 3
    old = _plan(_peers_context([*fresh, "2025-10-30"]))
    assert old.selection.multiple is None
    assert old.public.stats.n_admitted == 2


def test_a_precedent_exactly_thirty_six_months_old_counts_and_one_day_older_does_not() -> None:
    def context(oldest: str) -> RunContext:
        deals = [
            _precedent("T0", "2026-03-31", "800"),
            _precedent("T1", "2025-03-31", "1000"),
            _precedent("T2", oldest, "1200"),
        ]
        return _context(peer_source="none", basis="precedents", precedents=deals)

    edge = _plan(context("2023-10-31"))
    assert edge.selection.multiple == Decimal("10.00")
    assert edge.precedents.stats.n_admitted == 3
    old = _plan(context("2023-10-30"))
    assert old.selection.multiple is None
    assert old.precedents.stats.n_admitted == 2


def test_the_auto_basis_reports_both_windows_in_months() -> None:
    plan = _plan(_context(peer_source="user_comps", basis="auto", peers=[], precedents=[]))
    assert "(12-month window)" in plan.selection.reason
    assert "(36-month window)" in plan.selection.reason


@pytest.mark.parametrize(("admitted", "thin"), [(3, True), (4, True), (5, False), (6, False)])
def test_medians_over_fewer_than_five_included_peers_carry_the_thin_universe_limitation(
    admitted: int, thin: bool
) -> None:
    dates = ["2026-09-30"] * admitted
    plan = _plan(_peers_context(dates))
    assert (THIN in cp1c._ev_limitations(plan, cp1c.DEFAULT_BASIS)) is thin


def _sheet_row(label: str, period_end: str) -> cp1c.PeerRow:
    return cp1c.PeerRow(label, period_end, {}, "", None)


def _stale_issues(period_end: str) -> list[str]:
    cite = Citation(source_id="peers", source_sha256="0" * 64, locator="page:1", quote="q")
    assessment = cp1c.PeerAssessment(
        peer="PeerA",
        comparability="Comparable",
        category="Analyst Interpretation",
        rationale="r",
        evidence=(cite,),
    )
    overall = cp1c.Overall(
        rationale="r",
        category="Analyst Interpretation",
        confidence="Low",
        limitation="l",
        evidence=(),
    )
    submission = cp1c.PeerBenchmarkSubmission(assessments=(assessment,), overall=overall, gaps=())
    sheet = cp1c.PeerSheet(
        "0" * 64, "USD", "MILLIONS", Decimal(1000000), None, (_sheet_row("PeerA", period_end),)
    )
    return cp1c._content_issues(submission, sheet, date(2026, 6, 30))


def test_a_comparable_peer_ending_exactly_twelve_months_before_the_ltm_end_is_not_stale() -> None:
    assert _stale_issues("2025-06-30") == []


def test_a_comparable_peer_ending_more_than_twelve_months_before_the_ltm_end_is_stale() -> None:
    issues = _stale_issues("2025-06-29")
    assert len(issues) == 1
    assert issues[0].startswith("Peer period end more than 12 months before the issuer's LTM end")
