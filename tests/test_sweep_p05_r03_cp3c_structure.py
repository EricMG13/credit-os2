"""P05 R03: cp3c ``submission_issues`` keeps its ordered issues; its complexity is gated.

PIN cases: expected lists are hand-written from the rule order in ``submission_issues``'s
docstring ("the oracle's order", expected.json#refusal_order, not in the repo): first-section
checks (both/neither, bps, one per kind), then text fields (all paths, in submission order),
then per path: basis_refs offered, feasibility/category coupling, Insufficient Information
limitation, stray limitation, basis_refs cited, liability-management refusal. The order itself is
a characterisation of the pre-refactor output.
STRUCTURE: no PLR09xx/C901 finding on ``submission_issues`` or ``_path_issues``.
"""

import ast
import subprocess
import sys
from pathlib import Path

from deploy_workflow.owners import cp3c as c

SRC = Path(c.__file__)
GATE = Path(__file__).resolve().parents[1] / "tools" / "ruff-gate.toml"
II = "Insufficient Information"
AI = "Analyst Interpretation"
OFFERED = {"f1": "x"}


def _path(kind, feas="Medium", cat=AI, refs=("f1",), **extra):
    return c.PathAssessment(
        kind=kind,
        feasibility=feas,
        category=cat,
        text=extra.get("text", "Text here."),
        credit_implication=extra.get("impl", "Implication here."),
        basis_refs=refs,
        limitation=extra.get("lim"),
    )


def _clean_paths():
    out = [_path(k) for k in c.KINDS]
    out[4] = _path("liability_management", II, II, (), lim="no capacity data")
    return out


def _both_case():
    paths = [
        _path("repay_from_resources", "High", II, ("zz",), text="Cost 5 bps."),
        _path("amend_and_extend", II, AI, (), lim="stray"),
        _path("market_refinancing", "High", AI, ()),
        _path("asset_sale_or_equity"),
        _path("repay_from_resources"),
    ]
    return c.RefinancingRiskSubmission(
        repricing=c.StepUp(bps=2000, rationale="Judgement."),
        repricing_absence=c.RepricingAbsence(reason="None.", follow_up="Ask."),
        paths=tuple(paths),
    )


BOTH_EXPECTED = (
    "repricing: give repricing or repricing_absence, not both",
    "repricing.bps: must be between 0 and 1000",
    "paths: must hold exactly one row per kind",
    "paths[repay_from_resources].text: must not contain a figure",
    "paths[repay_from_resources].basis_refs: names a fact the view does not offer",
    (
        "paths[repay_from_resources].feasibility: "
        "must be Insufficient Information exactly when the category is"
    ),
    (
        "paths[repay_from_resources].limitation: "
        "an Insufficient Information assessment states its limitation"
    ),
    (
        "paths[amend_and_extend].feasibility: "
        "must be Insufficient Information exactly when the category is"
    ),
    (
        "paths[amend_and_extend].limitation: "
        "only an Insufficient Information assessment carries a limitation"
    ),
    (
        "paths[market_refinancing].basis_refs: "
        "a High, Medium or Low feasibility cites at least one fact"
    ),
)


def _neither_case():
    paths = _clean_paths()
    paths[1] = _path("amend_and_extend", refs=("zzz",), lim="stray", impl="Up 3 notches.")
    paths[4] = _path("liability_management", "Low", AI, ())
    return c.RefinancingRiskSubmission(repricing=None, repricing_absence=None, paths=tuple(paths))


NEITHER_EXPECTED = (
    "repricing: give repricing or repricing_absence",
    "paths[amend_and_extend].credit_implication: must not contain a figure",
    "paths[amend_and_extend].basis_refs: names a fact the view does not offer",
    (
        "paths[amend_and_extend].limitation: "
        "only an Insufficient Information assessment carries a limitation"
    ),
    (
        "paths[liability_management].basis_refs: "
        "a High, Medium or Low feasibility cites at least one fact"
    ),
    (
        "paths[liability_management].feasibility: needs legal covenant capacity evidence, "
        "which is not bound; state Insufficient Information"
    ),
)


def _clean_case():
    return c.RefinancingRiskSubmission(
        repricing=c.StepUp(bps=0, rationale="Judgement."),
        repricing_absence=None,
        paths=tuple(_clean_paths()),
    )


def _issues(s):
    return c.submission_issues(submission=s, offered=OFFERED)


def test_pin_both_case_order():
    assert _issues(_both_case()) == BOTH_EXPECTED


def test_pin_neither_case_order():
    assert _issues(_neither_case()) == NEITHER_EXPECTED


def test_pin_clean_submission():
    assert _issues(_clean_case()) == ()


def _gate_codes(names):
    tree = ast.parse(SRC.read_text())
    spans = {
        n.name: (n.lineno, n.end_lineno)
        for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name in names
    }
    out = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--config",
            str(GATE),
            "--output-format",
            "concise",
            str(SRC),
        ],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    hits = []
    for line in out.splitlines():
        parts = line.split(":", 3)
        if len(parts) < 4:
            continue
        code = parts[3].split()[0]
        if not (code.startswith("PLR09") or code == "C901"):
            continue
        row = int(parts[1])
        hits += [(n, line) for n, (a, b) in spans.items() if a <= row <= b]
    return spans, hits


def test_structure_no_complexity_finding():
    spans, hits = _gate_codes({"submission_issues", "_path_issues"})
    assert set(spans) == {"submission_issues", "_path_issues"}
    assert hits == []
