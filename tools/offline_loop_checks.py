"""Extensions for `offline_issuer_loop`: golden facts, issue split, and pre-flight canary."""

from __future__ import annotations

import importlib
import importlib.metadata
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

GOLDEN_FACTS_SCHEMA, PREFLIGHT_SCHEMA = "golden-facts/1", "offline-issuer-loop-preflight/1"
DELIVERY_KIND = "cpos-markdown-delivery/1"
DEFAULT_TOLERANCE = Decimal("0.01")
_P = "OPENAI ANTHROPIC CODEX GEMINI GOOGLE DEEPSEEK TAVILY OPENROUTER CREDIT_OS_SEARCH OPENFIGI"
PROVIDER_KEYS = frozenset(f"{k}_API_KEY" for k in _P.split())
ANALYTICAL_CATEGORIES = frozenset({"fidelity_figure", "forecast_inputs", "sources_provenance"})
_FMT = ("lead_format_or_figure", "coverage_unit_label", "markdown_table", "basis_line")
FORMATTING_CATEGORIES = frozenset(_FMT)


def sanitized_env() -> dict[str, str]:
    """Return a child environment with all provider API keys stripped."""
    return {k: v for k, v in os.environ.items() if k not in PROVIDER_KEYS}


def split_issue_counts(issue_counts: Mapping[str, int]) -> dict[str, int]:
    """Partition review issue counts into analytical, formatting, and other buckets."""
    ana = sum(int(v) for k, v in issue_counts.items() if k in ANALYTICAL_CATEGORIES)
    fmt = sum(int(v) for k, v in issue_counts.items() if k in FORMATTING_CATEGORIES)
    known = ANALYTICAL_CATEGORIES | FORMATTING_CATEGORIES
    oth = sum(int(v) for k, v in issue_counts.items() if k not in known)
    return {
        "analytical_issue_count": ana,
        "formatting_issue_count": fmt,
        "other_issue_count": oth,
        "total_review_issues": ana + fmt + oth,
    }


def build_scorecard_buckets(
    issuers: Sequence[Mapping[str, Any]], agg: Mapping[str, int]
) -> dict[str, Any]:
    """Build top-level analytical, formatting, and other scorecard summary buckets."""
    t = split_issue_counts(agg)
    s2 = sum(int(r["candidate"]["signature"]["S2_missing_upstreams"]) for r in issuers)
    s6_vals = [int(r["candidate"]["signature"]["S6_mismatch_count"]) for r in issuers]
    s6 = sum(v for v in s6_vals if v > 0)
    s6_invalid = sum(1 for v in s6_vals if v < 0)
    gf = sum(int(r["candidate"]["golden_facts"]["failed"]) for r in issuers)
    ana_cats = {k: int(agg.get(k, 0)) for k in sorted(ANALYTICAL_CATEGORIES)}
    fmt_cats = {k: int(agg.get(k, 0)) for k in sorted(FORMATTING_CATEGORIES)}
    cross = {
        "S2_missing_upstreams": s2,
        "S6_mismatch_count": s6,
        "S6_invalid_count": s6_invalid,
        "golden_facts_failed": gf,
    }
    ana_tot, fmt_tot = t["analytical_issue_count"], t["formatting_issue_count"]
    known = ANALYTICAL_CATEGORIES | FORMATTING_CATEGORIES
    oth_tot = t["other_issue_count"]
    oth_cats = {k: int(v) for k, v in sorted(agg.items()) if k not in known}
    return {
        **t,
        "analytical_defects": {
            "review_issue_count": ana_tot,
            "categories": ana_cats,
            "cross_surface": cross,
            "total_signals": ana_tot + s2 + s6 + s6_invalid + gf,
        },
        "formatting_friction": {"review_issue_count": fmt_tot, "categories": fmt_cats},
        "other_issues": {"review_issue_count": oth_tot, "categories": oth_cats},
    }


def _load_json_obj(path: Path) -> dict[str, Any]:
    if not isinstance(raw := json.loads(path.read_text(encoding="utf-8")), dict):
        raise TypeError(f"Expected JSON object in {path}")
    return raw


def pick_completion(run_dir: Path) -> dict[str, Any]:
    """Select the newest valid `cpos-markdown-delivery/1` completion record."""
    valid: list[tuple[int, str, dict[str, Any]]] = []
    for path in run_dir.glob("completed-*.json"):
        try:
            rec = _load_json_obj(path)
            if rec.get("kind") == DELIVERY_KIND:
                valid.append((path.stat().st_mtime_ns, path.name, rec))
        except (OSError, TypeError, ValueError, json.JSONDecodeError):
            continue
    return max(valid, key=lambda item: (item[0], item[1]))[2] if valid else {}


def _to_decimal(val: Any) -> Decimal | None:
    if isinstance(val, dict):
        val = val.get("amount")
    if val is None or isinstance(val, bool):
        return None
    try:
        dec = Decimal(str(val).strip())
    except InvalidOperation:
        return None
    return dec if dec.is_finite() else None


def _compare_numeric(fact: Mapping[str, Any], entry: Any) -> str | None:
    exp = _to_decimal(fact.get("expected"))
    tol = _to_decimal(fact.get("tolerance_abs", DEFAULT_TOLERANCE))
    act = _to_decimal(entry)
    if exp is None or tol is None or tol < 0:
        return "invalid expected value or tolerance_abs"
    if act is None:
        return f"missing or non-numeric actual value ({entry!r})"
    return None if abs(act - exp) <= tol else f"actual {act} != expected {exp} (tol {tol})"


def _lookup_calc(calc: Mapping[str, Any], field: str, period: Any) -> Any:
    values = calc.get("values")
    if period is None:
        return values.get(field) if isinstance(values, dict) else None
    p_str = str(period)
    if isinstance(values, dict) and isinstance(per := values.get(p_str), dict) and field in per:
        return per[field]
    cols = hist.get("columns") if isinstance(hist := calc.get("history"), dict) else None
    for col in cols if isinstance(cols, list) else ():
        if (
            isinstance(col, dict)
            and p_str in (col.get("id"), col.get("label"))
            and isinstance(cv := col.get("values"), dict)
            and field in cv
        ):
            return cv[field]
    return None


def _check_numeric_surface(fact: Mapping[str, Any], delivery: Path | None, surf: str) -> str | None:
    fname = "forecast_exact.json" if surf == "forecast_base" else "calculation.json"
    if delivery is None or not (path := delivery / fname).is_file():
        return f"missing delivery {fname}"
    if not (field := str(fact.get("field") or "")):
        return "missing field name"
    doc = _load_json_obj(path)
    if surf == "forecast_base":
        entry = base.get(field) if isinstance(base := doc.get("base"), dict) else None
    else:
        entry = _lookup_calc(doc, field, fact.get("period"))
    if entry is None:
        return f"{fname} missing field {field!r}"
    return _compare_numeric(fact, entry)


def _check_handoff_regex(
    fact: Mapping[str, Any], run_dir: Path, comp: Mapping[str, Any]
) -> str | None:
    module, pattern = str(fact.get("module") or ""), fact.get("pattern")
    if not module or not isinstance(pattern, str) or not pattern:
        return "handoff_regex requires module and non-empty pattern"
    mods = comp.get("modules")
    raw = mods.get(module) if isinstance(mods, dict) else None
    rel = raw.get("path") if isinstance(raw, dict) else raw
    if not isinstance(rel, str) or not rel:
        return f"completed-*.json['modules'] missing module {module!r}"
    cand, res = run_dir / rel, (run_dir / rel).resolve()
    if cand.is_symlink() or not res.is_relative_to(run_dir.resolve()) or not res.is_file():
        return f"accepted handoff file missing for {module!r}: {rel}"
    flags = re.IGNORECASE if fact.get("case_insensitive") else 0
    try:
        matched = re.search(pattern, res.read_text(encoding="utf-8"), flags=flags)
    except re.error as exc:
        return f"invalid regex {pattern!r}: {exc}"
    return None if matched else f"pattern {pattern!r} not found in {module} handoff"


def _check_report_call(fact: Mapping[str, Any], delivery: Path | None) -> str | None:
    if delivery is None or not (path := delivery / "report-view.json").is_file():
        return "missing delivery report-view.json"
    expected = fact.get("expected")
    if expected is None or not str(expected).strip():
        return "report_call requires non-empty expected"
    call, target = _load_json_obj(path).get("call"), fact.get("label") or fact.get("field")
    if isinstance(call, dict) and target:
        key = str(target)
        if key not in call or call[key] is None:
            return f"call missing key {key!r}"
        actual = str(call[key])
        return None if actual == str(expected) else f"call[{key!r}]={actual!r} != {expected!r}"
    items = [it for it in call if isinstance(it, dict)] if isinstance(call, list) else []
    if target is not None:
        items = [it for it in items if it.get("label") == str(target)]
    vals: list[str] = []
    for it in items:
        raw = it.get("value_text") if it.get("value_text") is not None else it.get("value")
        if raw is not None:
            vals.append(str(raw))
    return None if str(expected) in vals else f"call value {expected!r} not found (got={vals!r})"


def _check_one_fact(
    fact: Any, run_dir: Path, delivery: Path | None, comp: Mapping[str, Any]
) -> dict[str, Any] | None:
    if not isinstance(fact, dict):
        return {"id": "", "surface": "", "reason": "fact entry must be a JSON object"}
    surface = str(fact.get("surface") or "")
    if surface in ("forecast_base", "calculation_value"):
        reason = _check_numeric_surface(fact, delivery, surface)
    elif surface == "handoff_regex":
        reason = _check_handoff_regex(fact, run_dir, comp)
    elif surface == "report_call":
        reason = _check_report_call(fact, delivery)
    else:
        reason = f"unsupported golden fact surface {surface!r}"
    if reason is None:
        return None
    note = {"source_note": str(fact["source_note"])} if fact.get("source_note") else {}
    return {"id": str(fact.get("id") or ""), "surface": surface, "reason": reason, **note}


def check_golden_facts(run_dir: Path, golden_facts_path: Path | None) -> dict[str, Any]:
    """Evaluate a run directory against an independent `golden-facts/1` file."""
    if golden_facts_path is None or not golden_facts_path.is_file():
        st = "not_provided" if golden_facts_path is None else "missing"
        return {"status": st, "checked": 0, "passed": 0, "failed": 0, "failures": []}
    data = _load_json_obj(golden_facts_path)
    facts = data.get("facts")
    if data.get("schema") != GOLDEN_FACTS_SCHEMA or not isinstance(facts, list):
        raise ValueError(f"Invalid golden facts schema or facts list in {golden_facts_path}")
    delivs = sorted(
        (p for p in (run_dir / "deliveries").glob("*") if p.is_dir()),
        key=lambda p: (r.stat() if (r := p / "delivery.json").exists() else p.stat()).st_mtime_ns,
    )
    deliv, comp = (delivs[-1] if delivs else None), pick_completion(run_dir)
    fails = [e for f in facts if (e := _check_one_fact(f, run_dir, deliv, comp)) is not None]
    return {
        "status": "ok",
        "checked": len(facts),
        "passed": len(facts) - len(fails),
        "failed": len(fails),
        "failures": fails,
    }


def _run_cmd(
    cmd: list[str], *, env: dict[str, str], timeout: float, stdin_text: str | None = None
) -> tuple[int | None, str, str]:
    try:
        proc = subprocess.run(
            cmd,
            env=env,
            input=stdin_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, "", str(exc)
    return proc.returncode, proc.stdout, proc.stderr


def _check_pdf_backend() -> dict[str, Any]:
    for name in ("pypdfium2", "pypdf"):
        if importlib.util.find_spec(name) is not None:
            try:
                ver = importlib.metadata.version(name)
            except importlib.metadata.PackageNotFoundError:
                ver = str(getattr(importlib.import_module(name), "__version__", "unknown"))
            return {"ok": True, "backend": name, "version": ver}
    return {"ok": False, "backend": None, "version": None, "error": "no PDF backend installed"}


def _find_eng_traineddata(tesseract_path: str, env: Mapping[str, str]) -> tuple[bool, str | None]:
    for key in ("CREDIT_OS_OCR_TESSDATA_DIR", "TESSDATA_PREFIX"):
        if raw := env.get(key):
            cand = Path(raw) / "eng.traineddata"
            return (True, str(cand)) if cand.is_file() else (False, None)
    rc, out, err = _run_cmd([tesseract_path, "--list-langs"], env=dict(env), timeout=15.0)
    if rc == 0 and "eng" in {ln.strip() for ln in (out + "\n" + err).splitlines()}:
        return True, "tesseract --list-langs"
    extra = ("/opt/homebrew/share/tessdata", "/usr/local/share/tessdata", "/usr/share/tessdata")
    roots = (
        Path(tesseract_path).resolve().parent.parent / "share" / "tessdata",
        *(Path(p) for p in extra),
    )
    hit = next((str(c) for r in roots if (c := r / "eng.traineddata").is_file()), None)
    return (True, hit) if hit else (False, None)


def _first_line(out: str, err: str) -> str:
    return next((s for ln in (out + "\n" + err).splitlines() if (s := ln.strip())), "")


def _check_ocr_tools(env: dict[str, str]) -> dict[str, Any]:
    pdf_bin = env.get("CREDIT_OS_OCR_PDFTOPPM") or shutil.which("pdftoppm")
    tess_bin = env.get("CREDIT_OS_OCR_TESSERACT") or shutil.which("tesseract")
    if not pdf_bin or not tess_bin:
        missing = [n for n, v in (("pdftoppm", pdf_bin), ("tesseract", tess_bin)) if not v]
        return {"ok": False, "error": f"missing OCR binary: {', '.join(missing)}"}
    p_rc, p_out, p_err = _run_cmd([pdf_bin, "-v"], env=env, timeout=15.0)
    t_rc, t_out, t_err = _run_cmd([tess_bin, "--version"], env=env, timeout=15.0)
    eng_ok, eng_path = _find_eng_traineddata(tess_bin, env)
    p_ver, t_ver = _first_line(p_out, p_err), _first_line(t_out, t_err)
    errs: list[str] = []
    if p_rc != 0 or not p_ver:
        errs.append(f"pdftoppm -v failed ({p_rc})")
    if t_rc != 0 or not t_ver:
        errs.append(f"tesseract --version failed ({t_rc})")
    if not eng_ok:
        errs.append("tessdata eng.traineddata not found")
    pd, td = {"path": pdf_bin, "version": p_ver}, {"path": tess_bin, "version": t_ver}
    ok = not errs
    res: dict[str, Any] = {"ok": ok, "pdftoppm": pd, "tesseract": td, "tessdata_eng": eng_path}
    if errs:
        res["error"] = "; ".join(errs)
    return res


def _check_codex_cli(
    codex_bin: str, env: dict[str, str]
) -> tuple[str | None, dict[str, Any], dict[str, Any]]:
    has_sep = "/" in codex_bin or "\\" in codex_bin
    cand = codex_bin if Path(codex_bin).is_file() else None
    resolved = cand if has_sep else shutil.which(codex_bin)
    if resolved is None:
        msg = f"codex binary not found: {codex_bin}"
        return None, {"ok": False, "error": msg}, {"ok": False, "error": msg}
    v_rc, v_out, v_err = _run_cmd([resolved, "--version"], env=env, timeout=15.0)
    v_text = _first_line(v_out, v_err)
    ver_res: dict[str, Any] = {"ok": v_rc == 0 and bool(v_text), "version": v_text}
    if not ver_res["ok"]:
        ver_res["error"] = f"codex --version failed ({v_rc})"
    a_rc, a_out, a_err = _run_cmd([resolved, "login", "status"], env=env, timeout=15.0)
    a_text = a_out.strip() or a_err.strip()
    auth_res: dict[str, Any] = {"ok": a_rc == 0, "status": a_text}
    if a_rc != 0:
        auth_res["error"] = f"codex login status failed ({a_rc}): {a_text}"
    return resolved, ver_res, auth_res


def _check_event_schema_canary(
    resolved_codex: str | None, driver_path: Path, env: dict[str, str], skip: bool
) -> dict[str, Any]:
    def _fail(msg: str) -> dict[str, Any]:
        return {"ok": False, "status": "failed", "error": msg}

    if skip:
        return {"ok": True, "status": "skipped"}
    if resolved_codex is None or not driver_path.is_file():
        return _fail("codex binary or driver missing")
    with tempfile.TemporaryDirectory(prefix="oil-canary-") as tmp:
        tp = Path(tmp)
        ans, ev = tp / "answer.md", tp / "canary.events.jsonl"
        flags = "--ignore-user-config --skip-git-repo-check --ephemeral --json"
        exec_cmd = [resolved_codex, "exec", *flags.split(), "-C", str(tp), "-o", str(ans), "-"]
        rc, out, err = _run_cmd(exec_cmd, env=env, timeout=30.0, stdin_text="Reply OK.\n")
        if rc != 0 or not out.strip():
            return _fail(f"codex exec failed ({rc}): {err.strip() or out.strip() or 'empty'}")
        ev.write_text(out, encoding="utf-8")
        drv_s = str(driver_path)
        chk_cmd = [sys.executable, drv_s, "--check-events", str(ev), "--bundle-root", str(tp)]
        d_rc, d_out, d_err = _run_cmd(chk_cmd, env=env, timeout=15.0)
        if d_rc != 0:
            return _fail(f"event schema check failed: {d_err.strip() or d_out.strip() or d_rc}")
    return {"ok": True, "status": "ok"}


def run_preflight(
    *,
    codex_bin: str = "codex",
    driver_path: Path | None = None,
    skip_codex_exec: bool = False,
    json_out: Path | None = None,
) -> dict[str, Any]:
    """Run offline environment and Codex event-schema pre-flight canary checks."""
    env = sanitized_env()
    drv = driver_path or (Path(__file__).resolve().parent / "host_codex_driver.py")
    resolved_codex, ver_res, auth_res = _check_codex_cli(codex_bin, env)
    if not skip_codex_exec and (not ver_res["ok"] or not auth_res["ok"]):
        canary: dict[str, Any] = {"ok": False, "status": "skipped_prior_failure"}
    else:
        canary = _check_event_schema_canary(resolved_codex, drv, env, skip_codex_exec)
    checks = {
        "pdf_backend": _check_pdf_backend(),
        "ocr_tools": _check_ocr_tools(env),
        "codex_version": ver_res,
        "codex_auth": auth_res,
        "event_schema_canary": canary,
    }
    ok = all(bool(i["ok"]) for i in checks.values())
    report: dict[str, Any] = {"schema": PREFLIGHT_SCHEMA, "ok": ok, "checks": checks}
    if json_out is not None:
        if json_out.is_symlink():
            raise FileExistsError(f"Refusing to overwrite symlink: {json_out}")
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def format_preflight_summary(report: Mapping[str, Any]) -> str:
    """Format a concise human-readable preflight check summary."""
    lines = [f"Preflight: {'PASS' if report.get('ok') else 'FAIL'}"]
    for name, item in (report.get("checks") or {}).items():
        d = item if isinstance(item, dict) else {}
        tag = "SKIP" if d.get("status") == "skipped" else ("PASS" if d.get("ok") else "FAIL")
        err = d.get("error", "unknown failure" if d else "invalid")
        lines.append(f"  [{tag}] {name}" + (f": {err}" if tag == "FAIL" else ""))
    return "\n".join(lines)
