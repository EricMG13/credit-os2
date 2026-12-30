"""Deterministic unit tests for `tools/offline_issuer_loop.py`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tools import offline_issuer_loop as oil


def _wj(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")


def _clean_scan(*, s2: dict[str, int] | None = None, errs: int = 0) -> dict[str, Any]:
    cp1: dict[str, Any] = {
        "S1_search_no_hits_indicative": 0, "S2_required_upstreams_missing_from_basis": s2 or {},
        "S3_method_checks": {"agreed_by_value": 1, "not_checked": 0, "not_calculable": 0},
        "S4_compaction_or_near_limit_events": 0, "S5_not_supplied_indicative": 0,
        "S5_not_supplied_with_input_indicative": 0,
    }
    bad = [{"path": "x", "reason": "bad"} for _ in range(errs)]
    return {"CP-1": cp1, **({"read_errors": bad} if bad else {})}


def _make_run(
    root: Path, *, complete: bool = True, unplaced: int = 0,
    scan: dict[str, Any] | None = None, issues: list[str] | None = None,
) -> Path:
    rd, ld = root / "run", root / "run-logs"
    ld.mkdir(parents=True, exist_ok=True)
    _wj(rd / "workflow.json", {
        "selection": "preset", "preset_requested_modules": ["CP-0", "CP-1"],
        "instructions": {"CP-0": "instructions/CP-0.md", "CP-1": "instructions/CP-1.md"},
    })
    if complete:
        _wj(rd / "completed-abc.json", {"modules": {"CP-0": "ok", "CP-1": "ok"}})
    _wj(rd / "deliveries/d1/delivery.json", {"kind": "test"})
    _wj(rd / "deliveries/d1/report-view.json", {"blocks": [{}], "unplaced": [{}] * unplaced})
    fp = rd / "requests/CP-1" / ("a" * 64)
    fp.mkdir(parents=True, exist_ok=True)
    for idx, iss in ([(1, issues or [])] + ([(2, [])] if issues else [])):
        (fp / f"{idx}.response.md").write_text("# CP-1\n", encoding="utf-8")
        _wj(fp / f"{idx}.review.json", {"issues": iss})
    rows = [{"module": "CP-1", "attempt": 1, "wall_seconds": 10.0, "exit": 0}]
    if issues:
        rows.append({"module": "CP-1", "attempt": 2, "wall_seconds": 6.0, "retry": True})
    (ld / "driver-log.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", "utf-8")
    _wj(rd / "signature-scan.json", scan if scan is not None else _clean_scan())
    return rd


def test_classify_issue_precedence() -> None:
    cases = (
        ("## Sources missing", "sources_provenance"), ("Source x not in y", "sources_provenance"),
        ("FORECAST INPUTS bad", "forecast_inputs"), ("Lead > 40 words", "lead_format_or_figure"),
        ("### Coverage Data: write unit as m", "coverage_unit_label"),
        ("Markdown table bad", "markdown_table"), ("Fidelity check", "fidelity_figure"),
        ("Basis line omits", "basis_line"), ("Other quirk", "other"),
    )
    assert all(oil.classify_issue(t) == e for t, e in cases)


def test_summarize_second_reading_cross_checks_and_noise(tmp_path: Path) -> None:
    assert oil.summarize_second_reading(None) == {"status": "not_provided"}
    assert oil.summarize_second_reading(tmp_path / "missing") == {"status": "missing"}
    pack = tmp_path / "pack"
    _wj(pack / "second-reading.json", {"schema": "second-reading/1", "sources": [
        {"source_id": "p1", "not_read": [{"locator": "page:4"}], "pages": [
            {"locator": "page:1", "parser_empty": True, "ocr_only": {"0.0.0.0": 2, "000": 1}},
            {"locator": "page:2", "parser_empty": True, "ocr_only": {"0.00": 1}},
            {"locator": "page:3", "parser_empty": True, "ocr_only": {"42.5": 1}},
        ]},
        {"source_id": "p2", "pages": [], "not_read": [], "not_checked": "unreadable"},
    ]})
    unv = oil.summarize_second_reading(pack)
    assert (unv["parser_empty_unrecovered_with_ocr_figures"], unv["not_read_pages"]) == (0, 1)
    assert (unv["parser_empty_ocr_unverified"], unv["noise_filtered_figures"]) == (2, 2)
    assert unv["not_checked_sources"] == 1
    _wj(pack / "pack.json", {"sources": [{"source_id": "p1", "coverage": [
        {"locator": "page:2", "limitation": f"{oil.OCR_MARK} (eng)"},
    ]}]})
    chk = oil.summarize_second_reading(pack)
    assert (chk["fallback_ocr_pages"], chk["parser_empty_ocr_unverified"]) == (1, 0)
    assert chk["parser_empty_unrecovered_with_ocr_figures"] == 1


def test_parse_signature_scan_s2_len_and_cp2g() -> None:
    absent = oil.parse_signature_scan(_clean_scan(s2={"CP-0": 0, "CP-1A": 0}, errs=2))
    assert (absent["S2_missing_upstreams"], absent["read_errors_count"]) == (2, 2)
    assert not absent["S6_present"] and absent["S6_mismatch_count"] == 0
    cp2g = {
        "S2_required_upstreams_missing_from_basis": {}, "S6_testable": True, "S6_complete": False,
        "S6_rows_compared": 4, "S6_expected_cells": 6,
        "S6_forecast_mismatches": {"REFERENCE ebitda": {"handoff": 10.0, "python": 12.0}},
    }
    p = oil.parse_signature_scan({**_clean_scan(), "CP-2G": cp2g})
    assert p["S6_present"] and (p["S6_mismatch_count"], p["S6_rows_compared"]) == (1, 4)


def test_read_requests_ignores_depth_pushback_and_bool_timestamps(tmp_path: Path) -> None:
    rd = _make_run(tmp_path)
    _wj(rd / "requests/CP-1" / ("a" * 64) / "depth_pushback.review.json",
        {"issues": ["depth pushback note"]})
    (tmp_path / "run-logs" / "driver-log.jsonl").write_text(
        json.dumps({"attempt": 1, "wall_seconds": True, "started_at_seconds": False}) + "\n",
        encoding="utf-8",
    )
    scored = oil.score_run(oil.ScoreSpec("acme", rd, tmp_path / "run-logs"))
    assert (scored["expected_modules"], scored["first_pass_count"]) == (2, 1)
    assert (scored["issue_counts"], scored["driver"]["wall_seconds"]) == ({}, 0.0)
    explicit = {"selection": "explicit", "preset_requested_modules": ["CP-0", "CP-1", "CP-2"],
                "instructions": {"CP-0": "a.md"}}
    assert oil._expected_modules(explicit) == 1


def test_score_end_to_end_clean_and_regressions(tmp_path: Path) -> None:
    base, cand = _make_run(tmp_path / "b", issues=["Basis line"]), _make_run(tmp_path / "c")
    m_path, out_dir = tmp_path / "manifest.json", tmp_path / "out"
    _wj(m_path, {"schema": oil.MANIFEST_SCHEMA, "issuers": [
        {"issuer_id": "acme", "baseline_run_dir": str(base), "existing_run_dir": str(cand)},
    ]})
    assert oil.main(["score", "--manifest", str(m_path), "--out", str(out_dir)]) == 0
    card = json.loads((out_dir / "scorecard.json").read_text(encoding="utf-8"))
    iss0 = card["issuers"][0]
    assert (card["total_regressions"], iss0["candidate"]["expected_modules"]) == (0, 2)
    assert iss0["deltas"]["first_pass_rate_delta"] == 1.0
    md = (out_dir / "scorecard.md").read_text(encoding="utf-8")
    assert "Rule Calibration Triage" in md and "owner ruling" in md and "| n/a |" in md

    sr_bad = tmp_path / "sr-bad"
    pg = {"locator": "p:1", "parser_empty": True, "ocr_only": {"9": 1}}
    _wj(sr_bad / "second-reading.json", {"sources": [{"source_id": "p", "pages": [pg]}]})
    _wj(sr_bad / "pack.json", {"sources": [{"source_id": "p", "coverage": []}]})
    mm = {"S6_testable": True, "S6_complete": True, "S6_forecast_mismatches": {"k": {"h": 1}}}
    inc = {"S6_testable": True, "S6_complete": False, "S6_forecast_mismatches": {}}
    for idx, (kw, sr) in enumerate([
        ({"complete": False}, None), ({"scan": _clean_scan(s2={"CP-0": 0})}, None),
        ({"scan": {**_clean_scan(), "CP-2G": mm}}, None), ({"unplaced": 1}, None),
        ({"scan": {**_clean_scan(), "CP-2G": inc}}, None),
        ({"scan": _clean_scan(errs=1)}, None), ({}, sr_bad),
    ]):
        row: dict[str, Any] = {
            "issuer_id": "acme", "existing_run_dir": str(_make_run(tmp_path / f"b{idx}", **kw)),
            **({"second_reading_dir": str(sr)} if sr else {}),
        }
        _wj(bm := tmp_path / f"m{idx}.json", {"schema": oil.MANIFEST_SCHEMA, "issuers": [row]})
        assert oil.main(["score", "--manifest", str(bm), "--out", str(tmp_path / f"o{idx}")]) == 1


def test_sanitized_env_and_dry_run(tmp_path: Path, monkeypatch: Any, capsys: Any) -> None:
    extra = ("OPENROUTER_API_KEY", "CREDIT_OS_SEARCH_API_KEY", "OPENFIGI_API_KEY")
    for key in (*oil.PROVIDER_KEYS, *extra):
        monkeypatch.setenv(key, "secret-token")
    monkeypatch.setenv("CODEX_HOME", "/tmp/codex-home")
    monkeypatch.setenv("CREDIT_OS_OCR_TESSERACT", "/usr/bin/tesseract")
    env = oil.sanitized_env()
    assert all(k not in env for k in (*oil.PROVIDER_KEYS, *extra))
    assert (env["CODEX_HOME"], env["CREDIT_OS_OCR_TESSERACT"]) == (
        "/tmp/codex-home", "/usr/bin/tesseract"
    )
    (ctx := tmp_path / "context.json").write_text("{}", encoding="utf-8")
    p_dir, t_dir = tmp_path / "pdf_src", tmp_path / "txt_src"
    for d, fn, b in ((p_dir, "f.pdf", b"%PDF-1.4\n"), (t_dir, "n.txt", b"text")):
        d.mkdir()
        (d / fn).write_bytes(b)
    _wj(m := tmp_path / "m.json", {"schema": oil.MANIFEST_SCHEMA, "issuers": [
        {"issuer_id": "czr", "context_path": str(ctx), "sources_dir": str(p_dir)},
        {"issuer_id": "txt", "context_path": str(ctx), "sources_dir": str(t_dir)},
    ]})
    cycle = tmp_path / "cycle"
    assert oil.main(["run", "--manifest", str(m), "--out", str(cycle), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "czr: has_pdfs=True second_reading=True" in out and "--live" not in out
    assert "txt: has_pdfs=False second_reading=False" in out and "--tier default" in out
    assert oil.main(["run", "--manifest", str(m), "--out", str(cycle),
                     "--second-reading", "on", "--dry-run"]) == 0
    assert "txt: has_pdfs=False second_reading=False" in capsys.readouterr().out
    (cycle / "czr").mkdir(parents=True)
    assert oil.main(["run", "--manifest", str(m), "--out", str(cycle), "--dry-run"]) == 2
