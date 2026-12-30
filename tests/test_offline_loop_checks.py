"""Deterministic unit tests for `tools/offline_loop_checks.py` and loop extensions."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tools import offline_issuer_loop as oil
from tools import offline_loop_checks as olc


def _wj(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")


def _sc(m: Path, out: Path) -> int:
    return oil.main(["score", "--manifest", str(m), "--out", str(out), "--allow-cached-scan"])


def _f(fid: str, surf: str, **kw: Any) -> dict[str, Any]:
    return {"id": fid, "surface": surf, **kw}


def _make_full_run(root: Path, issues: list[str] | None = None) -> Path:
    rd, ld = root / "run", root / "run-logs"
    ld.mkdir(parents=True, exist_ok=True)
    _wj(rd / "workflow.json", {"selection": "preset", "preset_requested_modules": ["CP-1"]})
    hp = rd / "requests" / "CP-1" / ("a" * 64)
    hp.mkdir(parents=True, exist_ok=True)
    (hp / "1.response.md").write_text("# CP-1\nAdjusted EBITDA was 3,813 million.\n", "utf-8")
    _wj(hp / "1.review.json", {"issues": issues or []})
    rel = f"requests/CP-1/{'a' * 64}/1.response.md"
    _wj(rd / "completed-abc.json", {"kind": oil.DELIVERY_KIND, "modules": {"CP-1": rel}})
    deliv = rd / "deliveries" / "d1"
    _wj(deliv / "delivery.json", {"kind": "test"})
    _wj(deliv / "forecast_exact.json", {"base": {"revenue": {"amount": "7940.4"}}})
    vals = {"ebitda": {"amount": "3813.0"}}
    hist = {"columns": [{"id": "FY2024", "values": {"leverage": {"amount": "4.25"}}}]}
    _wj(deliv / "calculation.json", {"values": vals, "history": hist})
    call = [{"kind": "fact", "label": "Recommendation", "value_text": "Buy"}]
    _wj(deliv / "report-view.json", {"blocks": [{}], "unplaced": [], "call": call})
    _wj(ld / "driver-log.jsonl", {"module": "CP-1", "attempt": 1, "wall_seconds": 5.0})
    _wj(rd / "signature-scan.json", {"CP-1": {"S2_required_upstreams_missing_from_basis": {}}})
    return rd


def test_golden_facts_all_surfaces_pass_and_regressions(tmp_path: Path) -> None:
    rd = _make_full_run(tmp_path / "ok")
    _wj(rd / "completed-comp.json", {"kind": "cpos-deliverable-comparison/1", "modules": {}})
    (rd / "completed-bad.json").write_text("{bad", encoding="utf-8")
    os.utime(rd / "completed-comp.json", (2_000_000, 2_000_000))
    assert olc.check_golden_facts(rd, None)["status"] == "not_provided"
    assert olc.check_golden_facts(rd, tmp_path / "missing.json")["status"] == "missing"
    facts_ok = [
        _f("r", "forecast_base", field="revenue", expected=7940.0, tolerance_abs=1.0),
        _f("e", "calculation_value", field="ebitda", expected=3813.0),
        _f("l", "calculation_value", field="leverage", period="FY2024", expected=4.25),
        _f("h", "handoff_regex", module="CP-1", pattern="3,813", case_insensitive=True),
        _f("c", "report_call", label="Recommendation", expected="Buy"),
    ]
    _wj(gf_ok := tmp_path / "golden_ok.json", {"schema": "golden-facts/1", "facts": facts_ok})
    res = olc.check_golden_facts(rd, gf_ok)
    assert (res["status"], res["checked"], res["passed"], res["failed"]) == ("ok", 5, 5, 0)
    facts_bad = [
        _f("r", "forecast_base", field="revenue", expected=9000.0, source_note="10-K"),
        _f("h", "handoff_regex", module="CP-1", pattern="999,999"),
        _f("c", "report_call", field="Recommendation", expected="Sell"),
    ]
    _wj(gf_bad := tmp_path / "golden_bad.json", {"schema": "golden-facts/1", "facts": facts_bad})
    cases = (("ok", gf_ok, 0), ("miss", tmp_path / "absent.json", 1), ("bad", gf_bad, 1))
    for tag, gf_p, want in cases:
        row = {"issuer_id": "tdg", "existing_run_dir": str(rd), "golden_facts_path": str(gf_p)}
        _wj(mp := tmp_path / f"m_{tag}.json", {"schema": oil.MANIFEST_SCHEMA, "issuers": [row]})
        assert _sc(mp, tmp_path / f"o_{tag}") == want
    card = json.loads((tmp_path / "o_bad" / "scorecard.json").read_text(encoding="utf-8"))
    assert "golden_facts_failed" in card["issuers"][0]["regressions"]
    assert card["analytical_defects"]["cross_surface"]["golden_facts_failed"] == 3


def test_analytical_vs_formatting_split_in_scorecard(tmp_path: Path) -> None:
    issues = ["### Coverage Data: write unit as m"] * 48
    issues += ["Fidelity check mismatch on debt", "Unclassified note"]
    rd = _make_full_run(tmp_path / "split", issues=issues)
    s2 = {"S2_required_upstreams_missing_from_basis": {"X": 1}}
    _wj(rd / "signature-scan.json", {"CP-1": s2})
    iss = {"issuer_id": "acme", "pathway": "credit_snapshot", "existing_run_dir": str(rd)}
    _wj(m := tmp_path / "m.json", {"schema": oil.MANIFEST_SCHEMA, "issuers": [iss]})
    out = tmp_path / "out"
    assert _sc(m, out) == 1
    card = json.loads((out / "scorecard.json").read_text(encoding="utf-8"))
    assert (card["analytical_issue_count"], card["formatting_issue_count"]) == (1, 48)
    assert card["other_issue_count"] == 1 and card["analytical_defects"]["total_signals"] == 2
    assert card["formatting_friction"]["categories"]["coverage_unit_label"] == 48
    md = (out / "scorecard.md").read_text(encoding="utf-8")
    assert "Analytical issues: **1** | Formatting friction: **48** | Other: **1**" in md
    assert "| 1 | 48 |" in md


def test_preflight_checks_sanitizes_env_and_canary(tmp_path: Path, monkeypatch: Any) -> None:
    mp = monkeypatch
    for key in olc.PROVIDER_KEYS:
        mp.setenv(key, "secret")
    _wj(tmp_path / "tessdata" / "eng.traineddata", {})
    mp.setenv("CREDIT_OS_OCR_TESSDATA_DIR", str(tmp_path / "tessdata"))
    (driver := tmp_path / "driver.py").write_text("# fake driver\n", encoding="utf-8")
    mp.setattr(olc.shutil, "which", lambda name: f"/usr/bin/{name}")
    mp.setattr(olc.importlib.util, "find_spec", lambda n: object() if n == "pypdf" else None)
    mp.setattr(olc.importlib.metadata, "version", lambda n: "7.2.0")
    calls, driver_rc = [], 0
    outs = {"-v": ("", "pdftoppm 24\n"), "--version": ("tess 5\n", ""), "status": ("ok\n", "")}

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append((cmd, kwargs.get("env") or {}))
        if cmd[1:2] == ["exec"]:
            return subprocess.CompletedProcess(cmd, 0, '{"type":"turn.completed"}\n', "")
        for tok, (so, se) in outs.items():
            if tok in cmd[1:3]:
                return subprocess.CompletedProcess(cmd, 0, so, se)
        rc = driver_rc if "--check-events" in cmd else 0
        return subprocess.CompletedProcess(cmd, rc, "", "bad" if rc else "")

    mp.setattr(olc.subprocess, "run", fake_run)
    jo = tmp_path / "p.json"
    assert oil.main(["preflight", "--driver", str(driver), "--json", str(jo)]) == 0
    rep = json.loads(jo.read_text(encoding="utf-8"))
    assert rep["ok"] and rep["checks"]["pdf_backend"]["backend"] == "pypdf"
    assert rep["checks"]["event_schema_canary"]["status"] == "ok"
    assert all(k not in env for _, env in calls for k in olc.PROVIDER_KEYS)
    exec_cmds = [c for c, _ in calls if c[1:2] == ["exec"]]
    assert "--ignore-user-config" in exec_cmds[0] and "--tier" not in exec_cmds[0]
    driver_rc = 2
    assert oil.main(["preflight", "--driver", str(driver)]) == 1
    assert oil.main(["preflight", "--driver", str(driver), "--skip-codex-exec"]) == 0
    (ctx := tmp_path / "ctx.json").write_text("{}", encoding="utf-8")
    (src := tmp_path / "src").mkdir()
    iss = {"issuer_id": "czr", "context_path": str(ctx), "sources_dir": str(src)}
    _wj(m := tmp_path / "m.json", {"schema": oil.MANIFEST_SCHEMA, "issuers": [iss]})
    assert oil.main(["run", "--manifest", str(m), "--out", str(tmp_path / "r"), "--preflight"]) == 1
    dry = ["run", "--manifest", str(m), "--out", str(tmp_path / "r"), "--preflight", "--dry-run"]
    assert oil.main(dry) == 0


def test_scorecard_buckets_s6_invalid_and_unknown_categories() -> None:
    def _iss(s6: int) -> dict[str, Any]:
        sig = {"S2_missing_upstreams": 0, "S6_mismatch_count": s6}
        return {"candidate": {"signature": sig, "golden_facts": {"failed": 0}}}

    two = olc.build_scorecard_buckets([_iss(1), _iss(-1)], {"custom_other": 2})
    cross = two["analytical_defects"]["cross_surface"]
    assert cross["S6_mismatch_count"] == 1 and cross["S6_invalid_count"] == 1
    assert two["analytical_defects"]["total_signals"] >= 2
    assert two["other_issues"]["categories"] == {"custom_other": 2}
    one = olc.build_scorecard_buckets([_iss(-1)], {})
    assert one["analytical_defects"]["cross_surface"]["S6_mismatch_count"] == 0
    assert one["analytical_defects"]["cross_surface"]["S6_invalid_count"] == 1
    assert one["analytical_defects"]["total_signals"] >= 1


def test_report_call_and_handoff_regex_reject_empty_inputs(tmp_path: Path) -> None:
    rd = _make_full_run(tmp_path / "empty")
    deliv = rd / "deliveries" / "d1"
    _wj(deliv / "report-view.json", {"call": {"Recommendation": "Buy"}})
    assert olc._check_report_call(_f("c1", "report_call", field="Miss", expected=""), deliv)
    assert olc._check_report_call(_f("c2", "report_call", field="Miss", expected="Buy"), deliv)
    _wj(deliv / "report-view.json", {"call": [{"kind": "fact", "label": "Missing"}]})
    assert olc._check_report_call(_f("c3", "report_call", label="Missing", expected=""), deliv)
    comp = olc.pick_completion(rd)
    assert olc._check_handoff_regex(_f("h", "handoff_regex", module="CP-1", pattern=""), rd, comp)


def test_preflight_skips_canary_on_auth_failure_and_refuses_symlink(
    tmp_path: Path, monkeypatch: Any
) -> None:
    mp = monkeypatch
    (driver := tmp_path / "driver.py").write_text("# fake\n", encoding="utf-8")
    mp.setattr(olc.shutil, "which", lambda name: f"/usr/bin/{name}")
    mp.setattr(olc.importlib.util, "find_spec", lambda n: object() if n == "pypdf" else None)
    mp.setattr(olc.importlib.metadata, "version", lambda n: "7.2.0")
    mp.setattr(olc, "_check_ocr_tools", lambda _env: {"ok": True})
    seen: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen.append(cmd)
        if cmd[1:2] == ["--version"]:
            return subprocess.CompletedProcess(cmd, 0, "codex 1.0\n", "")
        if cmd[1:3] == ["login", "status"]:
            return subprocess.CompletedProcess(cmd, 1, "", "not logged in\n")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    mp.setattr(olc.subprocess, "run", fake_run)
    rep = olc.run_preflight(driver_path=driver)
    assert not rep["ok"]
    assert rep["checks"]["event_schema_canary"] == {"ok": False, "status": "skipped_prior_failure"}
    assert not any(c[1:2] == ["exec"] for c in seen)
    sym = tmp_path / "out.json"
    sym.symlink_to(tmp_path / "target.json")
    with pytest.raises(FileExistsError):
        olc.run_preflight(driver_path=driver, skip_codex_exec=True, json_out=sym)
