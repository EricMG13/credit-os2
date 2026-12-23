"""Decision boundaries, rollup and module blocker wire format for P2-01."""

import json

import pytest

from deploy_workflow.confidence import (
    STAGE_DUE_CORE,
    STAGE_DUE_SUPPORTING,
    STAGE_NOT_YET_DUE,
    evidence_axis,
    grounding_axis,
    readiness_axis,
    rollup_trust_strip,
)
from deploy_workflow.handoff_contract import (
    ReadinessBlockersAbsent,
    deduplicate_readiness_blockers,
    parse_readiness_blockers,
)
from deploy_workflow.valuation_engine.dtos import DealStage, ReadinessBlocker

CONDITIONAL = ReadinessBlocker(
    "Final-Pricing", "Pricing is pending", "conditional", "CP-3", "Price talk, p. 2"
)
BLOCKING = ReadinessBlocker(
    " final_pricing ", "Pricing prevents a decision", "blocking", "CP-4", "Preliminary OM, p. 9"
)
AGREEMENT = ReadinessBlocker("agreement", "Agreement pending", "conditional", "CP-4", "")


@pytest.mark.parametrize(
    ("stage", "due_counts", "not_due", "core_example", "supp_example"),
    [
        (
            "pre_launch",
            (2, 2),
            ("Executed credit agreement", "final OM/indenture", "final pricing", "compliance cert"),
            "Capital-structure/deal summary",
            "Management/rating agency summary",
        ),
        (
            "marketed",
            (4, 4),
            ("Executed credit agreement/indenture", "final pricing", "post-close compliance cert"),
            "Audited historicals (≥2y, incl. inside Prelim OM)",
            "Historical quarterly/interim bridge",
        ),
        (
            "priced",
            (4, 3),
            ("Executed credit agreement (pre-funding)", "first compliance cert"),
            "Pro-forma cap table",
            "Quarterly/interim financials",
        ),
        (
            "executed",
            (4, 3),
            ("First post-close compliance cert (if < 90d from close)",),
            "Facility register",
            "Latest quarterly/interim",
        ),
        (
            "secondary",
            (4, 3),
            (),
            "Current market/RV pricing",
            "Compliance certificate / covenant calculation",
        ),
    ],
)
def test_stage_checklists(
    stage: DealStage,
    due_counts: tuple[int, int],
    not_due: tuple[str, ...],
    core_example: str,
    supp_example: str,
) -> None:
    core_count, supp_count = due_counts
    assert len(STAGE_DUE_CORE[stage]) == core_count
    assert len(STAGE_DUE_SUPPORTING[stage]) == supp_count
    assert STAGE_NOT_YET_DUE[stage] == not_due
    missing_core = evidence_axis(
        stage, core=(0, core_count), supp=(supp_count, supp_count), solvency_core_ok=False
    )
    missing_supporting = evidence_axis(
        stage, core=(core_count, core_count), supp=(0, supp_count), solvency_core_ok=True
    )
    assert missing_core.missing_due == STAGE_DUE_CORE[stage]
    assert core_example in missing_core.missing_due
    assert missing_supporting.missing_due == STAGE_DUE_SUPPORTING[stage]
    assert supp_example in missing_supporting.missing_due
    assert missing_supporting.not_yet_due == not_due


@pytest.mark.parametrize(
    ("core", "supp", "solvency", "band"),
    [
        ((4, 4), (9, 10), False, "Full"),
        ((4, 4), (9 * 10**30 - 1, 10**31), True, "Working"),
        ((3, 4), (10, 16), True, "Working"),
        ((3, 4), (9, 16), True, "Preliminary"),
        ((2, 4), (11, 16), True, "Preliminary"),
        ((3, 4), (5, 16), True, "Preliminary"),
        ((3, 4), (4, 16), True, "Sparse"),
        ((3, 4), (11, 16), False, "Sparse"),
    ],
)
def test_evidence_boundaries(
    core: tuple[int, int], supp: tuple[int, int], solvency: bool, band: str
) -> None:
    assert evidence_axis("marketed", core=core, supp=supp, solvency_core_ok=solvency).band == band


def test_evidence_uses_exact_document_overrides_and_preserves_an_empty_tuple() -> None:
    axis = evidence_axis(
        "executed",
        core=(4, 4),
        supp=(2, 3),
        solvency_core_ok=True,
        missing_due=("Peer RV book",),
        not_yet_due=(),
    )
    assert axis.missing_due == ("Peer RV book",)
    assert axis.not_yet_due == ()
    complete = evidence_axis("secondary", core=(4, 4), supp=(3, 3), solvency_core_ok=True)
    assert complete.missing_due == complete.not_yet_due == ()


@pytest.mark.parametrize("counts", [(0, 0), (0, -1), (-1, 4), (5, 4)])
def test_evidence_rejects_impossible_counts(counts: tuple[int, int]) -> None:
    with pytest.raises(ValueError, match="Evidence"):
        evidence_axis("marketed", core=counts, supp=(4, 4), solvency_core_ok=True)
    with pytest.raises(ValueError, match="Evidence"):
        evidence_axis("marketed", core=(4, 4), supp=counts, solvency_core_ok=True)


@pytest.mark.parametrize(
    ("assessable", "verified", "findings", "band"),
    [
        (0, 0, {"critical": 1}, "Unusable"),
        (0, 0, {"material": 1}, "Not Assessed"),
        (20, 20, {"critical": 1}, "Unusable"),
        (20, 20, {"CRITICAL": 1}, "Unusable"),
        (20, 20, {"material": 1}, "Weak"),
        (20, 20, {"minor": 2}, "Weak"),
        (20, 20, {"minor": 1}, "Moderate"),
        (20, 12, {}, "Weak"),
        (20, 13, {}, "Moderate"),
        (20, 16, {}, "Moderate"),
        (20, 17, {}, "Strong"),
    ],
)
def test_grounding_boundaries(
    assessable: int, verified: int, findings: dict[str, int], band: str
) -> None:
    axis = grounding_axis(
        total_claims=assessable + 3,
        verified_assessable=verified,
        expected_absences=2,
        insufficient_info_disclosures=1,
        findings=findings,
    )
    assert (axis.band, axis.assessable, axis.verified_assessable) == (band, assessable, verified)
    assert (axis.expected_absences, axis.insufficient_info_disclosures) == (2, 1)


def test_grounding_sums_normalized_severity_counts() -> None:
    axis = grounding_axis(
        total_claims=20, verified_assessable=20, findings={" MINOR ": 1, "minor": 1}
    )
    assert (axis.band, axis.minor_errors) == ("Weak", 2)


def test_grounding_rejects_unknown_severity() -> None:
    with pytest.raises(ValueError, match="unknown finding severity 'warning'"):
        grounding_axis(total_claims=1, verified_assessable=1, findings={"warning": 0})


@pytest.mark.parametrize(
    ("total", "findings", "error"),
    [
        (True, {}, TypeError),
        (1, {"CRITICAL": True}, TypeError),
        (1, {"CRITICAL": "1"}, TypeError),
        (1, {"MINOR": 2, "minor": -1}, ValueError),
    ],
)
def test_grounding_rejects_invalid_counts(
    total: int, findings: dict[str, int], error: type[Exception]
) -> None:
    with pytest.raises(error, match="must be"):
        grounding_axis(total_claims=total, verified_assessable=1, findings=findings)


@pytest.mark.parametrize(
    ("total", "verified", "expected_absences"), [(2, 0, 3), (2, 3, 0), (2, -1, 0)]
)
def test_grounding_rejects_impossible_counts(
    total: int, verified: int, expected_absences: int
) -> None:
    with pytest.raises(ValueError, match="assessable"):
        grounding_axis(
            total_claims=total, verified_assessable=verified, expected_absences=expected_absences
        )


def test_readiness_first_match_and_blocker_union() -> None:
    full = evidence_axis("marketed", core=(4, 4), supp=(4, 4), solvency_core_ok=True)
    working = evidence_axis("marketed", core=(3, 4), supp=(3, 4), solvency_core_ok=True)
    sparse = evidence_axis("marketed", core=(1, 4), supp=(0, 4), solvency_core_ok=True)
    strong = grounding_axis(total_claims=20, verified_assessable=17)
    moderate = grounding_axis(total_claims=20, verified_assessable=13)
    weak = grounding_axis(total_claims=20, verified_assessable=12)
    assert readiness_axis(full, strong, ()).band == "Ready"
    assert readiness_axis(working, strong, ()).band == "Ready"
    assert readiness_axis(full, moderate, ()).band == "Conditional"
    assert readiness_axis(sparse, strong, ()).band == "Conditional"
    assert readiness_axis(full, strong, (CONDITIONAL,)).band == "Conditional"
    assert readiness_axis(full, weak, ()).band == "Not Decidable"

    axis = readiness_axis(full, strong, (CONDITIONAL, AGREEMENT, BLOCKING, CONDITIONAL))
    assert (axis.band, axis.blocking_count, axis.conditional_count) == ("Not Decidable", 1, 1)
    assert axis.blockers == (BLOCKING, AGREEMENT)


def test_rollup_pools_claims_and_excludes_unscored_modules() -> None:
    evidence = evidence_axis("secondary", core=(4, 4), supp=(3, 3), solvency_core_ok=True)
    moderate = grounding_axis(total_claims=22, verified_assessable=13, expected_absences=2)
    strong = grounding_axis(
        total_claims=81, verified_assessable=80, insufficient_info_disclosures=1
    )
    unscored = grounding_axis(
        total_claims=10,
        verified_assessable=0,
        expected_absences=6,
        insufficient_info_disclosures=4,
        findings={"material": 1},
    )
    strip = rollup_trust_strip(evidence, iter((moderate, unscored, strong)), ())
    assert strip.evidence is evidence
    assert not strip.legacy_archive
    assert strip.grounding.band == "Strong"
    assert (strip.grounding.assessable, strip.grounding.verified_assessable) == (100, 93)
    assert strip.grounding.material_errors == 0
    assert strip.grounding.expected_absences == 2
    assert strip.grounding.insufficient_info_disclosures == 1
    assert strip.readiness.band == "Ready"
    assert rollup_trust_strip(evidence, (unscored,), ()).grounding.band == "Not Assessed"


def test_rollup_keeps_the_worst_module_and_applies_pooled_error_thresholds() -> None:
    evidence = evidence_axis("secondary", core=(4, 4), supp=(3, 3), solvency_core_ok=True)
    strong = grounding_axis(total_claims=100, verified_assessable=100)
    weak = grounding_axis(total_claims=2, verified_assessable=0)
    minor = grounding_axis(total_claims=20, verified_assessable=20, findings={"minor": 1})
    critical = grounding_axis(total_claims=0, verified_assessable=0, findings={"critical": 1})

    strip = rollup_trust_strip(evidence, (strong, weak), ())
    assert strip.grounding.band == "Weak"
    assert strip.readiness.band == "Not Decidable"
    assert rollup_trust_strip(evidence, (minor, minor), ()).grounding.band == "Weak"
    assert rollup_trust_strip(evidence, (strong, weak, critical), ()).grounding.band == "Unusable"


def test_rollup_marks_legacy_inputs_and_retains_all_blockers() -> None:
    evidence = evidence_axis("marketed", core=(4, 4), supp=(4, 4), solvency_core_ok=True)
    grounding = grounding_axis(total_claims=20, verified_assessable=20)
    blockers = (
        CONDITIONAL,
        AGREEMENT,
        ReadinessBlocker("financials", "Audited financials pending", "conditional", "CP-1", ""),
        ReadinessBlocker("ratings", "Presale report pending", "conditional", "CP-3", ""),
    )
    assert rollup_trust_strip(evidence, (grounding,), None).legacy_archive
    strip = rollup_trust_strip(evidence, (grounding,), blockers, legacy_archive=True)
    assert strip.legacy_archive
    assert strip.readiness.band == "Conditional"
    assert strip.readiness.conditional_count == 4
    assert strip.readiness.blockers == blockers


def test_parser_preserves_front_matter_order_and_provenance() -> None:
    blockers = (CONDITIONAL, AGREEMENT, BLOCKING)
    payload = json.dumps([blocker.to_dict() for blocker in blockers])
    handoff = (
        "\ufeff---\r\nmodule: CP-4\r\n"
        f"readiness_blockers: {payload}\r\n---\r\n"
        "## Findings\r\nreadiness_blockers: []\r\n"
    )
    assert parse_readiness_blockers(handoff, required=True) == blockers
    assert parse_readiness_blockers(payload) == blockers
    assert parse_readiness_blockers(f'{{"readiness_blockers": {payload}}}') == blockers


def test_parser_can_distinguish_absence_from_an_explicit_empty_list() -> None:
    legacy = "---\nmetadata:\n  readiness_blockers: []\n---\n## Gaps\nreadiness_blockers: []\n"
    assert parse_readiness_blockers(legacy) == ()
    with pytest.raises(ReadinessBlockersAbsent):
        parse_readiness_blockers(legacy, required=True)
    assert parse_readiness_blockers("---\nreadiness_blockers: []\n---", required=True) == ()


@pytest.mark.parametrize("value", ["null", "{}"])
def test_parser_rejects_a_blocker_field_that_is_not_an_array(value: str) -> None:
    with pytest.raises(TypeError, match="readiness_blockers must be a JSON array"):
        parse_readiness_blockers(f'{{"readiness_blockers": {value}}}')


@pytest.mark.parametrize(
    "handoff",
    [
        "---\nreadiness_blockers: [\n---",
        "---\nreadiness_blockers: []\nreadiness_blockers: []\n---",
        "---\nreadiness_blockers: []",
        '{"readiness_blockers": [], "readiness_blockers": []}',
        '[{"id": "agreement"}]',
        '[{"id": "a", "item": "Missing", "severity": "unknown", "module": "CP-4", "locator": ""}]',
        '[{"id": "a", "item": "X", "severity": "blocking", "module": "CP-4", "locator": null}]',
    ],
)
def test_parser_refuses_a_malformed_blocker_field(handoff: str) -> None:
    with pytest.raises(ValueError):
        parse_readiness_blockers(handoff)


def test_dedup_preserves_first_seen_order_and_first_provenance_at_worst_severity() -> None:
    later = ReadinessBlocker("Final pricing", "Also blocked", "blocking", "CP-2", "Section 3")
    distinct = ReadinessBlocker("pricing", "Other pricing gap", "conditional", "CP-3", "")
    assert deduplicate_readiness_blockers(
        iter((CONDITIONAL, AGREEMENT, BLOCKING, later, CONDITIONAL, distinct))
    ) == (BLOCKING, AGREEMENT, distinct)
