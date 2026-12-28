"""Telemetry, accuracy, golden-sheet, parallel projection, and calculator comparison engine."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from deploy_vii.registry import dependencies
from deploy_workflow import method_scripts
from deploy_workflow.method_scripts_cp1b import period_columns_pinned
from deploy_workflow.model.configs import CONFIGS
from deploy_workflow.model.handoff import COMPACT_HANDOFF_MODULES
from deploy_workflow.model.pricing import handoff_reservation_usd, price_of
from deploy_workflow.owners.cpos_cp1_check import cp1_issues
from deploy_workflow.owners.cpos_launch import output_limit
from deploy_workflow.run_events import EVENTS, progress, read_events

BENCHMARK_MODULES: tuple[str, ...] = (
    "CP-0",
    "CP-1",
    "CP-1A",
    "CP-1B",
    "CP-DR",
    "CP-1C",
    "CP-1D",
)
_MATRIX_CONFIGS: tuple[str, ...] = (
    "copilot-sol-medium",
    "copilot-luna-xhigh",
    "copilot-opus-medium",
    "sol-medium",
)
_COMPACT_HANDOFF_STATUS = (
    f"n/a for CP-0..CP-1D (COMPACT_HANDOFF_MODULES = {sorted(COMPACT_HANDOFF_MODULES)})"
)
_CONVERTED_SOURCE_SUFFIXES = (
    ".pdf.jsonl",
    ".htm.jsonl",
    ".html.jsonl",
    ".docx.jsonl",
    ".pptx.jsonl",
)
_TEN_K_RE = re.compile(r"(?:10[-_ ]?k|annual[-_ ]?report)", re.IGNORECASE)
_PAGE_LOCATOR_RE = re.compile(r"(\d+)")
_POST_CUTOFF_TOKENS = ("q1fy25", "2024-12-28", "2024_12_28")
_STATEMENT_KEYWORDS = (
    "consolidated statements of operations",
    "consolidated statement of operations",
    "consolidated statements of income",
    "consolidated statement of income",
    "consolidated balance sheets",
    "consolidated balance sheet",
    "consolidated statements of cash flows",
    "consolidated statement of cash flows",
    "ebitda reconciliation",
    "reconciliation of net income",
    "reconciliation of net income to ebitda",
    "reconciliation of net cash provided by operating activities to ebitda",
)
_METHOD_STATUSES = (
    "agreed",
    "present",
    "disagreed",
    "contradicted",
    "missing",
    "noted",
    "not checked",
)
_ATTEMPT_STEM_RE = re.compile(r"^(\d+)$")
_ORIG_PAGE_TAG_RE = re.compile(r"\[Original PDF page (\d+)\b")
_NEG_PREFIX_RE = re.compile(r"(?:[-−(]\s*(?:[$€£]\s*)?|[$€£]\s*[-−(]\s*)$")
_DASH_TRANS = str.maketrans({"\u2212": "-", "\u2013": "-", "\u2014": "-"})
_QUOTE_TRANS = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"'})


@dataclass(frozen=True)
class _HandoffSelection:
    module_id: str
    accepted: bool
    rejected_drafts: int
    raw_bytes: bytes
    text: str
    path: str | None
    unreviewed: bool = False


@dataclass(frozen=True)
class _EventSummary:
    started: dict[str, list[datetime]]
    accepted_times: dict[str, list[datetime]]
    accepted_modules: set[str]
    rejected_by_module: dict[str, int]
    stop_reason: str | None


@dataclass(frozen=True)
class _ParsedNumber:
    value: Decimal
    is_percent: bool


def normalize_source_name(name: str) -> str:
    """Strip .jsonl when preceded by .pdf, .htm, .html, .docx, or .pptx."""
    lower = name.lower()
    if lower.endswith(_CONVERTED_SOURCE_SUFFIXES):
        return name[:-6]
    return name


def _parse_iso_dt(raw: object) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return datetime.fromisoformat(raw.strip())
    except ValueError:
        return None


def _parse_decimal(raw: object) -> Decimal | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        val = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        return None
    return val if val.is_finite() else None


def _load_json_dict(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _read_event_summary(run_dir: Path) -> _EventSummary:
    events_path = run_dir / EVENTS
    started: dict[str, list[datetime]] = {}
    accepted_times: dict[str, list[datetime]] = {}
    rejected_by_module: dict[str, int] = {}
    if not events_path.is_file():
        return _EventSummary(started, accepted_times, set(), rejected_by_module, None)
    events = read_events(events_path)
    prog = progress(events)
    for event in events:
        kind = event.get("event")
        mod = event.get("module")
        if kind == "draft_rejected" and isinstance(mod, str):
            rejected_by_module[mod] = rejected_by_module.get(mod, 0) + 1
        stamp = _parse_iso_dt(event.get("at"))
        if isinstance(mod, str) and stamp is not None:
            if kind == "module_started":
                started.setdefault(mod, []).append(stamp)
            elif kind == "module_accepted":
                accepted_times.setdefault(mod, []).append(stamp)
    accepted_mods = {mod for mod, state in prog.modules.items() if state == "done"}
    return _EventSummary(started, accepted_times, accepted_mods, rejected_by_module, prog.stop)


def _attempt_sort_key(path: Path) -> tuple[int, float, str]:
    stem = path.name.split(".", 1)[0]
    match = _ATTEMPT_STEM_RE.match(stem)
    num = int(match.group(1)) if match is not None else -1
    return (num, path.stat().st_mtime, path.as_posix())


def _select_module_handoff(
    run_dir: Path, module_id: str, accepted_events: set[str]
) -> _HandoffSelection:
    mod_dir = run_dir / "requests" / module_id
    if not mod_dir.is_dir():
        return _HandoffSelection(module_id, module_id in accepted_events, 0, b"", "", None)
    responses = sorted(mod_dir.glob("*/*.response.md"), key=_attempt_sort_key)
    reviews = sorted(mod_dir.glob("*/*.review.json"), key=_attempt_sort_key)
    rejected = 0
    accepted_paths: list[Path] = []
    for rev_path in reviews:
        rev_data = _load_json_dict(rev_path)
        issues = rev_data.get("issues")
        if isinstance(issues, list) and len(issues) == 0:
            resp_path = rev_path.with_name(rev_path.name.replace(".review.json", ".response.md"))
            if resp_path.is_file():
                accepted_paths.append(resp_path)
        elif isinstance(issues, list) and len(issues) > 0:
            rejected += 1
    if accepted_paths:
        chosen: Path | None = accepted_paths[-1]
        accepted = True
        unreviewed = False
    elif reviews:
        return _HandoffSelection(module_id, False, rejected, b"", "", None, unreviewed=False)
    else:
        chosen = responses[-1] if responses else None
        accepted = module_id in accepted_events
        unreviewed = chosen is not None
    if chosen is None:
        return _HandoffSelection(module_id, accepted, rejected, b"", "", None, unreviewed=False)
    raw = chosen.read_bytes()
    return _HandoffSelection(
        module_id=module_id,
        accepted=accepted,
        rejected_drafts=rejected,
        raw_bytes=raw,
        text=raw.decode("utf-8", errors="replace"),
        path=chosen.relative_to(run_dir).as_posix(),
        unreviewed=unreviewed,
    )


def _parse_tool_args(raw_args: object) -> dict[str, Any]:
    if isinstance(raw_args, Mapping):
        return dict(raw_args)
    if isinstance(raw_args, str):
        try:
            parsed = json.loads(raw_args)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def _classify_10k_source(source_name: str) -> str | None:
    norm = normalize_source_name(source_name).lower()
    if _TEN_K_RE.search(norm) is None:
        return None
    if norm.endswith((".htm", ".html")):
        return "htm"
    if norm.endswith(".pdf"):
        return "pdf"
    return None


def _record_source_tool(
    tool_name: str,
    source_id: str,
    tool_stats: dict[str, Any],
) -> None:
    norm = normalize_source_name(source_id)
    bucket_raw = "reads_by_source_raw" if tool_name == "read_pages" else "searches_by_source_raw"
    bucket_norm = (
        "reads_by_source_normalized"
        if tool_name == "read_pages"
        else "searches_by_source_normalized"
    )
    tool_stats[bucket_raw][source_id] = tool_stats[bucket_raw].get(source_id, 0) + 1
    tool_stats[bucket_norm][norm] = tool_stats[bucket_norm].get(norm, 0) + 1
    kind = _classify_10k_source(source_id)
    if kind == "htm":
        key = "ten_k_htm_reads" if tool_name == "read_pages" else "ten_k_htm_searches"
        tool_stats[key] += 1
    elif kind == "pdf":
        key = "ten_k_pdf_reads" if tool_name == "read_pages" else "ten_k_pdf_searches"
        tool_stats[key] += 1


def _collect_call_tools(run_dir: Path, calls: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    stats: dict[str, Any] = {
        "counts": {},
        "reads_by_source_raw": {},
        "reads_by_source_normalized": {},
        "searches_by_source_raw": {},
        "searches_by_source_normalized": {},
        "ten_k_htm_reads": 0,
        "ten_k_pdf_reads": 0,
        "ten_k_htm_searches": 0,
        "ten_k_pdf_searches": 0,
    }
    for call in calls:
        digest = call.get("invocation_digest")
        idx = call.get("call_index")
        if not isinstance(digest, str) or not isinstance(idx, int):
            continue
        resp_path = run_dir / "live" / "modules" / digest / f"{idx}.response.json"
        resp = _load_json_dict(resp_path)
        turn = resp.get("turn")
        if not isinstance(turn, Mapping):
            continue
        for tc in turn.get("tool_calls") or ():
            if not isinstance(tc, Mapping):
                continue
            name = tc.get("name")
            if not isinstance(name, str):
                continue
            stats["counts"][name] = stats["counts"].get(name, 0) + 1
            if name in ("read_pages", "search_source"):
                args = _parse_tool_args(tc.get("arguments"))
                src = args.get("source_id")
                if isinstance(src, str) and src:
                    _record_source_tool(name, src, stats)
    return stats


def _sum_optional_int(calls: Sequence[Mapping[str, Any]], key: str) -> int:
    total = 0
    for call in calls:
        val = call.get(key)
        if isinstance(val, int) and not isinstance(val, bool):
            total += val
    return total


def _module_wall_times(
    calls: Sequence[Mapping[str, Any]],
    module_id: str,
    events: _EventSummary,
) -> tuple[float, float]:
    call_wall = 0.0
    starts: list[datetime] = []
    ends: list[datetime] = []
    for call in calls:
        st = _parse_iso_dt(call.get("started_at"))
        fn = _parse_iso_dt(call.get("finished_at"))
        if st is not None:
            starts.append(st)
        if fn is not None:
            ends.append(fn)
        if st is not None and fn is not None:
            call_wall += max(0.0, (fn - st).total_seconds())
    if not starts:
        starts.extend(events.started.get(module_id, ()))
    if not ends:
        ends.extend(events.accepted_times.get(module_id, ()))
    span_wall = max(0.0, (max(ends) - min(starts)).total_seconds()) if starts and ends else 0.0
    return call_wall, span_wall


def _count_live_module_rejections(run_dir: Path, calls: Sequence[Mapping[str, Any]]) -> int:
    digests = {
        digest
        for call in calls
        if isinstance((digest := call.get("invocation_digest")), str) and digest
    }
    rejected = 0
    for digest in sorted(digests):
        mod_live_dir = run_dir / "live" / "modules" / digest
        if not mod_live_dir.is_dir():
            continue
        for rev_path in sorted(mod_live_dir.glob("*.review.json")):
            rev_data = _load_json_dict(rev_path)
            issues = rev_data.get("issues")
            if isinstance(issues, list) and len(issues) > 0:
                rejected += 1
    return rejected


def _module_telemetry(
    run_dir: Path,
    module_id: str,
    calls: Sequence[Mapping[str, Any]],
    events: _EventSummary,
) -> dict[str, Any]:
    handoff_sel = _select_module_handoff(run_dir, module_id, events.accepted_modules)
    settled = Decimal(0)
    unknown_calls = 0
    for call in calls:
        amount = _parse_decimal(call.get("settled_usd"))
        if amount is None or call.get("cost_status") == "unknown":
            unknown_calls += 1
        else:
            settled += amount
    call_wall, span_wall = _module_wall_times(calls, module_id, events)
    tool_stats = _collect_call_tools(run_dir, calls)
    events_rejected = events.rejected_by_module.get(module_id, 0)
    live_rejected = _count_live_module_rejections(run_dir, calls)
    total_rejected = max(events_rejected, live_rejected) + handoff_sel.rejected_drafts
    return {
        "module_id": module_id,
        "accepted": handoff_sel.accepted,
        "calls": len(calls),
        "rejected_drafts": total_rejected,
        "settled_usd": str(settled),
        "unknown_cost_calls": unknown_calls,
        "call_wall_seconds": call_wall,
        "span_wall_seconds": span_wall,
        "input_tokens": _sum_optional_int(calls, "input_tokens"),
        "cached_read_tokens": _sum_optional_int(calls, "cached_read_tokens"),
        "cache_write_tokens": _sum_optional_int(calls, "cache_write_tokens"),
        "output_tokens": _sum_optional_int(calls, "output_tokens"),
        "reasoning_tokens": _sum_optional_int(calls, "reasoning_tokens"),
        "handoff_words": len(handoff_sel.text.split()),
        "handoff_bytes": len(handoff_sel.raw_bytes),
        "handoff_path": handoff_sel.path,
        "tool_calls": tool_stats,
    }


def _read_calls_jsonl(run_dir: Path) -> list[dict[str, Any]]:
    calls_path = run_dir / "live" / "calls.jsonl"
    if not calls_path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in calls_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        parsed = json.loads(line)
        if isinstance(parsed, dict):
            rows.append(parsed)
    return rows


def _aggregate_module_totals(per_module: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    settled = sum((Decimal(str(m["settled_usd"])) for m in per_module.values()), Decimal(0))
    int_keys = (
        "calls",
        "rejected_drafts",
        "unknown_cost_calls",
        "input_tokens",
        "cached_read_tokens",
        "cache_write_tokens",
        "output_tokens",
        "reasoning_tokens",
        "handoff_words",
        "handoff_bytes",
    )
    totals: dict[str, Any] = {
        key: sum(int(m[key]) for m in per_module.values()) for key in int_keys
    }
    totals["settled_usd"] = str(settled)
    totals["call_wall_seconds"] = sum(float(m["call_wall_seconds"]) for m in per_module.values())
    totals["span_wall_seconds"] = sum(float(m["span_wall_seconds"]) for m in per_module.values())
    for tool_key in (
        "ten_k_htm_reads",
        "ten_k_pdf_reads",
        "ten_k_htm_searches",
        "ten_k_pdf_searches",
    ):
        totals[tool_key] = sum(int(m["tool_calls"][tool_key]) for m in per_module.values())
    return totals


def parse_run_telemetry(
    run_dir: Path, modules: Sequence[str] = BENCHMARK_MODULES
) -> dict[str, Any]:
    """Parse run metadata, calls, tool reads/searches, and accepted handoff telemetry."""
    workflow = _load_json_dict(run_dir / "workflow.json")
    raw_run = workflow.get("run")
    run_meta: Mapping[str, Any] = raw_run if isinstance(raw_run, Mapping) else {}
    loop_meta = _load_json_dict(run_dir / "live" / "loop.json")
    calls = _read_calls_jsonl(run_dir)
    events = _read_event_summary(run_dir)

    calls_by_module: dict[str, list[dict[str, Any]]] = {}
    for call in calls:
        mod = call.get("module_id")
        if isinstance(mod, str):
            calls_by_module.setdefault(mod, []).append(call)

    per_module = {
        mod: _module_telemetry(run_dir, mod, calls_by_module.get(mod, ()), events)
        for mod in modules
    }
    instructions = workflow.get("instructions")
    all_workflow_modules = list(instructions.keys()) if isinstance(instructions, Mapping) else []
    accepted_all = [
        mod
        for mod in all_workflow_modules
        if _select_module_handoff(run_dir, mod, events.accepted_modules).accepted
    ]
    incomplete_tail = [mod for mod in all_workflow_modules if mod not in accepted_all]
    raw_sources = {
        name: info.get("sha256")
        for name, info in (workflow.get("sources") or {}).items()
        if isinstance(info, Mapping)
    }
    config_id = loop_meta.get("config") or (calls[0].get("config_id") if calls else None)
    return {
        "run_dir": str(run_dir),
        "run_id": run_meta.get("run_id"),
        "config_id": config_id,
        "as_of": run_meta.get("as_of"),
        "pathway": run_meta.get("pathway"),
        "all_workflow_modules": all_workflow_modules,
        "accepted_modules": accepted_all,
        "incomplete_tail_modules": incomplete_tail,
        "stop_reason": events.stop_reason,
        "raw_sources": raw_sources,
        "modules": per_module,
        "totals": _aggregate_module_totals(per_module),
    }


def project_parallel_schedule(
    per_module_seconds: Mapping[str, float],
    modules: Sequence[str] = BENCHMARK_MODULES,
    width: int = 2,
) -> dict[str, Any]:
    """Exact discrete-event greedy list-scheduler over registry dependencies."""
    if width < 1:
        raise ValueError("width must be at least 1")
    ordered = tuple(modules)
    deps = {mod: dep & set(ordered) for mod, dep in dependencies(ordered).items() if mod in ordered}
    remaining = list(ordered)
    completed: dict[str, float] = {}
    in_flight: list[tuple[float, int, str]] = []
    free_slots = list(range(width))
    schedule: list[dict[str, Any]] = []
    now = 0.0

    while remaining:
        ready = [mod for mod in remaining if deps[mod] <= completed.keys()]
        while free_slots and ready:
            mod = ready.pop(0)
            slot = min(free_slots)
            free_slots.remove(slot)
            remaining.remove(mod)
            dur = float(per_module_seconds.get(mod, 0.0))
            end = now + dur
            schedule.append(
                {"module": mod, "slot": slot, "start": now, "end": end, "duration": dur}
            )
            in_flight.append((end, slot, mod))
            ready = [item for item in remaining if deps[item] <= completed.keys()]
        if not in_flight:
            raise ValueError(f"unschedulable modules remain: {remaining}")
        now = min(end for end, _, _ in in_flight)
        finished = [item for item in in_flight if item[0] <= now]
        in_flight = [item for item in in_flight if item[0] > now]
        for end, slot, mod in finished:
            completed[mod] = end
            free_slots.append(slot)

    serial_seconds = sum(float(per_module_seconds.get(mod, 0.0)) for mod in ordered)
    projected_seconds = max((item["end"] for item in schedule), default=0.0)
    saved_seconds = serial_seconds - projected_seconds
    speedup_pct = (saved_seconds / serial_seconds * 100.0) if serial_seconds > 0 else 0.0
    return {
        "width": width,
        "serial_seconds": serial_seconds,
        "projected_seconds": projected_seconds,
        "saved_seconds": saved_seconds,
        "speedup_pct": speedup_pct,
        "schedule": schedule,
    }


def can_overlap_matrix(
    max_turns: int = 32,
    caps_usd: Sequence[Decimal] = (Decimal(25), Decimal(40)),
) -> list[dict[str, Any]]:
    """Compute exact Decimal single-call and two-module overlap holds by config."""
    rows: list[dict[str, Any]] = []
    for cfg in _MATRIX_CONFIGS:
        if cfg not in CONFIGS:
            continue
        hold = handoff_reservation_usd(cfg, 0, output_limit(cfg))
        res_ctx = price_of(cfg).reservation_context_tokens
        two_hold = hold * max_turns * 2
        allows = {str(cap): (res_ctx is not None and two_hold <= cap) for cap in caps_usd}
        rows.append(
            {
                "config": cfg,
                "single_call_hold_usd": str(hold),
                "reservation_context_tokens": res_ctx,
                "max_turns": max_turns,
                "two_module_hold_usd": str(two_hold),
                "allows_overlap_by_cap": allows,
                "compact_handoff_status": _COMPACT_HANDOFF_STATUS,
            }
        )
    return rows


def _unwrap_parens_and_percent(raw_text: str) -> tuple[str, bool, bool]:
    text = raw_text.strip().replace("\u2212", "-")
    is_percent = False
    if text.endswith("%"):
        is_percent = True
        text = text[:-1].strip()
    neg = False
    stripped_cur = text.lstrip("$€£").strip()
    if stripped_cur.startswith("(") and stripped_cur.endswith(")"):
        neg = True
        text = stripped_cur[1:-1].strip()
        if text.endswith("%"):
            is_percent = True
            text = text[:-1].strip()
    return text, neg, is_percent


def _parse_numeric_value(raw: object) -> _ParsedNumber | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, Decimal):
        return _ParsedNumber(raw, False) if raw.is_finite() else None
    if isinstance(raw, int | float):
        val = _parse_decimal(raw)
        return _ParsedNumber(val, False) if val is not None else None
    raw_str = str(raw).strip()
    if not raw_str:
        return None
    text, neg, is_percent = _unwrap_parens_and_percent(raw_str)
    compact = re.sub(r"[\s,]+", "", text)
    compact = re.sub(r"^([-+]?)[$€£]+", r"\1", compact)
    compact = re.sub(r"^[$€£]+([-+]?)", r"\1", compact)
    val = _parse_decimal(compact)
    if val is None:
        return None
    signed = -val if neg and val > 0 else val
    return _ParsedNumber(signed, is_percent)


def _abs_number_regex(abs_val: Decimal) -> str:
    text = format(abs_val, "f")
    int_part, dot, frac_part = text.partition(".")
    grouped = ""
    if len(int_part) > 3:
        groups: list[str] = []
        rem = int_part
        while len(rem) > 3:
            groups.append(rem[-3:])
            rem = rem[:-3]
        groups.append(rem)
        grouped = ",?".join(reversed(groups))
    else:
        grouped = int_part
    frac_trimmed = frac_part.rstrip("0") if dot else ""
    if frac_trimmed:
        return rf"{grouped}\.{re.escape(frac_trimmed)}0*"
    return rf"{grouped}(?:\.0+)?"


def _match_non_numeric(value: object, norm_text: str) -> bool:
    needle = " ".join(str(value).lower().translate(_DASH_TRANS).split())
    if not needle:
        return False
    hay_norm = " ".join(norm_text.lower().translate(_DASH_TRANS).split())
    left_b = r"(?<![A-Za-z0-9])" if needle[0].isalnum() else ""
    right_b = r"(?![A-Za-z0-9])" if needle[-1].isalnum() else ""
    return re.search(f"{left_b}{re.escape(needle)}{right_b}", hay_norm) is not None


def _match_percent_value(num: Decimal, abs_pat: str, norm_text: str) -> bool:
    if num < 0:
        minus_pct = rf"(?<![A-Za-z0-9.,])-\s*(?:[$€£]\s*)?{abs_pat}\s*%(?![\d.])"
        paren_pct = (
            rf"(?<![A-Za-z0-9.,])(?:[$€£]\s*)?\(\s*(?:[$€£]\s*)?"
            rf"(?:-\s*)?{abs_pat}\s*(?:%\s*\)|\)\s*%)"
        )
        return re.search(f"(?:{minus_pct}|{paren_pct})", norm_text) is not None
    for match in re.finditer(rf"(?<![\d.,]){abs_pat}\s*%(?![\d.])", norm_text):
        before = norm_text[max(0, match.start() - 16) : match.start()]
        if _NEG_PREFIX_RE.search(before):
            continue
        if re.match(r"\s*\)", norm_text[match.end() : match.end() + 8]):
            continue
        return True
    return False


def _match_plain_number(num: Decimal, abs_pat: str, norm_text: str) -> bool:
    if num < 0:
        minus_pat = (
            rf"(?<![A-Za-z0-9.,])"
            rf"(?:-\s*(?:[$€£]\s*)?|[$€£]\s*-\s*)"
            rf"{abs_pat}(?!\d)(?!\.\d)(?!,\d)"
        )
        paren_pat = (
            rf"(?<![A-Za-z0-9.,])"
            rf"(?:[$€£]\s*)?\(\s*(?:[$€£]\s*)?{abs_pat}\s*%?\s*\)"
        )
        return re.search(f"(?:{minus_pat}|{paren_pat})", norm_text) is not None
    pos_pat = rf"(?<![\d.,]){abs_pat}(?!\s*\))(?!\d)(?!\.\d)(?!,\d)"
    for match in re.finditer(pos_pat, norm_text):
        before = norm_text[max(0, match.start() - 16) : match.start()]
        if _NEG_PREFIX_RE.search(before):
            continue
        return True
    return False


def _value_matches_text(value: object, haystack: str) -> bool:
    norm_text = haystack.replace("\u2212", "-")
    parsed = _parse_numeric_value(value)
    if parsed is None:
        return _match_non_numeric(value, norm_text)
    abs_pat = _abs_number_regex(abs(parsed.value))
    if parsed.is_percent:
        return _match_percent_value(parsed.value, abs_pat, norm_text)
    return _match_plain_number(parsed.value, abs_pat, norm_text)


def _is_post_cutoff_fact(fact: Mapping[str, Any], cutoff_date: str) -> bool:
    period_end = fact.get("period_end")
    if period_end is not None and str(period_end) > cutoff_date:
        return True
    text_fields = (
        str(fact.get("subject", "")).lower(),
        str(fact.get("fact_id", "")).lower(),
        str(fact.get("value", "")).lower(),
    )
    if any(tok in field for tok in _POST_CUTOFF_TOKENS for field in text_fields):
        return True
    evidence = fact.get("evidence")
    if period_end is not None and isinstance(evidence, list) and evidence:
        return all(isinstance(ev, Mapping) and ev.get("source_id") == "Q1FY25" for ev in evidence)
    return False


def score_run_against_module_golden(
    run_dir: Path,
    golden_path: Path,
    *,
    as_of: str | None = None,
    modules: Sequence[str] = BENCHMARK_MODULES,
) -> dict[str, Any]:
    """Score accepted handoffs against module_golden.json with strict cutoff filtering."""
    workflow = _load_json_dict(run_dir / "workflow.json")
    run_as_of = str((workflow.get("run") or {}).get("as_of") or "")
    cutoff_date = as_of or run_as_of
    golden = _load_json_dict(golden_path)
    raw_facts = golden.get("facts")
    facts: list[Any] = raw_facts if isinstance(raw_facts, list) else []
    events = _read_event_summary(run_dir)
    handoff_texts: dict[str, str] = {}
    for mod in modules:
        sel = _select_module_handoff(run_dir, mod, events.accepted_modules)
        handoff_texts[mod] = sel.text if (sel.accepted or (sel.unreviewed and sel.text)) else ""
    per_mod: dict[str, dict[str, Any]] = {
        mod: {
            "in_scope_total": 0,
            "in_scope_matched": 0,
            "in_scope_recall": None,
            "excluded_post_cutoff": 0,
            "missed_fact_ids": [],
        }
        for mod in modules
    }
    excluded_total = 0
    missed_all: list[str] = []

    for fact in facts:
        if not isinstance(fact, Mapping):
            continue
        fact_mod = fact.get("module")
        if (
            not isinstance(fact_mod, str)
            or fact_mod not in per_mod
            or fact.get("status") != "known"
        ):
            continue
        if cutoff_date and _is_post_cutoff_fact(fact, cutoff_date):
            excluded_total += 1
            per_mod[fact_mod]["excluded_post_cutoff"] += 1
            continue
        fid = str(fact.get("fact_id", ""))
        per_mod[fact_mod]["in_scope_total"] += 1
        if _value_matches_text(fact.get("value"), handoff_texts[fact_mod]):
            per_mod[fact_mod]["in_scope_matched"] += 1
        else:
            per_mod[fact_mod]["missed_fact_ids"].append(fid)
            missed_all.append(fid)

    for mod_stats in per_mod.values():
        tot = mod_stats["in_scope_total"]
        mod_stats["in_scope_recall"] = (mod_stats["in_scope_matched"] / tot) if tot else None
    total = sum(m["in_scope_total"] for m in per_mod.values())
    matched = sum(m["in_scope_matched"] for m in per_mod.values())
    return {
        "cutoff_date": cutoff_date,
        "in_scope_total": total,
        "in_scope_matched": matched,
        "in_scope_recall": (matched / total) if total else None,
        "excluded_post_cutoff": excluded_total,
        "missed_fact_ids": missed_all,
        "per_module": per_mod,
    }


def score_extraction_against_tdg_financial_gold(
    pages: Sequence[str], golden_path: Path
) -> dict[str, Any]:
    """Score extracted PDF pages against direct FY2024 known facts in financial_gold.json."""
    raw = json.loads(golden_path.read_text(encoding="utf-8"))
    facts = raw.get("facts", []) if isinstance(raw, dict) else raw
    direct_facts = [
        fact
        for fact in facts
        if isinstance(fact, Mapping)
        and fact.get("period_id") == "FY2024"
        and fact.get("status") == "known"
        and not fact.get("derivation")
    ]
    stmt_indices = [
        idx
        for idx, text in enumerate(pages)
        if any(kw in text.lower() for kw in _STATEMENT_KEYWORDS)
    ]
    stmt_text = "\n".join(pages[idx] for idx in stmt_indices)
    full_text = "\n".join(pages)
    stmt_matched = 0
    full_matched = 0
    neg_total = 0
    neg_preserved = 0
    missed: list[str] = []
    missed_neg: list[str] = []

    for fact in direct_facts:
        fid = str(fact.get("fact_id", ""))
        val = fact.get("value")
        parsed = _parse_numeric_value(val)
        is_neg = parsed is not None and parsed.value < 0
        if is_neg:
            neg_total += 1
        in_stmt = _value_matches_text(val, stmt_text)
        in_full = _value_matches_text(val, full_text)
        if in_stmt:
            stmt_matched += 1
        if in_full:
            full_matched += 1
            if is_neg:
                neg_preserved += 1
        else:
            missed.append(fid)
            if is_neg:
                missed_neg.append(fid)

    total = len(direct_facts)
    return {
        "facts_total": total,
        "statement_pages": [idx + 1 for idx in stmt_indices],
        "statement_page_matched": stmt_matched,
        "statement_page_recall": (stmt_matched / total) if total else None,
        "full_doc_matched": full_matched,
        "full_doc_recall": (full_matched / total) if total else None,
        "negative_facts_total": neg_total,
        "negative_facts_sign_preserved": neg_preserved,
        "missed_fact_ids": missed,
        "missed_negative_fact_ids": missed_neg,
    }


def _caesars_entries(golden_path: Path) -> list[dict[str, Any]]:
    raw = json.loads(golden_path.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    if isinstance(raw, dict):
        for key in ("entries", "tables", "items"):
            val = raw.get(key)
            if isinstance(val, list):
                return [item for item in val if isinstance(item, dict)]
    return []


def _line_matches_page(row: Mapping[str, Any], page_text: str) -> tuple[bool, int, int]:
    label = " ".join(str(row.get("label", "")).lower().translate(_QUOTE_TRANS).split())
    norm_page = " ".join(page_text.lower().translate(_QUOTE_TRANS).split())
    label_ok = bool(label) and (label in norm_page)
    raw_vals = row.get("raw_values") if row.get("raw_values") is not None else row.get("values")
    vals = [v for v in (raw_vals or ()) if v is not None and str(v).strip()]
    neg_tot = 0
    neg_ok = 0
    all_vals_ok = True
    for val in vals:
        parsed = _parse_numeric_value(val)
        is_neg = parsed is not None and parsed.value < 0
        matched = _value_matches_text(val, page_text)
        if is_neg:
            neg_tot += 1
            if matched:
                neg_ok += 1
        if not matched:
            all_vals_ok = False
    return (label_ok and all_vals_ok), neg_tot, neg_ok


def _score_table_on_page(rows: Sequence[Mapping[str, Any]], page_text: str) -> tuple[int, int, int]:
    matched = 0
    neg_tot = 0
    neg_ok = 0
    for row in rows:
        ok, row_neg_tot, row_neg_ok = _line_matches_page(row, page_text)
        if ok:
            matched += 1
        neg_tot += row_neg_tot
        neg_ok += row_neg_ok
    return matched, neg_tot, neg_ok


def _caesars_page_index(pages: Sequence[str]) -> tuple[bool, dict[int, str]]:
    by_orig: dict[int, str] = {}
    has_tags = False
    for idx, text in enumerate(pages, 1):
        match = _ORIG_PAGE_TAG_RE.search(text)
        if match is not None:
            has_tags = True
            by_orig[int(match.group(1))] = text
        elif idx <= 3 and not text.startswith("[Relevant Page Map"):
            by_orig[idx] = text
    return has_tags, by_orig


def _score_caesars_entry(
    entry: Mapping[str, Any],
    pages: Sequence[str],
    has_tags: bool,
    by_orig: Mapping[int, str],
) -> tuple[str, int, int, int, int, int, int | None]:
    locator = str(entry.get("locator", ""))
    loc_match = _PAGE_LOCATOR_RE.search(locator)
    page_no = int(loc_match.group(1)) if loc_match is not None else 0
    rows = [
        row for row in (entry.get("rows") or entry.get("lines") or ()) if isinstance(row, Mapping)
    ]

    def get_page(pno: int) -> str:
        if has_tags:
            return by_orig.get(pno, "")
        return pages[pno - 1] if 1 <= pno <= len(pages) else ""

    ex_ok, ex_neg_t, ex_neg_ok = _score_table_on_page(rows, get_page(page_no))
    best_page = page_no if ex_ok > 0 else None
    best_score = (ex_ok, ex_neg_t, ex_neg_ok)
    if ex_ok < len(rows) and pages and page_no >= 1:
        max_page = max(by_orig, default=len(pages)) if has_tags else len(pages)
        start = max(1, page_no - 2)
        end = min(max_page, page_no + 4)
        for cand in range(start, end + 1):
            cand_score = _score_table_on_page(rows, get_page(cand))
            if cand_score[0] > best_score[0]:
                best_score = cand_score
                best_page = cand
    key = locator or f"page:{page_no}"
    mapped = best_page if best_score[0] > 0 else None
    return key, len(rows), ex_ok, best_score[0], best_score[1], best_score[2], mapped


def score_extraction_against_caesars_golden(
    pages: Sequence[str], golden_path: Path
) -> dict[str, Any]:
    """Score extracted Caesars 10-K pages strictly against czr-fy2025-10k entries."""
    all_entries = _caesars_entries(golden_path)
    entries = [e for e in all_entries if e.get("source_id") == "czr-fy2025-10k"]
    has_tags, by_orig = _caesars_page_index(pages)
    lines_total = 0
    exact_matched = 0
    window_matched = 0
    neg_total = 0
    neg_preserved = 0
    page_map: dict[str, int | None] = {}

    for entry in entries:
        key, n_rows, ex_ok, win_ok, n_tot, n_ok, mapped = _score_caesars_entry(
            entry, pages, has_tags, by_orig
        )
        lines_total += n_rows
        exact_matched += ex_ok
        window_matched += win_ok
        neg_total += n_tot
        neg_preserved += n_ok
        page_map[key] = mapped

    return {
        "entries_total": len(entries),
        "ignored_entries_count": len(all_entries) - len(entries),
        "lines_total": lines_total,
        "exact_page_matched_lines": exact_matched,
        "exact_page_recall": (exact_matched / lines_total) if lines_total else None,
        "window_matched_lines": window_matched,
        "window_matched_recall": (window_matched / lines_total) if lines_total else None,
        "matched_page_map": page_map,
        "negative_values_total": neg_total,
        "negative_values_sign_preserved": neg_preserved,
    }


def _period_pin(run_dir: Path, handoff_path: str, module: str) -> bool:
    """Whether the request that produced a handoff carried the period columns pin (G-28), as
    `owners/cpos.py` derives it from the task's instructions. The instructions are read from the
    attempt's retained `<n>.request.json` beside the response. Without that file the pin is not
    assumed: False (this tool's behaviour before the pin was read), and a line names the module."""
    response = run_dir / handoff_path
    request = response.with_name(response.name.replace(".response.md", ".request.json"))
    instructions = _load_json_dict(request).get("instructions") if request.is_file() else None
    if not isinstance(instructions, str):
        print(f"{module}: no retained request with instructions; the G-28 pin is taken as absent")
        return False
    return period_columns_pinned(instructions.encode("utf-8"))


def run_repo_checks_on_handoffs(
    run_dir: Path, modules: Sequence[str] = BENCHMARK_MODULES
) -> dict[str, Any]:
    """Run cp1_issues and method_scripts.record over accepted module handoffs."""
    events = _read_event_summary(run_dir)
    accepted_bytes: dict[str, bytes] = {}
    handoff_paths: dict[str, str] = {}
    for mod in modules:
        sel = _select_module_handoff(run_dir, mod, events.accepted_modules)
        if sel.raw_bytes and (sel.accepted or sel.unreviewed):
            accepted_bytes[mod] = sel.raw_bytes
            handoff_paths[mod] = sel.path or ""

    cp1_raw = accepted_bytes.get("CP-1")
    found_cp1_issues = cp1_issues(cp1_raw.decode("utf-8", errors="replace")) if cp1_raw else ()
    summary: dict[str, dict[str, int]] = {}
    deps = dependencies(tuple(modules))
    for mod in modules:
        raw = accepted_bytes.get(mod)
        if raw is None:
            continue
        upstream: dict[str, bytes] = {
            dep: accepted_bytes[dep]
            for dep in deps.get(mod, set())
            if dep in accepted_bytes and dep != mod
        }
        # Only CP-1B's checks read the pin (`fy_pairs`); other modules' records ignore it.
        pinned = _period_pin(run_dir, handoff_paths[mod], mod) if mod == "CP-1B" else False
        rec = method_scripts.record(mod, raw, upstream, fy_pairs=pinned)
        if rec is None:
            continue
        counts = {status: 0 for status in _METHOD_STATUSES}
        for check in rec.get("checks", ()):
            status = check.get("status")
            if status in counts:
                counts[status] += 1
        summary[mod] = counts

    return {
        "cp1_issue_count": len(found_cp1_issues),
        "cp1_issues": list(found_cp1_issues),
        "method_script_summary": summary,
    }


def _validate_workflow_json(workflow_path: Path, run_dir: Path) -> str | None:
    if not workflow_path.is_file():
        return f"compare: run has no workflow.json: {run_dir}"
    try:
        parsed = json.loads(workflow_path.read_text(encoding="utf-8"))
    except OSError as exc:
        return f"compare: cannot read workflow.json in {run_dir}: {exc}"
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return f"compare: invalid workflow.json in {run_dir}: {exc}"
    if not isinstance(parsed, dict):
        return f"compare: workflow.json must be a JSON object in {run_dir}"
    return None


def _validate_calls_jsonl(calls_path: Path, run_dir: Path) -> str | None:
    if not calls_path.is_file():
        return f"compare: run has no live/calls.jsonl: {run_dir}"
    has_dict_row = False
    try:
        with calls_path.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if not line.strip():
                    continue
                parsed = json.loads(line)
                if isinstance(parsed, dict):
                    has_dict_row = True
    except OSError as exc:
        return f"compare: cannot read live/calls.jsonl in {run_dir}: {exc}"
    except json.JSONDecodeError as exc:
        return f"compare: invalid live/calls.jsonl in {run_dir}: {exc}"
    if not has_dict_row:
        return f"compare: run has empty live/calls.jsonl: {run_dir}"
    return None


def compare_input_refusal(run_dirs: Sequence[Path], module_golden: Path | None) -> str | None:
    """Why the comparison cannot honestly run, or None: a missing input is not a zero-cost run."""
    for run_dir in run_dirs:
        if not run_dir.is_dir():
            return f"compare: run is not a directory: {run_dir}"
        if reason := _validate_workflow_json(run_dir / "workflow.json", run_dir):
            return reason
        if reason := _validate_calls_jsonl(run_dir / "live" / "calls.jsonl", run_dir):
            return reason
    if module_golden is not None and not module_golden.is_file():
        return f"compare: --module-golden is not a file: {module_golden}"
    return None


def compare_runs(run_dirs: Sequence[Path], *, module_golden: Path | None = None) -> dict[str, Any]:
    """Compare telemetry, parallel projections, overlap math, and repo checks across runs."""
    runs_out: list[dict[str, Any]] = []
    for run_dir in run_dirs:
        telemetry = parse_run_telemetry(run_dir, BENCHMARK_MODULES)
        durations = {
            mod: float(data["span_wall_seconds"] or data["call_wall_seconds"])
            for mod, data in telemetry["modules"].items()
        }
        parallel = project_parallel_schedule(durations, BENCHMARK_MODULES, width=2)
        repo_checks = run_repo_checks_on_handoffs(run_dir, BENCHMARK_MODULES)
        entry: dict[str, Any] = {
            "telemetry": telemetry,
            "parallel_projection": parallel,
            "repo_checks": repo_checks,
        }
        if module_golden is not None and module_golden.is_file():
            entry["module_golden"] = score_run_against_module_golden(run_dir, module_golden)
        runs_out.append(entry)

    return {
        "runs": runs_out,
        "can_overlap_matrix": can_overlap_matrix(),
    }


def _format_comparison_markdown(report: Mapping[str, Any]) -> str:
    lines = ["# OCR/PDF Run Comparison Report", "", "## Runs Summary", ""]
    lines.append(
        "| Run | Config | Settled USD | Unknown Calls | Rejected | Wall (s) | "
        "P2 Projected (s) | Speedup % | CP-1 Issues |"
    )
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for item in report.get("runs", ()):
        tel = item["telemetry"]
        tot = tel["totals"]
        par = item["parallel_projection"]
        chk = item["repo_checks"]
        lines.append(
            f"| {tel.get('run_id') or Path(tel['run_dir']).name} | {tel.get('config_id')} "
            f"| {tot['settled_usd']} | {tot['unknown_cost_calls']} | {tot['rejected_drafts']} "
            f"| {tot['span_wall_seconds']:.2f} | {par['projected_seconds']:.2f} "
            f"| {par['speedup_pct']:.1f}% | {chk['cp1_issue_count']} |"
        )
    lines.extend(["", "## Overlap Hold Matrix (`can_overlap_matrix`)", ""])
    lines.append("| Config | Single Hold (USD) | Two-Module Hold (USD) | <= $25 | <= $40 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for row in report.get("can_overlap_matrix", ()):
        caps = row["allows_overlap_by_cap"]
        lines.append(
            f"| {row['config']} | {row['single_call_hold_usd']} | {row['two_module_hold_usd']} "
            f"| {caps.get('25')} | {caps.get('40')} |"
        )
    return "\n".join(lines) + "\n"


def write_comparison_report(report: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    """Write comparison.json and comparison.md inside ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "comparison.json"
    md_path = out_dir / "comparison.md"
    json_path.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    md_path.write_text(_format_comparison_markdown(report), encoding="utf-8")
    return json_path, md_path
