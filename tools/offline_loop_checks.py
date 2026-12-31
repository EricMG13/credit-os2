"""Extensions for `offline_issuer_loop`: golden facts, issue split, and pre-flight canary."""

from __future__ import annotations

import hashlib
import importlib
import importlib.metadata
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

Map = Mapping[str, Any]
Obj = dict[str, Any]
StrMap = dict[str, str]
CmdRes = tuple[int | None, str, str]

GOLDEN_FACTS_SCHEMA, PREFLIGHT_SCHEMA = "golden-facts/1", "offline-issuer-loop-preflight/1"
DELIVERY_KIND, DEFAULT_TOLERANCE = "cpos-markdown-delivery/1", Decimal("0.01")
_P = "OPENAI ANTHROPIC CODEX GEMINI GOOGLE DEEPSEEK TAVILY OPENROUTER CREDIT_OS_SEARCH OPENFIGI"
PROVIDER_KEYS = frozenset(f"{k}_API_KEY" for k in _P.split())
ANALYTICAL_CATEGORIES = frozenset({"fidelity_figure", "forecast_inputs", "sources_provenance"})
_FMT = (
    "ocr_citation",
    "lead_format_or_figure",
    "coverage_unit_label",
    "cp1a_coverage_fields",
    "cp3_peer_table",
    "markdown_table",
    "basis_line",
)
FORMATTING_CATEGORIES = frozenset(_FMT)
KNOWN_CATEGORIES = ANALYTICAL_CATEGORIES | FORMATTING_CATEGORIES
_ENV_K = "PATH HOME CODEX_HOME USER LOGNAME SHELL TMPDIR TMP TEMP LANG LC_ALL LC_CTYPE TERM"
CODEX_ENV_KEYS = tuple(_ENV_K.split())
_S = r"sk-[A-Za-z0-9_-]{8,}|(?:gh[pous]|github_pat)_[A-Za-z0-9_]{8,}|Bearer\s+\S+"
_SECRET_RE = re.compile(_S)


def _codex_env(base_env: Mapping[str, str]) -> StrMap:
    return {k: v for k, v in base_env.items() if k in CODEX_ENV_KEYS}


def _redact_text(text: str) -> str:
    home_s = str(Path.home())
    redacted = text.replace(home_s, "~") if home_s and home_s != "/" else text
    return _SECRET_RE.sub("[REDACTED]", redacted)


def sanitized_env() -> StrMap:
    """Return a child environment with all provider API keys stripped."""
    return {k: v for k, v in os.environ.items() if k not in PROVIDER_KEYS}


def split_issue_counts(issue_counts: Mapping[str, int]) -> dict[str, int]:
    """Partition review issue counts into analytical, formatting, and other buckets."""
    ana = sum(int(v) for k, v in issue_counts.items() if k in ANALYTICAL_CATEGORIES)
    fmt = sum(int(v) for k, v in issue_counts.items() if k in FORMATTING_CATEGORIES)
    oth = sum(int(v) for k, v in issue_counts.items() if k not in KNOWN_CATEGORIES)
    res = {"analytical_issue_count": ana, "formatting_issue_count": fmt}
    return {**res, "other_issue_count": oth, "total_review_issues": ana + fmt + oth}


def build_scorecard_buckets(issuers: Sequence[Map], agg: Mapping[str, int]) -> Obj:
    """Build top-level analytical, formatting, and other scorecard summary buckets."""
    t, sigs = split_issue_counts(agg), [r["candidate"]["signature"] for r in issuers]
    gfs = [r["candidate"]["golden_facts"] for r in issuers]
    s2 = sum(int(s["S2_missing_upstreams"]) for s in sigs)
    s6_v = [int(s["S6_mismatch_count"]) for s in sigs]
    s6, s6_inv = sum(v for v in s6_v if v > 0), sum(1 for v in s6_v if v < 0)
    gf, gf_m = sum(int(g["failed"]) for g in gfs), sum(g.get("status") == "missing" for g in gfs)
    ana, fmt = t["analytical_issue_count"], t["formatting_issue_count"]
    cross = {"S2_missing_upstreams": s2, "S6_mismatch_count": s6, "S6_invalid_count": s6_inv}
    cross.update({"golden_facts_failed": gf, "golden_facts_missing": gf_m})
    oth_cats = {k: int(v) for k, v in sorted(agg.items()) if k not in KNOWN_CATEGORIES}
    ana_cats = {k: int(agg.get(k, 0)) for k in sorted(ANALYTICAL_CATEGORIES)}
    fmt_cats = {k: int(agg.get(k, 0)) for k in sorted(FORMATTING_CATEGORIES)}
    ad: Obj = {"review_issue_count": ana, "categories": ana_cats, "cross_surface": cross}
    ad["total_signals"] = ana + s2 + s6 + s6_inv + gf + gf_m
    ff = {"review_issue_count": fmt, "categories": fmt_cats}
    oi = {"review_issue_count": t["other_issue_count"], "categories": oth_cats}
    return {**t, "analytical_defects": ad, "formatting_friction": ff, "other_issues": oi}


def _load_json_obj(path: Path) -> Obj:
    if not isinstance(raw := json.loads(path.read_text(encoding="utf-8")), dict):
        raise TypeError(f"Expected JSON object in {path}")
    return raw


def safe_run_file(run_dir: Path, rel: str | Path) -> Path | None:
    """Resolve `rel` inside `run_dir`, rejecting absolutes, escapes, and symlinks."""
    if (rp := Path(rel)).is_absolute() or not rp.parts or run_dir.is_symlink():
        return None
    cur = run_dir
    if any((cur := cur / part).is_symlink() for part in rp.parts):
        return None
    try:
        res, root = cur.resolve(), run_dir.resolve()
    except OSError:
        return None
    return res if res.is_relative_to(root) and res.is_file() else None


def pick_completion(run_dir: Path) -> Obj:
    """Select the newest valid `cpos-markdown-delivery/1` completion record."""
    if run_dir.is_symlink() or not run_dir.is_dir():
        return {}
    valid: list[tuple[int, str, Obj]] = []
    for path in sorted(run_dir.glob("completed-*.json")):
        w = f"warning: skipping invalid completion marker {path.name}"
        if path.is_symlink():
            print(_redact_text(f"{w}: symlink"), file=sys.stderr)
            continue
        try:
            if (rec := _load_json_obj(path)).get("kind") == DELIVERY_KIND:
                valid.append((path.stat().st_mtime_ns, path.name, rec))
        except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
            print(_redact_text(f"{w}: {exc}"), file=sys.stderr)
    return max(valid, key=lambda item: (item[0], item[1]))[2] if valid else {}


def _valid_deliv_dir(cand: Path, deliv_res: Path) -> bool:
    if cand.is_symlink() or not cand.is_dir() or (cand / "delivery.json").is_symlink():
        return False
    try:
        return (res := cand.resolve()).is_relative_to(deliv_res) and res != deliv_res
    except OSError:
        return False


def _match_delivery_sha(rd: Path, droot: Path, dres: Path, dsha: object) -> Path | None:
    if not isinstance(dsha, str) or not dsha:
        return None
    try:
        entries = sorted(droot.iterdir(), key=lambda x: x.name)
    except OSError:
        return None
    for p in entries:
        if p.name.startswith(".") or not _valid_deliv_dir(p, dres):
            continue
        dj = safe_run_file(rd, f"deliveries/{p.name}/delivery.json")
        if dj is not None and hashlib.sha256(dj.read_bytes()).hexdigest() == dsha:
            return p
    return None


def resolve_delivery_dir(run_dir: Path, comp: Map | None) -> Path | None:
    """Resolve the active non-symlinked delivery directory under `run_dir / 'deliveries'`."""
    droot = run_dir / "deliveries"
    if run_dir.is_symlink() or droot.is_symlink() or not droot.is_dir():
        return None
    try:
        if not (dres := droot.resolve()).is_relative_to(run_dir.resolve()):
            return None
    except OSError:
        return None
    if isinstance(comp, Mapping) and "delivery_sha256" in comp:
        return _match_delivery_sha(run_dir, droot, dres, comp["delivery_sha256"])
    cands = [
        ((r if (r := p / "delivery.json").is_file() else p).stat().st_mtime_ns, p.name, p)
        for p in droot.iterdir()
        if not p.name.startswith(".") and _valid_deliv_dir(p, dres)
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


def _compare_numeric(fact: Map, entry: Any) -> str | None:
    exp, act = _to_decimal(fact.get("expected")), _to_decimal(entry)
    tol = _to_decimal(fact.get("tolerance_abs", DEFAULT_TOLERANCE))
    if exp is None or tol is None or tol < 0:
        return "invalid expected value or tolerance_abs"
    if act is None:
        return f"missing or non-numeric actual value ({entry!r})"
    return None if abs(act - exp) <= tol else f"actual {act} != expected {exp} (tol {tol})"


def _lookup_calc(calc: Map, field: str, period: Any) -> Any:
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


def delivery_file(deliv: Path | None, fname: str, rd: Path | None) -> Path | None:
    """Resolve `fname` safely inside `deliv` (anchored under `rd` when provided)."""
    if deliv is None or (rd is not None and not deliv.is_relative_to(rd)):
        return None
    rel = fname if rd is None else deliv.relative_to(rd) / fname
    return safe_run_file(deliv if rd is None else rd, rel)


def _check_numeric_surface(fact: Map, deliv: Path | None, surf: str, rd: Path) -> str | None:
    fname = "forecast_exact.json" if surf == "forecast_base" else "calculation.json"
    if (path := delivery_file(deliv, fname, rd)) is None:
        return f"missing delivery {fname}"
    if not (field := str(fact.get("field") or "")):
        return "missing field name"
    doc = _load_json_obj(path)
    if surf == "forecast_base":
        entry = bd.get(field) if isinstance(bd := doc.get("base"), dict) else None
    else:
        entry = _lookup_calc(doc, field, fact.get("period"))
    return f"{fname} missing field {field!r}" if entry is None else _compare_numeric(fact, entry)


def _check_handoff_regex(fact: Map, run_dir: Path, comp: Map) -> str | None:
    module, pattern = str(fact.get("module") or ""), fact.get("pattern")
    if not module or not isinstance(pattern, str) or not pattern:
        return "handoff_regex requires module and non-empty pattern"
    raw = mods.get(module) if isinstance(mods := comp.get("modules"), dict) else None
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


def _check_report_call(fact: Map, deliv: Path | None, rd: Path | None = None) -> str | None:
    if (path := delivery_file(deliv, "report-view.json", rd)) is None:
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
        str(v)
        for it in items
        if (v := it.get("value_text")) is not None or (v := it.get("value")) is not None
    ]
    return None if str(exp) in vals else f"call value {exp!r} not found (got={vals!r})"


def _check_one_fact(fact: Any, run_dir: Path, deliv: Path | None, comp: Map) -> Obj | None:
    if not isinstance(fact, dict):
        return {"id": "", "surface": "", "reason": "fact entry must be a JSON object"}
    surf = str(fact.get("surface") or "")
    if surf in ("forecast_base", "calculation_value"):
        err = _check_numeric_surface(fact, deliv, surf, run_dir)
    elif surf == "handoff_regex":
        err = _check_handoff_regex(fact, run_dir, comp)
    elif surf == "report_call":
        err = _check_report_call(fact, deliv, run_dir)
    else:
        err = f"unsupported golden fact surface {surf!r}"
    if err is None:
        return None
    note = {"source_note": str(fact["source_note"])} if fact.get("source_note") else {}
    return {"id": str(fact.get("id") or ""), "surface": surf, "reason": err, **note}


def check_golden_facts(run_dir: Path, golden_facts_path: Path | None) -> Obj:
    """Evaluate a run directory against an independent `golden-facts/1` file."""
    if golden_facts_path is None or not golden_facts_path.is_file():
        st = "not_provided" if golden_facts_path is None else "missing"
        return {"status": st, "checked": 0, "passed": 0, "failed": 0, "failures": []}
    data = _load_json_obj(golden_facts_path)
    if data.get("schema") != GOLDEN_FACTS_SCHEMA:
        raise ValueError(f"Invalid golden facts schema in {golden_facts_path}")
    if not isinstance(facts := data.get("facts"), list) or not facts:
        raise ValueError(f"golden-facts/1 facts must be a non-empty list in {golden_facts_path}")
    comp = pick_completion(run_dir)
    deliv = resolve_delivery_dir(run_dir, comp)
    fails = [e for f in facts if (e := _check_one_fact(f, run_dir, deliv, comp)) is not None]
    n = len(facts)
    res: Obj = {"status": "ok", "checked": n, "passed": n - len(fails), "failed": len(fails)}
    return {**res, "failures": fails}


def _run_cmd(cmd: list[str], *, env: StrMap, timeout: float, stdin: str | None = None) -> CmdRes:
    try:
        p = subprocess.run(
            cmd,
            env=env,
            input=stdin,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return p.returncode, p.stdout, p.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, "", str(exc)


def _check_pdf_backend() -> Obj:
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
    roots = (Path(tesseract_path).resolve().parents[1] / "share" / "tessdata", *map(Path, extra))
    hit = next((str(c) for r in roots if (c := r / "eng.traineddata").is_file()), None)
    return (True, hit) if hit else (False, None)


def _first_line(out: str, err: str) -> str:
    return next((s for ln in (out + "\n" + err).splitlines() if (s := ln.strip())), "")


_EXPLICIT_OCR_KEYS = (
    "CREDIT_OS_OCR_PDFTOPPM",
    "CREDIT_OS_OCR_TESSERACT",
    "CREDIT_OS_OCR_TESSDATA_DIR",
    "CREDIT_OS_INSTALL_LEASE_PAIR",
)


def _explicit_unconfigured(pdf: Path | None, tess: Path | None, comp: str) -> Obj:
    return {
        "ok": False,
        "pdftoppm": {"path": str(pdf) if pdf else None, "version": ""},
        "tesseract": {"path": str(tess) if tess else None, "version": ""},
        "tessdata_eng": None,
        "error": f"OCR unavailable: {comp} unconfigured",
    }


def _is_readable_nonempty_file(path: Path) -> bool:
    try:
        st = path.stat()
        if not stat.S_ISREG(st.st_mode) or st.st_size <= 0:
            return False
        with path.open("rb") as handle:
            return bool(handle.read(1))
    except OSError:
        return False


def _probe_ocr_binaries(pdf_b: str, tess_b: str, env: StrMap) -> tuple[Obj, Obj, list[str]]:
    p_rc, p_o, p_e = _run_cmd([pdf_b, "-v"], env=env, timeout=15.0)
    t_rc, t_o, t_e = _run_cmd([tess_b, "--version"], env=env, timeout=15.0)
    pv, tv = _first_line(p_o, p_e), _first_line(t_o, t_e)
    e1 = ["pdftoppm -v failed"] if p_rc != 0 or not pv else []
    e2 = ["tesseract --version failed"] if t_rc != 0 or not tv else []
    return {"path": pdf_b, "version": pv}, {"path": tess_b, "version": tv}, e1 + e2


def _check_explicit_ocr_tools(env: StrMap) -> Obj | None:
    if not any(name in env for name in _EXPLICIT_OCR_KEYS):
        return None
    from deploy_vii.runtime.ocr_environment import settings_from_environment

    try:
        settings = settings_from_environment(env)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    pdf, tess, td = settings.pdftoppm, settings.tesseract, settings.tessdata_dir
    if pdf is None or not pdf.is_absolute():
        return _explicit_unconfigured(pdf, tess, "pdftoppm")
    if tess is None or not tess.is_absolute():
        return _explicit_unconfigured(pdf, tess, "tesseract")
    if td is None or not td.is_absolute() or settings.language != "eng":
        return _explicit_unconfigured(pdf, tess, "language_data")
    eng_file = td / f"{settings.language}.traineddata"
    eng_ok = _is_readable_nonempty_file(eng_file)
    eng_p = str(eng_file) if eng_ok else None
    p_inf, t_inf, bin_errs = _probe_ocr_binaries(str(pdf), str(tess), env)
    errs = bin_errs + ([] if eng_ok else ["OCR unavailable: language_data missing"])
    res: Obj = {"ok": not errs, "pdftoppm": p_inf, "tesseract": t_inf, "tessdata_eng": eng_p}
    return {**res, "error": "; ".join(errs)} if errs else res


def _check_ocr_tools(env: StrMap) -> Obj:
    if (explicit := _check_explicit_ocr_tools(env)) is not None:
        return explicit
    pdf_b, tess_b = shutil.which("pdftoppm"), shutil.which("tesseract")
    if not pdf_b or not tess_b:
        miss = [n for n, v in (("pdftoppm", pdf_b), ("tesseract", tess_b)) if not v]
        return {"ok": False, "error": f"missing OCR binary: {', '.join(miss)}"}
    p_inf, t_inf, bin_errs = _probe_ocr_binaries(pdf_b, tess_b, env)
    eng_ok, eng_p = _find_eng_traineddata(tess_b, env)
    errs = bin_errs + ([] if eng_ok else ["tessdata eng.traineddata not found"])
    res: Obj = {"ok": not errs, "pdftoppm": p_inf, "tesseract": t_inf, "tessdata_eng": eng_p}
    return {**res, "error": "; ".join(errs)} if errs else res


def _check_codex_cli(codex_bin: str, env: StrMap) -> tuple[str | None, Obj, Obj]:
    cand = codex_bin if Path(codex_bin).is_file() else None
    resolved = cand if ("/" in codex_bin or "\\" in codex_bin) else shutil.which(codex_bin)
    if resolved is None:
        msg = _redact_text(f"codex binary not found: {codex_bin}")
        return None, {"ok": False, "error": msg}, {"ok": False, "error": msg}
    c_env = _codex_env(env)
    v_rc, v_o, v_e = _run_cmd([resolved, "--version"], env=c_env, timeout=15.0)
    v_txt = _redact_text(_first_line(v_o, v_e))
    v_ok = v_rc == 0 and bool(v_txt)
    v_err = {} if v_ok else {"error": f"codex --version failed ({v_rc})"}
    a_rc, a_o, a_e = _run_cmd([resolved, "login", "status"], env=c_env, timeout=15.0)
    a_txt = _redact_text(" | ".join(p for p in (a_o.strip(), a_e.strip()) if p))
    a_low = f"{a_o}\n{a_e}".lower()
    a_ok = a_rc == 0 and "chatgpt" in a_low and "api key" not in a_low
    why = "failed" if a_rc != 0 else "not ChatGPT subscription"
    a_err = {} if a_ok else {"error": f"codex login status {why} ({a_rc}): {a_txt}"}
    return resolved, {"ok": v_ok, "version": v_txt, **v_err}, {"ok": a_ok, "status": a_txt, **a_err}


def _has_turn_completed(text: str) -> bool:
    for line in text.splitlines():
        if raw := line.strip():
            try:
                row = json.loads(raw)
            except json.JSONDecodeError:
                row = None
            if isinstance(row, dict) and row.get("type") == "turn.completed":
                return True
    return False


def _check_event_schema_canary(codex: str | None, drv: Path, env: StrMap, skip: bool) -> Obj:
    if skip:
        return {"ok": True, "status": "skipped"}
    if codex is None or not drv.is_file():
        return {"ok": False, "status": "failed", "error": "codex binary or driver missing"}
    with tempfile.TemporaryDirectory(prefix="oil-canary-") as tmp:
        ev = (tp := Path(tmp)) / "canary.events.jsonl"
        flags = '--ignore-user-config --ignore-rules -c approval_policy="never" '
        flags += '-c web_search="disabled" --skip-git-repo-check --ephemeral --json'
        cmd = [codex, "exec", *flags.split(), "-C", str(tp), "-o", str(tp / "answer.md"), "-"]
        rc, out, err = _run_cmd(cmd, env=_codex_env(env), timeout=30.0, stdin="Reply OK.\n")
        if rc != 0 or not out.strip():
            msg = f"codex exec failed ({rc}): {err.strip() or out.strip() or 'empty'}"
            return {"ok": False, "status": "failed", "error": _redact_text(msg)}
        ev.write_text(out, encoding="utf-8")
        chk = [sys.executable, str(drv), "--check-events", str(ev), "--bundle-root", str(tp)]
        d_rc, d_out, d_err = _run_cmd(chk, env=env, timeout=15.0)
        if d_rc != 0 or d_out.strip() != "":
            msg = f"event schema check failed: {d_err.strip() or d_out.strip() or d_rc}"
        elif not _has_turn_completed(ev.read_text(encoding="utf-8")):
            msg = "codex exec output missing turn.completed event"
        else:
            return {"ok": True, "status": "ok"}
        return {"ok": False, "status": "failed", "error": _redact_text(msg)}


def run_preflight(
    *,
    codex_bin: str = "codex",
    driver_path: Path | None = None,
    skip_codex_exec: bool = False,
    json_out: Path | None = None,
) -> Obj:
    """Run offline environment and Codex event-schema pre-flight canary checks."""
    env = sanitized_env()
    drv = driver_path or (Path(__file__).resolve().parent / "host_codex_driver.py")
    codex, v_res, a_res = _check_codex_cli(codex_bin, env)
    if not skip_codex_exec and (not v_res["ok"] or not a_res["ok"]):
        err = "skipped due to prior codex_version/codex_auth failure"
        canary: Obj = {"ok": False, "status": "skipped_prior_failure", "error": err}
    else:
        canary = _check_event_schema_canary(codex, drv, env, skip_codex_exec)
    checks = {"pdf_backend": _check_pdf_backend(), "ocr_tools": _check_ocr_tools(env)}
    checks.update({"codex_version": v_res, "codex_auth": a_res, "event_schema_canary": canary})
    ok = all(bool(i["ok"]) for i in checks.values())
    rep = {"schema": PREFLIGHT_SCHEMA, "ok": ok, "checks": checks}
    if json_out is not None:
        if json_out.is_symlink():
            raise FileExistsError(f"Refusing to overwrite symlink: {json_out}")
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
    return rep


def format_preflight_summary(report: Map) -> str:
    """Format a concise human-readable preflight check summary."""
    lines = [f"Preflight: {'PASS' if report.get('ok') else 'FAIL'}"]
    for name, item in (report.get("checks") or {}).items():
        d = item if isinstance(item, dict) else {}
        tag = "SKIP" if d.get("status") == "skipped" else ("PASS" if d.get("ok") else "FAIL")
        err = d.get("error", "unknown failure" if d else "invalid")
        lines.append(f"  [{tag}] {name}" + (f": {err}" if tag == "FAIL" else ""))
    return "\n".join(lines)
