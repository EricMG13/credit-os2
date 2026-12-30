"""Deterministic unit tests for `tools/offline_loop_checks.py` and loop extensions."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from tools import offline_issuer_loop as oil
from tools import offline_loop_checks as olc


def _wj(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")


def _make_full_run(root: Path, issues: list[str] | None = None) -> Path:
    rd, ld = root / "run", root / "run-logs"
    ld.mkdir(parents=True, exist_ok=True)
    _wj(rd / "workflow.json", {"selection": "preset", "preset_requested_modules": ["CP-1"]})
    hp = rd / "requests" / "CP-1" / ("a" * 64)
    hp.mkdir(parents=True, exist_ok=True)
    (hp / "1.response.md").write_text("# CP-1\nAdjusted EBITDA was 3,813 million.\n", "utf-8")
    _wj(hp / "1.review.json", {"issues": issues or []})
    _wj(rd / "completed-abc.json", {"modules": {"CP-1": f"requests/CP-1/{'a' * 64}/1.response.md"}})
    deliv = rd / "deliveries" / "d1"
    _wj(deliv / "delivery.json", {"kind": "test"})
    _wj(deliv / "forecast_exact.json", {"base": {"revenue": {"amount": "7940.4"}}})
    _wj(deliv / "calculation.json", {
        "values": {"ebitda": {"amount": "3813.0"}},
        "history": {"columns": [{"id": "FY2024", "values": {"leverage": {"amount": "4.25"}}}]},
    })
    _wj(deliv / "report-view.json", {"blocks": [{}], "unplaced": [], "call": [
        {"kind": "fact", "label": "Recommendation", "value_text": "Buy"},
    ]})
    (ld / "driver-log.jsonl").write_text(
        json.dumps({"module": "CP-1", "attempt": 1, "wall_seconds": 5.0, "exit": 0}) + "\n", "utf-8"
    )
    _wj(rd / "signature-scan.json", {"CP-1": {"S2_required_upstreams_missing_from_basis": {}}})
    return rd


def test_golden_facts_all_surfaces_pass_and_regressions(tmp_path: Path) -> None:
    rd = _make_full_run(tmp_path / "ok")
    assert olc.check_golden_facts(rd, None)["status"] == "not_provided"
    assert olc.check_golden_facts(rd, tmp_path / "missing.json")["status"] == "missing"
    _wj(gf_ok := tmp_path / "golden_ok.json", {"schema": "golden-facts/1", "facts": [
        {"id": "r", "surface": "forecast_base", "field": "revenue", "expected": 7940.0,
         "tolerance_abs": 1.0},
        {"id": "e", "surface": "calculation_value", "field": "ebitda", "expected": 3813.0},
        {"id": "l", "surface": "calculation_value", "field": "leverage", "period": "FY2024",
         "expected": 4.25},
        {"id": "h", "surface": "handoff_regex", "module": "CP-1", "pattern": "3,813",
         "case_insensitive": True},
        {"id": "c", "surface": "report_call", "label": "Recommendation", "expected": "Buy"},
    ]})
    res = olc.check_golden_facts(rd, gf_ok)
    assert (res["status"], res["checked"], res["passed"], res["failed"]) == ("ok", 5, 5, 0)
    for tag, gf_p, want in (("ok", gf_ok, 0), ("miss", tmp_path / "absent.json", 1)):
        _wj(mp := tmp_path / f"m_{tag}.json", {"schema": oil.MANIFEST_SCHEMA, "issuers": [
            {"issuer_id": "tdg", "existing_run_dir": str(rd), "golden_facts_path": str(gf_p)},
        ]})
        out_d = tmp_path / f"o_{tag}"
        assert oil.main(["score", "--manifest", str(mp), "--out", str(out_d)]) == want
    _wj(gf_bad := tmp_path / "golden_bad.json", {"schema": "golden-facts/1", "facts": [
        {"id": "r", "surface": "forecast_base", "field": "revenue", "expected": 9000.0,
         "source_note": "10-K"},
        {"id": "h", "surface": "handoff_regex", "module": "CP-1", "pattern": "999,999"},
        {"id": "c", "surface": "report_call", "field": "Recommendation", "expected": "Sell"},
    ]})
    _wj(m_bad := tmp_path / "m_bad.json", {"schema": oil.MANIFEST_SCHEMA, "issuers": [
        {"issuer_id": "tdg", "existing_run_dir": str(rd), "golden_facts_path": str(gf_bad)},
    ]})
    assert oil.main(["score", "--manifest", str(m_bad), "--out", str(tmp_path / "o_bad")]) == 1
    card = json.loads((tmp_path / "o_bad" / "scorecard.json").read_text(encoding="utf-8"))
    assert "golden_facts_failed" in card["issuers"][0]["regressions"]
    assert card["analytical_defects"]["cross_surface"]["golden_facts_failed"] == 3


def test_analytical_vs_formatting_split_in_scorecard(tmp_path: Path) -> None:
    issues = ["### Coverage Data: write unit as m"] * 48 + [
        "Fidelity check mismatch on debt", "Unclassified note",
    ]
    rd = _make_full_run(tmp_path / "split", issues=issues)
    _wj(
        rd / "signature-scan.json",
        {"CP-1": {"S2_required_upstreams_missing_from_basis": {"X": 1}}},
    )
    _wj(m := tmp_path / "m.json", {"schema": oil.MANIFEST_SCHEMA, "issuers": [
        {"issuer_id": "acme", "pathway": "credit_snapshot", "existing_run_dir": str(rd)},
    ]})
    assert oil.main(["score", "--manifest", str(m), "--out", str(out := tmp_path / "out")]) == 1
    card = json.loads((out / "scorecard.json").read_text(encoding="utf-8"))
    assert (card["analytical_issue_count"], card["formatting_issue_count"]) == (1, 48)
    assert card["other_issue_count"] == 1 and card["analytical_defects"]["total_signals"] == 2
    assert card["formatting_friction"]["categories"]["coverage_unit_label"] == 48
    md = (out / "scorecard.md").read_text(encoding="utf-8")
    assert "Analytical issues: **1** | Formatting friction: **48** | Other: **1**" in md
    assert "| 1 | 48 |" in md


def test_preflight_checks_sanitizes_env_and_canary(tmp_path: Path, monkeypatch: Any) -> None:
    for key in olc.PROVIDER_KEYS:
        monkeypatch.setenv(key, "secret")
    (tess_dir := tmp_path / "tessdata").mkdir()
    (tess_dir / "eng.traineddata").write_bytes(b"data")
    monkeypatch.setenv("CREDIT_OS_OCR_TESSDATA_DIR", str(tess_dir))
    (driver := tmp_path / "driver.py").write_text("# fake driver\n", encoding="utf-8")
    monkeypatch.setattr(olc.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(
        olc.importlib.util, "find_spec", lambda n: object() if n == "pypdf" else None
    )
    monkeypatch.setattr(olc.importlib.metadata, "version", lambda n: "7.2.0")
    calls, driver_rc = [], 0

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append((cmd, kwargs.get("env") or {}))
        out_map = {
            "-v": (0, "", "pdftoppm version 24.02.0\n"),
            "--version": (0, "tesseract 5.3.0\n", ""),
            "status": (0, "Logged in\n", ""),
            "exec": (0, '{"type":"turn.completed"}\n', ""),
        }
        for tok, (rc, so, se) in out_map.items():
            if tok in cmd[1:3]:
                return subprocess.CompletedProcess(cmd, rc, so, se)
        if "--check-events" in cmd:
            return subprocess.CompletedProcess(cmd, driver_rc, "", "bad" if driver_rc else "")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(olc.subprocess, "run", fake_run)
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
    _wj(m := tmp_path / "m.json", {"schema": oil.MANIFEST_SCHEMA, "issuers": [
        {"issuer_id": "czr", "context_path": str(ctx), "sources_dir": str(src)},
    ]})
    assert oil.main(["run", "--manifest", str(m), "--out", str(tmp_path / "r"), "--preflight"]) == 1
    assert oil.main(["run", "--manifest", str(m), "--out", str(tmp_path / "r"),
                     "--preflight", "--dry-run"]) == 0
