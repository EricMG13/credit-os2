"""Hand-keyed fixture checks for the QA signature scan's six reported patterns."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).parent / "fixtures/qa_root_cause/scan/run"
SPEC = importlib.util.spec_from_file_location(
    "qa_signature_scan", Path(__file__).parents[1] / "tools/qa_signature_scan.py"
)
assert SPEC is not None and SPEC.loader is not None
SCAN = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SCAN)


def test_signature_counts_are_derived_from_handwritten_run_fixture() -> None:
    result = SCAN.scan_run(ROOT)

    assert result["CP-2"] == {
        "S1_search_no_hits_indicative": 1,
        "S2_required_upstreams_missing_from_basis": {"CP-1": 0},
        "S3_method_checks": {
            "agreed_by_value": 1,
            "agreed_presence_only": 1,
            "not_calculable": 1,
            "not_checked": 1,
        },
        "S4_compaction_or_near_limit_events": 2,
        "S5_not_supplied_indicative": 1,
        "S6_forecast_mismatches": {},
    }
    assert result["CP-2G"]["S6_forecast_mismatches"] == {
        "interest": {"handoff": 1554.0, "python": 1540.0},
        "coverage": {"handoff": 2.16, "python": 2.1},
        "fcf": {"handoff": 614.4, "python": 610.0},
    }


def test_scan_does_not_modify_the_run_folder() -> None:
    before = {
        path.relative_to(ROOT): path.read_bytes() for path in ROOT.rglob("*") if path.is_file()
    }

    SCAN.scan_run(ROOT)

    after = {
        path.relative_to(ROOT): path.read_bytes() for path in ROOT.rglob("*") if path.is_file()
    }
    assert after == before


def test_json_output_must_stay_outside_the_run_folder(tmp_path: Path, capsys) -> None:
    assert SCAN.main([str(ROOT), "--json", str(ROOT / "report.json")]) == 2
    assert not (ROOT / "report.json").exists()

    output = tmp_path / "report.json"
    assert SCAN.main([str(ROOT), "--json", str(output)]) == 0
    assert '"CP-2G"' in output.read_text(encoding="utf-8")
    capsys.readouterr()


def test_upstream_identifier_must_match_as_a_complete_token() -> None:
    assert SCAN._s2_counts(
        {"handoffs": {"CP-1": {}, "CP-10": {}}, "instructions": "Required upstream: CP-1"},
        "Basis: CP-10 reports the result.",
        "CP-2",
    ) == {"CP-1": 0}
