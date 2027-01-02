"""Hand-keyed fixture checks for the QA signature scan's six reported patterns."""

from __future__ import annotations

import importlib.util
import json
import os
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


AS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0  # no geteuid on Windows


@pytest.mark.parametrize(
    ("damage", "reason"),
    [
        pytest.param(
            "unreadable response",
            "Permission denied",
            marks=pytest.mark.skipif(AS_ROOT, reason="root reads any file"),
        ),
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


def test_downside_notes_with_a_comma_do_not_crash(run_copy: Path) -> None:
    path = run_copy / "deliveries/d1/CP-2G.md"
    path.write_text(
        "| Scenario | Year | Interest | Interest coverage | FCF | Notes |\n"
        "| --- | --- | ---: | ---: | ---: | --- |\n"
        "| Downside | FY2025 | 1,554.0 | 2.16x | 614.4 | N/A, see note |\n",
        encoding="utf-8",
    )
    assert SCAN.scan_run(run_copy)["CP-2G"]["S6_forecast_mismatches"] == {
        "interest": {"handoff": 1554.0, "python": 1540.0},
        "coverage": {"handoff": 2.16, "python": 2.1},
        "fcf": {"handoff": 614.4, "python": 610.0},
    }


@pytest.mark.parametrize(("amount", "mismatch"), [(614.9, True), (614.45, False), (614.5, False)])
def test_forecast_tolerance_follows_stated_precision(
    run_copy: Path, amount: float, mismatch: bool
) -> None:
    path = run_copy / "deliveries/d1/forecast_exact.json"
    exact = json.loads(path.read_text(encoding="utf-8"))
    exact["outputs"]["DOWNSIDE"]["years"][0]["fcf"]["amount"] = amount
    path.write_text(json.dumps(exact), encoding="utf-8")

    mismatches = SCAN.scan_run(run_copy)["CP-2G"]["S6_forecast_mismatches"]
    assert mismatches.get("fcf") == ({"handoff": 614.4, "python": amount} if mismatch else None)


@pytest.mark.parametrize("scenario", ["unmatched", "fixture", "newest clean", "newest folder"])
def test_forecast_reports_comparisons_of_latest_delivery(run_copy: Path, scenario: str) -> None:
    import os

    first = run_copy / "deliveries/d1"
    if scenario == "unmatched":
        path = first / "CP-2G.md"
        path.write_text(path.read_text(encoding="utf-8").replace("Downside", "Stress case"))
    elif scenario.startswith("newest"):
        newest = shutil.copytree(first, first.with_name("d0"))
        (newest / "forecast_exact.json").write_text(
            '{"outputs":{"DOWNSIDE":{"years":[{"year":2025,"interest":{"amount":1554},'
            '"coverage":{"amount":2.16},"fcf":{"amount":614.4}}]}}}',
            encoding="utf-8",
        )
        os.utime(first, (10, 10))
        os.utime(newest, (20, 20))
        if scenario == "newest clean":
            for folder, timestamp in ((first, 30), (newest, 40)):
                manifest = folder / "delivery.json"
                manifest.write_text("{}", encoding="utf-8")
                os.utime(manifest, (timestamp, timestamp))
            os.utime(first, (50, 50))

    report = SCAN.scan_run(run_copy)
    if scenario != "fixture":
        assert report.get("CP-2G", {}).get("S6_forecast_mismatches", {}) == {}
    assert report["CP-2G"]["S6_rows_compared"] == (0 if scenario == "unmatched" else 3)
    assert report["CP-2G"]["S6_testable"] is (scenario != "unmatched")


@pytest.mark.parametrize(
    ("module", "upstream", "expected"),
    [
        ("CP-3C", "CP-2D", {"CP-2D": 0}),
        ("CP-2", "CP-1A", {"CP-1A": 0}),
        ("CP-6", "CP-5", {"CP-5": 0}),
        ("CP-2", "CP-0", None),
    ],
)
def test_required_upstreams_include_registry_edges(
    module: str, upstream: str, expected: dict[str, int] | None
) -> None:
    handoffs = {upstream: {}} if upstream == "CP-0" else {"CP-1": {}, upstream: {}}
    request = {"handoffs": handoffs, "instructions": "Required upstream: CP-1"}
    assert SCAN._s2_counts(request, "Basis: CP-1 reports leverage.", module) == expected


@pytest.mark.parametrize(
    ("upstream", "citation", "expected"),
    [("CP-1", "CP-1", {}), ("CP-9", "CP-90", {"CP-9": 0})],
)
def test_basis_cites_only_whole_upstream_ids(
    upstream: str, citation: str, expected: dict[str, int]
) -> None:
    request = {"handoffs": {upstream: {}}, "instructions": f"Required upstream: {upstream}"}
    assert SCAN._s2_counts(request, f"Basis: {citation} reports leverage.", "CP-2") == expected


def test_not_calculable_label_takes_precedence_over_agreement(run_copy: Path) -> None:
    path = next(run_copy.glob("requests/CP-2/*/*.method-checks.json"))
    path.write_text(
        '{"checks":[{"status":"agreed","recomputed":null,'
        '"recomputed_label":"Not Calculable","stated":"n/a"}]}',
        encoding="utf-8",
    )
    counts = SCAN.scan_run(run_copy)["CP-2"]["S3_method_checks"]
    assert (counts["not_calculable"], counts["agreed_by_value"]) == (1, 0)


def test_relative_run_path_finds_shared_inputs(run_copy: Path, monkeypatch) -> None:
    inputs = run_copy / "inputs"
    request = next(run_copy.glob("requests/CP-2/*/*.request.json"))
    payload = json.loads(request.read_text(encoding="utf-8"))
    payload["sources"] = {"context": next(inputs.iterdir()).name}
    request.write_text(json.dumps(payload), encoding="utf-8")
    inputs.rename(run_copy.parent / "inputs")
    monkeypatch.chdir(run_copy)

    assert not SCAN.scan_run(".").get("read_errors")


def test_compaction_is_counted_without_a_module_request(run_copy: Path) -> None:
    with (run_copy / "events.jsonl").open("a", encoding="utf-8") as events:
        events.write('{"event":"context_compacted","module":"CP-3"}\n')

    assert SCAN.scan_run(run_copy)["CP-3"]["S4_compaction_or_near_limit_events"] == 1


def test_invalid_request_folder_is_reported_as_a_read_error(run_copy: Path, capsys) -> None:
    invalid = run_copy / "requests/read_errors"
    invalid.mkdir()

    assert SCAN.main([str(run_copy)]) == 3
    report = json.loads(capsys.readouterr().out)
    assert report["read_errors"] == [{"path": str(invalid), "reason": "not a module folder"}]


def test_highest_response_attempt_wins_even_with_older_mtime(run_copy: Path) -> None:
    import os

    first = next(run_copy.glob("requests/CP-2/*/1.response.md"))
    second = first.with_name("2.response.md")
    second.write_text("Ratings and market prices were not supplied.\n", encoding="utf-8")
    shutil.copyfile(first.with_name("1.request.json"), second.with_name("2.request.json"))
    os.utime(first, (20, 20))
    os.utime(second, (10, 10))

    assert SCAN.scan_run(run_copy)["CP-2"]["S5_not_supplied_indicative"] == 2


@pytest.mark.parametrize(
    ("column", "year", "cell"),
    [
        ("Interest coverage", "FY2025", "N/A, see note 2"),
        ("Interest coverage", "FY2025", "7.39x / 6.66x"),
        ("Interest coverage", "FY2025", "Base 2.1; 2.3"),
        ("Interest coverage", "FY2025", "2.10x (note 3)"),
        ("Interest", "FY2025", "1,554.0x"),
        ("Interest coverage", "FY2024–FY2025", "9.99x"),
    ],
)
def test_forecast_requires_a_stated_value_for_the_exact_year(
    run_copy: Path, column: str, year: str, cell: str
) -> None:
    (run_copy / "deliveries/d1/CP-2G.md").write_text(
        f"| Scenario | Year | {column} |\n| --- | --- | ---: |\n| Downside | {year} | {cell} |\n",
        encoding="utf-8",
    )

    forecast = SCAN.scan_run(run_copy)["CP-2G"]
    assert (
        forecast["S6_rows_compared"],
        forecast["S6_testable"],
        forecast["S6_forecast_mismatches"],
    ) == (0, False, {})


def test_stray_file_under_requests_is_ignored(run_copy: Path) -> None:
    (run_copy / "requests/.DS_Store").touch()

    assert "read_errors" not in SCAN.scan_run(run_copy)


def test_newer_request_folder_wins_over_higher_attempt_in_stale_folder(run_copy: Path) -> None:
    import os

    old = next(run_copy.glob("requests/CP-2/*"))
    new = old.with_name("0" * 64)
    assert new < old
    shutil.copytree(old, new)
    for attempt in (2, 3):
        shutil.copyfile(old / "1.request.json", old / f"{attempt}.request.json")
        (old / f"{attempt}.response.md").write_text(
            "Clean answer.\n" if attempt == 2 else "Ratings were not supplied.\n",
            encoding="utf-8",
        )
    (old / "1.response.md").write_text("Clean answer.\n", encoding="utf-8")
    (new / "1.response.md").write_text("Clean answer.\n", encoding="utf-8")
    for attempt in (1, 2, 3):
        os.utime(old / f"{attempt}.response.md", (10, 10))
    os.utime(new / "1.response.md", (20, 20))

    assert SCAN.scan_run(run_copy)["CP-2"]["S5_not_supplied_indicative"] == 0


def test_run_without_forecast_requests_or_deliveries_omits_cp2g(run_copy: Path) -> None:
    shutil.rmtree(run_copy / "deliveries")

    assert "CP-2G" not in SCAN.scan_run(run_copy)


def test_s6_uses_latest_delivery_with_forecast_inputs(run_copy: Path) -> None:
    import os

    first = run_copy / "deliveries/d1"
    newest = first.with_name("d2")
    newest.mkdir()
    (newest / "CP-6.md").write_text("## Portfolio decision\n", encoding="utf-8")
    manifest = newest / "delivery.json"
    manifest.write_text("{}", encoding="utf-8")
    os.utime(first, (10, 10))
    os.utime(manifest, (20, 20))

    forecast = SCAN.scan_run(run_copy)["CP-2G"]
    assert forecast["S6_forecast_mismatches"] == {
        "interest": {"handoff": 1554.0, "python": 1540.0},
        "coverage": {"handoff": 2.16, "python": 2.1},
        "fcf": {"handoff": 614.4, "python": 610.0},
    }
    assert forecast["S6_rows_compared"] == 3


@pytest.mark.parametrize("first_year_matches", [False, True], ids=["both-years", "later-year-only"])
def test_s6_compares_every_downside_year(run_copy: Path, first_year_matches: bool) -> None:
    delivery = run_copy / "deliveries/d1"
    with (delivery / "CP-2G.md").open("a", encoding="utf-8") as handoff:
        handoff.write("| Downside | FY2026 | 1,700.0 | 2.00x | 500.0 |\n")
    path = delivery / "forecast_exact.json"
    exact = json.loads(path.read_text(encoding="utf-8"))
    years = exact["outputs"]["DOWNSIDE"]["years"]
    years.extend(
        [
            {
                "year": 2026,
                "interest": {"amount": "2046.74"},
                "coverage": {"amount": "2.0"},
                "fcf": {"amount": "500.0"},
            },
            None,
            {"year": 2027, "interest": {"amount": "2000.0"}},
        ]
    )
    expected = {"interest FY2026": {"handoff": 1700.0, "python": 2046.74}}
    if first_year_matches:
        years[0].update(
            interest={"amount": 1554.0}, coverage={"amount": 2.16}, fcf={"amount": 614.4}
        )
    else:
        expected.update(
            interest={"handoff": 1554.0, "python": 1540.0},
            coverage={"handoff": 2.16, "python": 2.1},
            fcf={"handoff": 614.4, "python": 610.0},
        )
    path.write_text(json.dumps(exact), encoding="utf-8")

    forecast = SCAN.scan_run(run_copy)["CP-2G"]
    assert forecast["S6_forecast_mismatches"] == expected
    assert forecast["S6_rows_compared"] == 6


def test_s6_does_not_compare_recovery_as_coverage(run_copy: Path) -> None:
    (run_copy / "deliveries/d1/CP-2G.md").write_text(
        "| Scenario | Year | Recovery |\n| --- | --- | ---: |\n| Downside | FY2025 | 45.0 |\n",
        encoding="utf-8",
    )

    forecast = SCAN.scan_run(run_copy)["CP-2G"]
    assert (forecast["S6_rows_compared"], forecast["S6_forecast_mismatches"]) == (0, {})


def _scan_forecast(run: Path, outputs: dict, markdown: str) -> dict:
    delivery = run / "deliveries/d1"
    (delivery / "forecast_exact.json").write_text(
        json.dumps({"outputs": outputs}), encoding="utf-8"
    )
    (delivery / "CP-2G.md").write_text(markdown, encoding="utf-8")
    return SCAN.scan_run(run)["CP-2G"]


@pytest.mark.parametrize("year", ["FY2025E", "fy 2025e", "**2025E**"])
@pytest.mark.parametrize("value", [24.5, 31.0])
def test_estimate_year(run_copy: Path, year: str, value: float) -> None:
    outputs = {"DOWNSIDE": {"years": [{"year": 2025, "fcf": {"amount": 24.5}}]}}
    report = _scan_forecast(
        run_copy, outputs, f"| Case | Year | FCF |\n| Downside | {year} | {value} |"
    )
    assert report["S6_complete"] is True
    assert report["S6_forecast_mismatches"] == (
        {} if value == 24.5 else {"fcf": {"handoff": 31.0, "python": 24.5}}
    )


@pytest.mark.parametrize("value", [2.5, 3.4])
def test_drivers_prefer_explicit_rows(run_copy: Path, value: float) -> None:
    outputs = {"DOWNSIDE_DRIVERS": {"years": [{"year": 2026, "coverage": {"amount": 2.5}}]}}
    report = _scan_forecast(
        run_copy,
        outputs,
        "| Scenario | Coverage |\n| Downside FY2026E | 8x |\n"
        f"| **Downside_drivers** FY2026E | {value}x |",
    )
    assert report["S6_complete"] is True
    assert report["S6_forecast_mismatches"] == (
        {}
        if value == 2.5
        else {"DOWNSIDE_DRIVERS coverage FY2026": {"handoff": 3.4, "python": 2.5}}
    )


@pytest.mark.parametrize("last", ["14.0", "29.5", None])
def test_forecast_coverage_through_final_year(run_copy: Path, last: str | None) -> None:
    metrics = (
        "closing_debt",
        "closing_cash",
        "total_leverage",
        "net_leverage",
        "interest",
        "coverage",
        "fcf",
    )
    outputs = {}
    rows = [
        (
            "| Case | Year | Closing Debt | Cash | Debt/EBITDA | Net Debt to EBITDA | "
            "Interest | Coverage | FCF | FCF/debt | FCF % | Interest / Debt |"
        )
    ]
    for case, label, values in [
        ("REFERENCE", "Base", (500, 80, 3.5, 2.9, 30, 4.8, 65)),
        ("DOWNSIDE", "Downside", (540, 45, 4.5, 4.1, 36, 3.3, 14)),
    ]:
        years = []
        for year in (2025, 2026, 2027):
            years.append(
                {
                    "year": year,
                    **{key: {"amount": n} for key, n in zip(metrics, values, strict=True)},
                }
            )
            final = case == "DOWNSIDE" and year == 2027
            if final and last is None:
                continue
            cells = " | ".join(map(str, values[:-1]))
            fcf = last if final else values[-1]
            rows.append(f"| {label} | FY{year}E | {cells} | {fcf} | 99 | 99 | 99 |")
        outputs[case] = {"years": years}
    report = _scan_forecast(run_copy, outputs, "\n".join(rows))
    assert report["S6_expected_cells"] == 42
    assert report["S6_rows_compared"] == (35 if last is None else 42)
    assert report["S6_complete"] is (last is not None)
    assert report["S6_missing_years"] == (["DOWNSIDE FY2027"] if last is None else [])
    assert report["S6_missing_cells"] == (
        [
            f"DOWNSIDE FY2027 {kind}"
            for kind in (
                "closing_debt",
                "closing_cash",
                "interest",
                "fcf",
                "total_leverage",
                "net_leverage",
                "coverage",
            )
        ]
        if last is None
        else []
    )
    assert report["S6_forecast_mismatches"] == (
        {"DOWNSIDE fcf FY2027": {"handoff": 29.5, "python": 14.0}} if last == "29.5" else {}
    )


def test_heading_context_and_partial_year(run_copy: Path) -> None:
    years = [{"year": 2025, "ebitda": {"amount": 120}, "fcf": {"amount": 14}}]
    outputs = {case: {"years": years} for case in ("REFERENCE", "DOWNSIDE", "DOWNSIDE_DRIVERS")}
    report = _scan_forecast(
        run_copy,
        outputs,
        "### Base Case\n| Year | Adj. EBITDA | FCF |\n| 2025 | 120 | 14 |\n\n"
        "| Case | Year | EBITDA | FCF |\n| Downside | FY2025E | 120 | 14x |",
    )
    assert report["S6_missing_cells"] == ["DOWNSIDE FY2025 fcf"]
    assert report["S6_missing_years"] == []
    assert report["S6_complete"] is False


@pytest.mark.parametrize("handoff", [None, ""])
def test_latest_exact_without_handoff(run_copy: Path, handoff: str | None) -> None:
    first = run_copy / "deliveries/d1"
    newest = first.with_name("d2")
    newest.mkdir()
    shutil.copyfile(first / "forecast_exact.json", newest / "forecast_exact.json")
    if handoff is not None:
        (newest / "CP-2G.md").write_text(handoff, encoding="utf-8")
    os.utime(first, (10, 10))
    os.utime(newest, (20, 20))
    report = SCAN.scan_run(run_copy)["CP-2G"]
    assert report["S6_rows_compared"] == 0
    assert report["S6_complete"] is False
    assert report["S6_missing_years"] == ["DOWNSIDE FY2025"]
    assert report["S6_missing_cells"] == [
        f"DOWNSIDE FY2025 {k}" for k in ("interest", "fcf", "coverage")
    ]


def test_fixture_s6_completeness() -> None:
    report = SCAN.scan_run(ROOT)["CP-2G"]
    assert report["S6_expected_cells"] == report["S6_rows_compared"] == 3
    assert report["S6_testable"] is report["S6_complete"] is True
    assert report["S6_missing_cells"] == report["S6_missing_years"] == []


@pytest.mark.parametrize(
    "label", ["Downside stress", "Downside case", "Downside", "Downside (CP-2G drivers)"]
)
def test_downside_aliases(run_copy: Path, label: str) -> None:
    outputs = {"DOWNSIDE": {"years": [{"year": 2025, "fcf": {"amount": 24.5}}]}}
    report = _scan_forecast(
        run_copy, outputs, f"| Scenario | Year | FCF |\n| {label} | FY2025 | 24.5 |"
    )
    assert report["S6_complete"] is True
    assert report["S6_forecast_mismatches"] == {}


@pytest.mark.parametrize("label", ["FY2025A", "FY2025E-FY2027E", "FY2026"])
def test_invalid_year_cannot_match_metric_value(run_copy: Path, label: str) -> None:
    outputs = {"REFERENCE": {"years": [{"year": 2025, "fcf": {"amount": 2025}}]}}
    report = _scan_forecast(run_copy, outputs, f"| Case | Year | FCF |\n| Base | {label} | 2025 |")
    assert report["S6_rows_compared"] == 0
    assert report["S6_missing_years"] == ["REFERENCE FY2025"]


def test_no_applicable_cells(run_copy: Path) -> None:
    years = [{"year": 2025, "interest": {"amount": True}, "fcf": {"amount": "NaN"}}]
    report = _scan_forecast(run_copy, {"REFERENCE": {"years": years}}, "")
    assert report["S6_expected_cells"] == report["S6_rows_compared"] == 0
    assert report["S6_complete"] is False
    assert report["S6_missing_years"] == report["S6_missing_cells"] == []


@pytest.mark.parametrize(
    ("label", "complete"), [("Downside", True), ("Downside case", True), ("Stress case", False)]
)
def test_drivers_fallback_labels(run_copy: Path, label: str, complete: bool) -> None:
    outputs = {"DOWNSIDE_DRIVERS": {"years": [{"year": 2025, "interest": {"amount": 38}}]}}
    report = _scan_forecast(
        run_copy, outputs, f"| Case | Year | Interest |\n| {label} | FY2025 | 38 |"
    )
    assert report["S6_complete"] is complete
    assert report["S6_forecast_mismatches"] == {}


@pytest.mark.parametrize("mutated", [False, True])
def test_canonical_pairs(run_copy: Path, mutated: bool) -> None:
    markdown = (ROOT.parents[1] / "s6/ak29_cp2g.md").read_text(encoding="utf-8")
    if mutated:
        markdown = markdown.replace("5.347619x", "9.347619x")
    year = {
        "year": 2025,
        "closing_debt": {"amount": 24306},
        "closing_cash": {"amount": 2693.303300},
        "total_leverage": {"amount": 6.014021},
        "net_leverage": {"amount": 5.347619},
    }
    report = _scan_forecast(run_copy, {"REFERENCE": {"years": [year]}}, markdown)
    assert report["S6_rows_compared"] == 4
    assert report["S6_complete"] is True
    assert report["S6_forecast_mismatches"] == (
        {"REFERENCE net_leverage FY2025": {"handoff": 9.347619, "python": 5.347619}}
        if mutated
        else {}
    )


@pytest.mark.parametrize("period", ["N/A", "Q1 FY2025", "Q2 2025", "LTM", "2025.0", "$2025"])
@pytest.mark.parametrize("column", ["Revenue", "Net Debt", "CapEx", "Notes", "Source"])
def test_nonannual_period(run_copy: Path, period: str, column: str) -> None:
    outputs = {"REFERENCE": {"years": [{"year": 2025, "fcf": {"amount": 14}}]}}
    report = _scan_forecast(
        run_copy, outputs, f"| Case | Year | {column} | FCF |\n| Base | {period} | 2025 | 14 |"
    )
    assert report["S6_rows_compared"] == 0
    assert report["S6_complete"] is False


@pytest.mark.parametrize("label", ["Period", "** Year **", "__Fiscal Year__", "`FY`"])
def test_period_with_net_debt(run_copy: Path, label: str) -> None:
    year = {"year": 2025, "ebitda": {"amount": 300}, "fcf": {"amount": 14}}
    report = _scan_forecast(
        run_copy,
        {"REFERENCE": {"years": [year]}},
        f"| Case | {label} | Net Debt | EBITDA | FCF |\n| Base | FY2025E | 1250 | 300 | 999 |",
    )
    assert report["S6_rows_compared"] == 2
    assert report["S6_forecast_mismatches"] == {
        "REFERENCE fcf FY2025": {"handoff": 999, "python": 14}
    }


@pytest.mark.parametrize("label", ["Forecast", "Case / Year", "Scenario"])
def test_combined_identifier(run_copy: Path, label: str) -> None:
    outputs = {"DOWNSIDE_DRIVERS": {"years": [{"year": 2025, "fcf": {"amount": 14}}]}}
    report = _scan_forecast(
        run_copy,
        outputs,
        f"| {label} | Revenue | Notes | Source | FCF |\n"
        "| Downside Drivers FY2025E | 2400 | vs Base | Ref: Table 2 | 14 |",
    )
    assert report["S6_complete"] is True


@pytest.mark.parametrize("label", ["Closing", "Ending", "Total"])
def test_cash_flow_is_not_cash(run_copy: Path, label: str) -> None:
    outputs = {"REFERENCE": {"years": [{"year": 2025, "closing_cash": {"amount": 14}}]}}
    report = _scan_forecast(
        run_copy, outputs, f"| Case | Year | {label} Cash Flow |\n| Base | 2025 | 14 |"
    )
    assert report["S6_rows_compared"] == 0


@pytest.mark.parametrize(
    "heading",
    [
        "Net leverage change (%)",
        "Net Debt / EBITDA YoY",
        "Debt/EBITDA Change",
        "EBITDA margin",
        "Gross leverage bps",
        "Net leverage delta",
        "EBITDA growth",
        "EBITDA yield",
        "EBITDA to debt",
    ],
)
def test_excluded_metric_heading(run_copy: Path, heading: str) -> None:
    year = {
        "year": 2025,
        "net_leverage": {"amount": 3},
        "total_leverage": {"amount": 3.5},
        "ebitda": {"amount": 300},
    }
    report = _scan_forecast(
        run_copy,
        {"REFERENCE": {"years": [year]}},
        f"| Case | Year | {heading} | Net leverage | Total leverage | EBITDA |\n"
        "| Base | FY2025 | 3 | 9x | 3.5x | 300 |",
    )
    assert report["S6_rows_compared"] == 3
    assert report["S6_forecast_mismatches"] == {
        "REFERENCE net_leverage FY2025": {"handoff": 9, "python": 3}
    }


def test_duplicate_fcf(run_copy: Path) -> None:
    outputs = {"REFERENCE": {"years": [{"year": 2025, "fcf": {"amount": 14}}]}}
    report = _scan_forecast(
        run_copy, outputs, "| Case | Year | FCF |\n| Base | 2025 | 14 |\n| Base | 2025 | 29.5 |"
    )
    assert report["S6_rows_compared"] == 1
    assert report["S6_forecast_mismatches"] == {
        "REFERENCE fcf FY2025": {"handoff": 29.5, "python": 14}
    }


@pytest.mark.parametrize("case", ["DOWNSIDE", "DOWNSIDE_DRIVERS"])
def test_qualitative_then_split_tables(run_copy: Path, case: str) -> None:
    year = {
        "year": 2025,
        "total_leverage": {"amount": 3.5},
        "net_leverage": {"amount": 2.9},
        "fcf": {"amount": 14},
    }
    report = _scan_forecast(
        run_copy,
        {case: {"years": [year]}},
        "| Case | Year | Key Driver |\n| Downside Drivers | 2025 | Volume -8% |\n\n"
        "| Case | Year | FCF |\n| Downside Drivers | 2025 | N/A |\n"
        "| Downside | 2025 | 29.5 |\n\n"
        "| Case | Year | Total/net leverage |\n| Downside stress | 2025 | 3.5x / 2.9x |",
    )
    assert report["S6_rows_compared"] == 3
    key = "fcf" if case == "DOWNSIDE" else "DOWNSIDE_DRIVERS fcf FY2025"
    assert report["S6_forecast_mismatches"] == {key: {"handoff": 29.5, "python": 14}}


def test_ambiguous_heading(run_copy: Path) -> None:
    outputs = {"REFERENCE": {"years": [{"year": 2025, "fcf": {"amount": 14}}]}}
    report = _scan_forecast(
        run_copy, outputs, "### Base vs Downside\n| Year | FCF |\n| 2025 | 14 |"
    )
    assert report["S6_rows_compared"] == 0


def test_dangling_forecast_link(run_copy: Path) -> None:
    newest = run_copy / "deliveries/d2"
    newest.mkdir()
    (newest / "forecast_exact.json").symlink_to(newest / "missing")
    report = SCAN.scan_run(run_copy)
    assert "forecast_exact.json" in str(report["read_errors"])
    assert report["CP-2G"]["S6_rows_compared"] == 0


def test_unlabelled_combined_first_column(run_copy: Path) -> None:
    outputs = {"REFERENCE": {"years": [{"year": 2025, "fcf": {"amount": 14}}]}}
    report = _scan_forecast(run_copy, outputs, "| | Revenue | FCF |\n| Base FY2025E | 2025 | 14 |")
    assert report["S6_complete"] is True


@pytest.mark.parametrize("label", ["Stress", "Stress case"])
def test_bare_stress_is_unmatched(run_copy: Path, label: str) -> None:
    outputs = {"DOWNSIDE": {"years": [{"year": 2025, "fcf": {"amount": 14}}]}}
    report = _scan_forecast(run_copy, outputs, f"| Case | Year | FCF |\n| {label} | 2025 | 14 |")
    assert report["S6_rows_compared"] == 0


def test_paired_aliases(run_copy: Path) -> None:
    year = {
        "year": 2025,
        "closing_debt": {"amount": 24306},
        "closing_cash": {"amount": 2693.30},
        "total_leverage": {"amount": 6.01},
        "net_leverage": {"amount": 5.35},
    }
    report = _scan_forecast(
        run_copy,
        {"REFERENCE": {"years": [year]}},
        "| Case / Year | Debt / Cash | Total/net leverage |\n"
        "| Base FY2025 | 24,306 / 2,693.30 | 6.01x / 5.35x |",
    )
    assert report["S6_rows_compared"] == 4
    assert report["S6_forecast_mismatches"] == {}


def _annual_scan(run: Path, markdown: str, case: str = "REFERENCE", **metrics: float) -> dict:
    year = {"year": 2025, **{key: {"amount": value} for key, value in metrics.items()}}
    return _scan_forecast(run, {case: {"years": [year]}}, markdown)


@pytest.mark.parametrize("label", ["Downside drivers", "Downside (CP-2G drivers)"])
def test_driver_label_overrides_generic_downside(run_copy: Path, label: str) -> None:
    report = _annual_scan(
        run_copy,
        f"| Scenario | FCF |\n| Downside FY2025 | 29.5 |\n| {label} FY2025 | 14 |",
        "DOWNSIDE_DRIVERS",
        fcf=14,
    )
    assert report["S6_complete"] is True
    assert report["S6_forecast_mismatches"] == {}


@pytest.mark.parametrize("header", ["Case + Year", "Scenario / FY"])
def test_combined_first_column(run_copy: Path, header: str) -> None:
    report = _annual_scan(run_copy, f"| {header} | FCF |\n| Base FY2025E | 14 |", fcf=14)
    assert report["S6_complete"] is True


def test_split_driver_metrics(run_copy: Path) -> None:
    report = _annual_scan(
        run_copy,
        "| Case | Year | Interest |\n| Downside Drivers | 2025 | 38 |\n\n"
        "| Case | Year | FCF |\n| Downside | 2025 | 29.5 |",
        "DOWNSIDE_DRIVERS",
        interest=38,
        fcf=14,
    )
    assert report["S6_rows_compared"] == 2
    assert report["S6_forecast_mismatches"] == {
        "DOWNSIDE_DRIVERS fcf FY2025": {"handoff": 29.5, "python": 14}
    }


@pytest.mark.parametrize("case", ["DOWNSIDE", "DOWNSIDE_DRIVERS"])
def test_split_downside_and_drivers_tables(run_copy: Path, case: str) -> None:
    year = {
        "year": 2025,
        "ebitda": {"amount": 120},
        "fcf": {"amount": 14},
        "closing_debt": {"amount": 540},
        "total_leverage": {"amount": 3.5},
        "net_leverage": {"amount": 2.9},
    }
    report = _scan_forecast(
        run_copy,
        {case: {"years": [year]}},
        "| Case | Year | EBITDA | FCF |\n"
        "| Downside (CP-2G drivers) | FY2025 | 120 | 29.5 |\n\n"
        "| Case | Year | Closing Debt | Total/net leverage |\n"
        "| Downside stress | FY2025 | 600 | 3.5x / 2.9x |",
    )
    assert report["S6_expected_cells"] == report["S6_rows_compared"] == 5
    assert report["S6_complete"] is True
    assert report["S6_missing_cells"] == report["S6_missing_years"] == []
    fcf_key = "fcf" if case == "DOWNSIDE" else "DOWNSIDE_DRIVERS fcf FY2025"
    debt_key = "closing_debt" if case == "DOWNSIDE" else "DOWNSIDE_DRIVERS closing_debt FY2025"
    assert report["S6_forecast_mismatches"] == {
        fcf_key: {"handoff": 29.5, "python": 14},
        debt_key: {"handoff": 600, "python": 540},
    }


@pytest.mark.parametrize(
    ("header_row", "data_row"),
    [
        ("| Case | Year (FY) | FCF |", "| Downside | FY2025 | 999 |"),
        ("| Model Case | Period (FY) | FCF |", "| Downside | FY2025 | 999 |"),
        ("| Forecast Case | Forecast Year | FCF |", "| Downside | FY2025 | 999 |"),
        ("| Scenario | Forecast Period | FCF |", "| Downside | FY2025 | 999 |"),
        ("| Case / Period | FCF |", "| Downside FY2025 | 999 |"),
        ("| Case / FY | FCF |", "| Downside FY2025 | 999 |"),
        ("| Scenario / Period | FCF |", "| Downside FY2025 | 999 |"),
        ("| Scenario / FY | FCF |", "| Downside FY2025 | 999 |"),
        ("| | Year | FCF |", "| Downside | FY2025 | 999 |"),
    ],
)
def test_expanded_identifier_headers(run_copy: Path, header_row: str, data_row: str) -> None:
    outputs = {"DOWNSIDE": {"years": [{"year": 2025, "fcf": {"amount": 14}}]}}
    report = _scan_forecast(run_copy, outputs, f"{header_row}\n{data_row}")
    assert report["S6_complete"] is True
    assert report["S6_rows_compared"] == 1
    assert report["S6_forecast_mismatches"] == {"fcf": {"handoff": 999, "python": 14}}


@pytest.mark.parametrize(
    "header_row",
    ["| Case | Year | Year | FCF |", "| Case | Year | Year (FY) | FCF |"],
)
def test_duplicate_period_header_rejected(run_copy: Path, header_row: str) -> None:
    outputs = {"DOWNSIDE": {"years": [{"year": 2025, "fcf": {"amount": 14}}]}}
    report = _scan_forecast(
        run_copy, outputs, f"{header_row}\n| Downside | FY2025 | FY2026 | 999 |"
    )
    assert report["S6_rows_compared"] == 0
    assert report["S6_complete"] is False


@pytest.mark.parametrize(
    ("markdown", "expected_compared"),
    [
        ("### Base Case\n| Forecast | EBITDA | FCF |\n| FY2025E | 120 | 14 |", 2),
        ("### Base Case\n| Case / Year | EBITDA | FCF |\n| 2025 | 120 | 14 |", 2),
        ("### Base Case\n| | Year | FCF |\n| | FY2025 | 14 |", 1),
        ("### Base Case\n| Year | Forecast (EBITDA) | FCF |\n| FY2025 | 120 | 14 |", 2),
        ("### Base Case\n| Forecast | EBITDA | FCF |\n| Upside FY2025E | 120 | 14 |", 0),
        ("### Base Case\n| Forecast | EBITDA | FCF |\n| Stress FY2025E | 120 | 14 |", 0),
        ("### Base Case\n| | Revenue | FCF |\n| 2025 | 100 | 14 |", 0),
    ],
)
def test_heading_fallback_pure_year_forecast(
    run_copy: Path, markdown: str, expected_compared: int
) -> None:
    outputs = {
        "REFERENCE": {"years": [{"year": 2025, "ebitda": {"amount": 120}, "fcf": {"amount": 14}}]}
    }
    report = _scan_forecast(run_copy, outputs, markdown)
    assert report["S6_rows_compared"] == expected_compared
    assert report["S6_forecast_mismatches"] == {}


def test_snake_case_headers_and_scenarios(run_copy: Path) -> None:
    outputs = {
        "REFERENCE": {
            "years": [
                {
                    "year": 2025,
                    "closing_debt": {"amount": 500},
                    "closing_cash": {"amount": 80},
                    "total_leverage": {"amount": 3.5},
                    "net_leverage": {"amount": 2.9},
                }
            ]
        },
        "DOWNSIDE": {
            "years": [
                {
                    "year": 2025,
                    "closing_debt": {"amount": 540},
                    "closing_cash": {"amount": 45},
                    "total_leverage": {"amount": 4.5},
                    "net_leverage": {"amount": 4.1},
                }
            ]
        },
    }
    report = _scan_forecast(
        run_copy,
        outputs,
        "| Case | fiscal_year | closing_debt | closing_cash | total_leverage | net_leverage |\n"
        "| Base_Case | 2025 | 500 | 80 | _3.5x_ | 2.9x |\n"
        "| Downside_Stress | 2025 | 540 | 45 | 4.5x | 4.1x |",
    )
    assert report["S6_expected_cells"] == report["S6_rows_compared"] == 8
    assert report["S6_complete"] is True
    assert report["S6_forecast_mismatches"] == {}


@pytest.mark.parametrize("heading", ["### Base vs Downside_Drivers", "### Base vs DownsideDrivers"])
def test_ambiguous_snake_or_joined_drivers_heading(run_copy: Path, heading: str) -> None:
    outputs = {"REFERENCE": {"years": [{"year": 2025, "fcf": {"amount": 14}}]}}
    report = _scan_forecast(run_copy, outputs, f"{heading}\n| Year | FCF |\n| 2025 | 14 |")
    assert report["S6_rows_compared"] == 0


@pytest.mark.parametrize(
    "header",
    ["Closing Cash Flows", "Ending Cash Flows", "Total Cash Flows", "total_cash_flows"],
)
def test_plural_cash_flows_is_not_cash(run_copy: Path, header: str) -> None:
    outputs = {"REFERENCE": {"years": [{"year": 2025, "closing_cash": {"amount": 14}}]}}
    report = _scan_forecast(run_copy, outputs, f"| Case | Year | {header} |\n| Base | 2025 | 14 |")
    assert report["S6_rows_compared"] == 0


@pytest.mark.parametrize(
    ("header", "period"),
    [
        ("Case/Year", "H1 FY2025"),
        ("Case + Year", "H2 2025E"),
        ("Case/Year", "9M FY2025"),
        ("Case + Year", "1H FY2025"),
        ("Case + Year", "YTD FY2025"),
    ],
)
def test_combined_nonannual_period(run_copy: Path, header: str, period: str) -> None:
    outputs = {"REFERENCE": {"years": [{"year": 2025, "fcf": {"amount": 10}}]}}
    report = _scan_forecast(run_copy, outputs, f"| {header} | FCF |\n| Base {period} | 10 |")
    assert report["S6_rows_compared"] == 0
    assert report["S6_complete"] is False


def test_empty_trailing_notes_preserve_conflicting_fcf(run_copy: Path) -> None:
    outputs = {"REFERENCE": {"years": [{"year": 2025, "fcf": {"amount": 10}}]}}
    report = _scan_forecast(
        run_copy,
        outputs,
        "| Case | Year | FCF | Notes |\n| Base | FY2025 | 10.0 | ok |\n| Base | FY2025 | 55.0 ||",
    )
    assert report["S6_forecast_mismatches"] == {
        "REFERENCE fcf FY2025": {"handoff": 55.0, "python": 10.0}
    }


@pytest.mark.parametrize(
    "markdown",
    [
        "| FCF | Scenario + Period (forecast) |\n| 10 | Base FY2025 |",
        "### Base Case\n| Case + Year | FCF |\n| FY2025 | 10 |",
    ],
)
def test_combined_plus_header(run_copy: Path, markdown: str) -> None:
    outputs = {"REFERENCE": {"years": [{"year": 2025, "fcf": {"amount": 10}}]}}
    assert _scan_forecast(run_copy, outputs, markdown)["S6_complete"] is True


def test_plus_metric_headers_are_not_leverage_ratios(run_copy: Path) -> None:
    report = _annual_scan(
        run_copy,
        "| Case + Year | Debt + EBITDA | Net Debt + EBITDA | FCF |\n"
        "| Base FY2025 | 3.5x | 2.9x | 14 |",
        total_leverage=3.5,
        net_leverage=2.9,
        fcf=14,
    )
    assert report["S6_rows_compared"] == 1
    assert set(report["S6_missing_cells"]) == {
        "REFERENCE FY2025 total_leverage",
        "REFERENCE FY2025 net_leverage",
    }


@pytest.mark.parametrize(
    ("pair", "metric"),
    [
        ("999 / N/A", "closing_debt"),
        ("N/A / 999", "closing_cash"),
        ("999/N/A", "closing_debt"),
        ("N/A/999", "closing_cash"),
        ("999/n/a", "closing_debt"),
    ],
)
def test_partial_pair_preserves_duplicate_mismatch(run_copy: Path, pair: str, metric: str) -> None:
    report = _annual_scan(
        run_copy,
        "| Case | Year | Debt / Cash |\n"
        "| Base | 2025 | 500/80 |\n"
        "| Base | 2025 | N/A / 80 |\n"
        f"| Base | 2025 | {pair} |",
        closing_debt=500,
        closing_cash=80,
    )
    assert report["S6_complete"] is True
    assert report["S6_forecast_mismatches"] == {
        f"REFERENCE {metric} FY2025": {
            "handoff": 999,
            "python": 500 if metric == "closing_debt" else 80,
        }
    }


def test_numeric_plus_metrics_do_not_override_amounts(run_copy: Path) -> None:
    report = _annual_scan(
        run_copy,
        "| Case + Year | EBITDA | Interest | Closing Cash | Debt + EBITDA | Net Debt + EBITDA |"
        " Cash + Revolver | EBITDA + Interest |\n"
        "| Base FY2025E | 300 | 30 | 80 | 800 | 720 | 100 | 330 |",
        ebitda=300,
        interest=30,
        closing_cash=80,
    )
    assert report["S6_complete"] is True
    assert report["S6_forecast_mismatches"] == {}


@pytest.mark.parametrize(
    "period",
    [
        "Q1",
        "Q2",
        "Q3",
        "Q4",
        "1Q",
        "2Q",
        "3Q",
        "4Q",
        "H1",
        "H2",
        "1H",
        "2H",
        "3M",
        "6M",
        "9M",
        "YTD",
        "TTM",
        "LTM",
        "Quarterly",
    ],
)
@pytest.mark.parametrize("explicit_case", [False, True])
def test_nonannual_heading_skips_table(run_copy: Path, period: str, explicit_case: bool) -> None:
    table = (
        "| Case | Year | FCF |\n| Base | 2025 | 99 |"
        if explicit_case
        else "| Year | FCF |\n| FY2025E | 14 |"
    )
    report = _annual_scan(run_copy, f"### Base case {period}\n{table}", fcf=14)
    assert report["S6_forecast_mismatches"] == {}
    assert report["S6_rows_compared"] == 0
    assert report["S6_complete"] is False


@pytest.mark.parametrize("years", ["FY2024E", "FY2024E FY2025E"])
def test_conflicting_scenario_years(run_copy: Path, years: str) -> None:
    report = _annual_scan(
        run_copy, f"| Case + Year | Year | FCF |\n| Base {years} | 2025 | 14 |", fcf=14
    )
    assert report["S6_rows_compared"] == 0
    assert report["S6_complete"] is False


@pytest.mark.parametrize(
    "note", ["shock on base drivers", "vs base", "from base", "on base drivers"]
)
def test_downside_annotation_preserves_duplicate_mismatch(run_copy: Path, note: str) -> None:
    report = _annual_scan(
        run_copy,
        "| Case + Year | FCF |\n"
        "| Downside FY2025E | 14 |\n"
        f"| Downside stress ({note}) FY2025E | 99 |",
        case="DOWNSIDE",
        fcf=14,
    )
    assert report["S6_complete"] is True
    assert report["S6_forecast_mismatches"] == {"fcf": {"handoff": 99, "python": 14}}


@pytest.mark.parametrize("label", ["Base vs Downside", "Downside vs Base"])
def test_case_comparison_is_ambiguous(run_copy: Path, label: str) -> None:
    report = _annual_scan(
        run_copy, f"### {label}\n| Year | FCF |\n| 2025 | 14 |", case="DOWNSIDE", fcf=14
    )
    assert report["S6_rows_compared"] == 0


def test_s6_omits_cp2g_when_manifest_excludes_cp2g(run_copy: Path) -> None:
    (run_copy / "deliveries/d1/CP-2G.md").unlink()
    (run_copy / "workflow.json").write_text(
        json.dumps({"instructions": {"CP-0": {"path": "x"}, "CP-1": {"path": "y"}}}),
        encoding="utf-8",
    )

    report = SCAN.scan_run(run_copy)
    assert "CP-2G" not in report
    assert not report.get("read_errors")

    (run_copy / "deliveries/d1/forecast_exact.json").unlink()
    empty_delivery_report = SCAN.scan_run(run_copy)
    assert "CP-2G" not in empty_delivery_report
    assert not empty_delivery_report.get("read_errors")


def test_s6_flags_cp2g_when_manifest_includes_cp2g_and_handoff_missing(run_copy: Path) -> None:
    (run_copy / "deliveries/d1/CP-2G.md").unlink()
    (run_copy / "workflow.json").write_text(
        json.dumps({"instructions": {"CP-0": {"path": "x"}, "CP-2G": {"path": "y"}}}),
        encoding="utf-8",
    )

    report = SCAN.scan_run(run_copy)
    assert "CP-2G" in report
    assert report["CP-2G"]["S6_complete"] is False


def test_s6_fails_closed_on_dangling_cp2g_symlink(run_copy: Path) -> None:
    cp2g = run_copy / "deliveries/d1/CP-2G.md"
    cp2g.unlink()
    cp2g.symlink_to("missing.md")
    (run_copy / "workflow.json").write_text(
        json.dumps({"instructions": {"CP-0": {"path": "x"}, "CP-1": {"path": "y"}}}),
        encoding="utf-8",
    )

    report = SCAN.scan_run(run_copy)
    assert "CP-2G" in report
    assert report["CP-2G"]["S6_complete"] is False


def test_s6_fails_closed_on_corrupt_or_empty_manifest(run_copy: Path) -> None:
    (run_copy / "deliveries/d1/CP-2G.md").unlink()
    workflow = run_copy / "workflow.json"
    workflow.write_text("{corrupt", encoding="utf-8")

    corrupt_report = SCAN.scan_run(run_copy)
    assert "CP-2G" in corrupt_report
    assert corrupt_report["CP-2G"]["S6_complete"] is False
    assert [err["path"] for err in corrupt_report["read_errors"]] == [str(workflow)]

    workflow.write_text(json.dumps({"instructions": {}}), encoding="utf-8")
    empty_report = SCAN.scan_run(run_copy)
    assert "CP-2G" in empty_report
    assert empty_report["CP-2G"]["S6_complete"] is False
    assert not empty_report.get("read_errors")


def test_s6_classifies_post_interest_fcf_and_rejects_unlevered_or_non_interest_labels(
    run_copy: Path,
) -> None:
    cases = [
        ("Post-interest FCF (USD m)", "fcf"),
        ("FCF after interest", "fcf"),
        ("Free cash flow after interest", "fcf"),
        ("FCF (USD m)", "fcf"),
        ("Pre-interest FCF", None),
        ("FCF before interest", None),
        ("Ex-interest FCF", None),
        ("Unlevered FCF", None),
        ("Cash flow after interest", None),
        ("Non-interest expense", None),
        ("EBITDA before interest", "ebitda"),
        ("Interest (USD m)", "interest"),
        ("Cash interest", "interest"),
        ("Interest paid", "interest"),
        ("Interest expense", "interest"),
        ("Net interest", "interest"),
        ("EBITDA / Cash Interest", "coverage"),
    ]
    for label, expected in cases:
        assert SCAN._forecast_kind(label) == expected, label

    delivery = run_copy / "deliveries/d1"
    outputs = {
        "REFERENCE": {
            "years": [{"year": 2025, "interest": {"amount": 38.0}, "fcf": {"amount": 14.5}}]
        }
    }
    (delivery / "forecast_exact.json").write_text(
        json.dumps({"outputs": outputs}), encoding="utf-8"
    )
    (delivery / "CP-2G.md").write_text(
        "### Forward credit path\n"
        "| Case | Year | Post-interest FCF (USD m) |\n"
        "| --- | --- | ---: |\n"
        "| Base | FY2025E | 14.5 |\n\n"
        "#### T2H.5 Debt and interest\n"
        "| Case | Year | Interest (USD m) |\n"
        "| --- | --- | ---: |\n"
        "| Base | FY2025E | 38.0 |\n",
        encoding="utf-8",
    )
    clean_report = SCAN.scan_run(run_copy)["CP-2G"]
    assert clean_report["S6_rows_compared"] == 2
    assert clean_report["S6_forecast_mismatches"] == {}

    (delivery / "CP-2G.md").write_text(
        "### Forward credit path\n"
        "| Case | Year | Post-interest FCF (USD m) |\n"
        "| --- | --- | ---: |\n"
        "| Base | FY2025E | 14.5 |\n\n"
        "#### T2H.5 Debt and interest\n"
        "| Case | Year | Interest (USD m) |\n"
        "| --- | --- | ---: |\n"
        "| Base | FY2025E | 99.0 |\n",
        encoding="utf-8",
    )
    mismatch_report = SCAN.scan_run(run_copy)["CP-2G"]
    assert mismatch_report["S6_forecast_mismatches"] == {
        "REFERENCE interest FY2025": {"handoff": 99.0, "python": 38.0}
    }
