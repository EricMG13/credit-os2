"""Offline multi-issuer host-mode runner, scorer, and D1119 second-reading auditor."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from tools import offline_loop_checks
else:
    try:
        from tools import offline_loop_checks
    except ImportError:
        import offline_loop_checks

ROOT = Path(__file__).resolve().parents[1]
QA_SCAN = ROOT / "tools" / "qa_signature_scan.py"
MANIFEST_SCHEMA = "offline-issuer-loop-manifest/1"
DELIVERY_KIND = offline_loop_checks.DELIVERY_KIND
PROVIDER_KEYS = offline_loop_checks.PROVIDER_KEYS
OCR_MARK = "OCR text: the page has no text layer"
ISSUER_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
DOT_LEADER_NOISE = re.compile(r"^-?0(?:\.0+){2,}$|^-?0{2,}$")
SOURCE_STAGED_RE = re.compile(r"^Source:\s+.+?\s+sha256\s+[0-9a-f]{64}\s+at\s+(.+)$")
_PROV = ("unlisted", "provenance", "not in", "missing", "sha256")
_TRIAGE = {
    "ocr_citation": (
        "code+check-or-rule",
        "too_harsh",
        "Filter cover/divider OCR noise, add line diagnostics, and gate with ruling.",
    ),
    "cp1a_coverage_fields": (
        "instruction",
        "correct",
        "Align CP-1A Coverage data instructions to one assessment Period.",
    ),
    "cp3_peer_table": (
        "instruction",
        "correct",
        "Clarify CP-3 peer table reasoned-gap and unit rules.",
    ),
    "sources_provenance": ("both", "correct", "Pin aliases vs ## Sources; keep strict (low FP)."),
    "forecast_inputs": ("code", "correct", "Fix parser/writer; keep strict (high precision)."),
    "lead_format_or_figure": ("check-or-rule", "too_harsh", "Cap vs figure clash; ruling to fix."),
    "coverage_unit_label": ("instruction", "correct", "Clarify Coverage Data unit labels."),
    "markdown_table": ("code", "correct", "Align separator regex vs host formatting."),
    "fidelity_figure": ("both", "correct", "Verify rounding vs source; keep strict."),
    "basis_line": ("instruction", "correct", "Require upstream IDs on Basis lines."),
    "other": ("park-stochastic", "wrong", "Check for miscount/FP before tuning."),
}


@dataclass(frozen=True)
class ScoreSpec:
    issuer_id: str
    run_dir: Path
    log_dir: Path | None = None
    second_reading_dir: Path | None = None
    scan_json: Path | None = None
    allow_cached_scan: bool = False
    golden_facts_path: Path | None = None
    execution_error: str | None = None
    scan_error: str | None = None


def sanitized_env() -> dict[str, str]:
    """Return a child environment with all provider API keys stripped."""
    return offline_loop_checks.sanitized_env()


def classify_issue(text: str) -> str:
    """Classify a checker issue string using strict precedence."""
    low = text.lower()
    prov = "## sources" in low or ("source" in low and any(w in low for w in _PROV))
    cp1a = "largest segment's share of revenue" in low or (
        "### coverage data" in low and "ownership type" in low
    )
    checks = (
        ("ocr_citation", "was read by ocr" in low),
        ("cp1a_coverage_fields", cp1a),
        ("cp3_peer_table", "### descriptive peer and benchmark evidence" in low),
        ("sources_provenance", prov),
        ("forecast_inputs", "forecast inputs" in low or "forecast_lines" in low),
        ("lead_format_or_figure", "lead" in low),
        ("coverage_unit_label", "### coverage data" in low and "write unit as" in low),
        ("markdown_table", "markdown table" in low or "separator row" in low),
        ("fidelity_figure", "fidelity check" in low),
        ("basis_line", "basis line" in low or "basis:" in low),
    )
    return next((cat for cat, hit in checks if hit), "other")


_SCORE_ERRORS = (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError)
_RUN_ERRORS = (*_SCORE_ERRORS, RuntimeError)


def _record_err(errors: list[str], label: str, detail: BaseException | str) -> None:
    msg = f"{label}: {_format_error(detail)}"
    print(f"Warning: {msg}", file=sys.stderr)
    errors.append(msg)


def _load_json(path: Path) -> dict[str, Any]:
    if not isinstance(raw := json.loads(path.read_text(encoding="utf-8")), dict):
        raise TypeError(f"Expected JSON object in {path}")
    return raw


def _safe_load_json(
    path: Path | None, errors: list[str], label: str, *, optional: bool = False
) -> dict[str, Any]:
    if path is None or (optional and not path.is_file() and not path.is_symlink()):
        return {}
    if path.is_symlink():
        _record_err(errors, label, f"Refusing symlink: {path}")
        return {}
    try:
        return _load_json(path)
    except _SCORE_ERRORS as exc:
        _record_err(errors, label, exc)
        return {}


def _run_cap(
    cmd: list[str], env: dict[str, str] | None = None, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, env=env, cwd=cwd, capture_output=True, text=True, check=False)


def _sum_int(items: list[dict[str, Any]], key: str) -> int:
    return sum(int(m.get(key) or 0) for m in items)


def _opt_list(obj: dict[str, Any], key: str, errs: list[str], label: str) -> list[Any]:
    if (val := obj.get(key)) is None:
        return []
    if isinstance(val, list):
        return val
    _record_err(errs, label, f"expected list for {key}")
    return []


def _pack_fallback_map(pack_path: Path, errs: list[str]) -> tuple[bool, dict[str, set[str]]]:
    if not pack_path.is_file() and not pack_path.is_symlink():
        return False, {}
    n_err = len(errs)
    doc = _safe_load_json(pack_path, errs, "pack.json")
    srcs = _opt_list(doc, "sources", errs, "pack.json")
    if len(errs) > n_err:
        return False, {}
    fb_map = {
        str(s.get("source_id") or ""): {
            str(it.get("locator") or "")
            for it in _opt_list(s, "coverage", errs, "pack.json")
            if isinstance(it, dict) and str(it.get("limitation") or "").startswith(OCR_MARK)
        }
        for s in srcs
        if isinstance(s, dict)
    }
    return (True, fb_map) if len(errs) == n_err else (False, {})


def _count_sr_pages(
    sources: list[dict[str, Any]],
    fb_map: dict[str, set[str]],
    has_pack: bool,
    errs: list[str],
) -> dict[str, Any]:
    c: Counter[str] = Counter()
    for src in sources:
        fb = fb_map.get(str(src.get("source_id") or ""), set())
        c["nc"] += int(bool(src.get("not_checked")))
        c["nr"] += len(_opt_list(src, "not_read", errs, "second-reading.json"))
        for page in _opt_list(src, "pages", errs, "second-reading.json"):
            if not isinstance(page, dict):
                continue
            c["pg"] += 1
            keys = list(ocr) if isinstance(ocr := page.get("ocr_only"), dict) else []
            noise = sum(1 for k in keys if DOT_LEADER_NOISE.fullmatch(str(k)))
            c["noise"] += noise
            if has_pack and str(page.get("locator") or "") in fb:
                c["fb"] += 1
            elif page.get("parser_empty") and len(keys) > noise:
                c["unrec" if has_pack else "unv"] += 1
    return {
        "status": "checked",
        "sources_count": len(sources),
        "pages_checked": c["pg"],
        "fallback_ocr_pages": c["fb"],
        "parser_empty_unrecovered_with_ocr_figures": c["unrec"],
        "parser_empty_ocr_unverified": c["unv"],
        "not_read_pages": c["nr"],
        "not_checked_sources": c["nc"],
        "noise_filtered_figures": c["noise"],
    }


def summarize_second_reading(
    pack_dir: Path | None, errors: list[str] | None = None
) -> dict[str, Any]:
    """Summarize D1119 `second-reading.json` cross-checked against `pack.json`."""
    if pack_dir is None:
        return {"status": "not_provided"}
    errs = errors if errors is not None else []
    if pack_dir.is_symlink():
        _record_err(errs, "second-reading", f"Refusing symlink dir: {pack_dir}")
        return {"status": "missing"}
    sr_path = pack_dir / "second-reading.json"
    if not sr_path.is_file() and not sr_path.is_symlink():
        return {"status": "missing"}
    n_err = len(errs)
    sr_doc = _safe_load_json(sr_path, errs, "second-reading.json")
    if len(errs) > n_err:
        return {"status": "missing"}
    has_pack, fb_map = _pack_fallback_map(pack_dir / "pack.json", errs)
    n_sr = len(errs)
    raw_sr = _opt_list(sr_doc, "sources", errs, "second-reading.json")
    if len(errs) > n_sr:
        return {"status": "missing"}
    sources = [s for s in raw_sr if isinstance(s, dict)]
    return _count_sr_pages(sources, fb_map, has_pack, errs)


def parse_signature_scan(data: dict[str, Any]) -> dict[str, Any]:
    """Aggregate `qa_signature_scan.py` output across modules."""
    mods = [m for k, m in data.items() if k != "read_errors" and isinstance(m, dict)]
    s3s = [s3 for m in mods if isinstance(s3 := m.get("S3_method_checks"), dict)]
    cp2g: dict[str, Any] = raw if (has_s6 := isinstance(raw := data.get("CP-2G"), dict)) else {}
    mm = cp2g.get("S6_forecast_mismatches", {})
    s2k = "S2_required_upstreams_missing_from_basis"
    return {
        "read_errors_count": len(data.get("read_errors") or []),
        "S2_missing_upstreams": sum(len(s2) for m in mods if isinstance(s2 := m.get(s2k), dict)),
        "S6_present": has_s6,
        "S6_testable": bool(cp2g.get("S6_testable")),
        "S6_complete": bool(cp2g.get("S6_complete")),
        "S6_rows_compared": int(cp2g.get("S6_rows_compared") or 0),
        "S6_expected_cells": int(cp2g.get("S6_expected_cells") or 0),
        "S6_mismatch_count": len(mm) if isinstance(mm, dict) else -1,
        "S1_search_no_hits": _sum_int(mods, "S1_search_no_hits_indicative"),
        "S4_compactions": _sum_int(mods, "S4_compaction_or_near_limit_events"),
        "S5_not_supplied": _sum_int(mods, "S5_not_supplied_indicative"),
        "S5_not_supplied_with_input": _sum_int(mods, "S5_not_supplied_with_input_indicative"),
        "S3_agreed_by_value": _sum_int(s3s, "agreed_by_value"),
        "S3_not_checked": _sum_int(s3s, "not_checked"),
        "S3_not_calculable": _sum_int(s3s, "not_calculable"),
    }


def _req_out(att: dict[str, int], fp: int, a3: int, ic: dict[str, int]) -> dict[str, Any]:
    return {
        "modules_with_requests": len(att),
        "attempts_by_module": att,
        "first_pass_count": fp,
        "first_pass_rate": round(fp / len(att), 4) if att else 0.0,
        "attempt_3_count": a3,
        "issue_counts": ic,
    }


def _safe_glob(md: Path, pat: str, errs: list[str], seen: set[Path] | None = None) -> list[Path]:
    out: list[Path] = []
    skip = seen if seen is not None else set()
    for p in sorted(md.glob(pat)):
        if p.parent.is_symlink():
            if p.parent not in skip:
                skip.add(p.parent)
                lbl = f"{md.name}/{p.parent.name}"
                _record_err(errs, lbl, f"Refusing symlink dir: {p.parent}")
        elif p.is_symlink():
            lbl = f"{md.name}/{p.parent.name}/{p.name}"
            _record_err(errs, lbl, f"Refusing symlink: {p}")
        elif p.is_file():
            out.append(p)
    return out


def _read_module_requests(md: Path, errs: list[str]) -> tuple[int, list[str]]:
    seen: set[Path] = set()
    for h in sorted(md.iterdir()):
        if h.is_symlink():
            seen.add(h)
            _record_err(errs, f"{md.name}/{h.name}", f"Refusing symlink: {h}")
    resps = _safe_glob(md, "*/*.response.md", errs, seen)
    nums = [int(s) for p in resps if (s := p.name.split(".")[0]).isdigit()]
    revs = [p for p in _safe_glob(md, "*/*.review.json", errs, seen) if p.name[:-12].isdigit()]
    iss: list[str] = []
    for rp in revs:
        lbl = f"{md.name}/{rp.name}"
        rev = _safe_load_json(rp, errs, lbl)
        iss.extend(str(x) for x in _opt_list(rev, "issues", errs, lbl))
    return max(nums, default=0), iss


def _read_requests(run_dir: Path, errors: list[str] | None = None) -> dict[str, Any]:
    errs = errors if errors is not None else []
    req_root = run_dir / "requests"
    if run_dir.is_symlink():
        _record_err(errs, "requests", f"Refusing symlink run_dir: {run_dir}")
        return _req_out({}, 0, 0, {})
    if req_root.is_symlink():
        _record_err(errs, "requests", f"Refusing symlink dir: {req_root}")
        return _req_out({}, 0, 0, {})
    if not req_root.is_dir():
        return _req_out({}, 0, 0, {})
    att: dict[str, int] = {}
    ic: Counter[str] = Counter()
    fp = a3 = 0
    for md in sorted(req_root.iterdir()):
        if md.is_symlink():
            _record_err(errs, f"requests/{md.name}", f"Refusing symlink: {md}")
            continue
        if not md.is_dir():
            continue
        n, iss = _read_module_requests(md, errs)
        ic.update(classify_issue(x) for x in iss)
        if n > 0:
            att[md.name], fp, a3 = n, fp + int(n == 1 and not iss), a3 + int(n >= 3)
    return _req_out(att, fp, a3, dict(ic))


def _parse_driver_lines(log_dir: Path | None, errs: list[str]) -> tuple[bool, list[dict[str, Any]]]:
    lp = log_dir / "driver-log.jsonl" if log_dir else None
    if log_dir is not None and (log_dir.is_symlink() or (lp is not None and lp.is_symlink())):
        _record_err(errs, "driver-log.jsonl", f"Refusing symlink path: {lp or log_dir}")
        return False, []
    if not (lp and lp.is_file()):
        return False, []
    try:
        lines = lp.read_text("utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        _record_err(errs, "driver-log.jsonl", exc)
        return True, []
    recs: list[dict[str, Any]] = []
    for idx, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            _record_err(errs, f"driver-log.jsonl:{idx}", exc)
            continue
        if isinstance(row, dict):
            recs.append(row)
        else:
            _record_err(errs, f"driver-log.jsonl:{idx}", "expected JSON object")
    return True, recs


def _read_driver_log(log_dir: Path | None, errors: list[str] | None = None) -> dict[str, Any]:
    def _num(val: Any) -> float | None:
        return float(val) if isinstance(val, (int, float)) and not isinstance(val, bool) else None

    errs = errors if errors is not None else []
    present, recs = _parse_driver_lines(log_dir, errs)
    rep_recs = [
        r
        for r in recs
        if isinstance(a := r.get("attempt"), int) and not isinstance(a, bool) and a > 1
    ]
    rep_w = [w for r in rep_recs if (w := _num(r.get("wall_seconds"))) is not None]
    st = [v for r in recs if (v := _num(r.get("started_at_seconds"))) is not None]
    en = [v for r in recs if (v := _num(r.get("ended_at_seconds"))) is not None]
    raw = sum(_num(r.get("wall_seconds")) or 0.0 for r in recs)
    return {
        "present": present,
        "repair_calls": len(rep_recs),
        "truncated_read_retries": sum(1 for r in recs if r.get("retry") is True),
        "repair_median_seconds": round(statistics.median(rep_w), 3) if rep_w else 0.0,
        "compactions": sum(1 for r in recs if r.get("compacted") is True),
        "driver_errors": sum(1 for r in recs if r.get("error") or r.get("exit") not in (None, 0)),
        "wall_seconds": round(max(en) - min(st) if st and en else raw, 3),
    }


def _read_signature_scan(
    run_dir: Path, scan_json: Path | None, allow_cached: bool
) -> dict[str, Any]:
    if scan_json is not None:
        if scan_json.is_symlink():
            raise ValueError(f"Refusing symlink signature scan: {scan_json}")
        return parse_signature_scan(_load_json(scan_json))
    if allow_cached:
        p1 = run_dir.parent / f"{run_dir.name}-signature-scan.json"
        p2 = run_dir / "signature-scan.json"
        for cand in (p1, p2):
            if cand.is_symlink():
                raise ValueError(f"Refusing symlink signature scan: {cand}")
            if cand.is_file():
                return parse_signature_scan(_load_json(cand))
    req_root = run_dir / "requests"
    if req_root.is_symlink():
        raise ValueError(f"Refusing symlink requests dir: {req_root}")
    if not req_root.is_dir():
        return parse_signature_scan({})
    cmd = [sys.executable, str(QA_SCAN), str(run_dir)]
    if (proc := _run_cap(cmd, sanitized_env())).returncode not in (0, 3):
        raise RuntimeError(f"qa_signature_scan failed ({proc.returncode}): {proc.stderr.strip()}")
    if not isinstance(raw := json.loads(proc.stdout), dict):
        raise TypeError("qa_signature_scan did not return a JSON object")
    return parse_signature_scan(raw)


def _expected_modules(wf: dict[str, Any]) -> int:
    ins, prm, sel = wf.get("instructions"), wf.get("preset_requested_modules"), wf.get("selection")
    cands = (prm if sel != "explicit" else None, ins, prm, sel)
    return next((len(c) for c in cands if isinstance(c, (dict, list, tuple)) and c), 0)


def _pick_completion(run_dir: Path) -> dict[str, Any]:
    return {} if run_dir.is_symlink() else offline_loop_checks.pick_completion(run_dir)


def _empty_run_row(
    spec: ScoreSpec, execution_error: str | None = None, scan_error: str | None = None
) -> dict[str, Any]:
    req = _req_out({}, 0, 0, {})
    out: dict[str, Any] = {
        "issuer_id": spec.issuer_id,
        "run_dir": str(spec.run_dir),
        "expected_modules": 0,
        "complete": False,
        "completed_modules": 0,
        "cp_forecast_published": None,
        "forecast_failure": None,
        "delivery_blocks": 0,
        "delivery_unplaced": 0,
        "delivery_call": [],
        **req,
        **offline_loop_checks.split_issue_counts(req["issue_counts"]),
        "driver": _read_driver_log(None),
        "signature": parse_signature_scan({}),
        "second_reading": summarize_second_reading(None),
        "golden_facts": offline_loop_checks.check_golden_facts(spec.run_dir, None),
    }
    if execution_error is not None:
        out["execution_error"] = execution_error
    if scan_error is not None:
        out["scan_error"] = scan_error
    return out


def _score_signature(spec: ScoreSpec) -> tuple[dict[str, Any], str | None]:
    if spec.scan_error is not None:
        return parse_signature_scan({}), spec.scan_error
    try:
        return _read_signature_scan(spec.run_dir, spec.scan_json, spec.allow_cached_scan), None
    except _RUN_ERRORS as exc:
        err = _format_error(exc)
        print(f"Warning: signature scan failed for {spec.issuer_id}: {err}", file=sys.stderr)
        return parse_signature_scan({}), err


def score_run(spec: ScoreSpec) -> dict[str, Any]:
    """Compute full offline metrics for a single run folder."""
    errors: list[str] = []
    if spec.run_dir.is_symlink():
        sym_msg = f"Refusing symlink run_dir: {spec.run_dir}"
        _record_err(errors, "run_dir", sym_msg)
        err = spec.execution_error or _format_error(sym_msg)
        out = _empty_run_row(spec, err, spec.scan_error)
        if spec.execution_error is not None:
            out["artifact_errors"] = errors
        return out
    wf = _safe_load_json(spec.run_dir / "workflow.json", errors, "workflow.json", optional=True)
    comp = _pick_completion(spec.run_dir)
    expected = _expected_modules(wf)
    completed_mods = len(mods) if isinstance(mods := comp.get("modules"), dict) else 0
    deliv = offline_loop_checks.resolve_delivery_dir(spec.run_dir, comp)
    rvp = offline_loop_checks.delivery_file(deliv, "report-view.json", spec.run_dir)
    rv = _safe_load_json(rvp, errors, "report-view.json", optional=True)
    req = _read_requests(spec.run_dir, errors)
    sig, scan_err = _score_signature(spec)
    blocks = _opt_list(rv, "blocks", errors, "report-view.json")
    unplaced = _opt_list(rv, "unplaced", errors, "report-view.json")
    out = _empty_run_row(spec, spec.execution_error, scan_err)
    out.update(
        {
            "expected_modules": expected,
            "complete": bool(comp) and expected > 0 and completed_mods >= expected,
            "completed_modules": completed_mods,
            "cp_forecast_published": comp.get("cp_forecast_published") if comp else None,
            "forecast_failure": comp.get("forecast_failure"),
            "delivery_blocks": len(blocks),
            "delivery_unplaced": len(unplaced),
            "delivery_call": rv.get("call") or [],
            **req,
            **offline_loop_checks.split_issue_counts(req["issue_counts"]),
            "driver": _read_driver_log(spec.log_dir, errors),
            "signature": sig,
            "second_reading": summarize_second_reading(spec.second_reading_dir, errors),
            "golden_facts": offline_loop_checks.check_golden_facts(
                spec.run_dir, spec.golden_facts_path
            ),
        }
    )
    if errors:
        out["artifact_errors"] = errors
    return out


def _safe_score_run(spec: ScoreSpec) -> dict[str, Any]:
    try:
        return score_run(spec)
    except _RUN_ERRORS as exc:
        cause = _format_error(exc)
        out = _empty_run_row(spec, spec.execution_error or cause, spec.scan_error)
        if spec.execution_error is not None:
            errs: list[str] = []
            _record_err(errs, f"scoring ({spec.issuer_id})", exc)
            out["artifact_errors"] = errs
        else:
            print(f"Warning: scoring failed for {spec.issuer_id}: {cause}", file=sys.stderr)
        return out


def evaluate_regressions(cand: dict[str, Any], base: dict[str, Any] | None) -> list[str]:
    """Apply hard regression guards to a candidate run."""
    reasons: list[str] = []
    if not cand.get("complete"):
        reasons.append("completion_drop" if base and base.get("complete") else "incomplete_run")
    elif cand.get("execution_error"):
        reasons.append("incomplete_run")
    sig, sr, gf = cand["signature"], cand["second_reading"], cand.get("golden_facts") or {}
    base_s2 = int(base["signature"]["S2_missing_upstreams"]) if base else 0
    s6_need = sig["S6_testable"] or int(sig["S6_expected_cells"]) > 0
    s6_bad = sig["S6_present"] and (
        int(sig["S6_mismatch_count"]) != 0 or (s6_need and not sig["S6_complete"])
    )
    checks = (
        (int(sig["S2_missing_upstreams"]) > base_s2, "s2_missing_upstreams_regression"),
        (s6_bad, "s6_forecast_regression"),
        (int(cand.get("delivery_unplaced") or 0) > 0, "delivery_unplaced"),
        (int(sig["read_errors_count"]) > 0, "signature_read_errors"),
        (sr.get("status") == "missing", "second_reading_missing"),
        (
            int(sr.get("parser_empty_unrecovered_with_ocr_figures") or 0) > 0,
            "second_reading_unrecovered_ocr_figures",
        ),
        (gf.get("status") == "missing", "golden_facts_missing"),
        (int(gf.get("failed") or 0) > 0, "golden_facts_failed"),
        (bool(cand.get("execution_error")), "execution_error"),
        (bool(cand.get("artifact_errors")), "corrupt_artifact"),
        (bool(cand.get("scan_error")), "signature_scan_failed"),
    )
    return [*reasons, *(label for hit, label in checks if hit)]


def _format_issuer_errors(issuer_id: str, cand: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    if err := cand.get("execution_error"):
        lines.append(f"- `{issuer_id}`: {err}")
    if scan_err := cand.get("scan_error"):
        lines.append(f"- `{issuer_id}` (scan): {scan_err}")
    for art_err in cand.get("artifact_errors") or ():
        lines.append(f"- `{issuer_id}` (artifact): {art_err}")
    return lines


def _render_scorecard_md(sc: dict[str, Any]) -> str:
    ad, cs = sc["analytical_defects"], sc["analytical_defects"]["cross_surface"]
    gf_tot = cs["golden_facts_failed"] + cs["golden_facts_missing"]
    h1 = (
        f"# Offline Multi-Issuer Scorecard\n\n- PDF backend: `{sc['pdf_backend']}` | "
        f"Hard regressions: **{sc['total_regressions']}** | Analytical issues: "
        f"**{sc['analytical_issue_count']}** | Formatting friction: "
        f"**{sc['formatting_issue_count']}** | Other: **{sc['other_issue_count']}**\n"
        f"- Analytical signals: **{ad['total_signals']}** "
        f"(review={sc['analytical_issue_count']}, S2={cs['S2_missing_upstreams']}, "
        f"S6={cs['S6_mismatch_count']}, S6_inv={cs['S6_invalid_count']}, GF={gf_tot})\n"
    )
    h2 = "| Issuer | Pathway | Complete | 1st-Pass | Att-3 | Repairs | Analytical | Formatting | "
    h2 += "Other | S2 | S6 | Unpl | D1119 | GF | Reg |"
    h3 = "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|"
    lines = [h1, h2, h3]
    s3_nc = s5_in = sr_gaps = sr_miss = sr_unv = 0
    err_lines: list[str] = []
    for r in sc["issuers"]:
        c, s, sr = r["candidate"], r["candidate"]["signature"], r["candidate"]["second_reading"]
        err_lines.extend(_format_issuer_errors(str(r["issuer_id"]), c))
        gf = c["golden_facts"]
        gf_txt = f"{gf['passed']}/{gf['checked']}" if gf["status"] == "ok" else "missing"
        if gf["status"] == "not_provided":
            gf_txt = "-"
        unv = int(sr.get("parser_empty_ocr_unverified") or 0)
        s3_nc += int(s["S3_not_checked"])
        s5_in += int(s["S5_not_supplied_with_input"])
        sr_gaps += int(sr.get("not_read_pages") or 0) + int(sr.get("not_checked_sources") or 0)
        sr_unv += unv
        unrec = sr.get("parser_empty_unrecovered_with_ocr_figures", "-")
        d1119 = f"{unrec} ({unv} unv)" if unv else str(unrec)
        if sr.get("status") == "missing":
            d1119 = "missing"
        sr_miss += int(sr.get("status") == "missing")
        v = int(s["S6_mismatch_count"])
        s6 = ("invalid" if v < 0 else str(v)) if s["S6_present"] else "n/a"
        lines.append(
            f"| {r['issuer_id']} | {r['pathway']} | {c['complete']} | {c['first_pass_rate']:.1%}"
            + f" | {c['attempt_3_count']} | {c['driver']['repair_calls']} | "
            + f"{c['analytical_issue_count']} | {c['formatting_issue_count']} | "
            + f"{c['other_issue_count']} | {s['S2_missing_upstreams']} | {s6} | "
            + f"{c['delivery_unplaced']} | {d1119} | {gf_txt} | "
            + f"{', '.join(r['regressions']) or 'none'} |"
        )
    th = "| Cluster | Count | Fix Class | Calibration | Tradeoff / Action |"
    lines += ["\n## Code vs Instruction & Rule Calibration Triage\n", th, "|---|---:|---|---|---|"]
    for d in sc["ranked_defects"]:
        fix, cal, note = _TRIAGE.get(d["category"], _TRIAGE["other"])
        lines.append(f"| `{d['category']}` | {d['count']} | `{fix}` | `{cal}` | {note} |")
    if bs_tot := s3_nc + s5_in + sr_gaps + sr_miss + sr_unv:
        lines.append(
            f"| `blind_spots` (S3_nc={s3_nc}, S5_in={s5_in}, D1119_gaps={sr_gaps}, "
            + f"D1119_missing={sr_miss}, D1119_unv={sr_unv}) | {bs_tot} | `check-or-rule` "
            + "| `too_loose` | Tighten checker/OCR coverage before loosening gates. |"
        )
    if err_lines:
        lines += ["\n## Execution Errors\n", *err_lines]
    lines.append("\n> Loosening any rule/gate requires an owner ruling (`docs/rulings/`).")
    return "\n".join(lines) + "\n"


def _resolve_gf_path(item: dict[str, Any], base_dir: Path) -> Path | None:
    if "golden_facts_path" not in item:
        return None
    if not isinstance(gf := item["golden_facts_path"], str) or not gf.strip():
        raise ValueError("golden_facts_path must be a non-empty path string")
    return p if (p := Path(gf)).is_absolute() else (base_dir / p)


def load_manifest(manifest_path: Path) -> dict[str, Any]:
    """Load and validate an `offline-issuer-loop-manifest/1` file."""
    data = _load_json(manifest_path)
    iss = data.get("issuers")
    if data.get("schema") != MANIFEST_SCHEMA or not isinstance(iss, list) or not iss:
        raise ValueError(f"Invalid manifest schema or empty issuers list in {manifest_path}")
    seen: set[str] = set()
    for idx, item in enumerate(iss):
        if not isinstance(item, dict):
            raise TypeError(f"Issuer entry #{idx} must be a JSON object in {manifest_path}")
        iid = item.get("issuer_id")
        if not isinstance(iid, str) or not ISSUER_ID_RE.fullmatch(iid):
            raise ValueError(f"Invalid issuer_id {iid!r} in {manifest_path}")
        if iid in seen:
            raise ValueError(f"Duplicate issuer_id {iid!r} in {manifest_path}")
        _resolve_gf_path(item, manifest_path.parent)
        seen.add(iid)
    return data


def _score_one(
    item: dict[str, Any],
    out_dir: Path,
    ovr: ScoreSpec | None,
    allow_cached: bool,
    manifest_dir: Path | None = None,
) -> dict[str, Any]:
    def _logs(d: Path, val: Any) -> Path | None:
        sib = d.parent / f"{d.name}-logs"
        return Path(val) if val else (sib if sib.is_dir() else None)

    iid = str(item["issuer_id"])
    cdir = Path(raw) if (raw := item.get("existing_run_dir")) else out_dir / iid
    sr_raw, auto = item.get("second_reading_dir"), out_dir / f"{iid}-second-reading"
    sr_dir = Path(sr_raw) if sr_raw else (auto if auto.is_dir() else None)
    logs = _logs(cdir, item.get("existing_log_dir"))
    gf_path = _resolve_gf_path(item, manifest_dir or Path.cwd())
    if ovr is not None and not ovr.golden_facts_path:
        ovr = replace(ovr, golden_facts_path=gf_path)
    cand = _safe_score_run(ovr or ScoreSpec(iid, cdir, logs, sr_dir, None, allow_cached, gf_path))
    base = None
    if rb := item.get("baseline_run_dir"):
        b_logs = _logs(Path(rb), item.get("baseline_log_dir"))
        base = _safe_score_run(ScoreSpec(iid, Path(rb), b_logs, None, None, allow_cached))
    deltas = None
    if base is not None:
        cs, bs = cand["signature"], base["signature"]
        deltas = {
            "first_pass_rate_delta": round(cand["first_pass_rate"] - base["first_pass_rate"], 4),
            "attempt_3_delta": int(cand["attempt_3_count"]) - int(base["attempt_3_count"]),
            "repair_calls_delta": cand["driver"]["repair_calls"] - base["driver"]["repair_calls"],
            "s2_delta": int(cs["S2_missing_upstreams"]) - int(bs["S2_missing_upstreams"]),
            "s4_delta": int(cs["S4_compactions"]) - int(bs["S4_compactions"]),
        }
    return {
        "issuer_id": iid,
        "pathway": str(item.get("pathway") or ""),
        "candidate": cand,
        "baseline": base,
        "deltas": deltas,
        "regressions": evaluate_regressions(cand, base),
    }


def score_manifest(
    manifest_path: Path,
    out_dir: Path,
    overrides: dict[str, ScoreSpec] | None = None,
    selected_ids: set[str] | None = None,
    allow_cached_scan: bool = False,
) -> int:
    """Score manifest issuers and write `scorecard.json` and `scorecard.md`."""
    manifest = load_manifest(manifest_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    agg: Counter[str] = Counter()
    for item in manifest["issuers"]:
        iid = str(item["issuer_id"])
        unselected = selected_ids is not None and iid not in selected_ids
        if unselected and not item.get("existing_run_dir") and not (out_dir / iid).exists():
            continue
        ovr_spec = (overrides or {}).get(iid)
        row = _score_one(item, out_dir, ovr_spec, allow_cached_scan, manifest_path.parent)
        results.append(row)
        agg.update(row["candidate"]["issue_counts"])
    ranked_items = sorted(agg.items(), key=lambda x: (-x[1], x[0]))
    buckets = offline_loop_checks.build_scorecard_buckets(results, agg)
    card = {
        "schema": "offline-issuer-loop-scorecard/1",
        "pdf_backend": "pypdfium2" if importlib.util.find_spec("pypdfium2") else "pypdf",
        "total_regressions": (total_reg := sum(len(row["regressions"]) for row in results)),
        **buckets,
        "ranked_defects": [{"category": k, "count": v} for k, v in ranked_items],
        "issuers": results,
    }
    for name, text in (
        ("scorecard.json", json.dumps(card, indent=2) + "\n"),
        ("scorecard.md", _render_scorecard_md(card)),
    ):
        if (target := out_dir / name).is_symlink():
            raise FileExistsError(f"Refusing to overwrite symlink: {target}")
        target.write_text(text, encoding="utf-8")
    return 1 if total_reg > 0 else 0


def _real_files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if not p.is_symlink() and p.is_file())


def _flags(**kw: object) -> list[str]:
    return [x for k, v in kw.items() for x in (f"--{k.replace('_', '-')}", str(v))]


def _run_second_reading(
    issuer_id: str, ctx_path: Path, pdfs: list[Path], sr_dir: Path, env: dict[str, str]
) -> None:
    with tempfile.TemporaryDirectory(prefix="oil-sr-") as temp:
        root = Path(temp)
        shutil.copy2(ctx_path, staged := root / "context.json")
        src_args: list[str] = []
        for idx, pdf in enumerate(pdfs, 1):
            shutil.copy2(pdf, root / (rel := f"pdf_{idx:03d}.pdf"))
            src_args += ["--source", f"pdf_{idx:03d}={rel}:pdf"]
        cmd = [sys.executable, "-m", "deploy_workflow.context", "prepare", *src_args]
        cmd += _flags(context=staged, root=root, run_id=f"{issuer_id}-sr", destination=sr_dir)
        if (proc := _run_cap(cmd, env=env)).returncode != 0:
            err_txt = _format_error(proc.stderr)
            print(f"Warning: D1119 failed for {issuer_id}: {err_txt}", file=sys.stderr)


def _build_commands(
    item: dict[str, Any], out_dir: Path, args: argparse.Namespace
) -> tuple[list[str], list[str]]:
    iid, max_c = str(item["issuer_id"]), int(item.get("max_calls") or 65)
    run_dir, log_dir = out_dir / iid, out_dir / f"{iid}-logs"
    cpos = [sys.executable, "-m", "deploy_workflow.owners.cpos_launch"]
    cpos += _flags(config="host", prior="none", context=item["context_path"])
    cpos += _flags(sources=item["sources_dir"], out=run_dir, parallel_modules=args.parallel_modules)
    drv = [sys.executable, str(ROOT / "tools/host_codex_driver.py")]
    drv += _flags(pinned=run_dir / "pinned.txt", log_dir=log_dir, model=args.model)
    drv += _flags(effort=args.effort, tier=args.tier, call_timeout=2700, max_calls=max_c)
    return cpos, [*drv, "--", *cpos]


def _execute_issuer(
    item: dict[str, Any],
    out_dir: Path,
    args: argparse.Namespace,
    env: dict[str, str],
) -> ScoreSpec:
    iid, ctx, src = str(item["issuer_id"]), Path(item["context_path"]), Path(item["sources_dir"])
    run_dir, log_dir = out_dir / iid, out_dir / f"{iid}-logs"
    scan_path, sr_dir = out_dir / f"{iid}-signature-scan.json", out_dir / f"{iid}-second-reading"
    cpos_cmd, driver_cmd = _build_commands(item, out_dir, args)
    out_dir.mkdir(parents=True, exist_ok=True)
    if (prep := _run_cap(cpos_cmd, env=env)).returncode not in (0, 3):
        raise RuntimeError(f"cpos_launch failed ({prep.returncode}): {prep.stderr.strip()}")
    pins = {ctx.resolve(), *(p.resolve() for p in _real_files(src))}
    for ln in prep.stdout.splitlines():
        m = SOURCE_STAGED_RE.match(ln.strip())
        if m and not (s := Path(m[1])).is_symlink() and s.is_file():
            pins.add(s.resolve())
    (run_dir / "pinned.txt").write_text("\n".join(sorted(str(p) for p in pins)) + "\n", "utf-8")
    git_p = _run_cap([shutil.which("git") or "git", "rev-parse", "HEAD"], cwd=ROOT)
    (run_dir / "candidate.txt").write_text((git_p.stdout.strip() or "unknown") + "\n", "utf-8")
    if subprocess.run(driver_cmd, env=env, check=False).returncode != 0:
        raise RuntimeError(f"host_codex_driver failed for {iid}")
    scan_cmd = [sys.executable, str(QA_SCAN), str(run_dir), "--json", str(scan_path)]
    if (scan := _run_cap(scan_cmd, env=env)).returncode not in (0, 3):
        raise RuntimeError(f"qa_signature_scan failed ({scan.returncode}): {scan.stderr.strip()}")
    pdfs = [p for p in _real_files(src) if p.suffix.lower() == ".pdf"]
    if sr_expected := bool(pdfs) and args.second_reading in ("on", "auto"):
        _run_second_reading(iid, ctx, pdfs, sr_dir, env)
    gf_p = _resolve_gf_path(item, args.manifest.parent)
    sr_out = sr_dir if sr_expected else None
    return ScoreSpec(iid, run_dir, log_dir, sr_out, scan_path, False, gf_p)


def _preflight_for_run(args: argparse.Namespace) -> int | None:
    if not args.preflight:
        return None
    if args.dry_run:
        print("[dry-run] preflight: enabled")
        return None
    pre = offline_loop_checks.run_preflight(driver_path=ROOT / "tools" / "host_codex_driver.py")
    print(offline_loop_checks.format_preflight_summary(pre))
    return None if pre["ok"] else 1


def _validate_active_items(active: list[dict[str, Any]], out_dir: Path) -> None:
    for item in active:
        iid = str(item["issuer_id"])
        for sfx in ("", "-logs", "-signature-scan.json", "-second-reading"):
            if os.path.lexists(target := out_dir / f"{iid}{sfx}"):
                raise FileExistsError(f"Refusing to overwrite existing output: {target}")
        if not Path(item["context_path"]).is_file() or not Path(item["sources_dir"]).is_dir():
            raise FileNotFoundError(f"Missing context_path or sources_dir for {iid}")


def _format_error(exc: BaseException | str) -> str:
    raw = str(exc) if isinstance(exc, BaseException) else exc
    cleaned = " ".join(offline_loop_checks._redact_text(raw).split())
    if not cleaned:
        cleaned = type(exc).__name__ if isinstance(exc, BaseException) else "error"
    return f"{cleaned[:237]}..." if len(cleaned) > 240 else cleaned


def _validate_scan_json(scan_path: Path) -> str | None:
    if scan_path.is_symlink():
        return _format_error(f"Refusing symlink signature scan: {scan_path}")
    try:
        raw = json.loads(scan_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as json_exc:
        return _format_error(json_exc)
    if not isinstance(raw, dict):
        return _format_error(f"Expected JSON object in {scan_path}")
    return None


def _precheck_partial_scan(
    run_dir: Path, scan_path: Path, initial_err: str | None
) -> tuple[bool, Path | None, str | None]:
    if initial_err is not None:
        return False, None, initial_err
    if scan_path.is_symlink():
        return False, None, _format_error(f"Refusing symlink signature scan: {scan_path}")
    if run_dir.is_symlink():
        return False, None, _format_error(f"Refusing symlink run_dir: {run_dir}")
    if scan_path.is_file():
        err = _validate_scan_json(scan_path)
        return False, (scan_path if err is None else None), err
    if os.path.lexists(scan_path):
        return False, None, _format_error(f"Unexpected signature scan path: {scan_path}")
    return run_dir.is_dir(), None, None


def _finish_partial_scan(
    scan: subprocess.CompletedProcess[str], scan_path: Path
) -> tuple[Path | None, str | None]:
    if scan_path.is_symlink():
        return None, _format_error(f"Refusing symlink signature scan: {scan_path}")
    if scan.returncode in (0, 3) and scan_path.is_file():
        err = _validate_scan_json(scan_path)
        return (scan_path, None) if err is None else (None, err)
    msg = f"qa_signature_scan failed ({scan.returncode}): {scan.stderr.strip()}"
    return None, _format_error(msg)


def _maybe_partial_second_reading(
    item: dict[str, Any], args: argparse.Namespace, env: dict[str, str]
) -> bool:
    iid = str(item["issuer_id"])
    ctx, src = Path(item["context_path"]), Path(item["sources_dir"])
    sr_dir = args.out / f"{iid}-second-reading"
    sr_json = sr_dir / "second-reading.json"
    sr_expected = False
    try:
        if src.is_symlink():
            raise OSError(f"Refusing symlink sources_dir: {src}")
        pdfs = [p for p in _real_files(src) if p.suffix.lower() == ".pdf"]
        sr_expected = bool(pdfs) and args.second_reading in ("on", "auto")
        if sr_expected:
            if sr_dir.is_symlink() or sr_json.is_symlink():
                raise OSError(f"Refusing symlink D1119 path: {sr_dir}")
            if not sr_json.is_file():
                _run_second_reading(iid, ctx, pdfs, sr_dir, env)
    except (OSError, RuntimeError) as sr_exc:
        msg = f"Warning: partial D1119 failed for {iid}: {_format_error(sr_exc)}"
        print(msg, file=sys.stderr)
    return sr_expected


def _collect_partial_artifacts(
    item: dict[str, Any],
    args: argparse.Namespace,
    env: dict[str, str],
    exc: Exception,
) -> ScoreSpec:
    iid = str(item["issuer_id"])
    run_dir, log_dir = args.out / iid, args.out / f"{iid}-logs"
    scan_path, sr_dir = args.out / f"{iid}-signature-scan.json", args.out / f"{iid}-second-reading"
    exec_err = _format_error(exc)
    init_err = exec_err if exec_err.startswith("qa_signature_scan failed") else None
    should_scan, scan_out, scan_err = _precheck_partial_scan(run_dir, scan_path, init_err)
    if should_scan:
        scan_cmd = [sys.executable, str(QA_SCAN), str(run_dir), "--json", str(scan_path)]
        try:
            scan = _run_cap(scan_cmd, env=env)
        except OSError as scan_exc:
            scan_err = _format_error(scan_exc)
        else:
            scan_out, scan_err = _finish_partial_scan(scan, scan_path)
    if scan_err is not None and init_err is None:
        print(f"Warning: partial scan failed for {iid}: {scan_err}", file=sys.stderr)
    sr_expected = _maybe_partial_second_reading(item, args, env)
    gf_p = _resolve_gf_path(item, args.manifest.parent)
    return ScoreSpec(
        iid,
        run_dir,
        log_dir,
        sr_dir if sr_expected else None,
        scan_out,
        False,
        gf_p,
        execution_error=exec_err,
        scan_error=scan_err,
    )


def _run_one_issuer(
    item: dict[str, Any], args: argparse.Namespace, env: dict[str, str]
) -> ScoreSpec:
    iid = str(item["issuer_id"])
    try:
        return _execute_issuer(item, args.out, args, env)
    except (RuntimeError, OSError) as exc:
        if getattr(args, "fail_fast", False):
            raise
        print(f"Warning: {iid} failed: {_format_error(exc)}", file=sys.stderr)
        return _collect_partial_artifacts(item, args, env, exc)


def _select_items(args: argparse.Namespace) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = load_manifest(args.manifest)["issuers"]
    if not args.issuers:
        return items
    by_id = {str(i["issuer_id"]): i for i in items}
    if miss := [m for m in args.issuers if m not in by_id]:
        raise ValueError(f"Unknown --issuers id(s): {', '.join(miss)}")
    return [by_id[m] for m in args.issuers]


def _print_dry_run(item: dict[str, Any], args: argparse.Namespace) -> None:
    iid = str(item["issuer_id"])
    has_pdfs = any(p.suffix.lower() == ".pdf" for p in _real_files(Path(item["sources_dir"])))
    use_sr = has_pdfs and args.second_reading in ("auto", "on")
    cpos_cmd, driver_cmd = _build_commands(item, args.out, args)
    print(
        f"[dry-run] {iid}: has_pdfs={has_pdfs} second_reading={use_sr}\n"
        + f"  cpos:   {' '.join(cpos_cmd)}\n"
        + f"  driver: {' '.join(driver_cmd)}"
    )


def run_loop(args: argparse.Namespace) -> int:
    """Execute or dry-run the offline multi-issuer loop and produce scorecards."""
    if not 1 <= args.parallel_modules <= 4:
        raise ValueError("--parallel-modules must be between 1 and 4")
    if (pre_rc := _preflight_for_run(args)) is not None:
        return pre_rc
    items = _select_items(args)
    env = sanitized_env()
    active = [i for i in items if not (i.get("existing_run_dir") and not args.rerun_existing)]
    _validate_active_items(active, args.out)
    if args.dry_run:
        for item in active:
            _print_dry_run(item, args)
        return 0
    overrides = {str(item["issuer_id"]): _run_one_issuer(item, args, env) for item in active}
    selected = {str(i["issuer_id"]) for i in items} if args.issuers else None
    return score_manifest(args.manifest, args.out, overrides, selected)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True)
    run_cmd, score_cmd = sub.add_parser("run"), sub.add_parser("score")
    for p in (run_cmd, score_cmd):
        p.add_argument("--manifest", type=Path, required=True)
        p.add_argument("--out", type=Path, required=True)
    run_cmd.add_argument("--issuers", nargs="+")
    run_cmd.add_argument("--parallel-modules", type=int, default=4)
    run_cmd.add_argument("--model", default="gpt-6.2-sol")
    run_cmd.add_argument("--effort", choices=("medium", "high"), default="medium")
    run_cmd.add_argument("--tier", choices=("default", "fast", "ultrafast"), default="ultrafast")
    run_cmd.add_argument("--second-reading", choices=("auto", "on", "off"), default="auto")
    run_cmd.add_argument("--rerun-existing", action="store_true")
    run_cmd.add_argument("--dry-run", action="store_true")
    run_cmd.add_argument("--preflight", action="store_true")
    run_cmd.add_argument("--fail-fast", action="store_true")
    score_cmd.add_argument("--allow-cached-scan", action="store_true")
    pre_cmd = sub.add_parser("preflight")
    pre_cmd.add_argument("--codex-bin", default="codex")
    pre_cmd.add_argument("--driver", type=Path, default=ROOT / "tools" / "host_codex_driver.py")
    pre_cmd.add_argument("--skip-codex-exec", action="store_true")
    pre_cmd.add_argument("--json", type=Path, dest="json_out")
    args = parser.parse_args(argv)
    try:
        if args.command == "preflight":
            rep = offline_loop_checks.run_preflight(
                codex_bin=args.codex_bin,
                driver_path=args.driver,
                skip_codex_exec=args.skip_codex_exec,
                json_out=args.json_out,
            )
            print(offline_loop_checks.format_preflight_summary(rep))
            return 0 if rep["ok"] else 1
        if args.command == "run":
            return run_loop(args)
        return score_manifest(args.manifest, args.out, allow_cached_scan=args.allow_cached_scan)
    except (OSError, TypeError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"offline_issuer_loop: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
