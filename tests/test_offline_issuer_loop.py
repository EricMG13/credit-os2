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
        "Leadership.pdf page 1 was read by OCR; Basis line and Source missing=ocr_citation|"
        + "CP-1A `### Coverage data` missing `ownership type` and Source=cp1a_coverage_fields|"
        + "CP-1A `largest segment's share of revenue` missing=cp1a_coverage_fields|"
        + "CP-3 `### Descriptive peer and benchmark evidence`: Source missing=cp3_peer_table|"
        + "## Sources missing=sources_provenance|Source x not in y=sources_provenance|"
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


def _setup_loop_manifest(tmp_path: Path) -> Path:
    (ctx := tmp_path / "ctx.json").write_text("{}", encoding="utf-8")
    (src1 := tmp_path / "src1").mkdir()
    (src1 / "doc.pdf").write_bytes(b"%PDF-1.4\n")
    (src2 := tmp_path / "src2").mkdir()
    (src2 / "note.txt").write_text("text\n", encoding="utf-8")
    iss1 = {"issuer_id": "iss1", "context_path": str(ctx), "sources_dir": str(src1)}
    iss2 = {"issuer_id": "iss2", "context_path": str(ctx), "sources_dir": str(src2)}
    _wj(m := tmp_path / "loop.json", {"schema": oil.MANIFEST_SCHEMA, "issuers": [iss1, iss2]})
    return m


def _fake_loop_runner(driver_calls: list[list[str]]) -> Any:
    def _arg(cmd: list[str], flag: str) -> Path:
        return Path(cmd[cmd.index(flag) + 1])

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if any("host_codex_driver.py" in part for part in cmd):
            driver_calls.append(cmd)
            rd = _arg(cmd, "--pinned").parent
            _wj(_arg(cmd, "--log-dir") / "driver-log.jsonl", {"attempt": 1, "wall_seconds": 1.0})
            if rd.name == "iss2":
                _wj(rd / "completed-a.json", {"kind": oil.DELIVERY_KIND, "modules": {"CP-1": 1}})
                _wj(rd / "deliveries/d1/report-view.json", {"blocks": [{}], "unplaced": []})
            rc = 1 if rd.name == "iss1" else 0
            return subprocess.CompletedProcess(cmd, rc, "", "driver boom" if rc else "")
        if "deploy_workflow.owners.cpos_launch" in cmd:
            rd = _arg(cmd, "--out")
            _wj(rd / "workflow.json", {"selection": "preset", "preset_requested_modules": ["CP-1"]})
            (rd / "requests" / "CP-1").mkdir(parents=True, exist_ok=True)
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if "rev-parse" in cmd:
            return subprocess.CompletedProcess(cmd, 0, "deadbeef\n", "")
        if any("qa_signature_scan.py" in part for part in cmd):
            if "--json" in cmd and _arg(cmd, "--json").name.startswith("iss1"):
                return subprocess.CompletedProcess(cmd, 2, "", "corrupt partial dir")
            if "--json" in cmd:
                _wj(_arg(cmd, "--json"), _clean_scan())
            return subprocess.CompletedProcess(cmd, 0, json.dumps(_clean_scan()), "")
        if "deploy_workflow.context" in cmd:
            _wj(_arg(cmd, "--destination") / "second-reading.json", {"sources": []})
            return subprocess.CompletedProcess(cmd, 0, "", "")
        raise AssertionError(f"unexpected subprocess command: {cmd}")

    return fake_run


def test_run_default_tier_ultrafast_and_continue_on_error(
    tmp_path: Path, monkeypatch: Any, capsys: Any
) -> None:
    m = _setup_loop_manifest(tmp_path)
    out = tmp_path / "out"
    assert oil.main(["run", "--manifest", str(m), "--out", str(out), "--dry-run"]) == 0
    dry_out = capsys.readouterr().out
    assert "--tier ultrafast" in dry_out

    driver_calls: list[list[str]] = []
    monkeypatch.setattr(oil.subprocess, "run", _fake_loop_runner(driver_calls))
    rc = oil.main(["run", "--manifest", str(m), "--out", str(out)])
    err = capsys.readouterr().err
    assert rc == 1
    assert len(driver_calls) == 2
    assert all(c[c.index("--tier") + 1] == "ultrafast" for c in driver_calls)
    assert "Warning: iss1 failed:" in err and "Warning: partial scan failed for iss1:" in err
    card = json.loads((out / "scorecard.json").read_text(encoding="utf-8"))
    by_id = {row["issuer_id"]: row for row in card["issuers"]}
    assert "host_codex_driver failed for iss1" in by_id["iss1"]["candidate"]["execution_error"]
    assert "qa_signature_scan failed (2)" in by_id["iss1"]["candidate"]["scan_error"]
    assert {"incomplete_run", "execution_error", "signature_scan_failed"} <= set(
        by_id["iss1"]["regressions"]
    )
    assert by_id["iss1"]["candidate"]["second_reading"]["status"] == "checked"
    assert by_id["iss2"]["candidate"]["complete"] is True and by_id["iss2"]["regressions"] == []
    md = (out / "scorecard.md").read_text(encoding="utf-8")
    assert "## Execution Errors" in md and "iss1" in md

    ff_calls: list[list[str]] = []
    out_ff = tmp_path / "out-ff"
    monkeypatch.setattr(oil.subprocess, "run", _fake_loop_runner(ff_calls))
    assert oil.main(["run", "--manifest", str(m), "--out", str(out_ff), "--fail-fast"]) == 2
    assert len(ff_calls) == 1 and not (out_ff / "scorecard.json").exists()


def test_partial_scan_oserror_probe(tmp_path: Path, monkeypatch: Any, capsys: Any) -> None:
    m = _setup_loop_manifest(tmp_path)
    out = tmp_path / "out"
    driver_calls: list[list[str]] = []
    base_runner = _fake_loop_runner(driver_calls)

    def raise_on_scan(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if any("qa_signature_scan.py" in p for p in cmd) and "iss1" in str(cmd):
            raise OSError("spawn failed")
        return base_runner(cmd, **kwargs)

    monkeypatch.setattr(oil.subprocess, "run", raise_on_scan)
    rc = oil.main(["run", "--manifest", str(m), "--out", str(out)])
    assert rc == 1 and len(driver_calls) == 2
    assert "Warning: partial scan failed for iss1: spawn failed" in capsys.readouterr().err
    card = json.loads((out / "scorecard.json").read_text(encoding="utf-8"))
    by_id = {row["issuer_id"]: row for row in card["issuers"]}
    assert {"execution_error", "signature_scan_failed"} <= set(by_id["iss1"]["regressions"])
    assert by_id["iss1"]["candidate"]["scan_error"] == "spawn failed"
    assert by_id["iss2"]["candidate"]["complete"] is True and by_id["iss2"]["regressions"] == []


def test_partial_scan_corrupt_json(tmp_path: Path, monkeypatch: Any) -> None:
    m = _setup_loop_manifest(tmp_path)
    out = tmp_path / "out"
    driver_calls: list[list[str]] = []
    base_runner = _fake_loop_runner(driver_calls)

    def write_corrupt_scan(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if any("qa_signature_scan.py" in p for p in cmd) and "--json" in cmd:
            target = Path(cmd[cmd.index("--json") + 1])
            if target.name.startswith("iss1"):
                target.write_text("{corrupt", encoding="utf-8")
                return subprocess.CompletedProcess(cmd, 0, "", "")
        return base_runner(cmd, **kwargs)

    monkeypatch.setattr(oil.subprocess, "run", write_corrupt_scan)
    rc = oil.main(["run", "--manifest", str(m), "--out", str(out)])
    assert rc == 1 and len(driver_calls) == 2
    card = json.loads((out / "scorecard.json").read_text(encoding="utf-8"))
    by_id = {row["issuer_id"]: row for row in card["issuers"]}
    assert "signature_scan_failed" in by_id["iss1"]["regressions"]
    assert by_id["iss2"]["candidate"]["complete"] is True and by_id["iss2"]["regressions"] == []


def test_format_error_and_partial_scan_symlinks(tmp_path: Path, monkeypatch: Any) -> None:
    assert oil._format_error(OSError()) == "OSError"
    fake_home = tmp_path / "fake-home"
    monkeypatch.setenv("HOME", str(fake_home))
    secret = f"{fake_home}/dir sk-abcdefghij\nnext\tline  " + ("x" * 260)
    formatted = oil._format_error(RuntimeError(secret))
    assert "\n" not in formatted and "sk-abcdefghij" not in formatted
    assert str(fake_home) not in formatted and "~" in formatted and "[REDACTED]" in formatted
    assert len(formatted) == 240 and formatted.endswith("...")

    out = tmp_path / "out"
    (ctx := tmp_path / "ctx.json").write_text("{}", encoding="utf-8")
    (src := tmp_path / "src").mkdir()
    out.mkdir()
    (out / "iss1-signature-scan.json").symlink_to(tmp_path / "target.json")
    ns = oil.argparse.Namespace(out=out, second_reading="off", manifest=tmp_path / "m.json")
    item = {"issuer_id": "iss1", "context_path": str(ctx), "sources_dir": str(src)}
    spec = oil._collect_partial_artifacts(item, ns, {}, RuntimeError("boom"))
    assert spec.scan_json is None and spec.scan_error and "symlink" in spec.scan_error

    (out / "iss1-signature-scan.json").unlink()
    real_run = _make_run(tmp_path / "real-run", issues=["Basis line"])
    (out / "iss1").symlink_to(real_run)
    spec2 = oil._collect_partial_artifacts(item, ns, {}, RuntimeError("boom"))
    assert spec2.scan_json is None and spec2.scan_error and "symlink" in spec2.scan_error
    scored2 = oil.score_run(spec2)
    assert not scored2["complete"] and scored2["expected_modules"] == 0
    assert scored2["modules_with_requests"] == 0 and scored2["issue_counts"] == {}
    assert scored2["execution_error"] == "boom" and scored2["scan_error"] == spec2.scan_error
    assert {"incomplete_run", "execution_error", "signature_scan_failed"} <= set(
        oil.evaluate_regressions(scored2, None)
    )
    bare = oil.score_run(oil.ScoreSpec("iss1", out / "iss1"))
    assert "Refusing symlink run_dir" in bare["execution_error"]
    assert oil._pick_completion(out / "iss1") == {}
    assert oil.offline_loop_checks.pick_completion(out / "iss1") == {}


def test_read_requests_skips_symlinks(tmp_path: Path) -> None:
    ext = _make_run(tmp_path / "ext", issues=["Basis line"])
    (rd1 := tmp_path / "rd1").mkdir()
    (rd1 / "requests").symlink_to(ext / "requests")
    assert oil._read_requests(rd1)["modules_with_requests"] == 0
    ((rd2 := tmp_path / "rd2") / "requests").mkdir(parents=True)
    (rd2 / "requests" / "CP-1").symlink_to(ext / "requests" / "CP-1")
    (hp := rd2 / "requests" / "CP-2" / ("b" * 64)).mkdir(parents=True)
    (hp / "1.response.md").write_text("# CP-2\n", encoding="utf-8")
    (hp / "1.review.json").symlink_to(ext / "requests/CP-1" / ("a" * 64) / "1.review.json")
    (rd2 / "requests/CP-2/symhash").symlink_to(ext / "requests/CP-1" / ("a" * 64))
    res = oil._read_requests(rd2)
    assert res["attempts_by_module"] == {"CP-2": 1} and res["issue_counts"] == {}


def test_corrupt_artifacts_do_not_abort_score_manifest(tmp_path: Path, capsys: Any) -> None:
    r1 = _make_run(tmp_path / "c1")
    for rel in (
        "workflow.json",
        "deliveries/d1/report-view.json",
        f"requests/CP-1/{'a' * 64}/1.review.json",
    ):
        (r1 / rel).write_text("{bad", encoding="utf-8")
    (tmp_path / "c1/run-logs/driver-log.jsonl").write_text("123\n{bad\n", encoding="utf-8")
    _wj(sr1 := tmp_path / "sr1" / "second-reading.json", {"sources": []})
    (sr1.parent / "pack.json").write_text("{bad", encoding="utf-8")
    (sr_bad := tmp_path / "sr_bad").mkdir()
    (sr_bad / "second-reading.json").write_text("{bad", encoding="utf-8")
    assert oil.summarize_second_reading(sr_bad, sr_errs := []) == {"status": "missing"}
    assert "second-reading.json" in sr_errs[0]
    r2 = _make_run(tmp_path / "c2")
    iss1 = {"issuer_id": "iss1", "existing_run_dir": str(r1), "second_reading_dir": str(sr1.parent)}
    iss2 = {"issuer_id": "iss2", "existing_run_dir": str(r2)}
    _wj(m := tmp_path / "m.json", {"schema": oil.MANIFEST_SCHEMA, "issuers": [iss1, iss2]})
    assert _sc(m, out := tmp_path / "out") == 1
    assert "Warning:" in capsys.readouterr().err
    card = json.loads((out / "scorecard.json").read_text(encoding="utf-8"))
    by_id = {row["issuer_id"]: row for row in card["issuers"]}
    errs = "\n".join(by_id["iss1"]["candidate"]["artifact_errors"])
    tags = ("workflow.json", "report-view.json", "1.review.json", "driver-log.jsonl", "pack.json")
    assert all(tag in errs for tag in tags)
    assert {"incomplete_run", "corrupt_artifact"} <= set(by_id["iss1"]["regressions"])
    assert by_id["iss2"]["candidate"]["complete"] is True and by_id["iss2"]["regressions"] == []
    assert "iss1 (artifact)" in (out / "scorecard.md").read_text(encoding="utf-8")


def test_partial_second_reading_guards_and_stderr_redaction(
    tmp_path: Path, monkeypatch: Any, capsys: Any
) -> None:
    (ctx := tmp_path / "ctx.json").write_text("{}", encoding="utf-8")
    (src := tmp_path / "src").mkdir()
    (pdf := src / "doc.pdf").write_bytes(b"%PDF-1.4\n")
    (out := tmp_path / "out").mkdir()
    ns = oil.argparse.Namespace(out=out, second_reading="auto", manifest=tmp_path / "m.json")
    item = {"issuer_id": "iss1", "context_path": str(ctx), "sources_dir": str(src)}
    (out / "iss1-second-reading").symlink_to(tmp_path / "target-sr")
    assert oil._maybe_partial_second_reading(item, ns, {}) is True
    assert "Refusing symlink D1119 path" in capsys.readouterr().err
    (out / "iss1-second-reading").unlink()
    (out / "iss1-second-reading").mkdir()
    (out / "iss1-second-reading" / "second-reading.json").symlink_to(tmp_path / "target.json")
    assert oil._maybe_partial_second_reading(item, ns, {}) is True
    assert "Refusing symlink D1119 path" in capsys.readouterr().err
    monkeypatch.setattr(oil, "_real_files", lambda _p: (_ for _ in ()).throw(OSError("gone")))
    assert oil._maybe_partial_second_reading(item, ns, {}) is False
    assert "partial D1119 failed for iss1: gone" in capsys.readouterr().err
    monkeypatch.setattr(
        oil,
        "_run_cap",
        lambda cmd, env=None, cwd=None: subprocess.CompletedProcess(cmd, 1, "", "sk-secret123456"),
    )
    oil._run_second_reading("iss1", ctx, [pdf], out / "sr-out", {})
    err = capsys.readouterr().err
    assert "D1119 failed for iss1:" in err and "sk-secret123456" not in err and "[REDACTED]" in err
