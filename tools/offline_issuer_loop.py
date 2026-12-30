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
MANIFEST_SCHEMA = "offline-issuer-loop-manifest/1"
PROVIDER_KEYS = offline_loop_checks.PROVIDER_KEYS
OCR_MARK = "OCR text: the page has no text layer"
DOT_LEADER_NOISE = re.compile(r"^-?0(?:\.0+){2,}$|^-?0{2,}$")
SOURCE_STAGED_RE = re.compile(r"^Source:\s+.+?\s+sha256\s+[0-9a-f]{64}\s+at\s+(.+)$")
_PROV = ("unlisted", "provenance", "not in", "missing", "sha256")
_TRIAGE = {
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
    signature_scan_path: Path | None = None
    golden_facts_path: Path | None = None


def sanitized_env() -> dict[str, str]:
    """Return a child environment with all provider API keys stripped."""
    return offline_loop_checks.sanitized_env()


def detect_pdf_backend() -> str:
    """Report the active primary PDF backend."""
    return "pypdfium2" if importlib.util.find_spec("pypdfium2") is not None else "pypdf"


def resolve_log_dir(run_dir: Path, explicit: str | Path | None) -> Path | None:
    """Resolve explicit log dir or `<run>-logs` sibling if it exists."""
    sib = run_dir.parent / f"{run_dir.name}-logs"
    return Path(explicit) if explicit else (sib if sib.is_dir() else None)


def classify_issue(text: str) -> str:
    """Classify a checker issue string using strict precedence."""
    low = text.lower()
    prov = "## sources" in low or ("source" in low and any(w in low for w in _PROV))
    checks = (
        ("sources_provenance", prov),
        ("forecast_inputs", "forecast inputs" in low or "forecast_lines" in low),
        ("lead_format_or_figure", "lead" in low),
        ("coverage_unit_label", "### coverage data" in low and "write unit as" in low),
        ("markdown_table", "markdown table" in low or "separator row" in low),
        ("fidelity_figure", "fidelity check" in low),
        ("basis_line", "basis line" in low or "basis:" in low),
    )
    return next((cat for cat, hit in checks if hit), "other")


def _load_json(path: Path) -> dict[str, Any]:
    if not isinstance(raw := json.loads(path.read_text(encoding="utf-8")), dict):
        raise ValueError(f"Expected JSON object in {path}")
    return raw


def _run_cap(
    cmd: list[str], env: dict[str, str] | None = None, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, env=env, cwd=cwd, capture_output=True, text=True, check=False)


def _sum_int(items: list[dict[str, Any]], key: str) -> int:
    return sum(int(m.get(key) or 0) for m in items)


def _fallback_ocr_map(pack_path: Path) -> tuple[bool, dict[str, set[str]]]:
    if not pack_path.is_file():
        return False, {}
    return True, {
        str(s.get("source_id") or ""): {
            str(it.get("locator") or "")
            for it in s.get("coverage") or []
            if isinstance(it, dict) and str(it.get("limitation") or "").startswith(OCR_MARK)
        }
        for s in (_load_json(pack_path).get("sources") or []) if isinstance(s, dict)
    }


def summarize_second_reading(pack_dir: Path | None) -> dict[str, Any]:
    """Summarize D1119 `second-reading.json` cross-checked against `pack.json`."""
    if pack_dir is None:
        return {"status": "not_provided"}
    if not (sr_path := pack_dir / "second-reading.json").is_file():
        return {"status": "missing"}
    has_pack, fb_map = _fallback_ocr_map(pack_dir / "pack.json")
    sources = [s for s in _load_json(sr_path).get("sources") or [] if isinstance(s, dict)]
    c: Counter[str] = Counter()
    for src in sources:
        fb = fb_map.get(str(src.get("source_id") or ""), set())
        c["nc"] += int(bool(src.get("not_checked")))
        c["nr"] += len(src.get("not_read") or [])
        for page in [p for p in src.get("pages") or [] if isinstance(p, dict)]:
            c["pg"] += 1
            keys = list(ocr.keys()) if isinstance(ocr := page.get("ocr_only"), dict) else []
            noise = sum(1 for k in keys if DOT_LEADER_NOISE.fullmatch(str(k)))
            c["noise"] += noise
            if has_pack and str(page.get("locator") or "") in fb:
                c["fb"] += 1
            elif bool(page.get("parser_empty")) and len(keys) > noise:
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


def parse_signature_scan(data: dict[str, Any]) -> dict[str, Any]:
    """Aggregate `qa_signature_scan.py` output across modules."""
    mods = [m for k, m in data.items() if k != "read_errors" and isinstance(m, dict)]
    s3s = [s3 for m in mods if isinstance(s3 := m.get("S3_method_checks"), dict)]
    cp2g: dict[str, Any] = raw if (has_s6 := isinstance(raw := data.get("CP-2G"), dict)) else {}
    mm = cp2g.get("S6_forecast_mismatches")
    return {
        "read_errors_count": len(data.get("read_errors") or []),
        "S2_missing_upstreams": sum(
            len(s2) for m in mods
            if isinstance(s2 := m.get("S2_required_upstreams_missing_from_basis"), dict)
        ),
        "S6_present": has_s6,
        "S6_testable": bool(cp2g.get("S6_testable")),
        "S6_complete": bool(cp2g.get("S6_complete")),
        "S6_rows_compared": int(cp2g.get("S6_rows_compared") or 0),
        "S6_expected_cells": int(cp2g.get("S6_expected_cells") or 0),
        "S6_mismatch_count": len(mm) if isinstance(mm, dict) else 0,
        "S1_search_no_hits": _sum_int(mods, "S1_search_no_hits_indicative"),
        "S4_compactions": _sum_int(mods, "S4_compaction_or_near_limit_events"),
        "S5_not_supplied": _sum_int(mods, "S5_not_supplied_indicative"),
        "S5_not_supplied_with_input": _sum_int(mods, "S5_not_supplied_with_input_indicative"),
        "S3_agreed_by_value": _sum_int(s3s, "agreed_by_value"),
        "S3_not_checked": _sum_int(s3s, "not_checked"),
        "S3_not_calculable": _sum_int(s3s, "not_calculable"),
    }


def _read_requests(run_dir: Path) -> dict[str, Any]:
    att: dict[str, int] = {}
    ic: Counter[str] = Counter()
    fp = a3 = 0
    if (req_root := run_dir / "requests").is_dir():
        for md in sorted(p for p in req_root.iterdir() if p.is_dir()):
            nums = [
                int(s) for p in md.glob("*/*.response.md") if (s := p.name.split(".")[0]).isdigit()
            ]
            revs = sorted(
                rp for rp in md.glob("*/*.review.json")
                if rp.name.removesuffix(".review.json").isdigit()
            )
            iss = [str(x) for rp in revs for x in (_load_json(rp).get("issues") or [])]
            ic.update(classify_issue(x) for x in iss)
            if (n := max(nums, default=0)) > 0:
                att[md.name], fp, a3 = n, fp + int(n == 1 and not iss), a3 + int(n >= 3)
    return {
        "modules_with_requests": len(att),
        "attempts_by_module": att,
        "first_pass_count": fp,
        "first_pass_rate": round(fp / len(att), 4) if att else 0.0,
        "attempt_3_count": a3,
        "issue_counts": dict(ic),
    }


def _num(val: Any) -> float | None:
    return float(val) if isinstance(val, (int, float)) and not isinstance(val, bool) else None


def _read_driver_log(log_dir: Path | None) -> dict[str, Any]:
    lp = log_dir / "driver-log.jsonl" if log_dir else None
    present = bool(lp and lp.is_file())
    recs = (
        [json.loads(x) for x in lp.read_text("utf-8").splitlines() if x.strip()]
        if present and lp else []
    )
    rep_w = [
        w for r in recs
        if int(r.get("attempt") or 0) > 1 and (w := _num(r.get("wall_seconds"))) is not None
    ]
    st = [v for r in recs if (v := _num(r.get("started_at_seconds"))) is not None]
    en = [v for r in recs if (v := _num(r.get("ended_at_seconds"))) is not None]
    raw = sum(_num(r.get("wall_seconds")) or 0.0 for r in recs)
    return {
        "present": present,
        "repair_calls": sum(1 for r in recs if int(r.get("attempt") or 0) > 1),
        "truncated_read_retries": sum(1 for r in recs if r.get("retry") is True),
        "repair_median_seconds": round(statistics.median(rep_w), 3) if rep_w else 0.0,
        "compactions": sum(1 for r in recs if r.get("compacted") is True),
        "driver_errors": sum(1 for r in recs if r.get("error") or r.get("exit") not in (None, 0)),
        "wall_seconds": round(max(en) - min(st) if st and en else raw, 3),
    }


def _read_signature_scan(run_dir: Path, scan_path: Path | None) -> dict[str, Any]:
    paths = (
        scan_path, run_dir.parent / f"{run_dir.name}-signature-scan.json",
        run_dir / "signature-scan.json",
    )
    if cands := [p for p in paths if p is not None and p.is_file()]:
        return parse_signature_scan(_load_json(cands[0]))
    if not (run_dir / "requests").is_dir():
        return parse_signature_scan({})
    proc = _run_cap(
        [sys.executable, str(ROOT / "tools" / "qa_signature_scan.py"), str(run_dir)],
        sanitized_env(),
    )
    if proc.returncode not in (0, 3):
        raise RuntimeError(f"qa_signature_scan failed ({proc.returncode}): {proc.stderr.strip()}")
    return parse_signature_scan(json.loads(proc.stdout))


def _expected_modules(wf: dict[str, Any]) -> int:
    ins, prm = wf.get("instructions"), wf.get("preset_requested_modules")
    if wf.get("selection") != "explicit" and isinstance(prm, (list, tuple)) and prm:
        return len(prm)
    if isinstance(ins, (dict, list, tuple)) and ins:
        return len(ins)
    if isinstance(prm, (list, tuple)) and prm:
        return len(prm)
    return len(sel) if isinstance(sel := wf.get("selection"), (list, tuple)) else 0


def score_run(spec: ScoreSpec) -> dict[str, Any]:
    """Compute full offline metrics for a single run folder."""
    wf = _load_json(wfp) if (wfp := spec.run_dir / "workflow.json").is_file() else {}
    files = sorted(spec.run_dir.glob("completed-*.json"))
    comp = _load_json(files[-1]) if files else {}
    delivs = sorted(
        (p for p in (spec.run_dir / "deliveries").glob("*") if p.is_dir()),
        key=lambda p: (r.stat() if (r := p / "delivery.json").exists() else p.stat()).st_mtime_ns,
    )
    rv = _load_json(rvp) if delivs and (rvp := delivs[-1] / "report-view.json").is_file() else {}
    req = _read_requests(spec.run_dir)
    return {
        "issuer_id": spec.issuer_id,
        "run_dir": str(spec.run_dir),
        "expected_modules": _expected_modules(wf),
        "complete": bool(files),
        "completed_modules": len(mods) if isinstance(mods := comp.get("modules"), dict) else 0,
        "cp_forecast_published": comp.get("cp_forecast_published") if files else None,
        "forecast_failure": comp.get("forecast_failure"),
        "delivery_blocks": len(rv.get("blocks") or []),
        "delivery_unplaced": len(rv.get("unplaced") or []),
        "delivery_call": rv.get("call") or [],
        **req,
        **offline_loop_checks.split_issue_counts(req["issue_counts"]),
        "driver": _read_driver_log(spec.log_dir),
        "signature": _read_signature_scan(spec.run_dir, spec.signature_scan_path),
        "second_reading": summarize_second_reading(spec.second_reading_dir),
        "golden_facts": offline_loop_checks.check_golden_facts(
            spec.run_dir, spec.golden_facts_path
        ),
    }


def evaluate_regressions(candidate: dict[str, Any], baseline: dict[str, Any] | None) -> list[str]:
    """Apply hard regression guards to a candidate run."""
    reasons: list[str] = []
    if not candidate.get("complete"):
        drop = baseline is not None and bool(baseline.get("complete"))
        reasons.append("completion_drop" if drop else "incomplete_run")
    sig = candidate["signature"]
    base_s2 = int(baseline["signature"]["S2_missing_upstreams"]) if baseline else 0
    if int(sig["S2_missing_upstreams"]) > base_s2:
        reasons.append("s2_missing_upstreams_regression")
    if sig["S6_present"] and (
        int(sig["S6_mismatch_count"]) > 0 or (sig["S6_testable"] and not sig["S6_complete"])
    ):
        reasons.append("s6_forecast_regression")
    if int(candidate.get("delivery_unplaced") or 0) > 0:
        reasons.append("delivery_unplaced")
    if int(sig["read_errors_count"]) > 0:
        reasons.append("signature_read_errors")
    if int(candidate["second_reading"].get("parser_empty_unrecovered_with_ocr_figures") or 0) > 0:
        reasons.append("second_reading_unrecovered_ocr_figures")
    gf = candidate.get("golden_facts") or {}
    if gf.get("status") == "missing":
        reasons.append("golden_facts_missing")
    if int(gf.get("failed") or 0) > 0:
        reasons.append("golden_facts_failed")
    return reasons


def _render_scorecard_md(sc: dict[str, Any]) -> str:
    lines = [
        f"# Offline Multi-Issuer Scorecard\n\n- PDF backend: `{sc['pdf_backend']}` | "
        f"Hard regressions: **{sc['total_regressions']}** | "
        f"Analytical issues: **{sc['analytical_issue_count']}** | "
        f"Formatting friction: **{sc['formatting_issue_count']}** | "
        f"Other: **{sc['other_issue_count']}**\n\n"
        "| Issuer | Pathway | Complete | 1st-Pass | Att-3 | Repairs | "
        "Analytical | Formatting | S2 | S6 | Unpl | D1119 | GF | Reg |\n"
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|"
    ]
    s3_nc = s5_in = sr_gaps = 0
    for r in sc["issuers"]:
        c, s, sr = r["candidate"], r["candidate"]["signature"], r["candidate"]["second_reading"]
        gf = c["golden_facts"]
        gf_txt = (
            "-" if gf["status"] == "not_provided"
            else ("missing" if gf["status"] == "missing" else f"{gf['passed']}/{gf['checked']}")
        )
        s3_nc += int(s["S3_not_checked"])
        s5_in += int(s["S5_not_supplied_with_input"])
        sr_gaps += int(sr.get("not_read_pages") or 0) + int(sr.get("not_checked_sources") or 0)
        s6 = s["S6_mismatch_count"] if s["S6_present"] else "n/a"
        lines.append(
            f"| {r['issuer_id']} | {r['pathway']} | {c['complete']} | {c['first_pass_rate']:.1%}"
            f" | {c['attempt_3_count']} | {c['driver']['repair_calls']} | "
            f"{c['analytical_issue_count']} | {c['formatting_issue_count']} | "
            f"{s['S2_missing_upstreams']} | {s6} | {c['delivery_unplaced']} | "
            f"{sr.get('parser_empty_unrecovered_with_ocr_figures', '-')} | {gf_txt} | "
            f"{', '.join(r['regressions']) or 'none'} |"
        )
    lines.append(
        "\n## Code vs Instruction & Rule Calibration Triage\n\n"
        "| Cluster | Count | Fix Class | Calibration | Tradeoff / Action |\n|---|---:|---|---|---|"
    )
    for d in sc["ranked_defects"]:
        fix, cal, note = _TRIAGE.get(d["category"], _TRIAGE["other"])
        lines.append(f"| `{d['category']}` | {d['count']} | `{fix}` | `{cal}` | {note} |")
    if s3_nc or s5_in or sr_gaps:
        lines.append(
            f"| `blind_spots` (S3_nc={s3_nc}, S5_in={s5_in}, D1119_gaps={sr_gaps}) "
            f"| {s3_nc + s5_in + sr_gaps} | `check-or-rule` | `too_loose` "
            "| Tighten checker/OCR coverage before loosening gates. |"
        )
    lines.append("\n> Loosening any rule/gate requires an owner ruling (`docs/rulings/`).")
    return "\n".join(lines) + "\n"


def load_manifest(manifest_path: Path) -> dict[str, Any]:
    """Load and validate an `offline-issuer-loop-manifest/1` file."""
    data = _load_json(manifest_path)
    iss = data.get("issuers")
    if data.get("schema") != MANIFEST_SCHEMA or not isinstance(iss, list) or not iss:
        raise ValueError(f"Invalid manifest schema or empty issuers list in {manifest_path}")
    return data


def _score_one(item: dict[str, Any], out_dir: Path, ovr: ScoreSpec | None) -> dict[str, Any]:
    iid = str(item["issuer_id"])
    cdir = Path(raw) if (raw := item.get("existing_run_dir")) else out_dir / iid
    sr_dir = (
        Path(sr) if (sr := item.get("second_reading_dir"))
        else (auto if (auto := out_dir / f"{iid}-second-reading").is_dir() else None)
    )
    gf_path = Path(gf) if (gf := item.get("golden_facts_path")) else None
    spec = (
        replace(ovr, golden_facts_path=ovr.golden_facts_path or gf_path)
        if ovr is not None
        else ScoreSpec(
            iid, cdir, resolve_log_dir(cdir, item.get("existing_log_dir")), sr_dir, None, gf_path
        )
    )
    cand = score_run(spec)
    base = (
        score_run(ScoreSpec(iid, Path(rb), resolve_log_dir(Path(rb), item.get("baseline_log_dir"))))
        if (rb := item.get("baseline_run_dir")) else None
    )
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
        "issuer_id": iid, "pathway": str(item.get("pathway") or ""),
        "candidate": cand, "baseline": base, "deltas": deltas,
        "regressions": evaluate_regressions(cand, base),
    }


def score_manifest(
    manifest_path: Path, out_dir: Path,
    overrides: dict[str, ScoreSpec] | None = None, selected_ids: set[str] | None = None,
) -> int:
    """Score manifest issuers and write `scorecard.json` and `scorecard.md`."""
    manifest = load_manifest(manifest_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    agg: Counter[str] = Counter()
    for item in [i for i in manifest["issuers"] if isinstance(i, dict)]:
        iid = str(item["issuer_id"])
        unselected = selected_ids is not None and iid not in selected_ids
        if unselected and not item.get("existing_run_dir") and not (out_dir / iid).exists():
            continue
        results.append(row := _score_one(item, out_dir, (overrides or {}).get(iid)))
        agg.update(row["candidate"]["issue_counts"])
    ranked = [{"category": k, "count": v}
              for k, v in sorted(agg.items(), key=lambda x: (-x[1], x[0]))]
    total_reg = sum(len(row["regressions"]) for row in results)
    buckets = offline_loop_checks.build_scorecard_buckets(results, agg)
    card = {"schema": "offline-issuer-loop-scorecard/1", "pdf_backend": detect_pdf_backend(),
            "total_regressions": total_reg, **buckets, "ranked_defects": ranked, "issuers": results}
    (out_dir / "scorecard.json").write_text(json.dumps(card, indent=2) + "\n", encoding="utf-8")
    (out_dir / "scorecard.md").write_text(_render_scorecard_md(card), encoding="utf-8")
    return 1 if total_reg > 0 else 0


def _pdfs_in(sources_dir: Path) -> list[Path]:
    return sorted(
        p for p in sources_dir.rglob("*")
        if not p.is_symlink() and p.is_file() and p.suffix.lower() == ".pdf"
    )


def _run_second_reading(
    issuer_id: str, ctx_path: Path, pdfs: list[Path], sr_dir: Path, env: dict[str, str]
) -> None:
    with tempfile.TemporaryDirectory(prefix="oil-sr-") as temp:
        root = Path(temp)
        shutil.copy2(ctx_path, staged := root / "context.json")
        src_args: list[str] = []
        for idx, pdf in enumerate(pdfs, 1):
            shutil.copy2(pdf, root / (rel := f"pdf_{idx:03d}.pdf"))
            src_args.extend(["--source", f"pdf_{idx:03d}={rel}:pdf"])
        proc = _run_cap([
            sys.executable, "-m", "deploy_workflow.context", "prepare", "--context", str(staged),
            "--root", str(root), "--run-id", f"{issuer_id}-sr", *src_args,
            "--destination", str(sr_dir),
        ], env=env)
        if proc.returncode != 0:
            print(f"Warning: D1119 failed for {issuer_id}: {proc.stderr.strip()}", file=sys.stderr)


def _build_commands(
    item: dict[str, Any], out_dir: Path, args: argparse.Namespace
) -> tuple[list[str], list[str]]:
    iid, max_c = str(item["issuer_id"]), int(item.get("max_calls") or 65)
    run_dir, log_dir = out_dir / iid, out_dir / f"{iid}-logs"
    cpos = [sys.executable, "-m", "deploy_workflow.owners.cpos_launch", "--config", "host",
            "--prior", "none", "--context", str(item["context_path"]),
            "--sources", str(item["sources_dir"]), "--out", str(run_dir),
            "--parallel-modules", str(args.parallel_modules)]
    drv = [sys.executable, str(ROOT / "tools/host_codex_driver.py"), "--pinned",
           str(run_dir / "pinned.txt"), "--log-dir", str(log_dir), "--model", args.model,
           "--effort", args.effort, "--tier", args.tier,
           "--call-timeout", "2700", "--max-calls", str(max_c), "--", *cpos]
    return cpos, drv


def _execute_issuer(
    item: dict[str, Any], out_dir: Path, args: argparse.Namespace, env: dict[str, str]
) -> ScoreSpec:
    iid, ctx, src = str(item["issuer_id"]), Path(item["context_path"]), Path(item["sources_dir"])
    run_dir, log_dir = out_dir / iid, out_dir / f"{iid}-logs"
    scan_path, sr_dir = out_dir / f"{iid}-signature-scan.json", out_dir / f"{iid}-second-reading"
    cpos_cmd, driver_cmd = _build_commands(item, out_dir, args)
    out_dir.mkdir(parents=True, exist_ok=True)
    if (prep := _run_cap(cpos_cmd, env=env)).returncode not in (0, 3):
        raise RuntimeError(f"cpos_launch failed ({prep.returncode}): {prep.stderr.strip()}")
    pins = {ctx.resolve()} | {
        p.resolve() for p in src.rglob("*") if not p.is_symlink() and p.is_file()
    }
    for ln in prep.stdout.splitlines():
        if (m := SOURCE_STAGED_RE.match(ln.strip())) and not (s := Path(m[1])).is_symlink():
            if s.is_file():
                pins.add(s.resolve())
    (run_dir / "pinned.txt").write_text("\n".join(sorted(str(p) for p in pins)) + "\n", "utf-8")
    git_p = _run_cap([shutil.which("git") or "git", "rev-parse", "HEAD"], cwd=ROOT)
    (run_dir / "candidate.txt").write_text((git_p.stdout.strip() or "unknown") + "\n", "utf-8")
    if subprocess.run(driver_cmd, env=env, check=False).returncode != 0:
        raise RuntimeError(f"host_codex_driver failed for {iid}")
    scan_cmd = [sys.executable, str(ROOT / "tools/qa_signature_scan.py"),
                str(run_dir), "--json", str(scan_path)]
    if (scan := _run_cap(scan_cmd, env=env)).returncode not in (0, 3):
        raise RuntimeError(f"qa_signature_scan failed ({scan.returncode}): {scan.stderr.strip()}")
    if (pdfs := _pdfs_in(src)) and args.second_reading in ("on", "auto"):
        _run_second_reading(iid, ctx, pdfs, sr_dir, env)
    gf_path = Path(gf) if (gf := item.get("golden_facts_path")) else None
    return ScoreSpec(iid, run_dir, log_dir, sr_dir if sr_dir.is_dir() else None, scan_path, gf_path)


def _select_items(manifest_path: Path, issuers: list[str] | None) -> list[dict[str, Any]]:
    items = [i for i in load_manifest(manifest_path)["issuers"] if isinstance(i, dict)]
    if not issuers:
        return items
    by_id = {str(i["issuer_id"]): i for i in items}
    if missing := [mid for mid in issuers if mid not in by_id]:
        raise ValueError(f"Unknown --issuers id(s): {', '.join(missing)}")
    return [by_id[mid] for mid in issuers]


def run_loop(args: argparse.Namespace) -> int:
    """Execute or dry-run the offline multi-issuer loop and produce scorecards."""
    if not 1 <= args.parallel_modules <= 4:
        print("--parallel-modules must be between 1 and 4", file=sys.stderr)
        return 2
    if args.preflight and not args.dry_run:
        pre = offline_loop_checks.run_preflight(driver_path=ROOT / "tools" / "host_codex_driver.py")
        print(offline_loop_checks.format_preflight_summary(pre))
        if not pre["ok"]:
            return 1
    if args.dry_run and args.preflight:
        print("[dry-run] preflight: enabled")
    items, env = _select_items(args.manifest, args.issuers), sanitized_env()
    overrides: dict[str, ScoreSpec] = {}
    for item in items:
        if item.get("existing_run_dir") and not args.rerun_existing:
            continue
        iid = str(item["issuer_id"])
        if os.path.lexists(run_dir := args.out / iid):
            raise FileExistsError(f"Refusing to overwrite existing run dir: {run_dir}")
        if not Path(item["context_path"]).is_file() or not Path(item["sources_dir"]).is_dir():
            raise FileNotFoundError(f"Missing context_path or sources_dir for {iid}")
        has_pdfs = bool(_pdfs_in(Path(item["sources_dir"])))
        use_sr = has_pdfs and args.second_reading in ("auto", "on")
        if args.dry_run:
            cpos_cmd, driver_cmd = _build_commands(item, args.out, args)
            print(f"[dry-run] {iid}: has_pdfs={has_pdfs} second_reading={use_sr}\n"
                  f"  cpos:   {' '.join(cpos_cmd)}\n  driver: {' '.join(driver_cmd)}")
            continue
        overrides[iid] = _execute_issuer(item, args.out, args, env)
    if args.dry_run:
        return 0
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
    run_cmd.add_argument("--tier", choices=("default", "fast", "ultrafast"), default="default")
    run_cmd.add_argument("--second-reading", choices=("auto", "on", "off"), default="auto")
    run_cmd.add_argument("--rerun-existing", action="store_true")
    run_cmd.add_argument("--dry-run", action="store_true")
    run_cmd.add_argument("--preflight", action="store_true")
    pre_cmd = sub.add_parser("preflight")
    pre_cmd.add_argument("--codex-bin", default="codex")
    pre_cmd.add_argument("--driver", type=Path, default=ROOT / "tools" / "host_codex_driver.py")
    pre_cmd.add_argument("--skip-codex-exec", action="store_true")
    pre_cmd.add_argument("--json", type=Path, dest="json_out")
    args = parser.parse_args(argv)
    try:
        if args.command == "preflight":
            rep = offline_loop_checks.run_preflight(
                codex_bin=args.codex_bin, driver_path=args.driver,
                skip_codex_exec=args.skip_codex_exec, json_out=args.json_out,
            )
            print(offline_loop_checks.format_preflight_summary(rep))
            return 0 if rep["ok"] else 1
        return run_loop(args) if args.command == "run" else score_manifest(args.manifest, args.out)
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"offline_issuer_loop: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
