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
DEFAULT_TOLERANCE = Decimal("0.01")
PROVIDER_KEYS = frozenset(f"{k}_API_KEY" for k in (
    "OPENAI", "ANTHROPIC", "CODEX", "GEMINI", "GOOGLE", "DEEPSEEK", "TAVILY",
    "OPENROUTER", "CREDIT_OS_SEARCH", "OPENFIGI",
))
ANALYTICAL_CATEGORIES = frozenset({"fidelity_figure", "forecast_inputs", "sources_provenance"})
FORMATTING_CATEGORIES = frozenset(
    {"lead_format_or_figure", "coverage_unit_label", "markdown_table", "basis_line"}
)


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
        "analytical_issue_count": ana, "formatting_issue_count": fmt,
        "other_issue_count": oth, "total_review_issues": ana + fmt + oth,
    }


def build_scorecard_buckets(
    issuers: Sequence[Mapping[str, Any]], agg: Mapping[str, int]
) -> dict[str, Any]:
    """Build top-level analytical, formatting, and other scorecard summary buckets."""
    t = split_issue_counts(agg)
    s2 = sum(int(r["candidate"]["signature"]["S2_missing_upstreams"]) for r in issuers)
    s6 = sum(int(r["candidate"]["signature"]["S6_mismatch_count"]) for r in issuers)
    gf = sum(int(r["candidate"]["golden_facts"]["failed"]) for r in issuers)
    return {
        **t,
        "analytical_defects": {
            "review_issue_count": t["analytical_issue_count"],
            "categories": {k: int(agg.get(k, 0)) for k in sorted(ANALYTICAL_CATEGORIES)},
            "cross_surface": {"S2_missing_upstreams": s2, "S6_mismatch_count": s6,
                              "golden_facts_failed": gf},
            "total_signals": t["analytical_issue_count"] + s2 + s6 + gf,
        },
        "formatting_friction": {
            "review_issue_count": t["formatting_issue_count"],
            "categories": {k: int(agg.get(k, 0)) for k in sorted(FORMATTING_CATEGORIES)},
        },
        "other_issues": {"review_issue_count": t["other_issue_count"],
                         "categories": {"other": int(agg.get("other", 0))}},
    }


def _load_json_obj(path: Path) -> dict[str, Any]:
    if not isinstance(raw := json.loads(path.read_text(encoding="utf-8")), dict):
        raise ValueError(f"Expected JSON object in {path}")
    return raw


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
    if isinstance(cols, list):
        for col in cols:
            if isinstance(col, dict) and p_str in (col.get("id"), col.get("label")):
                if isinstance(cv := col.get("values"), dict) and field in cv:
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
        base = doc.get("base")
        entry = base[field] if isinstance(base, dict) and field in base else None
    else:
        entry = _lookup_calc(doc, field, fact.get("period"))
    if entry is None:
        return f"{fname} missing field {field!r}"
    return _compare_numeric(fact, entry)


def _check_handoff_regex(
    fact: Mapping[str, Any], run_dir: Path, comp: Mapping[str, Any]
) -> str | None:
    module, pattern = str(fact.get("module") or ""), fact.get("pattern")
    if not module or not isinstance(pattern, str):
        return "handoff_regex requires module and pattern"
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
    if (expected := fact.get("expected")) is None:
        return "report_call requires expected"
    call, target = _load_json_obj(path).get("call"), fact.get("label") or fact.get("field")
    if isinstance(call, dict) and target:
        actual = str(call.get(str(target), ""))
        return None if actual == str(expected) else f"call[{target!r}]={actual!r} != {expected!r}"
    items = [it for it in call if isinstance(it, dict)] if isinstance(call, list) else []
    if target is not None:
        items = [it for it in items if it.get("label") == str(target)]
    vals = [str(it.get("value_text") if it.get("value_text") is not None else it.get("value", ""))
            for it in items]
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
    if golden_facts_path is None:
        return {"status": "not_provided", "checked": 0, "passed": 0, "failed": 0, "failures": []}
    if not golden_facts_path.is_file():
        return {"status": "missing", "checked": 0, "passed": 0, "failed": 0, "failures": []}
    data = _load_json_obj(golden_facts_path)
    if (
        data.get("schema") != GOLDEN_FACTS_SCHEMA
        or not isinstance(facts := data.get("facts"), list)
    ):
        raise ValueError(f"Invalid golden facts schema or facts list in {golden_facts_path}")
    delivs = sorted(
        (p for p in (run_dir / "deliveries").glob("*") if p.is_dir()),
        key=lambda p: (r.stat() if (r := p / "delivery.json").exists() else p.stat()).st_mtime_ns,
    )
    deliv = delivs[-1] if delivs else None
    comp = _load_json_obj(cf[-1]) if (cf := sorted(run_dir.glob("completed-*.json"))) else {}
    fails = [e for f in facts if (e := _check_one_fact(f, run_dir, deliv, comp)) is not None]
    return {"status": "ok", "checked": len(facts), "passed": len(facts) - len(fails),
            "failed": len(fails), "failures": fails}


def _run_cmd(
    cmd: list[str], *, env: dict[str, str], timeout: float, stdin_text: str | None = None
) -> tuple[int | None, str, str]:
    try:
        p = subprocess.run(cmd, env=env, input=stdin_text, capture_output=True,
                           text=True, timeout=timeout, check=False)
        return p.returncode, p.stdout, p.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, "", str(exc)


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
    roots = (
        Path(tesseract_path).resolve().parent.parent / "share" / "tessdata",
        Path("/opt/homebrew/share/tessdata"), Path("/usr/local/share/tessdata"),
        Path("/usr/share/tessdata"),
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
    errs = [
        *([] if p_rc == 0 and p_ver else [f"pdftoppm -v failed ({p_rc})"]),
        *([] if t_rc == 0 and t_ver else [f"tesseract --version failed ({t_rc})"]),
        *([] if eng_ok else ["tessdata eng.traineddata not found"]),
    ]
    return {
        "ok": not errs, "pdftoppm": {"path": pdf_bin, "version": p_ver},
        "tesseract": {"path": tess_bin, "version": t_ver}, "tessdata_eng": eng_path,
        **({"error": "; ".join(errs)} if errs else {}),
    }


def _check_codex_cli(
    codex_bin: str, env: dict[str, str]
) -> tuple[str | None, dict[str, Any], dict[str, Any]]:
    resolved = (codex_bin if Path(codex_bin).is_file() else None) if (
        "/" in codex_bin or "\\" in codex_bin
    ) else shutil.which(codex_bin)
    if resolved is None:
        msg = f"codex binary not found: {codex_bin}"
        return None, {"ok": False, "error": msg}, {"ok": False, "error": msg}
    v_rc, v_out, v_err = _run_cmd([resolved, "--version"], env=env, timeout=15.0)
    v_text = _first_line(v_out, v_err)
    v_err_map = {} if v_rc == 0 and v_text else {"error": f"codex --version failed ({v_rc})"}
    ver_res: dict[str, Any] = {"ok": v_rc == 0 and bool(v_text), "version": v_text, **v_err_map}
    a_rc, a_out, a_err = _run_cmd([resolved, "login", "status"], env=env, timeout=15.0)
    a_text = a_out.strip() or a_err.strip()
    a_err_map = {} if a_rc == 0 else {"error": f"codex login status failed ({a_rc}): {a_text}"}
    auth_res: dict[str, Any] = {"ok": a_rc == 0, "status": a_text, **a_err_map}
    return resolved, ver_res, auth_res


def _check_event_schema_canary(
    resolved_codex: str | None, driver_path: Path, env: dict[str, str], skip: bool
) -> dict[str, Any]:
    if skip:
        return {"ok": True, "status": "skipped"}
    if resolved_codex is None or not driver_path.is_file():
        return {"ok": False, "status": "failed", "error": "codex binary or driver missing"}
    with tempfile.TemporaryDirectory(prefix="oil-canary-") as tmp:
        tp = Path(tmp)
        ans, ev = tp / "answer.md", tp / "canary.events.jsonl"
        cmd = [resolved_codex, "exec", "--ignore-user-config", "--skip-git-repo-check",
               "--ephemeral", "--json", "-C", str(tp), "-o", str(ans), "-"]
        rc, out, err = _run_cmd(cmd, env=env, timeout=30.0, stdin_text="Reply OK.\n")
        if rc != 0 or not out.strip():
            msg = err.strip() or out.strip() or "empty event stream"
            return {"ok": False, "status": "failed", "error": f"codex exec failed ({rc}): {msg}"}
        ev.write_text(out, encoding="utf-8")
        d_rc, d_out, d_err = _run_cmd([
            sys.executable, str(driver_path), "--check-events", str(ev), "--bundle-root", str(tp)
        ], env=env, timeout=15.0)
        if d_rc != 0:
            msg = d_err.strip() or d_out.strip() or f"exit {d_rc}"
            return {"ok": False, "status": "failed", "error": f"event schema check failed: {msg}"}
    return {"ok": True, "status": "ok"}


def run_preflight(
    *, codex_bin: str = "codex", driver_path: Path | None = None,
    skip_codex_exec: bool = False, json_out: Path | None = None,
) -> dict[str, Any]:
    """Run offline environment and Codex event-schema pre-flight canary checks."""
    env = sanitized_env()
    drv = driver_path or (Path(__file__).resolve().parent / "host_codex_driver.py")
    resolved_codex, ver_res, auth_res = _check_codex_cli(codex_bin, env)
    canary = _check_event_schema_canary(resolved_codex, drv, env, skip_codex_exec)
    checks = {"pdf_backend": _check_pdf_backend(), "ocr_tools": _check_ocr_tools(env),
              "codex_version": ver_res, "codex_auth": auth_res, "event_schema_canary": canary}
    report: dict[str, Any] = {"schema": PREFLIGHT_SCHEMA,
                              "ok": all(bool(i["ok"]) for i in checks.values()), "checks": checks}
    if json_out is not None:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def format_preflight_summary(report: Mapping[str, Any]) -> str:
    """Format a concise human-readable preflight check summary."""
    lines = [f"Preflight: {'PASS' if report.get('ok') else 'FAIL'}"]
    for name, item in (report.get("checks") or {}).items():
        if isinstance(item, dict) and item.get("status") == "skipped":
            lines.append(f"  [SKIP] {name}")
        elif isinstance(item, dict) and item.get("ok"):
            lines.append(f"  [PASS] {name}")
        else:
            err = item.get("error", "unknown failure") if isinstance(item, dict) else "invalid"
            lines.append(f"  [FAIL] {name}: {err}")
    return "\n".join(lines)
