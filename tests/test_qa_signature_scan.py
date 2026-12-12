"""Hand-keyed fixture checks for the QA signature scan's six reported patterns."""

from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

import pytest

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
        "S2_testable": True,
        "S3_method_checks": {
            "agreed_by_value": 1,
            "agreed_presence_only": 1,
            "not_calculable": 1,
            "not_checked": 1,
        },
        "S4_compaction_or_near_limit_events": 2,
        "S5_not_supplied_indicative": 1,
        "S5_not_supplied_with_input_indicative": 0,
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


@pytest.fixture
def run_copy(tmp_path: Path) -> Path:
    return shutil.copytree(ROOT, tmp_path / "run")


@pytest.mark.parametrize("markdown", ["", "## Findings\nThere are no citations here.\n"])
def test_s2_marks_handoffs_without_basis_untestable(run_copy: Path, markdown: str) -> None:
    response = next(run_copy.glob("requests/CP-2/*/*.response.md"))
    response.write_text(markdown, encoding="utf-8")

    module = SCAN.scan_run(run_copy)["CP-2"]
    assert module["S2_required_upstreams_missing_from_basis"] == {}
    assert module["S2_testable"] is False


def test_s5_counts_each_supply_topic_and_ignores_generic_absence(run_copy: Path) -> None:
    response = next(run_copy.glob("requests/CP-2/*/*.response.md"))
    response.write_text(
        "Market quotes, ratings and credit agreements were not supplied.\n"
        "No evidence of seasonality was found.\n",
        encoding="utf-8",
    )

    assert SCAN.scan_run(run_copy)["CP-2"]["S5_not_supplied_indicative"] == 3


def test_s5_legal_attachment_flag_is_not_a_document(run_copy: Path) -> None:
    response = next(run_copy.glob("requests/CP-2/*/*.response.md"))
    response.write_text("Ratings and legal documents were not supplied.\n", encoding="utf-8")
    request = next(run_copy.glob("requests/CP-2/*/*.request.json"))
    payload = json.loads(request.read_text(encoding="utf-8"))
    context = next(run_copy.glob("inputs/*"))
    payload["sources"] = {"context": context.name}
    request.write_text(json.dumps(payload), encoding="utf-8")

    module = SCAN.scan_run(run_copy)["CP-2"]
    assert module["S5_not_supplied_indicative"] == 2
    assert module["S5_not_supplied_with_input_indicative"] == 1

    payload["sources"]["Credit agreement.pdf"] = "2" * 64
    request.write_text(json.dumps(payload), encoding="utf-8")
    assert SCAN.scan_run(run_copy)["CP-2"]["S5_not_supplied_with_input_indicative"] == 2


def test_s1_failed_provider_turn_has_no_tool_calls(run_copy: Path) -> None:
    invocation = next(run_copy.glob("live/modules/*/invocation.json"))
    invocation.with_name("1.response.json").write_text(
        '{"kind": "sent_unknown", "turn": null, "error": "request timed out"}',
        encoding="utf-8",
    )

    report = SCAN.scan_run(run_copy)
    assert not report.get("read_errors")
    assert report["CP-2"]["S1_search_no_hits_indicative"] == 1


def _damage_implied_artifact(run: Path, damage: str) -> Path:
    patterns = {
        "missing live turn": "live/modules/*/0.response.json",
        "missing tool results": "live/modules/*/0.tools.json",
        "missing search result": "live/modules/*/0.tools.json",
        "orphaned handoff": "requests/CP-2/*/1.request.json",
        "malformed sources": "requests/CP-2/*/1.request.json",
        "malformed checks": "requests/CP-2/*/1.method-checks.json",
        "missing context": "requests/CP-2/*/1.request.json",
    }
    path = next(run.glob(patterns[damage]))
    if damage in {"missing live turn", "missing tool results", "orphaned handoff"}:
        path.unlink()
    elif damage == "missing search result":
        path.write_text(
            '[{"call_id":"call-b","name":"search_source","text":"page 2: match"}]',
            encoding="utf-8",
        )
    elif damage == "malformed checks":
        path.write_text('{"checks": 5}', encoding="utf-8")
    else:
        payload = json.loads(path.read_text(encoding="utf-8"))
        digest = "a" * 64
        payload["sources"] = ["x"] if damage == "malformed sources" else {"context": digest}
        path.write_text(json.dumps(payload), encoding="utf-8")
        if damage == "missing context":
            return run / "inputs" / digest
    return path


@pytest.mark.parametrize(
    ("damage", "reason"),
    [
        ("unreadable response", "Permission denied"),
        ("invalid JSON", "Expecting value"),
        ("bad events line", "line 2"),
        ("bad event shape", "line 2"),
        ("bad live turn", "turn"),
        ("missing response", "No such file"),
        ("missing live turn", "No such file"),
        ("missing tool results", "No such file"),
        ("missing search result", "call-a"),
        ("orphaned handoff", "No such file"),
        ("malformed sources", "sources"),
        ("malformed checks", "checks"),
        ("missing context", "No such file"),
    ],
)
def test_read_errors_keep_the_report_and_fail_the_command(
    run_copy: Path, tmp_path: Path, capsys, damage: str, reason: str
) -> None:
    response = next(run_copy.glob("requests/CP-2/*/*.response.md"))
    path = response
    if damage == "unreadable response":
        path.chmod(0o000)
    elif damage == "invalid JSON":
        path = next(run_copy.glob("requests/CP-2/*/*.method-checks.json"))
        path.write_text("?", encoding="utf-8")
    elif damage in {"bad events line", "bad event shape"}:
        path = run_copy / "events.jsonl"
        line = "invalid" if damage == "bad events line" else '{"event": []}'
        with path.open("a", encoding="utf-8") as events:
            events.write(f"{line}\n")
    elif damage == "bad live turn":
        path = next(run_copy.glob("live/modules/*/0.response.json"))
        path.write_text('{"turn": "invalid"}', encoding="utf-8")
    elif damage == "missing response":
        path.unlink()
    else:
        path = _damage_implied_artifact(run_copy, damage)

    output = tmp_path / "report.json"
    try:
        outcome = SCAN.main([str(run_copy), "--json", str(output)])
    finally:
        if damage == "unreadable response":
            path.chmod(0o600)

    captured = capsys.readouterr()
    assert outcome == 3
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report == json.loads(captured.out)
    [error] = report["read_errors"]
    assert error["path"] == str(path)
    assert reason in error["reason"]
    assert captured.err.splitlines() == [f"{path}: {error['reason']}"]
    assert "CP-2G" in report
    if damage == "missing response":
        assert report["CP-2"]["S1_search_no_hits_indicative"] == 1
    if damage == "missing live turn":
        assert report["CP-2"]["S1_search_no_hits_indicative"] == 0


def test_s6_does_not_compare_fcf_debt_to_a_cash_amount(run_copy: Path) -> None:
    (run_copy / "deliveries/d1/CP-2G.md").write_text(
        "| Scenario | Year | FCF/debt |\n| --- | --- | ---: |\n| Downside | FY2025 | 4.0% |\n",
        encoding="utf-8",
    )

    assert not SCAN.scan_run(run_copy).get("CP-2G", {}).get("S6_forecast_mismatches")


@pytest.mark.parametrize(
    "label",
    ["FCF %", "FCF to debt", "FCF margin", "FCF yield", "Interest %", "Interest / Debt"],
)
def test_s6_does_not_use_ratios_as_amounts_or_coverage(run_copy: Path, label: str) -> None:
    (run_copy / "deliveries/d1/CP-2G.md").write_text(
        f"| Scenario | Year | {label} |\n| --- | --- | ---: |\n| Downside | FY2025 | 4.0% |\n",
        encoding="utf-8",
    )

    assert not SCAN.scan_run(run_copy).get("CP-2G", {}).get("S6_forecast_mismatches")


def test_s6_accepts_interest_as_coverage_denominator(run_copy: Path) -> None:
    handoff = run_copy / "deliveries/d1/CP-2G.md"
    handoff.write_text(
        handoff.read_text(encoding="utf-8").replace("Interest coverage", "EBITDA / Cash Interest"),
        encoding="utf-8",
    )

    assert SCAN.scan_run(run_copy)["CP-2G"]["S6_forecast_mismatches"]["coverage"] == {
        "handoff": 2.16,
        "python": 2.1,
    }
