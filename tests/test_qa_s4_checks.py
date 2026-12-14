"""Frozen S4 answer key, AK-16 to AK-18.

AK-17 and AK-18 were re-keyed by the controller (D-S4-4, D-S4-5): the full-width one-gap-row shape
is already judged on the base, and `lost_values` already keeps a value moved between cells; the
shapes that fail on the base are a short gap row and a value in another notation."""

import json
from pathlib import Path

import pytest
from test_method_scripts_completeness_columns import T3B3_COLUMNS, outcomes, t3b3

from deploy_workflow.credit_os.evidence import check_record
from deploy_workflow.prose_checks import lost_values


def test_ak16_every_declared_column_and_no_recomputed_value_is_present_not_agreed(
    tmp_path: Path,
) -> None:
    found = outcomes("CP-3", t3b3(T3B3_COLUMNS), ("CP-3A",))[("T3B.3", "columns")]
    assert found.recomputed is None
    assert found.status == "present"
    # The Evidence page counts it under its own word, apart from a recomputed agreement.
    path = tmp_path / "a" / "b" / "c" / "1.method-checks.json"
    path.parent.mkdir(parents=True)
    checks = [
        {"register": "T3B.3", "figure": "columns", "status": found.status, "reason": found.reason},
        {"register": "T3B.4", "figure": "Net debt", "status": "agreed", "recomputed": 5},
    ]
    path.write_text(json.dumps({"response_sha256": "0" * 64, "checks": checks}), encoding="utf-8")
    record = check_record(path, "run", [])
    assert record is not None
    assert {c["status"]: c["n"] for c in record["counts"]} == {"agreed": 1, "present": 1}


def _register(*extra: str) -> str:
    head = "| " + " | ".join(T3B3_COLUMNS) + " |\n|" + "---|" * len(T3B3_COLUMNS) + "\n"
    rows = "".join("| " + " | ".join(f"v{i}{j}" for j in range(10)) + " |\n" for i in range(4))
    return (
        f"---\nmodule_id: CP-3\n---\n\n## Findings\n\n### T3B.3 - Pricing\n\n{head}{rows}"
        + "".join(extra)
    )


def _columns(text: str) -> str:
    return outcomes("CP-3", text, ("CP-3A",))[("T3B.3", "columns")].status


SHORT_GAP = "| Bond 5 | Not calculable: no quote |\n"
FULL_GAP = "| Bond 5 | Not calculable: no quote | " + " | ".join(["x"] * 8) + " |\n"


def test_ak17_a_short_gap_row_does_not_void_the_registers_column_check() -> None:
    alone = _columns(_register())
    assert alone != "not checked"
    assert _columns(_register(SHORT_GAP)) == alone


def test_ak17_guards_a_full_gap_row_and_a_malformed_short_row() -> None:
    assert _columns(_register(FULL_GAP)) == _columns(_register())
    assert _columns(_register("| Bond 5 | 99 |\n")) == "not checked"


@pytest.mark.parametrize(
    ("previous", "new"),
    [
        ("EUR 47m", "47m EUR"),
        ("USD 1.2bn", "USD 1,200m"),
        ("2027-03-05", "5 March 2027"),
        ("5 March 2027", "5 Mar 2027"),
    ],
)
def test_ak18_a_value_in_both_drafts_in_another_cell_and_notation_is_not_lost(
    previous: str, new: str
) -> None:
    head = "| Measure | FY24 | FY25 |\n|---|---|---|\n"
    assert lost_values(head + f"| X | {previous} | 5 |\n", head + f"| X | 5 | {new} |\n") == []


def test_ak18_guards_a_removed_value_and_a_changed_unit_stay_reported() -> None:
    head = "| Measure | FY24 | FY25 |\n|---|---|---|\n"
    gone = lost_values(head + "| X | USD 47m | 5 |\n", head + "| X | 5 | 6 |\n")
    assert [v["value"] for v in gone] == ["USD 47m"]
    unit = lost_values(head + "| X | 47 | 5 |\n", head + "| X | 5 | 47x |\n")
    assert [v["value"] for v in unit] == ["47"]


def test_ak18_shared_scale_in_one_cell_keeps_its_figures() -> None:
    prefix = "| D1 | Reported 3813"
    old = f"{prefix}, as defined 4173, and supported EBITDA 3886, FY2024 USD million | x |"
    new = f"{prefix} USD million; as defined 4173 USD million; supported 3886 USD million | x |"
    assert lost_values(old, new) == []


def test_ak18_shared_currency_in_one_cell_keeps_its_figures() -> None:
    old = "| P | FY2023 USD 4m and 5m | x |"
    assert lost_values(old, "| P | FY2023 US USD 4m and non-US USD 5m | x |") == []
