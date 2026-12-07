"""Synthetic CP-8 pack and checker cases from the D387 design's frozen answer key."""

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
from deploy_workflow.changes import PriorRun, history_snapshot, pack_builder
from deploy_workflow.changes_check import cp8_issues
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


SYNTHETIC_COMPARABLE_REASON = "Both credit analyses formed the view from the same forecast horizon."
SYNTHETIC_DIRECTION_HEADING = "### Credit direction comparison"
SYNTHETIC_DIRECTION_COLUMNS = "| Assessment | Earlier | Current | Comparability | Reason |"


def synthetic_direction_inputs(
    *, earlier=SYNTHETIC_PRIOR_CP2, pathways=("full", "full"), enabled=True
):
    pathway, current_pathway = pathways
    prior = synthetic_prior(pathway).model_copy(update={"issuer_id": "acme", "case_kind": "public"})
    sources = {"prior/CP-2.md": earlier}
    build = pack_builder(
        prior,
        "2025-09-30",
        current_pathway,
        history=[history_snapshot(prior, {"CP-2": earlier})],
        current_run="acme-full-002",
        issuer_id="acme",
        case_kind="public",
        direction_comparison=enabled,
    )
    return sources, build(sources, SYNTHETIC_CURRENT_HANDOFFS)


def synthetic_direction_handoff(
    *,
    earlier=SYNTHETIC_PRIOR_CP2,
    pathways=("full", "full"),
    view="Stable",
    comparability="Comparable",
    reason=SYNTHETIC_COMPARABLE_REASON,
):
    pathway, current_pathway = pathways
    prior_hash = sha256(earlier).hexdigest()
    current_hash = sha256(SYNTHETIC_CURRENT_CP2).hexdigest()
    return f"""# CP-8 for Acme Synthetic

## Request

Acme Synthetic as of 2025-09-30.

## Sources

| Source | Document | Document date | sha256 | Use |
| --- | --- | --- | --- | --- |
| prior/CP-2.md | Earlier credit analysis | 2024-09-30 | {prior_hash} | Earlier view |
| CP-2 | Current credit analysis | 2025-09-30 | {current_hash} | Current view |

## Findings

### Bottom line

Refinancing pressure worsened, which increases the risk of higher funding costs for creditors.
Basis: Run comparison.

### Key findings

The main change was the pressure on refinancing.
Basis: Run comparison.

### Contrary evidence and what would change the view

A longer funding runway would ease refinancing pressure.
Basis: Run comparison.

### Limitations

The forecast depends on access to funding.

### What changed: the issuer

| Measure or fact | Earlier | Current | Cause | Effect on the credit view |
| --- | --- | --- | --- | --- |
| Refinancing pressure | Manageable | Elevated | Unresolved | Funding is less certain. |

### What changed: the analysis

| Module | Status | Cause | Why |
| --- | --- | --- | --- |
| Credit view (CP-2) | Weakened | Unresolved | Refinancing pressure increased. |

### Limitations ledger

| Earlier ref | Current ref | Limitation | Status | What closed it |
| --- | --- | --- | --- | --- |
| E1 | C1 | Synthetic data only. | Remaining | — |

{SYNTHETIC_DIRECTION_HEADING}

{SYNTHETIC_DIRECTION_COLUMNS}
| --- | --- | --- | --- | --- |
| Credit Direction | {view} | Deteriorating | {comparability} | {reason} |

### Cross-run trajectory & summary

The earlier credit analysis covered the funding outlook.
Basis: Cross-run trajectory (2024-09-30, {pathway}).

The current credit analysis focuses on refinancing pressure.
Basis: Cross-run trajectory (2025-09-30, {current_pathway}).

## Calculations

None.

## Gaps

None.

## Next module

None.
"""


def test_synthetic_c2_refuses_comparable_when_cp2_has_no_prior_view():
    _, pack = synthetic_direction_inputs(earlier=SYNTHETIC_NO_ASSESSMENT)
    text = synthetic_direction_handoff(earlier=SYNTHETIC_NO_ASSESSMENT, view="Not stated")
    issues = cp8_issues(text, json.loads(pack))
    assert len(issues) == 1 and "K15e" in issues[0] and "Comparability" in issues[0]


def test_synthetic_g_refuses_comparable_for_different_pathways():
    pathways = ("earnings_update", "full")
    _, pack = synthetic_direction_inputs(pathways=pathways)
    text = synthetic_direction_handoff(pathways=pathways)
    issues = cp8_issues(text, json.loads(pack))
    assert len(issues) == 1 and "K15f" in issues[0]
    assert cp8_issues(text.replace("| Comparable |", "| Not comparable |"), json.loads(pack)) == ()


@pytest.mark.parametrize(
    ("old", "new", "rule", "cell"),
    [
        (SYNTHETIC_DIRECTION_HEADING, "### Another heading", "K15a", "heading"),
        ("## Gaps", f"{SYNTHETIC_DIRECTION_HEADING}\n\n## Gaps", "K15a", "heading"),
        (
            SYNTHETIC_DIRECTION_COLUMNS,
            "| Measure | Earlier | Current | Comparability | Reason |",
            "K15a",
            "Assessment",
        ),
        ("| Credit Direction | Stable", "| Another assessment | Stable", "K15b", "Assessment"),
        ("| Stable | Deteriorating", "| Improving | Deteriorating", "K15c", "Earlier"),
        ("| Deteriorating | Comparable", "| Stable | Comparable", "K15c", "Current"),
        ("| Comparable |", "| comparable |", "K15d", "Comparability"),
        (SYNTHETIC_COMPARABLE_REASON, "Not stated", "K15g", "Reason"),
        (SYNTHETIC_COMPARABLE_REASON, "", "K15g", "Reason"),
        (SYNTHETIC_COMPARABLE_REASON, "The horizon extends 777 years.", "K10", "777"),
    ],
)
def test_synthetic_direction_failures_name_the_rule_and_cell(old, new, rule, cell):
    _, pack = synthetic_direction_inputs()
    issues = cp8_issues(synthetic_direction_handoff().replace(old, new), json.loads(pack))
    if rule == "K10":
        assert any(cell in issue and "held in neither" in issue for issue in issues)
    else:
        assert len(issues) == 1 and rule in issues[0] and cell in issues[0]


@pytest.mark.parametrize("count", [0, 2])
def test_synthetic_direction_needs_exactly_one_row(count):
    _, pack = synthetic_direction_inputs()
    text = synthetic_direction_handoff()
    row = text.splitlines(keepends=True)[56]
    assert row.startswith("| Credit Direction |")
    issues = cp8_issues(text.replace(row, row * count), json.loads(pack))
    assert len(issues) == 1 and "K15b" in issues[0] and "row" in issues[0]


def test_synthetic_direction_needs_a_table_with_a_delimiter():
    _, pack = synthetic_direction_inputs()
    text = synthetic_direction_handoff().replace(
        SYNTHETIC_DIRECTION_COLUMNS + "\n| --- | --- | --- | --- | --- |",
        SYNTHETIC_DIRECTION_COLUMNS,
    )
    issues = cp8_issues(text, json.loads(pack))
    assert len(issues) == 1 and "K15a" in issues[0] and "readable table" in issues[0]
