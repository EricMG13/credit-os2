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
KNOWN_CATEGORIES = ANALYTICAL_CATEGORIES | FORMATTING_CATEGORIES
_ENV_K = "PATH HOME CODEX_HOME USER LOGNAME SHELL TMPDIR TMP TEMP LANG LC_ALL LC_CTYPE TERM"
CODEX_ENV_KEYS = tuple(_ENV_K.split())
_SECRET_RE = re.compile(r"sk-[A-Za-z0-9_-]{8,}|gh[po]_[A-Za-z0-9_]{8,}|Bearer\s+\S+")


def _codex_env(base_env: Mapping[str, str]) -> dict[str, str]:
    return {k: v for k, v in base_env.items() if k in CODEX_ENV_KEYS}


def _redact_text(text: str) -> str:
    home = str(Path.home())
    return _SECRET_RE.sub("[REDACTED]", text.replace(home, "~") if home else text)


def sanitized_env() -> dict[str, str]:
    """Return a child environment with all provider API keys stripped."""
    return {k: v for k, v in os.environ.items() if k not in PROVIDER_KEYS}


def split_issue_counts(issue_counts: Mapping[str, int]) -> dict[str, int]:
    """Partition review issue counts into analytical, formatting, and other buckets."""
    ana = sum(int(v) for k, v in issue_counts.items() if k in ANALYTICAL_CATEGORIES)
    fmt = sum(int(v) for k, v in issue_counts.items() if k in FORMATTING_CATEGORIES)
    oth = sum(int(v) for k, v in issue_counts.items() if k not in KNOWN_CATEGORIES)
    return {
        "analytical_issue_count": ana, "formatting_issue_count": fmt,
        "other_issue_count": oth, "total_review_issues": ana + fmt + oth,
    }


def build_scorecard_buckets(
    issuers: Sequence[Mapping[str, Any]], agg: Mapping[str, int]
) -> dict[str, Any]:
    """Build top-level analytical, formatting, and other scorecard summary buckets."""
    t = split_issue_counts(agg)
    sigs = [r["candidate"]["signature"] for r in issuers]
    gfs = [r["candidate"]["golden_facts"] for r in issuers]
    s2 = sum(int(s["S2_missing_upstreams"]) for s in sigs)
    s6_v = [int(s["S6_mismatch_count"]) for s in sigs]
    s6, s6_inv = sum(v for v in s6_v if v > 0), sum(1 for v in s6_v if v < 0)
    gf, gf_m = sum(int(g["failed"]) for g in gfs), sum(g.get("status") == "missing" for g in gfs)
    ana = t["analytical_issue_count"]
    cross = {
        "S2_missing_upstreams": s2, "S6_mismatch_count": s6, "S6_invalid_count": s6_inv,
        "golden_facts_failed": gf, "golden_facts_missing": gf_m,
    }
    oth_cats = {k: int(v) for k, v in sorted(agg.items()) if k not in KNOWN_CATEGORIES}
    ana_cats = {k: int(agg.get(k, 0)) for k in sorted(ANALYTICAL_CATEGORIES)}
    fmt_cats = {k: int(agg.get(k, 0)) for k in sorted(FORMATTING_CATEGORIES)}
    fmt = t["formatting_issue_count"]
    return {
        **t,
        "analytical_defects": {
            "review_issue_count": ana, "categories": ana_cats,
            "cross_surface": cross, "total_signals": ana + s2 + s6 + s6_inv + gf + gf_m,
        },
        "formatting_friction": {"review_issue_count": fmt, "categories": fmt_cats},
        "other_issues": {"review_issue_count": t["other_issue_count"], "categories": oth_cats},
    }


def _load_json_obj(path: Path) -> dict[str, Any]:
    if not isinstance(raw := json.loads(path.read_text(encoding="utf-8")), dict):
        raise TypeError(f"Expected JSON object in {path}")
    return raw


def safe_run_file(run_dir: Path, rel: str | Path) -> Path | None:
    """Resolve `rel` inside `run_dir`, rejecting absolutes, escapes, and symlinks."""
    if (rel_p := Path(rel)).is_absolute() or not rel_p.parts or run_dir.is_symlink():
        return None
    cur = run_dir
    for part in rel_p.parts:
        if (cur := cur / part).is_symlink():
            return None
    try:
        res, root = cur.resolve(), run_dir.resolve()
    except OSError:
        return None
    return res if res.is_relative_to(root) and res.is_file() else None


def pick_completion(run_dir: Path) -> dict[str, Any]:
    """Select the newest valid `cpos-markdown-delivery/1` completion record."""
    valid: list[tuple[int, str, dict[str, Any]]] = []
    for path in sorted(run_dir.glob("completed-*.json")):
        w = f"warning: skipping invalid completion marker {path.name}"
        if path.is_symlink():
            print(f"{w}: symlink", file=sys.stderr)
            continue
        try:
            if (rec := _load_json_obj(path)).get("kind") == DELIVERY_KIND:
                valid.append((path.stat().st_mtime_ns, path.name, rec))
        except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
            print(f"{w}: {exc}", file=sys.stderr)
    return max(valid, key=lambda item: (item[0], item[1]))[2] if valid else {}


def _valid_deliv_dir(cand: Path, deliv_res: Path) -> bool:
    if cand.is_symlink() or not cand.is_dir() or (cand / "delivery.json").is_symlink():
        return False
    try:
        return (res := cand.resolve()).is_relative_to(deliv_res) and res != deliv_res
    except OSError:
        return False


def _comp_deliv(
    run_dir: Path, comp: Mapping[str, Any], deliv_root: Path, deliv_res: Path
) -> Path | None:
    dsha = comp.get("delivery_sha256")
    if isinstance(dsha, str) and dsha and "/" not in dsha and "\\" not in dsha:
        if _valid_deliv_dir(cand := deliv_root / dsha, deliv_res):
            return cand
    msha = comp.get("delivery_manifest_sha256")
    bad_m = not isinstance(msha, str) or not msha or "/" in msha or "\\" in msha
    if bad_m or (mf := safe_run_file(run_dir, f"delivery-{msha}.json")) is None:
        return None
    try:
        doc = _load_json_obj(mf)
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return None
    for key in ("delivery_dir", "delivery_id", "folder", "delivery_sha256"):
        if isinstance(val := doc.get(key), str) and val:
            cand = (run_dir / val) if val.startswith("deliveries/") else (deliv_root / val)
            if _valid_deliv_dir(cand, deliv_res):
                return cand
    return None


def resolve_delivery_dir(run_dir: Path, comp: Mapping[str, Any] | None) -> Path | None:
    """Resolve the active non-symlinked delivery directory under `run_dir / 'deliveries'`."""
    deliv_root = run_dir / "deliveries"
    if run_dir.is_symlink() or deliv_root.is_symlink() or not deliv_root.is_dir():
        return None
    try:
        root_res, deliv_res = run_dir.resolve(), deliv_root.resolve()
    except OSError:
        return None
    if not deliv_res.is_relative_to(root_res):
        return None
    if isinstance(comp, Mapping) and (hit := _comp_deliv(run_dir, comp, deliv_root, deliv_res)):
        return hit
    cands = [
        ((r if (r := p / "delivery.json").is_file() else p).stat().st_mtime_ns, p.name, p)
        for p in deliv_root.iterdir() if _valid_deliv_dir(p, deliv_res)
    ]
    return max(cands, key=lambda item: (item[0], item[1]))[2] if cands else None


def _to_decimal(val: Any) -> Decimal | None:
    v = val.get("amount") if isinstance(val, dict) else val
    if v is None or isinstance(v, bool):
        return None
    try:
        return dec if (dec := Decimal(str(v).strip())).is_finite() else None
    except InvalidOperation:
        return None


def _compare_numeric(fact: Mapping[str, Any], entry: Any) -> str | None:
    exp, act = _to_decimal(fact.get("expected")), _to_decimal(entry)
    tol = _to_decimal(fact.get("tolerance_abs", DEFAULT_TOLERANCE))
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
        if isinstance(col, dict) and p_str in (col.get("id"), col.get("label")):
            if isinstance(cv := col.get("values"), dict) and field in cv:
                return cv[field]
    return None


def _delivery_file(delivery: Path | None, fname: str, run_dir: Path | None) -> Path | None:
    if delivery is None:
        return None
    if run_dir is None:
        return safe_run_file(delivery, fname)
    rel = delivery.relative_to(run_dir) if delivery.is_relative_to(run_dir) else None
    return safe_run_file(run_dir, rel / fname) if rel is not None else None


def _check_numeric_surface(
    fact: Mapping[str, Any], delivery: Path | None, surf: str, run_dir: Path | None = None
) -> str | None:
    fname = "forecast_exact.json" if surf == "forecast_base" else "calculation.json"
    if (path := _delivery_file(delivery, fname, run_dir)) is None:
        return f"missing delivery {fname}"
    if not (field := str(fact.get("field") or "")):
        return "missing field name"
    doc = _load_json_obj(path)
    base_d = doc.get("base")
    entry = (
        base_d.get(field) if surf == "forecast_base" and isinstance(base_d, dict)
        else (_lookup_calc(doc, field, fact.get("period")) if surf != "forecast_base" else None)
    )
    return f"{fname} missing field {field!r}" if entry is None else _compare_numeric(fact, entry)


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
    if (res := safe_run_file(run_dir, rel)) is None:
        return f"accepted handoff file missing for {module!r}: {rel}"
    flags = re.IGNORECASE if fact.get("case_insensitive") else 0
    try:
        matched = re.search(pattern, res.read_text(encoding="utf-8"), flags=flags)
    except re.error as exc:
        return f"invalid regex {pattern!r}: {exc}"
    return None if matched else f"pattern {pattern!r} not found in {module} handoff"


def _check_report_call(
    fact: Mapping[str, Any], delivery: Path | None, run_dir: Path | None = None
) -> str | None:
    if (path := _delivery_file(delivery, "report-view.json", run_dir)) is None:
        return "missing delivery report-view.json"
    exp = fact.get("expected")
    if exp is None or not str(exp).strip():
        return "report_call requires non-empty expected"
    call, target = _load_json_obj(path).get("call"), fact.get("label") or fact.get("field")
    if isinstance(call, dict) and target:
        if (val := call.get(key := str(target))) is None:
            return f"call missing key {key!r}"
        return None if str(val) == str(exp) else f"call[{key!r}]={val!r} != {exp!r}"
    items = [it for it in call if isinstance(it, dict)] if isinstance(call, list) else []
    if target is not None:
        items = [it for it in items if it.get("label") == str(target)]
    vals = [
        str(v) for it in items
        if (v := it.get("value_text")) is not None or (v := it.get("value")) is not None
    ]
    return None if str(exp) in vals else f"call value {exp!r} not found (got={vals!r})"


def _check_one_fact(
    fact: Any, run_dir: Path, delivery: Path | None, comp: Mapping[str, Any]
) -> dict[str, Any] | None:
    if not isinstance(fact, dict):
        return {"id": "", "surface": "", "reason": "fact entry must be a JSON object"}
    surf = str(fact.get("surface") or "")
    if surf in ("forecast_base", "calculation_value"):
        err = _check_numeric_surface(fact, delivery, surf, run_dir)
    elif surf == "handoff_regex":
        err = _check_handoff_regex(fact, run_dir, comp)
    elif surf == "report_call":
        err = _check_report_call(fact, delivery, run_dir)
    else:
        err = f"unsupported golden fact surface {surf!r}"
    return None if err is None else {
        "id": str(fact.get("id") or ""), "surface": surf, "reason": err,
        **({"source_note": str(fact["source_note"])} if fact.get("source_note") else {}),
    }


def check_golden_facts(run_dir: Path, golden_facts_path: Path | None) -> dict[str, Any]:
    """Evaluate a run directory against an independent `golden-facts/1` file."""
    if golden_facts_path is None or not golden_facts_path.is_file():
        st = "not_provided" if golden_facts_path is None else "missing"
        return {"status": st, "checked": 0, "passed": 0, "failed": 0, "failures": []}
    data = _load_json_obj(golden_facts_path)
    facts = data.get("facts")
    if data.get("schema") != GOLDEN_FACTS_SCHEMA:
        raise ValueError(f"Invalid golden facts schema in {golden_facts_path}")
    if not isinstance(facts, list) or not facts:
        raise ValueError(f"golden-facts/1 facts must be a non-empty list in {golden_facts_path}")
    comp = pick_completion(run_dir)
    deliv = resolve_delivery_dir(run_dir, comp)
    fails = [e for f in facts if (e := _check_one_fact(f, run_dir, deliv, comp)) is not None]
    n = len(facts)
    return {
        "status": "ok", "checked": n, "passed": n - len(fails),
        "failed": len(fails), "failures": fails,
    }


def _run_cmd(
    cmd: list[str], *, env: dict[str, str], timeout: float, stdin_text: str | None = None
) -> tuple[int | None, str, str]:
    try:
        p = subprocess.run(
            cmd, env=env, input=stdin_text, capture_output=True, text=True, timeout=timeout
        )
        return p.returncode, p.stdout, p.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, "", str(exc)


def _check_pdf_backend() -> dict[str, Any]:
    for name in ("pypdfium2", "pypdf"):
        if importlib.util.find_spec(name) is None:
            continue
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
    roots = (Path(tesseract_path).resolve().parents[1] / "share" / "tessdata", *map(Path, extra))
    hit = next((str(c) for r in roots if (c := r / "eng.traineddata").is_file()), None)
    return (True, hit) if hit else (False, None)


def _first_line(out: str, err: str) -> str:
    return next((s for ln in (out + "\n" + err).splitlines() if (s := ln.strip())), "")


def _check_ocr_tools(env: dict[str, str]) -> dict[str, Any]:
    pdf_b = env.get("CREDIT_OS_OCR_PDFTOPPM") or shutil.which("pdftoppm")
    tess_b = env.get("CREDIT_OS_OCR_TESSERACT") or shutil.which("tesseract")
    if not pdf_b or not tess_b:
        miss = [n for n, v in (("pdftoppm", pdf_b), ("tesseract", tess_b)) if not v]
        return {"ok": False, "error": f"missing OCR binary: {', '.join(miss)}"}
    p_rc, p_o, p_e = _run_cmd([pdf_b, "-v"], env=env, timeout=15.0)
    t_rc, t_o, t_e = _run_cmd([tess_b, "--version"], env=env, timeout=15.0)
    eng_ok, eng_p = _find_eng_traineddata(tess_b, env)
    pv, tv = _first_line(p_o, p_e), _first_line(t_o, t_e)
    errs = [
        *(["pdftoppm -v failed"] if p_rc != 0 or not pv else []),
        *(["tesseract --version failed"] if t_rc != 0 or not tv else []),
        *(["tessdata eng.traineddata not found"] if not eng_ok else []),
    ]
    res: dict[str, Any] = {
        "ok": not errs, "pdftoppm": {"path": pdf_b, "version": pv},
        "tesseract": {"path": tess_b, "version": tv}, "tessdata_eng": eng_p,
    }
    return {**res, "error": "; ".join(errs)} if errs else res


def _check_codex_cli(
    codex_bin: str, env: dict[str, str]
) -> tuple[str | None, dict[str, Any], dict[str, Any]]:
    has_sep = "/" in codex_bin or "\\" in codex_bin
    cand = codex_bin if Path(codex_bin).is_file() else None
    if (resolved := cand if has_sep else shutil.which(codex_bin)) is None:
        msg = _redact_text(f"codex binary not found: {codex_bin}")
        return None, {"ok": False, "error": msg}, {"ok": False, "error": msg}
    c_env = _codex_env(env)
    v_rc, v_o, v_e = _run_cmd([resolved, "--version"], env=c_env, timeout=15.0)
    v_txt = _redact_text(_first_line(v_o, v_e))
    v_ok = v_rc == 0 and bool(v_txt)
    v_err = {} if v_ok else {"error": f"codex --version failed ({v_rc})"}
    a_rc, a_o, a_e = _run_cmd([resolved, "login", "status"], env=c_env, timeout=15.0)
    a_txt, a_low = _redact_text(a_o.strip() or a_e.strip()), a_o.lower()
    a_ok = a_rc == 0 and "chatgpt" in a_low and "api key" not in a_low
    why = "failed" if a_rc != 0 else "not ChatGPT subscription"
    a_err = {} if a_ok else {"error": f"codex login status {why} ({a_rc}): {a_txt}"}
    return resolved, {"ok": v_ok, "version": v_txt, **v_err}, {"ok": a_ok, "status": a_txt, **a_err}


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
        flags = '--ignore-user-config --ignore-rules -c approval_policy="never" '
        flags += '-c web_search="disabled" --skip-git-repo-check --ephemeral --json'
        cmd = [resolved_codex, "exec", *flags.split(), "-C", str(tp), "-o", str(ans), "-"]
        rc, out, err = _run_cmd(cmd, env=_codex_env(env), timeout=30.0, stdin_text="Reply OK.\n")
        if rc != 0 or not out.strip():
            msg = f"codex exec failed ({rc}): {err.strip() or out.strip() or 'empty'}"
            return {"ok": False, "status": "failed", "error": _redact_text(msg)}
        ev.write_text(out, encoding="utf-8")
        chk = [sys.executable, str(driver_path), "--check-events", str(ev)]
        d_rc, d_out, d_err = _run_cmd([*chk, "--bundle-root", str(tp)], env=env, timeout=15.0)
        if "turn.completed" not in ev.read_text(encoding="utf-8"):
            msg = "codex exec output missing turn.completed event"
        elif d_rc != 0 or d_out.strip() != "":
            msg = f"event schema check failed: {d_err.strip() or d_out.strip() or d_rc}"
        else:
            return {"ok": True, "status": "ok"}
        return {"ok": False, "status": "failed", "error": _redact_text(msg)}


def run_preflight(
    *, codex_bin: str = "codex", driver_path: Path | None = None,
    skip_codex_exec: bool = False, json_out: Path | None = None,
) -> dict[str, Any]:
    """Run offline environment and Codex event-schema pre-flight canary checks."""
    env = sanitized_env()
    drv = driver_path or (Path(__file__).resolve().parent / "host_codex_driver.py")
    resolved_codex, ver_res, auth_res = _check_codex_cli(codex_bin, env)
    if not skip_codex_exec and (not ver_res["ok"] or not auth_res["ok"]):
        err = "skipped due to prior codex_version/codex_auth failure"
        canary: dict[str, Any] = {"ok": False, "status": "skipped_prior_failure", "error": err}
    else:
        canary = _check_event_schema_canary(resolved_codex, drv, env, skip_codex_exec)
    checks = {
        "pdf_backend": _check_pdf_backend(), "ocr_tools": _check_ocr_tools(env),
        "codex_version": ver_res, "codex_auth": auth_res, "event_schema_canary": canary,
    }
    ok = all(bool(i["ok"]) for i in checks.values())
    rep = {"schema": PREFLIGHT_SCHEMA, "ok": ok, "checks": checks}
    if json_out is not None:
        if json_out.is_symlink():
            raise FileExistsError(f"Refusing to overwrite symlink: {json_out}")
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
    return rep


def format_preflight_summary(report: Mapping[str, Any]) -> str:
    """Format a concise human-readable preflight check summary."""
    lines = [f"Preflight: {'PASS' if report.get('ok') else 'FAIL'}"]
    for name, item in (report.get("checks") or {}).items():
        d = item if isinstance(item, dict) else {}
        tag = "SKIP" if d.get("status") == "skipped" else ("PASS" if d.get("ok") else "FAIL")
        err = d.get("error", "unknown failure" if d else "invalid")
        lines.append(f"  [{tag}] {name}" + (f": {err}" if tag == "FAIL" else ""))
    return "\n".join(lines)
