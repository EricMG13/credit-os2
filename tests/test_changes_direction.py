"""Synthetic CP-8 pack cases from the D387 design's frozen answer key."""

import json
from datetime import date
from hashlib import sha256

import pytest
from pydantic import ValidationError
from test_changes import two_priors as synthetic_two_priors
from test_cp2_scorecard import ASSESSMENT_ROWS as SYNTHETIC_ASSESSMENT_ROWS
from test_cp2_scorecard import handoff as synthetic_handoff
from test_cp2_scorecard import scorecard_rows as synthetic_scorecard_rows

from deploy_vii.contracts import Run
from deploy_workflow.changes import PriorRun, pack_builder
from deploy_workflow.owners.cpos import HandoffInput, HandoffPlan
from deploy_workflow.owners.cpos_launch import prepare


def synthetic_cp2(row):
    return synthetic_handoff(
        synthetic_scorecard_rows(), [*SYNTHETIC_ASSESSMENT_ROWS[:-1], row]
    ).encode()


SYNTHETIC_PRIOR_CP2 = synthetic_cp2(
    "| Credit Direction | Stable | Leverage and cover are unchanged. |"
)
SYNTHETIC_CURRENT_CP2 = synthetic_cp2(
    "| Credit Direction | Deteriorating | Forecast refinancing pressure. |"
)
SYNTHETIC_NO_ASSESSMENT = synthetic_handoff().encode()
SYNTHETIC_PRIOR_SOURCES = {"prior/CP-2.md": SYNTHETIC_PRIOR_CP2}
SYNTHETIC_CURRENT_HANDOFFS = {"CP-2": SYNTHETIC_CURRENT_CP2}


def synthetic_prior(pathway="full"):
    return PriorRun(
        folder="acme-full-001",
        run_id="acme-full-001",
        as_of="2024-09-30",
        pathway=pathway,
        earlier_format=False,
        methods_changed=(),
        started_at=None,
        modules=("CP-2",),
    )


def synthetic_plan(*, prior=None):
    sources = {
        "issuer.txt": HandoffInput(path="issuer.txt", sha256=sha256(b"Synthetic.").hexdigest())
    }
    modules = ("CP-2",)
    if prior is not None:
        sources["prior/CP-2.md"] = HandoffInput(
            path="prior/CP-2.md", sha256=sha256(SYNTHETIC_PRIOR_CP2).hexdigest()
        )
        modules = (*modules, "CP-8")
    return HandoffPlan(
        run=Run(
            run_id="acme-full-002",
            issuer_id="acme",
            issuer_name="Acme Synthetic",
            case_kind="synthetic",
            as_of=date(2025, 9, 30),
            requested_modules=modules,
        ),
        sources=sources,
        instructions={},
        execution="synthetic",
        prior=prior,
    )


def test_synthetic_a_copies_the_two_credit_direction_views_and_hashes():
    build = pack_builder(synthetic_prior(), "2025-09-30", "full", direction_comparison=True)
    pack = json.loads(build(SYNTHETIC_PRIOR_SOURCES, SYNTHETIC_CURRENT_HANDOFFS))
    assert pack["credit_direction"] == {
        "label": "Credit Direction",
        "comparable": "judge",
        "reason": None,
        "prior": {
            "view": "Stable",
            "gap": None,
            "source": {"module": "CP-2", "sha256": sha256(SYNTHETIC_PRIOR_CP2).hexdigest()},
        },
        "current": {
            "view": "Deteriorating",
            "gap": None,
            "source": {"module": "CP-2", "sha256": sha256(SYNTHETIC_CURRENT_CP2).hexdigest()},
        },
    }


def test_synthetic_c_keeps_the_source_when_the_assessment_table_is_absent():
    build = pack_builder(synthetic_prior(), "2025-09-30", "full", direction_comparison=True)
    pack = json.loads(build({"prior/CP-2.md": SYNTHETIC_NO_ASSESSMENT}, SYNTHETIC_CURRENT_HANDOFFS))
    direction = pack["credit_direction"]
    assert direction["comparable"] == "no"
    assert direction["reason"] == "Earlier run: The credit analysis has no credit assessment table."
    assert direction["prior"]["view"] is None
    assert direction["prior"]["source"]["sha256"] == sha256(SYNTHETIC_NO_ASSESSMENT).hexdigest()


def test_synthetic_d_preserves_pack_bytes_without_the_plan_flag():
    build = pack_builder(synthetic_prior(), "2025-09-30", "full")
    raw = build(SYNTHETIC_PRIOR_SOURCES, SYNTHETIC_CURRENT_HANDOFFS)
    assert "credit_direction" not in json.loads(raw)
    # The same inputs through the pre-change builder at 6f099b3b3.
    assert (
        sha256(raw).hexdigest()
        == "0ccad68c57bf563625e94ee830b4cd19f024c87dd279ea55aadcd752b3271e0e"
    )


def test_synthetic_g_leaves_cross_pathway_comparability_for_cp8_to_judge():
    build = pack_builder(
        synthetic_prior("earnings_update"), "2025-09-30", "full", direction_comparison=True
    )
    pack = json.loads(build(SYNTHETIC_PRIOR_SOURCES, SYNTHETIC_CURRENT_HANDOFFS))
    assert pack["prior"]["pathway"] == "earnings_update"
    assert pack["credit_direction"]["comparable"] == "judge"


def test_synthetic_legacy_plan_round_trips_without_the_flag():
    plan = synthetic_plan(prior=synthetic_prior())
    raw = plan.model_dump_json(indent=2).encode()
    # The pre-change manifest at 6f099b3b3 for this same plan.
    assert (
        sha256(raw).hexdigest()
        == "75f0566f68a6bfae2af15842943ac783b05740485e734352bb27ee47c7eb57ea"
    )
    assert "direction_comparison" not in json.loads(raw)
    restored = HandoffPlan.model_validate_json(raw)
    assert restored.direction_comparison is False
    assert restored.model_dump_json(indent=2).encode() == raw
    pack = restored.comparison_pack(SYNTHETIC_PRIOR_SOURCES, SYNTHETIC_CURRENT_HANDOFFS)
    assert "credit_direction" not in json.loads(pack)


def test_synthetic_plan_refuses_direction_comparison_without_a_prior():
    doc = synthetic_plan().model_dump()
    with pytest.raises(ValidationError, match="direction_comparison requires a prior"):
        HandoffPlan.model_validate(dict(doc, direction_comparison=True))


def test_synthetic_flag_reaches_the_pack_only_with_a_current_handoff():
    doc = synthetic_plan(prior=synthetic_prior()).model_dump()
    plan = HandoffPlan.model_validate(dict(doc, direction_comparison=True))
    assert json.loads(plan.model_dump_json())["direction_comparison"] is True
    assert "credit_direction" not in json.loads(plan.comparison_pack(SYNTHETIC_PRIOR_SOURCES, {}))
    raw = plan.comparison_pack(SYNTHETIC_PRIOR_SOURCES, SYNTHETIC_CURRENT_HANDOFFS)
    assert json.loads(raw)["credit_direction"]["comparable"] == "judge"


def test_synthetic_missing_prior_cp2_has_no_source():
    build = pack_builder(
        synthetic_prior().model_copy(update={"modules": ()}),
        "2025-09-30",
        "full",
        direction_comparison=True,
    )
    direction = json.loads(build({}, SYNTHETIC_CURRENT_HANDOFFS))["credit_direction"]
    assert direction["comparable"] == "no"
    assert direction["reason"] == "Earlier run: This run has no credit analysis handoff."
    assert direction["prior"] == {
        "view": None,
        "gap": "This run has no credit analysis handoff.",
        "source": None,
    }


def test_synthetic_unassessed_and_malformed_cells_explain_both_gaps():
    synthetic_unassessed = synthetic_cp2(
        "| Credit Direction | Not assessed | No supported forecast. |"
    )
    synthetic_malformed = SYNTHETIC_CURRENT_CP2.replace(b"Deteriorating", b"Unclear")
    build = pack_builder(synthetic_prior(), "2025-09-30", "full", direction_comparison=True)
    pack = json.loads(build({"prior/CP-2.md": synthetic_unassessed}, {"CP-2": synthetic_malformed}))
    direction = pack["credit_direction"]
    assert direction["prior"]["view"] is None
    assert direction["current"]["view"] is None
    assert direction["comparable"] == "no"
    assert direction["reason"] == (
        "Earlier run: Credit Direction is written as Not assessed. "
        "Current run: T2.14 row `Credit Direction`: View `Unclear` is not allowed; "
        "write exactly one of Improving, Stable, Deteriorating or `Not assessed`."
    )


def test_synthetic_prepare_pins_the_flag_when_it_has_a_prior(tmp_path):
    workspace, context, folder = synthetic_two_priors(tmp_path)
    prepared = prepare(context, folder, workspace / "runs/current", config="sol-medium", cap="15")
    assert prepared.plan.direction_comparison is True
    assert json.loads(prepared.manifest.read_bytes())["direction_comparison"] is True
