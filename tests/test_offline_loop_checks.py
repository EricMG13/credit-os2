"""Deterministic unit tests for `tools/offline_loop_checks.py` and loop extensions."""

from __future__ import annotations

import hashlib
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


def _make_run(root: Path, issues: list[str] | None = None) -> Path:
    rd, ld = root / "run", root / "run-logs"
    _wj(rd / "workflow.json", {"selection": "preset", "preset_requested_modules": ["CP-1"]})
    hp = rd / "requests" / "CP-1" / ("a" * 64)
    _wj(hp / "1.review.json", {"issues": issues or []})
    (hp / "1.response.md").write_text("# CP-1\nAdjusted EBITDA was 3,813 million.\n", "utf-8")
    rel = f"requests/CP-1/{'a' * 64}/1.response.md"
    _wj(rd / "completed-abc.json", {"kind": oil.DELIVERY_KIND, "modules": {"CP-1": rel}})
    d = rd / "deliveries" / "d1"
    _wj(d / "delivery.json", {"kind": "test"})
    _wj(d / "forecast_exact.json", {"base": {"revenue": {"amount": "7940.4"}}})
    hist = {"columns": [{"id": "FY2024", "values": {"leverage": {"amount": "4.25"}}}]}
    _wj(d / "calculation.json", {"values": {"ebitda": {"amount": "3813.0"}}, "history": hist})
    call = [{"kind": "fact", "label": "Recommendation", "value_text": "Buy"}]
    _wj(d / "report-view.json", {"blocks": [{}], "unplaced": [], "call": call})
    _wj(ld / "driver-log.jsonl", {"module": "CP-1", "attempt": 1, "wall_seconds": 5.0})
    _wj(rd / "signature-scan.json", {"CP-1": {"S2_required_upstreams_missing_from_basis": {}}})
    return rd


def test_golden_facts_all_surfaces_and_regressions(tmp_path: Path, capsys: Any) -> None:
    rd = _make_run(tmp_path / "ok")
    _wj(rd / "completed-comp.json", {"kind": "cpos-deliverable-comparison/1", "modules": {}})
    (rd / "completed-bad.json").write_text("{bad", encoding="utf-8")
    (rd / "completed-sk-1234567890.json").write_text("{bad", encoding="utf-8")
    (rd / "completed-sym.json").symlink_to(rd / "completed-abc.json")
    os.utime(rd / "completed-comp.json", (2_000_000, 2_000_000))
    assert olc.check_golden_facts(rd, None)["status"] == "not_provided"
    assert olc.pick_completion(rd)["modules"]
    err = capsys.readouterr().err
    assert "completed-bad.json" in err and "completed-sym.json" in err
    assert "[REDACTED]" in err and "sk-1234567890" not in err
    assert olc.check_golden_facts(rd, tmp_path / "missing.json")["status"] == "missing"
    f_ok = [
        _f("r", "forecast_base", field="revenue", expected=7940.0, tolerance_abs=1.0),
        _f("e", "calculation_value", field="ebitda", expected=3813.0),
        _f("l", "calculation_value", field="leverage", period="FY2024", expected=4.25),
        _f("h", "handoff_regex", module="CP-1", pattern="3,813", case_insensitive=True),
        _f("c", "report_call", label="Recommendation", expected="Buy"),
    ]
    _wj(gf_ok := tmp_path / "golden_ok.json", {"schema": "golden-facts/1", "facts": f_ok})
    res = olc.check_golden_facts(rd, gf_ok)
    assert res["status"] == "ok" and res["passed"] == 5
    f_bad = [
        _f("r", "forecast_base", field="revenue", expected=9000.0, source_note="10-K"),
        _f("h", "handoff_regex", module="CP-1", pattern="999,999"),
        _f("c", "report_call", field="Recommendation", expected="Sell"),
    ]
    _wj(gf_b := tmp_path / "golden_bad.json", {"schema": "golden-facts/1", "facts": f_bad})
    cases = (("ok", "golden_ok.json", 0), ("miss", "absent.json", 1), ("bad", str(gf_b), 1))
    for tag, gf_p, want in cases:
        row = {"issuer_id": "tdg", "existing_run_dir": str(rd), "golden_facts_path": str(gf_p)}
        _wj(mp := tmp_path / f"m_{tag}.json", {"schema": oil.MANIFEST_SCHEMA, "issuers": [row]})
        assert _sc(mp, tmp_path / f"o_{tag}") == want
    c = json.loads((tmp_path / "o_bad" / "scorecard.json").read_text(encoding="utf-8"))
    assert "golden_facts_failed" in c["issuers"][0]["regressions"]
    assert c["analytical_defects"]["cross_surface"]["golden_facts_failed"] == 3


def test_analytical_split_and_s6_invalid_scorecard(tmp_path: Path) -> None:
    issues = ["### Coverage Data: write unit as m"] * 48 + ["Fidelity check mismatch", "Other"]
    rd = _make_run(tmp_path / "split", issues=issues)
    s2 = {"S2_required_upstreams_missing_from_basis": {"X": 1}}
    _wj(rd / "signature-scan.json", {"CP-1": s2})
    iss = {"issuer_id": "acme", "pathway": "credit_snapshot", "existing_run_dir": str(rd)}
    _wj(m := tmp_path / "m.json", {"schema": oil.MANIFEST_SCHEMA, "issuers": [iss]})
    out = tmp_path / "out"
    assert _sc(m, out) == 1
    card = json.loads((out / "scorecard.json").read_text(encoding="utf-8"))
    assert (card["analytical_issue_count"], card["formatting_issue_count"]) == (1, 48)
    assert card["other_issue_count"] == 1 and card["analytical_defects"]["total_signals"] == 2
    md = (out / "scorecard.md").read_text(encoding="utf-8")
    assert "Formatting friction: **48** | Other: **1**" in md and "| 1 | 48 | 1 |" in md

    def _iss(s6: int, st: str = "ok") -> dict[str, Any]:
        sig = {"S2_missing_upstreams": 0, "S6_mismatch_count": s6}
        return {"candidate": {"signature": sig, "golden_facts": {"failed": 0, "status": st}}}

    bk = olc.build_scorecard_buckets
    two = bk([_iss(1), _iss(-1)], {"custom_other": 2})["analytical_defects"]
    assert two["cross_surface"]["S6_invalid_count"] == 1 and two["total_signals"] == 2
    one = bk([_iss(-1, "missing")], {})["analytical_defects"]
    assert one["cross_surface"]["golden_facts_missing"] == 1 and one["total_signals"] == 2
    _wj(rd / "signature-scan.json", {"CP-2G": {"S6_forecast_mismatches": None}})
    out2 = tmp_path / "out2"
    assert _sc(m, out2) == 1
    md2 = (out2 / "scorecard.md").read_text(encoding="utf-8")
    assert "S6=0, S6_inv=1, GF=0)" in md2 and "| 1 | 48 | 1 | 0 | invalid |" in md2


def _setup_pf(tmp_path: Path, mp: Any) -> tuple[Path, list[Any], dict[str, Any]]:
    for key in (*olc.PROVIDER_KEYS, "OPENAI_BASE_URL", "GH_TOKEN"):
        mp.setenv(key, "ghp_secretvalue123456")
    for key in olc._EXPLICIT_OCR_KEYS:
        mp.delenv(key, raising=False)
    _wj(tmp_path / "tessdata" / "eng.traineddata", {})
    mp.setenv("TESSDATA_PREFIX", str(tmp_path / "tessdata"))
    (driver := tmp_path / "driver.py").write_text("# fake\n", encoding="utf-8")
    mp.setattr(olc.shutil, "which", lambda name: f"/usr/bin/{name}")
    mp.setattr(olc.importlib.util, "find_spec", lambda n: object() if n == "pypdf" else None)
    mp.setattr(olc.importlib.metadata, "version", lambda n: "7.2.0")
    calls: list[Any] = []
    st: dict[str, Any] = {"rc": 0, "drv": "", "ev": '{"type":"turn.completed"}\n'}
    st["auth"] = (0, "Logged in using ChatGPT\n", "")

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append((cmd, kwargs.get("env") or {}))
        if cmd[1:2] == ["exec"]:
            return subprocess.CompletedProcess(cmd, 0, st["ev"], "")
        if cmd[1:3] == ["login", "status"]:
            a = st["auth"]
            return subprocess.CompletedProcess(cmd, a[0], a[1], a[2] if len(a) > 2 else "")
        rc = st["rc"] if "--check-events" in cmd else 0
        out_s = "tool 1\n" if "-v" in cmd[1:3] or "--version" in cmd[1:3] else st["drv"]
        return subprocess.CompletedProcess(cmd, rc, out_s, "bad" if rc else "")

    mp.setattr(olc.subprocess, "run", fake_run)
    return driver, calls, st


def test_preflight_env_canary_and_auth(tmp_path: Path, monkeypatch: Any) -> None:
    driver, calls, st = _setup_pf(tmp_path, monkeypatch)
    jo = tmp_path / "p.json"
    assert oil.main(["preflight", "--driver", str(driver), "--json", str(jo)]) == 0
    assert json.loads(jo.read_text("utf-8"))["checks"]["event_schema_canary"]["status"] == "ok"
    assert all(k not in env for _, env in calls for k in olc.PROVIDER_KEYS)
    exec_cmd = next(c for c, _ in calls if c[1:2] == ["exec"])
    want = {"--ignore-user-config", "--ignore-rules", 'approval_policy="never"'}
    assert want | {'web_search="disabled"'} <= set(exec_cmd) and "--tier" not in exec_cmd
    assert set(olc._codex_env(os.environ)) <= set(olc.CODEX_ENV_KEYS)
    s = f"{Path.home()}/x sk-1234567890 Bearer tok github_pat_12345678 ghu_12345678 ghs_12345678"
    red = olc._redact_text(s)
    assert red.count("[REDACTED]") == 5 and not any(x in red for x in ("sk-", "Bearer", "gh"))
    monkeypatch.setenv("HOME", "/")
    assert olc._redact_text("/var/folders/sk-12345678") == "/var/folders/[REDACTED]"
    bad_ev = '{"type":"item.completed","text":"turn.completed"}\n'
    for p in ({"drv": '{"blocked_read": ["x"]}\n'}, {"drv": "", "ev": "{}"}, {"rc": 2}):
        st.update({"ev": '{"type":"turn.completed"}\n', **p})
        assert oil.main(["preflight", "--driver", str(driver)]) == 1
    st.update({"rc": 0, "drv": "", "ev": bad_ev})
    assert oil.main(["preflight", "--driver", str(driver)]) == 1
    st.update({"drv": '{"blocked_read": ["x"]}\n', "ev": "{}\n"})
    rep_la = olc.run_preflight(driver_path=driver)
    assert "event schema check failed" in rep_la["checks"]["event_schema_canary"]["error"]
    st["auth"] = (0, "", "Logged in using ChatGPT\n")
    assert oil.main(["preflight", "--driver", str(driver), "--skip-codex-exec"]) == 0
    for auth in ((0, "Logged in using ChatGPT\n", "API key\n"), (0, "", "API key\n")):
        st["auth"] = auth
        assert oil.main(["preflight", "--driver", str(driver), "--skip-codex-exec"]) == 1


def test_preflight_auth_skip_and_containment(tmp_path: Path, monkeypatch: Any) -> None:
    driver, calls, st = _setup_pf(tmp_path, monkeypatch)
    st["auth"] = (0, "Logged in using API key\n")
    rep = olc.run_preflight(driver_path=driver)
    assert not rep["ok"] and not rep["checks"]["codex_auth"]["ok"]
    assert rep["checks"]["event_schema_canary"]["status"] == "skipped_prior_failure"
    s = olc.format_preflight_summary(rep)
    assert "unknown failure" not in s and "codex_version/codex_auth" in s
    assert not any(c[1:2] == ["exec"] for c, _ in calls)
    (sym := tmp_path / "out.json").symlink_to(tmp_path / "target.json")
    with pytest.raises(FileExistsError):
        olc.run_preflight(driver_path=driver, skip_codex_exec=True, json_out=sym)
    rd = _make_run(tmp_path / "empty")
    deliv = rd / "deliveries" / "d1"
    _wj(deliv / "report-view.json", {"call": {"Recommendation": "Buy"}})
    assert olc._check_report_call(_f("c1", "report_call", field="Miss", expected=""), deliv)
    assert olc._check_report_call(_f("c2", "report_call", field="Miss", expected="Buy"), deliv)
    (ext := tmp_path / "ext").mkdir()
    (ext / "1.response.md").write_text("SECRET\n", encoding="utf-8")
    (rd / "requests" / "SYM").symlink_to(ext)
    srf = olc.safe_run_file
    assert srf(rd, "/etc/passwd") is None and srf(rd, "requests/SYM/1.response.md") is None
    bad_c = {"modules": {"CP-SYM": "requests/SYM/1.response.md"}}
    hf = _f("s", "handoff_regex", module="CP-SYM", pattern=".")
    assert olc._check_handoff_regex(hf, rd, bad_c)
    rd2 = _make_run(tmp_path / "two")
    d1, d2 = rd2 / "deliveries" / "d1", rd2 / "deliveries" / "d2"
    _wj(d2 / "delivery.json", {"kind": "newer"})
    os.utime(d1 / "delivery.json", (1_000_000, 1_000_000))
    os.utime(d2 / "delivery.json", (2_000_000, 2_000_000))
    sha1 = hashlib.sha256((d1 / "delivery.json").read_bytes()).hexdigest()
    assert olc.resolve_delivery_dir(rd2, {"delivery_sha256": sha1}) == d1
    for bad_sha in ("0" * 64, "d1", None):
        assert olc.resolve_delivery_dir(rd2, {"delivery_sha256": bad_sha}) is None
    sha0 = hashlib.sha256(dj_b := (deliv / "delivery.json").read_bytes()).hexdigest()
    (ext / "dj.json").write_bytes(dj_b)
    (dj := deliv / "delivery.json").unlink()
    dj.symlink_to(ext / "dj.json")
    assert olc.resolve_delivery_dir(rd, None) is None
    assert olc.resolve_delivery_dir(rd, {"delivery_sha256": sha0}) is None
    _wj(gf_e := tmp_path / "gf_empty.json", {"schema": "golden-facts/1", "facts": []})
    with pytest.raises(ValueError, match="non-empty"):
        olc.check_golden_facts(rd, gf_e)
    bad = {"schema": oil.MANIFEST_SCHEMA, "issuers": [{"issuer_id": "a", "golden_facts_path": ""}]}
    _wj(m_e := tmp_path / "m_empty.json", bad)
    with pytest.raises(ValueError, match="golden_facts_path"):
        oil.load_manifest(m_e)


def test_p5_formatting_clusters_in_formatting_friction() -> None:
    agg = {"ocr_citation": 3, "cp1a_coverage_fields": 2, "cp3_peer_table": 4}
    split = olc.split_issue_counts(agg)
    assert split == {
        "analytical_issue_count": 0,
        "formatting_issue_count": 9,
        "other_issue_count": 0,
        "total_review_issues": 9,
    }
    sig = {"S2_missing_upstreams": 0, "S6_mismatch_count": 0}
    row = {"candidate": {"signature": sig, "golden_facts": {"failed": 0, "status": "ok"}}}
    buckets = olc.build_scorecard_buckets([row], agg)
    assert buckets["analytical_defects"]["total_signals"] == 0
    assert buckets["other_issues"]["categories"] == {}
    fmt_cats = buckets["formatting_friction"]["categories"]
    assert all(fmt_cats[k] == agg[k] for k in agg)


def test_check_ocr_tools_explicit_env_validation(tmp_path: Path, monkeypatch: Any) -> None:
    from deploy_vii import ocr_selection
    from deploy_vii.runtime.ocr_environment import INSTALLED_VARIABLE, OCR_ENVIRONMENT

    assert set(olc._EXPLICIT_OCR_KEYS) == {*OCR_ENVIRONMENT.values(), INSTALLED_VARIABLE}

    def _fail_check(_settings: Any) -> Any:
        raise AssertionError("check_ocr must not be called")

    monkeypatch.setattr(ocr_selection, "check_ocr", _fail_check)
    calls: list[tuple[list[str], dict[str, str]]] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append((cmd, dict(kwargs.get("env") or {})))
        if cmd[1:3] == ["login", "status"]:
            return subprocess.CompletedProcess(cmd, 0, "Logged in using ChatGPT\n", "")
        ver = "pdftoppm version 25.0\n" if "-v" in cmd else "tesseract 5.5\n"
        out = ver if "-v" in cmd or "--version" in cmd else "1\n"
        return subprocess.CompletedProcess(cmd, 0, out, "")

    monkeypatch.setattr(olc.subprocess, "run", fake_run)
    monkeypatch.setattr(olc.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(
        olc.importlib.util, "find_spec", lambda n: object() if n == "pypdf" else None
    )
    monkeypatch.setattr(olc.importlib.metadata, "version", lambda _n: "7.2.0")

    miss_dir = olc._check_ocr_tools(
        {"CREDIT_OS_OCR_PDFTOPPM": "/usr/bin/pdftoppm", "CREDIT_OS_OCR_TESSERACT": "/usr/bin/tess"}
    )
    assert not miss_dir["ok"] and miss_dir["tessdata_eng"] is None
    assert "language_data" in miss_dir["error"]

    dir_only = olc._check_ocr_tools({"CREDIT_OS_OCR_TESSDATA_DIR": str(tmp_path)})
    assert not dir_only["ok"] and "pdftoppm" in dir_only["error"]

    lease_only = olc._check_ocr_tools({INSTALLED_VARIABLE: "1"})
    assert not lease_only["ok"]

    empty_pdf = olc._check_ocr_tools(
        {
            "CREDIT_OS_OCR_PDFTOPPM": "",
            "CREDIT_OS_OCR_TESSERACT": "/usr/bin/tesseract",
            "CREDIT_OS_OCR_TESSDATA_DIR": str(tmp_path),
        }
    )
    assert not empty_pdf["ok"] and "absolute" in empty_pdf["error"]

    base_explicit = {
        "CREDIT_OS_OCR_PDFTOPPM": "/opt/homebrew/bin/pdftoppm",
        "CREDIT_OS_OCR_TESSERACT": "/opt/homebrew/bin/tesseract",
        "CREDIT_OS_OCR_TESSDATA_DIR": str(tmp_path),
    }
    miss_data = olc._check_ocr_tools(base_explicit)
    assert not miss_data["ok"] and miss_data["tessdata_eng"] is None
    assert "language_data" in miss_data["error"]

    eng_file = tmp_path / "eng.traineddata"
    eng_file.write_bytes(b"")
    empty_data = olc._check_ocr_tools(base_explicit)
    assert not empty_data["ok"] and empty_data["tessdata_eng"] is None
    assert "language_data" in empty_data["error"]

    eng_file.write_bytes(b"traineddata")
    for key in olc.PROVIDER_KEYS:
        monkeypatch.setenv(key, f"sk-test-{key.lower()}")
    for key, val in base_explicit.items():
        monkeypatch.setenv(key, val)
    (driver := tmp_path / "driver.py").write_text("# fake\n", encoding="utf-8")
    calls.clear()
    rep = olc.run_preflight(driver_path=driver, skip_codex_exec=True)
    assert rep["ok"] is True
    ok_res = rep["checks"]["ocr_tools"]
    assert ok_res["ok"] is True
    assert ok_res["pdftoppm"] == {
        "path": "/opt/homebrew/bin/pdftoppm",
        "version": "pdftoppm version 25.0",
    }
    assert ok_res["tesseract"] == {
        "path": "/opt/homebrew/bin/tesseract",
        "version": "tesseract 5.5",
    }
    assert ok_res["tessdata_eng"] == str(eng_file)
    assert any("pdftoppm" in c[0] for c, _ in calls)
    assert any("tesseract" in c[0] for c, _ in calls)
    assert all(k not in env for _, env in calls for k in olc.PROVIDER_KEYS)
