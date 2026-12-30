"""Deterministic unit tests for `tools/offline_issuer_loop.py`."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tools import offline_issuer_loop as oil


def _wj(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")


def _sc(m: Path, out: Path) -> int:
    return oil.main(["score", "--manifest", str(m), "--out", str(out), "--allow-cached-scan"])


def _clean_scan(*, s2: dict[str, int] | None = None, errs: int = 0) -> dict[str, Any]:
    cp1 = {"S2_required_upstreams_missing_from_basis": s2 or {}}
    bad = [{"path": "x", "reason": "bad"} for _ in range(errs)]
    return {"CP-1": cp1, **({"read_errors": bad} if bad else {})}


def _make_run(
    root: Path,
    *,
    complete: bool = True,
    unplaced: int = 0,
    scan: dict[str, Any] | None = None,
    issues: list[str] | None = None,
) -> Path:
    rd, ld = root / "run", root / "run-logs"
    ld.mkdir(parents=True, exist_ok=True)
    _wj(rd / "workflow.json", {"selection": "preset", "preset_requested_modules": ["CP-0", "CP-1"]})
    if complete:
        _wj(rd / "completed-a.json", {"kind": oil.DELIVERY_KIND, "modules": {"CP-0": 1, "CP-1": 1}})
    _wj(rd / "deliveries/d1/report-view.json", {"blocks": [{}], "unplaced": [{}] * unplaced})
    fp = rd / "requests/CP-1" / ("a" * 64)
    fp.mkdir(parents=True, exist_ok=True)
    for idx, iss in [(1, issues or [])] + ([(2, [])] if issues else []):
        (fp / f"{idx}.response.md").write_text("# CP-1\n", encoding="utf-8")
        _wj(fp / f"{idx}.review.json", {"issues": iss})
    rows = [{"module": "CP-1", "attempt": 1, "wall_seconds": 10.0, "exit": 0}]
    if issues:
        rows.append({"module": "CP-1", "attempt": 2, "wall_seconds": 6.0, "retry": True})
    (ld / "driver-log.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", "utf-8")
    _wj(rd / "signature-scan.json", scan if scan is not None else _clean_scan())
    return rd


def test_classify_issue_precedence() -> None:
    raw = (
        "## Sources missing=sources_provenance|Source x not in y=sources_provenance|"
        + "FORECAST INPUTS bad=forecast_inputs|Lead > 40 words=lead_format_or_figure|"
        + "### Coverage Data: write unit as m=coverage_unit_label|"
        + "Markdown table bad=markdown_table|Fidelity check=fidelity_figure|"
        + "Basis line omits=basis_line|Other quirk=other"
    )
    assert all(oil.classify_issue(t) == e for t, e in (x.split("=") for x in raw.split("|")))


def test_summarize_second_reading_cross_checks_and_noise(tmp_path: Path) -> None:
    assert oil.summarize_second_reading(None) == {"status": "not_provided"}
    assert oil.summarize_second_reading(tmp_path / "missing") == {"status": "missing"}
    pack = tmp_path / "pack"
    pages = [
        {"locator": "page:1", "parser_empty": True, "ocr_only": {"0.0.0.0": 2, "000": 1}},
        {"locator": "page:2", "parser_empty": True, "ocr_only": {"0.00": 1}},
        {"locator": "page:3", "parser_empty": True, "ocr_only": {"42.5": 1}},
    ]
    s1 = {"source_id": "p1", "not_read": [{"locator": "page:4"}], "pages": pages}
    s2 = {"source_id": "p2", "pages": [], "not_read": [], "not_checked": "unreadable"}
    _wj(pack / "second-reading.json", {"sources": [s1, s2]})
    unv = oil.summarize_second_reading(pack)
    assert (unv["parser_empty_unrecovered_with_ocr_figures"], unv["not_read_pages"]) == (0, 1)
    assert (unv["parser_empty_ocr_unverified"], unv["noise_filtered_figures"]) == (2, 2)
    assert unv["not_checked_sources"] == 1
    cov = [{"locator": "page:2", "limitation": oil.OCR_MARK}]
    _wj(pack / "pack.json", {"sources": [{"source_id": "p1", "coverage": cov}]})
    chk = oil.summarize_second_reading(pack)
    assert chk["fallback_ocr_pages"] == 1 and chk["parser_empty_ocr_unverified"] == 0
    assert chk["parser_empty_unrecovered_with_ocr_figures"] == 1


def test_parse_signature_scan_and_malformed_s6() -> None:
    absent = oil.parse_signature_scan(_clean_scan(s2={"CP-0": 0, "CP-1A": 0}, errs=2))
    assert (absent["S2_missing_upstreams"], absent["read_errors_count"]) == (2, 2)
    assert not absent["S6_present"] and absent["S6_mismatch_count"] == 0
    cp2g: dict[str, Any] = {"S6_testable": True, "S6_complete": False, "S6_rows_compared": 4}
    cp2g["S6_forecast_mismatches"] = {"REFERENCE ebitda": {"handoff": 10.0, "python": 12.0}}
    p = oil.parse_signature_scan({**_clean_scan(), "CP-2G": cp2g})
    assert p["S6_present"] and (p["S6_mismatch_count"], p["S6_rows_compared"]) == (1, 4)
    mal = oil.parse_signature_scan({**_clean_scan(), "CP-2G": {"S6_forecast_mismatches": []}})
    assert mal["S6_mismatch_count"] == -1


def test_completion_kind_module_count_and_fresh_scan(tmp_path: Path, monkeypatch: Any) -> None:
    rd = _make_run(tmp_path)
    _wj(rd / "requests/CP-1" / ("a" * 64) / "depth_pushback.review.json", {"issues": ["note"]})
    dl = json.dumps({"attempt": 1, "wall_seconds": True, "started_at_seconds": False})
    (tmp_path / "run-logs/driver-log.jsonl").write_text(dl + "\n", encoding="utf-8")
    scored = oil.score_run(oil.ScoreSpec("acme", rd, tmp_path / "run-logs", allow_cached_scan=True))
    assert (scored["expected_modules"], scored["complete"]) == (2, True)
    assert (scored["first_pass_count"], scored["driver"]["wall_seconds"]) == (1, 0.0)
    assert oil._expected_modules({"selection": "explicit", "instructions": {"CP-0": "a.md"}}) == 1
    _wj(rd / "completed-a.json", {"kind": oil.DELIVERY_KIND, "modules": {"CP-0": 1}})
    _wj(rd / "completed-b.json", {"kind": "cpos-deliverable-comparison/1", "modules": {"a": 1}})
    (rd / "completed-c.json").write_text("{bad", encoding="utf-8")
    os.utime(rd / "completed-b.json", (2_000_000, 2_000_000))
    partial = oil.score_run(oil.ScoreSpec("acme", rd, scan_json=rd / "signature-scan.json"))
    assert not partial["complete"] and partial["completed_modules"] == 1
    _wj(rd / "signature-scan.json", _clean_scan(s2={"CP-0": 1}))
    called: list[list[str]] = []

    def fake_cap(cmd: list[str], env: Any = None, cwd: Any = None) -> Any:
        called.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, json.dumps(_clean_scan()), "")

    monkeypatch.setattr(oil, "_run_cap", fake_cap)
    fresh = oil.score_run(oil.ScoreSpec("acme", rd))
    assert called and fresh["signature"]["S2_missing_upstreams"] == 0


def test_score_regressions_and_markdown_d1119(tmp_path: Path) -> None:
    base, cand = _make_run(tmp_path / "b", issues=["Basis line"]), _make_run(tmp_path / "c")
    m_path, out_dir, sr_dir = tmp_path / "manifest.json", tmp_path / "out", tmp_path / "sr"
    unv_pg = [{"locator": "p:1", "parser_empty": True, "ocr_only": {"9": 1}}]
    _wj(sr_dir / "second-reading.json", {"sources": [{"source_id": "p", "pages": unv_pg}]})
    iss = {"issuer_id": "acme", "baseline_run_dir": str(base), "existing_run_dir": str(cand)}
    iss["second_reading_dir"] = str(sr_dir)
    _wj(m_path, {"schema": oil.MANIFEST_SCHEMA, "issuers": [iss]})
    assert _sc(m_path, out_dir) == 0
    card = json.loads((out_dir / "scorecard.json").read_text(encoding="utf-8"))
    assert card["issuers"][0]["deltas"]["first_pass_rate_delta"] == 1.0
    md = (out_dir / "scorecard.md").read_text(encoding="utf-8")
    assert "| 0 (1 unv) |" in md and "D1119_unv=1" in md and "D1119_missing=0" in md

    _wj(sr_dir / "pack.json", {"sources": [{"source_id": "p", "coverage": []}]})
    (sr_miss := tmp_path / "sr-miss").mkdir()
    s6_zero = {"S6_testable": False, "S6_complete": False, "S6_expected_cells": 4}
    s6_bad = {"S6_testable": True, "S6_complete": True, "S6_forecast_mismatches": []}
    cases = [
        ({"complete": False}, None),
        ({"scan": _clean_scan(s2={"CP-0": 0})}, None),
        ({"scan": {**_clean_scan(), "CP-2G": s6_zero}}, None),
        ({"scan": {**_clean_scan(), "CP-2G": s6_bad}}, None),
        ({"unplaced": 1}, None),
        ({"scan": _clean_scan(errs=1)}, None),
        ({}, sr_dir),
        ({}, sr_miss),
    ]
    for idx, (kw, sr) in enumerate(cases):
        row = {"issuer_id": "acme", "existing_run_dir": str(_make_run(tmp_path / f"b{idx}", **kw))}
        if sr:
            row["second_reading_dir"] = str(sr)
        _wj(bm := tmp_path / f"m{idx}.json", {"schema": oil.MANIFEST_SCHEMA, "issuers": [row]})
        assert _sc(bm, out_i := tmp_path / f"o{idx}") == 1
        if sr is sr_miss:
            assert "| missing |" in (out_i / "scorecard.md").read_text(encoding="utf-8")


def test_manifest_validation_collisions_and_symlinks(tmp_path: Path, monkeypatch: Any) -> None:
    for key in oil.PROVIDER_KEYS:
        monkeypatch.setenv(key, "secret-token")
    assert all(k not in oil.sanitized_env() for k in oil.PROVIDER_KEYS)
    (ctx := tmp_path / "ctx.json").write_text("{}", encoding="utf-8")
    (src := tmp_path / "src").mkdir()
    (src / "f.pdf").write_bytes(b"%PDF-1.4\n")
    for bad in (["not-a-dict"], [{"issuer_id": "../evil"}], [{"issuer_id": "a"}] * 2):
        _wj(bm := tmp_path / "bad.json", {"schema": oil.MANIFEST_SCHEMA, "issuers": bad})
        with pytest.raises((TypeError, ValueError)):
            oil.load_manifest(bm)
    iss_ok = {"issuer_id": "czr", "context_path": str(ctx), "sources_dir": str(src)}
    _wj(m := tmp_path / "m.json", {"schema": oil.MANIFEST_SCHEMA, "issuers": [iss_ok]})
    cycle = tmp_path / "cycle"
    assert oil.main(["run", "--manifest", str(m), "--out", str(cycle), "--dry-run"]) == 0
    (cycle / "czr-logs").mkdir(parents=True)
    assert oil.main(["run", "--manifest", str(m), "--out", str(cycle), "--dry-run"]) == 2
    (cycle / "czr-logs").rmdir()
    (cycle / "czr-signature-scan.json").symlink_to(tmp_path / "dangling")
    assert oil.main(["run", "--manifest", str(m), "--out", str(cycle), "--dry-run"]) == 2
    (cycle / "scorecard.md").symlink_to(tmp_path / "dangling-md")
    sm_row = {"issuer_id": "czr", "existing_run_dir": str(_make_run(tmp_path / "r"))}
    _wj(sm := tmp_path / "sm.json", {"schema": oil.MANIFEST_SCHEMA, "issuers": [sm_row]})
    assert _sc(sm, cycle) == 2
