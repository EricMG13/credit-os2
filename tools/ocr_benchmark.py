"""CLI entry point for offline OCR/PDF benchmarking, run comparison, and gated live runs."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import sys
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal, DecimalException, InvalidOperation
from pathlib import Path
from typing import Any

from pypdf import PageObject, PdfReader

from deploy_vii.preparation import (
    PLAIN_HEADER,
    _alnum,
    _has_form_xobject,
    pdf_page_text,
)
from deploy_workflow.context import load_context
from deploy_workflow.model.adapter import AdapterReply, LivePauseInForce
from deploy_workflow.model.budget import BudgetError, exact_sum, read_reservation_snapshot
from deploy_workflow.model.configs import CONFIGS
from deploy_workflow.model.handoff import (
    _PAGE_TEXT,
    _PAGE_TEXT_LOCK,
    COMPACT_HANDOFF_MODULES,
    HandoffExecutor,
    pdf_cover_pages,
)
from deploy_workflow.model.handoff import _read_pages as handoff_read_pages
from deploy_workflow.model.turn import ToolCall, Turn, TurnRequest, Usage
from deploy_workflow.owners import cpos, cpos_launch
from deploy_workflow.owners.cpos import MAX_MODULE_WIDTH
from deploy_workflow.owners.cpos_launch import LaunchRefused, refuse_deactivated
from deploy_workflow.owners.cpos_launch_review import _attempt as _event_attempt
from deploy_workflow.owners.cpos_launch_review import _uncharged_summaries
from deploy_workflow.research.intake import effective_cutoff
from deploy_workflow.run_events import EVENTS, progress, read_events

_REPO_ROOT = str(Path(__file__).resolve().parents[1])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from proof import launcher
from tools.ocr_benchmark_compare import (
    BENCHMARK_MODULES,
    can_overlap_matrix,
    compare_runs,
    score_extraction_against_caesars_golden,
    score_extraction_against_tdg_financial_gold,
    write_comparison_report,
)
from tools.ocr_benchmark_converters import (
    CONVERTER_ARMS,
    ConversionResult,
    benchmark_non_pdf_formats,
    convert_pdf,
    pages_to_jsonl,
    rasterize_pdf_pages,
)

ROOT = Path(__file__).resolve().parents[1]
_TDG_10K_HTM = "TDG_2024-09-30_10-K_0001260221-24-000083_tdg-20240930.htm"
_P2_MODULES: tuple[str, ...] = ("CP-0", "CP-1", "CP-1A", "CP-DR")
_STMT_SEARCH_TERMS = (
    "consolidated statements of operations",
    "consolidated statement of operations",
    "consolidated statements of income",
    "consolidated statement of income",
    "consolidated balance sheets",
    "consolidated balance sheet",
    "consolidated statements of cash flows",
    "consolidated statement of cash flows",
    "reconciliation of net income to ebitda",
    "reconciliation of net cash provided by operating activities to ebitda",
)
_STMT_EXCLUDE_MARKERS = (
    "table of contents",
    "index to consolidated financial statements",
    "report of independent",
    "we have audited",
)
_STMT_TABLE_CUES = (
    "million",
    "thousand",
    "september 30",
    "$",
    "fiscal year",
    "years ended",
)
_MAX_RASTER_STMT_PAGES = 10


@dataclass(frozen=True)
class OfflineConfig:
    """Inputs and options for the zero-spend ``offline`` benchmark."""

    out: Path
    tdg_pdf: Path | None = None
    tdg_ocr_pdf: Path | None = None
    tdg_pack: Path | None = None
    tdg_context: Path | None = None
    caesars_pdf: Path | None = None
    caesars_golden: Path | None = None
    tdg_financial_gold: Path | None = None
    tdg_module_golden: Path | None = None
    vmo2_dir: Path | None = None
    msft_docx: Path | None = None
    pptx: Path | None = None
    arms: tuple[str, ...] = CONVERTER_ARMS
    vmo2_limit: int = 3
    skip_ocr_stress: bool = False
    skip_parallel_check: bool = False


@dataclass(frozen=True)
class LiveOptions:
    """Validated inputs for the gated ``live`` benchmark runner."""

    context: Path
    sources: Path
    config: str
    ruling: Path
    out: Path
    arms: tuple[str, ...] = ("pypdf-baseline",)
    cap: Decimal | None = None
    trial_cap: Decimal | None = None
    modules: tuple[str, ...] = BENCHMARK_MODULES
    max_turns: int = 32
    parallel_modules: int = 1  # the benchmark keeps one at a time, unlike the launcher's default
    web_lookup: str = "off"
    prior: str = "none"


def _legacy_two_pass(page: PageObject) -> str:
    layout = page.extract_text(extraction_mode="layout", layout_mode_strip_rotated=False)
    plain = page.extract_text()
    if not layout.strip():
        return plain if any(char.isalpha() for char in plain) else layout
    if _alnum(plain) <= _alnum(layout):
        return layout
    return f"{layout}\n\n{PLAIN_HEADER}\n{plain}"


def verify_priority1_pdf(pdf_path: Path) -> dict[str, Any]:
    """Benchmark Priority 1 cover detection and single-pass pdf_page_text vs two-pass."""
    raw = pdf_path.read_bytes()
    with _PAGE_TEXT_LOCK:
        _PAGE_TEXT.clear()
    t0 = time.perf_counter()
    cover = pdf_cover_pages(raw, limit=3)
    cover_seconds = time.perf_counter() - t0

    with _PAGE_TEXT_LOCK:
        _PAGE_TEXT.clear()
    t1 = time.perf_counter()
    full_pages = handoff_read_pages(pdf_path.name, raw)
    read_pages_seconds = time.perf_counter() - t1

    reader = PdfReader(io.BytesIO(raw))
    pages = list(reader.pages)
    form_xobject_pages = sum(1 for page in pages if _has_form_xobject(page))

    t2 = time.perf_counter()
    single_pages = [pdf_page_text(page)[0] for page in pages]
    single_pass_seconds = time.perf_counter() - t2

    t3 = time.perf_counter()
    legacy_pages = [_legacy_two_pass(page) for page in pages]
    legacy_two_pass_seconds = time.perf_counter() - t3

    byte_mismatches = sum(
        1
        for new_txt, old_txt in zip(single_pages, legacy_pages, strict=True)
        if new_txt.encode("utf-8") != old_txt.encode("utf-8")
    )
    if byte_mismatches != 0:
        raise AssertionError(
            f"Priority 1 parity failed on {pdf_path.name}: {byte_mismatches} mismatch(es)"
        )
    return {
        "path": str(pdf_path),
        "page_count": len(full_pages),
        "form_xobject_pages": form_xobject_pages,
        "cover_pages_returned": len(cover),
        "cover_seconds": cover_seconds,
        "read_pages_seconds": read_pages_seconds,
        "single_pass_seconds": single_pass_seconds,
        "legacy_two_pass_seconds": legacy_two_pass_seconds,
        "byte_mismatches": byte_mismatches,
    }


def _discover_vmo2_pdfs(vmo2_dir: Path | None, limit: int) -> list[Path]:
    if vmo2_dir is None or not vmo2_dir.is_dir():
        return []
    found = sorted(vmo2_dir.rglob("*.pdf"))
    return found[:limit] if limit > 0 else found


def _collect_priority1_pdfs(cfg: OfflineConfig) -> tuple[list[Path], list[str]]:
    pdfs: list[Path] = []
    skipped: list[str] = []
    for label, path in (
        ("tdg_pdf", cfg.tdg_pdf),
        ("tdg_ocr_pdf", cfg.tdg_ocr_pdf),
        ("caesars_pdf", cfg.caesars_pdf),
    ):
        if path is not None and path.is_file():
            pdfs.append(path)
        else:
            skipped.append(f"{label}: {path}" if path else f"{label}: not provided")
    vmo2_pdfs = _discover_vmo2_pdfs(cfg.vmo2_dir, cfg.vmo2_limit)
    if cfg.vmo2_dir is None or not cfg.vmo2_dir.is_dir():
        skipped.append(f"vmo2_dir: {cfg.vmo2_dir}" if cfg.vmo2_dir else "vmo2_dir: not provided")
    pdfs.extend(vmo2_pdfs)
    return pdfs, skipped


def _result_summary(result: ConversionResult) -> dict[str, Any]:
    src_pages = (
        result.source_page_count if result.source_page_count is not None else result.page_count
    )
    kept_count = len(result.kept_pages) if result.kept_pages else result.page_count
    return {
        "arm": result.arm,
        "source_path": result.source_path,
        "elapsed_seconds": result.elapsed_seconds,
        "page_count": result.page_count,
        "source_page_count": src_pages,
        "kept_page_count": kept_count,
        "char_reduction_pct": result.char_reduction_pct,
        "non_empty_pages": result.non_empty_pages,
        "ocr_pages": list(result.ocr_pages),
        "total_chars": result.total_chars,
        "jsonl_bytes": result.jsonl_bytes,
        "error": result.error,
    }


def _run_arms_on_pdf(
    pdf_path: Path, arms: Sequence[str]
) -> tuple[dict[str, ConversionResult], list[dict[str, Any]]]:
    by_arm: dict[str, ConversionResult] = {}
    records: list[dict[str, Any]] = []
    for arm in arms:
        res = convert_pdf(pdf_path, arm)
        by_arm[arm] = res
        records.append(_result_summary(res))
    return by_arm, records


def _is_statement_candidate(lower: str) -> tuple[bool, bool, bool]:
    if any(marker in lower for marker in _STMT_EXCLUDE_MARKERS):
        return False, False, False
    positions = [lower.find(term) for term in _STMT_SEARCH_TERMS if term in lower]
    if not positions or sum(ch.isdigit() for ch in lower) < 3:
        return False, False, False
    has_cue = any(cue in lower for cue in _STMT_TABLE_CUES)
    near_top = min(positions) < 500
    return True, has_cue, near_top


def _locate_tdg_statement_pages(pages: Sequence[str]) -> list[int]:
    preferred: list[tuple[bool, int]] = []
    fallback: list[tuple[bool, int]] = []
    for idx, text in enumerate(pages, 1):
        matches, has_cue, near_top = _is_statement_candidate(text.lower())
        if not matches:
            continue
        bucket = preferred if has_cue else fallback
        bucket.append((near_top, idx))
    chosen = preferred or fallback
    if len(chosen) > _MAX_RASTER_STMT_PAGES:
        top_first = sorted(chosen, key=lambda item: (not item[0], item[1]))
        chosen = sorted(top_first[:_MAX_RASTER_STMT_PAGES], key=lambda item: item[1])
    return [idx for _, idx in chosen]


def _run_ocr_stress_suite(
    cfg: OfflineConfig, tdg_baseline: ConversionResult | None
) -> dict[str, Any]:
    report: dict[str, Any] = {"tdg_ocr_pdf": [], "tdg_rasterized_statements": None}
    if cfg.tdg_ocr_pdf is not None and cfg.tdg_ocr_pdf.is_file():
        for arm, workers in (("tesseract-ocr", 1), ("tesseract-ocr", 4), ("docling-ocr", 1)):
            res = convert_pdf(cfg.tdg_ocr_pdf, arm, max_workers=workers)
            entry = _result_summary(res)
            entry["max_workers"] = workers
            entry["pages_2_3_chars"] = [
                len(res.pages[idx]) if idx < len(res.pages) else 0 for idx in (1, 2)
            ]
            report["tdg_ocr_pdf"].append(entry)

    if cfg.tdg_pdf is not None and cfg.tdg_pdf.is_file():
        base = tdg_baseline or convert_pdf(cfg.tdg_pdf, "pypdf-baseline")
        stmt_pages = _locate_tdg_statement_pages(base.pages)
        if stmt_pages:
            raster_path = cfg.out / "rasterized" / "tdg-fy2024-statements-raster.pdf"
            rasterize_pdf_pages(cfg.tdg_pdf, stmt_pages, raster_path)
            runs: list[dict[str, Any]] = []
            for arm, workers in (("tesseract-ocr", 1), ("tesseract-ocr", 4), ("docling-ocr", 1)):
                res = convert_pdf(raster_path, arm, max_workers=workers)
                entry = _result_summary(res)
                entry["max_workers"] = workers
                if (
                    res.error is None
                    and cfg.tdg_financial_gold is not None
                    and cfg.tdg_financial_gold.is_file()
                ):
                    entry["financial_gold"] = score_extraction_against_tdg_financial_gold(
                        res.pages, cfg.tdg_financial_gold
                    )
                runs.append(entry)
            report["tdg_rasterized_statements"] = {
                "source_pages": stmt_pages,
                "raster_pdf": str(raster_path),
                "runs": runs,
            }
    return report


def _run_phase2_converters(
    cfg: OfflineConfig,
) -> tuple[dict[str, Any], dict[str, ConversionResult]]:
    phase2: dict[str, Any] = {"tdg": [], "tdg_ocr": [], "caesars": [], "vmo2": []}
    tdg_results: dict[str, ConversionResult] = {}

    if cfg.tdg_pdf is not None and cfg.tdg_pdf.is_file():
        tdg_results, recs = _run_arms_on_pdf(cfg.tdg_pdf, cfg.arms)
        for rec in recs:
            res = tdg_results[rec["arm"]]
            if (
                res.error is None
                and cfg.tdg_financial_gold is not None
                and cfg.tdg_financial_gold.is_file()
            ):
                rec["financial_gold"] = score_extraction_against_tdg_financial_gold(
                    res.pages, cfg.tdg_financial_gold
                )
        phase2["tdg"] = recs

    if cfg.tdg_ocr_pdf is not None and cfg.tdg_ocr_pdf.is_file():
        ocr_map, recs = _run_arms_on_pdf(cfg.tdg_ocr_pdf, cfg.arms)
        for rec in recs:
            res = ocr_map[rec["arm"]]
            rec["pages_2_3_chars"] = [
                len(res.pages[idx]) if idx < len(res.pages) else 0 for idx in (1, 2)
            ]
        phase2["tdg_ocr"] = recs

    if cfg.caesars_pdf is not None and cfg.caesars_pdf.is_file():
        czr_map, recs = _run_arms_on_pdf(cfg.caesars_pdf, cfg.arms)
        for rec in recs:
            res = czr_map[rec["arm"]]
            if (
                res.error is None
                and cfg.caesars_golden is not None
                and cfg.caesars_golden.is_file()
            ):
                rec["caesars_golden"] = score_extraction_against_caesars_golden(
                    res.pages, cfg.caesars_golden
                )
        phase2["caesars"] = recs

    for pdf_path in _discover_vmo2_pdfs(cfg.vmo2_dir, cfg.vmo2_limit):
        _, recs = _run_arms_on_pdf(pdf_path, cfg.arms)
        phase2["vmo2"].append({"pdf": str(pdf_path), "arms": recs})

    phase2["ocr_stress"] = (
        {"skipped": True}
        if cfg.skip_ocr_stress
        else _run_ocr_stress_suite(cfg, tdg_results.get("pypdf-baseline"))
    )
    xlsx_path = (
        cfg.vmo2_dir / "output" / "VMO2_CP-MODEL_20260501.xlsx"
        if cfg.vmo2_dir is not None
        else None
    )
    phase2["non_pdf"] = benchmark_non_pdf_formats(
        docx_path=cfg.msft_docx, xlsx_path=xlsx_path, pptx_path=cfg.pptx
    )
    return phase2, tdg_results


def _is_excluded_tdg_pack_file(path: Path, tdg_pdf_name: str, tdg_pdf_sha: str) -> bool:
    name = path.name
    if name in (_TDG_10K_HTM, f"{_TDG_10K_HTM}.jsonl", tdg_pdf_name, f"{tdg_pdf_name}.jsonl"):
        return True
    if path.suffix.lower() == ".pdf":
        file_sha = hashlib.sha256(path.read_bytes()).hexdigest()
        if file_sha == tdg_pdf_sha or "10-k" in name.lower():
            return True
    return False


def stage_option1_sources(
    pack_dir: Path,
    tdg_pdf: Path,
    staged_dir: Path,
    arm: str,
    pages: Sequence[str] | None = None,
) -> Path:
    """Stage Option-1 TDG sources: exclude 10-K HTM/duplicates, add PDF or .pdf.jsonl."""
    if staged_dir.exists():
        shutil.rmtree(staged_dir)
    staged_dir.mkdir(parents=True, exist_ok=True)
    tdg_sha = hashlib.sha256(tdg_pdf.read_bytes()).hexdigest()
    for src in sorted(pack_dir.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(pack_dir)
        if any(part.startswith(".") for part in rel.parts):
            continue
        if _is_excluded_tdg_pack_file(src, tdg_pdf.name, tdg_sha):
            continue
        dest = staged_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
    if arm == "pypdf-baseline":
        shutil.copy2(tdg_pdf, staged_dir / tdg_pdf.name)
    elif pages is not None:
        (staged_dir / f"{tdg_pdf.name}.jsonl").write_bytes(pages_to_jsonl(pages))
    return staged_dir


def _run_phase3_staging(
    cfg: OfflineConfig, tdg_results: Mapping[str, ConversionResult]
) -> dict[str, Any]:
    if (
        cfg.tdg_pack is None
        or not cfg.tdg_pack.is_dir()
        or cfg.tdg_pdf is None
        or not cfg.tdg_pdf.is_file()
        or cfg.tdg_context is None
        or not cfg.tdg_context.is_file()
    ):
        return {"skipped": True, "reason": "tdg_pack, tdg_pdf, or tdg_context missing"}

    arms_out: list[dict[str, Any]] = []
    for arm in cfg.arms:
        res = tdg_results.get(arm)
        if arm != "pypdf-baseline" and (res is None or res.error is not None):
            arms_out.append({"arm": arm, "skipped": True, "error": res.error if res else "missing"})
            continue
        staged = stage_option1_sources(
            cfg.tdg_pack,
            cfg.tdg_pdf,
            cfg.out / "staged" / arm / "sources",
            arm,
            res.pages if res is not None else None,
        )
        t0 = time.perf_counter()
        reading = cpos_launch.read_documents(staged)
        read_seconds = time.perf_counter() - t0

        t1 = time.perf_counter()
        prepared = cpos_launch.prepare(
            cfg.tdg_context,
            staged,
            cfg.out / "prepared" / arm,
            config="copilot-sol-medium",
            cap="25",
            modules=BENCHMARK_MODULES,
            prior="none",
        )
        prepare_seconds = time.perf_counter() - t1
        if reading.documents != prepared.documents:
            raise AssertionError(f"read_documents vs prepare classification mismatch for {arm}")
        ten_k_doc = next(
            (doc for doc in prepared.documents if cfg.tdg_pdf.name in str(doc["source"])),
            None,
        )
        arms_out.append(
            {
                "arm": arm,
                "staged_dir": str(staged),
                "read_documents_seconds": read_seconds,
                "prepare_seconds": prepare_seconds,
                "classified_10k_kind": ten_k_doc["kind"] if ten_k_doc else None,
                "classified_10k_doc": ten_k_doc,
                "manifest_sha256": hashlib.sha256(prepared.manifest.read_bytes()).hexdigest(),
                "ordered_modules": list(prepared.ordered),
                "classification_matches_prepare": True,
            }
        )
    return {"skipped": False, "arms": arms_out}


class _SyntheticCannedAdapter:
    """In-memory fake ModelAdapter returning canned_handoff via HandoffExecutor."""

    def __init__(
        self, config_id: str, case_label: str, barrier: threading.Barrier | None = None
    ) -> None:
        self.config_id = config_id
        self.ruling: Path | None = Path("fake-ruling")
        self._case_label = case_label
        self._barrier = barrier

    def complete(self, request: TurnRequest, **_kwargs: Any) -> AdapterReply:
        ctx = json.loads(request.messages[1].text)
        module_id = ctx["module_id"]
        if self._barrier is not None and module_id in ("CP-1", "CP-1A"):
            self._barrier.wait()
        markdown = launcher.canned_handoff(ctx, self._case_label, gated=True)
        usage = Usage(input_tokens=100, output_tokens=50)
        call = ToolCall("p2-call", "write_handoff", {"markdown": markdown})
        turn = Turn("", (call,), usage, "tool_use", "synthetic", "synthetic", 200, Decimal(0))
        return AdapterReply("ok", turn, None, 200, None, None, 1.0, 2.0, usage, Decimal(0))


def _write_p2_workspace(root: Path) -> tuple[Path, Path]:
    data = json.loads((ROOT / "cases" / "context" / "research-minimal.json").read_text())
    data["run"].update(
        pathway="credit_snapshot", as_of="2025-04-30", cutoff="", case_kind="synthetic"
    )
    data["identity"].update(issuer_name="Example Synthetic Group", issuer_id="example")
    data["attachments"]["legal_documents"] = "none"
    sources_dir = root / "sources"
    sources_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(launcher.FILING, sources_dir / launcher.FILING.name)
    context_path = root / "context.json"
    context_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return context_path, sources_dir


def _run_p2_variant(
    ws_root: Path,
    name: str,
    config_id: str,
    width: int,
    barrier: threading.Barrier | None = None,
) -> tuple[Path, bool, dict[str, bytes]]:
    context_path = ws_root / "context.json"
    sources_dir = ws_root / "sources"
    run_dir = ws_root / name
    prepared = cpos_launch.prepare(
        context_path,
        sources_dir,
        run_dir,
        config=config_id,
        cap="25",
        modules=_P2_MODULES,
        prior="none",
    )
    plan_data = json.loads(prepared.manifest.read_text(encoding="utf-8"))
    plan_data["execution"] = "synthetic"
    plan_data["provider_cap_usd"] = "0"
    synth_manifest = run_dir / "synthetic.json"
    synth_manifest.write_text(json.dumps(plan_data, indent=2), encoding="utf-8")

    case_label = f"{prepared.plan.run.issuer_name} as of {prepared.plan.run.as_of}."
    adapter = _SyntheticCannedAdapter(config_id, case_label, barrier)
    check = cpos_launch.checker(prepared.layout)
    executor = HandoffExecutor(
        run_dir / "live",
        adapter=adapter,
        cap_usd=Decimal(25),
        check=check,
        max_turns=32,
        events=run_dir,
    )
    overlap_allowed = executor.can_overlap(["CP-1", "CP-1A"], "synthetic", 1)
    cpos.run_handoffs(
        synth_manifest,
        run_dir,
        execute=executor,
        check=check,
        events=run_dir,
        width=width,
    )
    accepted: dict[str, bytes] = {}
    for mod in _P2_MODULES:
        files = sorted((run_dir / "requests" / mod).glob("*/*.response.md"))
        accepted[mod] = files[-1].read_bytes()
    return run_dir, overlap_allowed, accepted


def verify_priority2_parallel(out_dir: Path) -> dict[str, Any]:
    """Run real HandoffExecutor + fake ModelAdapter + real checker for width=1 vs width=2."""
    p2_root = out_dir / "priority2_parallel"
    if p2_root.exists():
        shutil.rmtree(p2_root)
    _write_p2_workspace(p2_root)

    sol_dir, sol_overlap, _ = _run_p2_variant(p2_root, "sol-w2", "copilot-sol-medium", 2)
    if sol_overlap:
        raise AssertionError("copilot-sol-medium under $25 cap must return can_overlap=False")
    sol_events = [(e["event"], e.get("module")) for e in read_events(sol_dir / EVENTS)]
    if sol_events.index(("module_accepted", "CP-1")) >= sol_events.index(
        ("module_started", "CP-1A")
    ):
        raise AssertionError("copilot-sol-medium width=2 did not fall back to serial order")

    luna1_dir, luna1_overlap, luna1_bytes = _run_p2_variant(
        p2_root, "luna-w1", "copilot-luna-xhigh", 1
    )
    barrier = threading.Barrier(2, timeout=15)
    luna2_dir, luna2_overlap, luna2_bytes = _run_p2_variant(
        p2_root, "luna-w2", "copilot-luna-xhigh", 2, barrier
    )
    if not luna1_overlap or not luna2_overlap:
        raise AssertionError("copilot-luna-xhigh under $25 cap must return can_overlap=True")
    if luna1_bytes != luna2_bytes:
        raise AssertionError("width=1 and width=2 produced differing accepted handoff bytes")

    luna2_raw_events = read_events(luna2_dir / EVENTS)
    launch_evt = next(e for e in luna2_raw_events if e.get("event") == "launch_started")
    luna2_names = [(e["event"], e.get("module")) for e in luna2_raw_events]
    if launch_evt.get("modules_at_once") != 2:
        raise AssertionError(f"expected modules_at_once=2, got {launch_evt.get('modules_at_once')}")
    if luna2_names.index(("module_started", "CP-1A")) >= luna2_names.index(
        ("module_accepted", "CP-1")
    ):
        raise AssertionError("width=2 did not overlap CP-1A with CP-1")

    states = progress(luna2_raw_events)
    luna_row = next(
        (row for row in can_overlap_matrix() if row["config"] == "copilot-luna-xhigh"), None
    )
    pairing_note = (
        {
            "config": "copilot-luna-xhigh",
            "single_call_hold_usd": luna_row["single_call_hold_usd"],
            "two_module_hold_usd": luna_row["two_module_hold_usd"],
            "allows_overlap_by_cap": luna_row["allows_overlap_by_cap"],
            "recommended_input_arm": "ocr-relevant-text",
        }
        if luna_row is not None
        else None
    )
    return {
        "sol_medium_can_overlap": sol_overlap,
        "sol_medium_serial_verified": True,
        "luna_xhigh_can_overlap": luna2_overlap,
        "luna_xhigh_modules_at_once": launch_evt.get("modules_at_once"),
        "luna_xhigh_overlap_verified": True,
        "width1_vs_width2_byte_identical": True,
        "luna1_dir": str(luna1_dir),
        "luna2_dir": str(luna2_dir),
        "accepted_modules": sorted(m for m, s in states.modules.items() if s == "done"),
        "compact_handoff_status": (
            f"n/a for CP-0..CP-1D (COMPACT_HANDOFF_MODULES = {sorted(COMPACT_HANDOFF_MODULES)})"
        ),
        "fast_text_llm_pairing": pairing_note,
    }


def _relevant_text_summary(phase2: Mapping[str, Any]) -> dict[str, Any] | None:
    entries: list[dict[str, Any]] = []
    for label in ("tdg", "caesars"):
        for rec in phase2.get(label, ()):
            if rec.get("arm") == "ocr-relevant-text" and rec.get("error") is None:
                entries.append(
                    {
                        "source": label,
                        "source_page_count": rec.get("source_page_count"),
                        "kept_page_count": rec.get("kept_page_count"),
                        "char_reduction_pct": rec.get("char_reduction_pct", 0.0),
                    }
                )
    if not entries:
        return None
    return {"arm": "ocr-relevant-text", "sources": entries}


def _format_offline_markdown(report: Mapping[str, Any]) -> str:
    lines = ["# Offline OCR/PDF Benchmark Report", "", "## Priority 1 Verification", ""]
    lines.append(
        "| PDF | Pages | Form XObjects | Cover (s) | Single-Pass (s) | Two-Pass (s) | Mismatches |"
    )
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")
    for item in report.get("priority1", ()):
        lines.append(
            f"| {Path(item['path']).name} | {item['page_count']} | {item['form_xobject_pages']} "
            f"| {item['cover_seconds']:.3f} | {item['single_pass_seconds']:.3f} "
            f"| {item['legacy_two_pass_seconds']:.3f} | {item['byte_mismatches']} |"
        )
    lines.extend(["", "## Phase 2 TDG Converter Arms", ""])
    lines.append(
        "| Arm | Time (s) | Pages | Src Pages | Kept Pages | Char Red. % "
        "| Chars | JSONL Bytes | Error |"
    )
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for item in report.get("phase2", {}).get("tdg", ()):
        src_p = item.get("source_page_count", item["page_count"])
        kept_p = item.get("kept_page_count", item["page_count"])
        red_pct = float(item.get("char_reduction_pct", 0.0))
        lines.append(
            f"| {item['arm']} | {item['elapsed_seconds']:.2f} | {item['page_count']} "
            f"| {src_p} | {kept_p} | {red_pct:.1f}% "
            f"| {item['total_chars']} | {item['jsonl_bytes']} | {item.get('error') or 'none'} |"
        )
    p4 = report.get("priority2", {})
    lines.extend(["", "## Priority 2 Parallel Check", ""])
    lines.append(f"- Status: {p4}")
    pairing = p4.get("fast_text_llm_pairing") if isinstance(p4, Mapping) else None
    if isinstance(pairing, Mapping):
        lines.append(
            f"- Fast Text LLM (`{pairing['config']}`): single hold "
            f"${pairing['single_call_hold_usd']}/call, "
            f"width=2 allowed={pairing['allows_overlap_by_cap']}"
        )
    rel_sum = report.get("relevant_text_summary")
    if isinstance(rel_sum, Mapping):
        lines.append(f"- Relevant-Text Reduction: {rel_sum['sources']}")
    return "\n".join(lines) + "\n"


def run_offline_benchmark(cfg: OfflineConfig) -> dict[str, Any]:
    """Execute all 4 zero-spend offline verification phases and write JSON/MD reports."""
    raw_out = cfg.out.expanduser()
    if raw_out.is_symlink():
        raise LaunchRefused(f"--out {cfg.out}: must not be a symlink")
    out = raw_out.resolve()
    cfg = replace(cfg, out=out)
    if cfg.tdg_pack is not None:
        pack_res = cfg.tdg_pack.expanduser().resolve()
        if out.is_relative_to(pack_res) or pack_res.is_relative_to(out):
            raise LaunchRefused("--out and --tdg-pack must not overlap")
    out.mkdir(parents=True, exist_ok=True)
    p1_pdfs, skipped = _collect_priority1_pdfs(cfg)
    priority1 = [verify_priority1_pdf(pdf) for pdf in p1_pdfs]
    phase2, tdg_results = _run_phase2_converters(cfg)
    phase3 = _run_phase3_staging(cfg, tdg_results)
    priority2: dict[str, Any] = (
        {"skipped": True} if cfg.skip_parallel_check else verify_priority2_parallel(out)
    )
    rel_summary = _relevant_text_summary(phase2)
    if rel_summary is not None and isinstance(priority2.get("fast_text_llm_pairing"), dict):
        priority2["fast_text_llm_pairing"]["relevant_text_sources"] = rel_summary["sources"]
    report: dict[str, Any] = {
        "skipped_inputs": skipped,
        "priority1": priority1,
        "phase2": phase2,
        "phase3_staging": phase3,
        "priority2": priority2,
        "relevant_text_summary": rel_summary,
    }
    (out / "offline_benchmark.json").write_text(
        json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8"
    )
    (out / "offline_benchmark.md").write_text(_format_offline_markdown(report), encoding="utf-8")
    return report


def _validate_positive_decimal(label: str, value: Decimal | None) -> Decimal | None:
    if value is None:
        return None
    if not value.is_finite() or value <= 0:
        raise LaunchRefused(f"{label} must be a finite positive USD amount")
    return value


def _parse_nonneg_usd(raw_usd: object, label: str) -> Decimal:
    if raw_usd is None or isinstance(raw_usd, bool):
        raise LaunchRefused(f"trial-cap halted: {label}")
    try:
        amount = Decimal(str(raw_usd))
    except (InvalidOperation, ValueError) as exc:
        raise LaunchRefused(f"trial-cap halted: {label}") from exc
    if not amount.is_finite() or amount < 0:
        raise LaunchRefused(f"trial-cap halted: {label}")
    return amount


def _parse_prior_call_usd(line: str) -> Decimal:
    try:
        row = json.loads(line)
    except json.JSONDecodeError as exc:
        raise LaunchRefused("trial-cap halted: invalid call record in prior arm") from exc
    if not isinstance(row, dict):
        raise LaunchRefused("trial-cap halted: invalid call record in prior arm")
    if row.get("cost_status") == "unknown":
        raise LaunchRefused("trial-cap halted: unknown charge in prior arm")
    return _parse_nonneg_usd(row.get("settled_usd"), "unknown charge in prior arm")


def _snapshot_spend(live_dir: Path) -> Decimal:
    if not live_dir.is_dir():
        return Decimal(0)
    try:
        snapshots = read_reservation_snapshot(live_dir)
    except (BudgetError, OSError, DecimalException) as exc:
        raise LaunchRefused(
            f"trial-cap halted: unreadable reservation state in prior arm: {exc}"
        ) from exc
    for snap in snapshots:
        if snap.status is None:
            raise LaunchRefused("trial-cap halted: unsettled reservation hold in prior arm")
        if snap.status == "unknown":
            raise LaunchRefused("trial-cap halted: unknown charge in prior arm")
    try:
        return exact_sum(m.settled_usd for m in snapshots if m.settled_usd is not None)
    except (BudgetError, DecimalException) as exc:
        raise LaunchRefused(f"trial-cap halted: invalid snapshot spend: {exc}") from exc


def _calls_spend(calls_path: Path) -> Decimal:
    if not calls_path.is_file():
        return Decimal(0)
    try:
        raw_text = calls_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise LaunchRefused(f"trial-cap halted: unreadable calls.jsonl: {exc}") from exc
    amounts = [_parse_prior_call_usd(ln) for ln in raw_text.splitlines() if ln.strip()]
    try:
        return exact_sum(amounts)
    except (BudgetError, DecimalException) as exc:
        raise LaunchRefused(f"trial-cap halted: invalid calls spend: {exc}") from exc


def _read_strict_events(events_path: Path) -> list[dict[str, Any]]:
    try:
        raw_text = events_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise LaunchRefused(f"trial-cap halted: unreadable events.jsonl: {exc}") from exc
    events: list[dict[str, Any]] = []
    for idx, line in enumerate(raw_text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise LaunchRefused(
                f"trial-cap halted: invalid JSON at events.jsonl line {idx}"
            ) from exc
        if not isinstance(row, dict):
            raise LaunchRefused(f"trial-cap halted: non-object row at events.jsonl line {idx}")
        events.append(row)
    return events


def _events_compaction_spend(events_path: Path) -> Decimal:
    if not events_path.is_file():
        return Decimal(0)
    events = _read_strict_events(events_path)
    try:
        if _uncharged_summaries(events):
            raise LaunchRefused("trial-cap halted: uncharged compaction summary in prior arm")
        late = {
            (e.get("module"), _event_attempt(e) or idx, e.get("call_index")): e.get("usd")
            for idx, e in enumerate(events)
            if e.get("event") == "compaction_charge_late"
        }
    except TypeError as exc:
        raise LaunchRefused("trial-cap halted: invalid compaction event in prior arm") from exc
    amounts = [
        _parse_nonneg_usd(usd, "unreadable late compaction charge in prior arm")
        for usd in late.values()
    ]
    try:
        return exact_sum(amounts)
    except (BudgetError, DecimalException) as exc:
        raise LaunchRefused(f"trial-cap halted: invalid late compaction spend: {exc}") from exc


def _inspect_prior_arm_spend(arm_run_dir: Path) -> Decimal:
    live_dir = arm_run_dir / "live"
    snapshot_spent = _snapshot_spend(live_dir)
    calls_spent = _calls_spend(live_dir / "calls.jsonl")
    late_compaction_spent = _events_compaction_spend(arm_run_dir / EVENTS)
    try:
        return exact_sum((max(calls_spent, snapshot_spent), late_compaction_spent))
    except (BudgetError, DecimalException) as exc:
        raise LaunchRefused(f"trial-cap halted: invalid prior arm spend: {exc}") from exc


def _stage_live_sources(
    sources_dir: Path,
    staged_dir: Path,
    arm: str,
    *,
    context_path: Path | None = None,
) -> Path:
    sources_res = sources_dir.expanduser().resolve()
    ctx_res = context_path.expanduser().resolve() if context_path is not None else None
    staged_dir.mkdir(parents=True, exist_ok=True)
    staged_dests: dict[str, Path] = {}
    for src in sorted(sources_res.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(sources_res)
        if any(part.startswith((".", "_", "~$")) for part in rel.parts):
            continue
        if src.suffix.lower() not in cpos_launch.SOURCE_SUFFIXES:
            continue
        if ctx_res is not None and src.resolve() == ctx_res:
            continue
        is_converted = arm != "pypdf-baseline" and src.suffix.lower() == ".pdf"
        dest = staged_dir / f"{rel.as_posix()}.jsonl" if is_converted else staged_dir / rel
        dest_key = dest.as_posix().lower()
        if dest_key in staged_dests:
            prev = staged_dests[dest_key]
            raise LaunchRefused(
                f"--sources collision: {prev.name} and {src.name} both map to {dest.name}"
            )
        staged_dests[dest_key] = src
        dest.parent.mkdir(parents=True, exist_ok=True)
        if is_converted:
            result = convert_pdf(src, arm)
            if result.error is not None:
                raise LaunchRefused(f"converter {arm} failed on {src.name}: {result.error}")
            dest.write_bytes(pages_to_jsonl(result.pages))
        else:
            shutil.copy2(src, dest)
    return staged_dir


def _next_arm_cap(
    completed_arms: Sequence[Path],
    effective_cap: Decimal,
    trial_cap: Decimal | None,
) -> Decimal | None:
    if trial_cap is None or not completed_arms:
        return min(effective_cap, trial_cap) if trial_cap is not None else effective_cap
    try:
        spent = exact_sum(_inspect_prior_arm_spend(arm_dir) for arm_dir in completed_arms)
    except (BudgetError, DecimalException) as exc:
        raise LaunchRefused(f"trial-cap halted: invalid cumulative spend: {exc}") from exc
    if spent >= trial_cap:
        return None
    remaining = trial_cap - spent
    arm_cap = min(effective_cap, remaining)
    return arm_cap if arm_cap > 0 else None


def _validate_live_paths_and_arms(opts: LiveOptions) -> tuple[Path, Path, Path]:
    raw_out = opts.out.expanduser()
    if raw_out.is_symlink() or raw_out.exists():
        raise LaunchRefused(
            f"--out {opts.out}: already exists or is a symlink; choose a fresh directory"
        )
    out = raw_out.resolve()
    if out.exists():
        raise LaunchRefused(f"--out {opts.out}: already exists; choose a fresh directory")
    sources = opts.sources.expanduser().resolve()
    context_path = opts.context.expanduser().resolve()
    if out.is_relative_to(sources) or sources.is_relative_to(out):
        raise LaunchRefused("--out and --sources must not overlap")
    cos_live_root = (Path.home() / "cos-live").resolve()
    if out.is_relative_to(cos_live_root):
        raise LaunchRefused(f"--out must not sit inside {cos_live_root}")
    if not opts.arms or len(set(opts.arms)) != len(opts.arms):
        raise LaunchRefused(f"--arms must be non-empty and unique: {opts.arms!r}")
    bad_arms = [arm for arm in opts.arms if arm not in CONVERTER_ARMS]
    if bad_arms:
        raise LaunchRefused(f"unknown --arms: {bad_arms!r}")
    return out, sources, context_path


def run_live_benchmark(opts: LiveOptions) -> dict[str, Any]:
    """Run fail-closed gated live benchmark arms under cap and cumulative trial-cap limits."""
    out, sources, context_path = _validate_live_paths_and_arms(opts)
    if opts.max_turns < 1 or opts.max_turns > 64:
        raise ValueError("--max-turns must be between 1 and 64")
    if not 1 <= opts.parallel_modules <= MAX_MODULE_WIDTH:
        raise ValueError(f"--parallel-modules must be between 1 and {MAX_MODULE_WIDTH}")
    if opts.config not in CONFIGS:
        raise LaunchRefused(f"unknown --config: {opts.config}")

    cpos_launch._check_cli_route(opts.config, live=True, ruling=opts.ruling)
    settings = load_context(context_path.read_bytes())
    refuse_deactivated(settings.run.pathway)
    asked_cap = _validate_positive_decimal("--cap", opts.cap)
    effective_cap = cpos_launch.run_cap(settings.run.pathway, asked_cap)
    if effective_cap is None:
        raise LaunchRefused("--cap is required for custom pathway live benchmarks")
    trial_cap = _validate_positive_decimal("--trial-cap", opts.trial_cap)

    completed_arms: list[Path] = []
    arm_reports: list[dict[str, Any]] = []
    halted_reason: str | None = None

    for arm in opts.arms:
        arm_cap = _next_arm_cap(completed_arms, effective_cap, trial_cap)
        if arm_cap is None:
            halted_reason = "trial_cap_reached"
            break
        staged = _stage_live_sources(sources, out / arm / "sources", arm, context_path=context_path)
        try:
            prepared = cpos_launch.prepare(
                context_path,
                staged,
                out / arm / "run",
                config=opts.config,
                cap=str(arm_cap),
                modules=opts.modules,
                prior=opts.prior,
            )
        except LaunchRefused as exc:
            if trial_cap is not None and completed_arms and "call holds up to USD" in str(exc):
                halted_reason = "trial_cap_insufficient_for_hold"
                break
            raise
        cpos.run_live_handoffs(
            prepared.manifest,
            prepared.directory,
            ruling=opts.ruling,
            check=cpos_launch.checker(prepared.layout),
            max_turns=opts.max_turns,
            max_output_tokens=cpos_launch.output_limit(opts.config),
            config=opts.config,
            web_lookup=opts.web_lookup,
            lookup_cutoff=effective_cutoff(prepared.plan.run.as_of, settings.run.cutoff),
            module_width=opts.parallel_modules,
        )
        completed_arms.append(prepared.directory)
        arm_reports.append(
            {
                "arm": arm,
                "arm_cap_usd": str(arm_cap),
                "run_dir": str(prepared.directory),
            }
        )

    summary = {
        "config": opts.config,
        "effective_cap_usd": str(effective_cap),
        "trial_cap_usd": str(trial_cap) if trial_cap is not None else None,
        "halted_reason": halted_reason,
        "arms": arm_reports,
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "live_benchmark.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def _add_offline_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = sub.add_parser("offline", help="Run zero-spend offline OCR/PDF & P1/P2 checks.")
    p.add_argument("--out", type=Path, required=True)
    for flag in (
        "--tdg-pdf",
        "--tdg-ocr-pdf",
        "--tdg-pack",
        "--tdg-context",
        "--caesars-pdf",
        "--caesars-golden",
        "--tdg-financial-gold",
        "--tdg-module-golden",
        "--vmo2-dir",
        "--msft-docx",
        "--pptx",
    ):
        p.add_argument(flag, type=Path, default=None)
    p.add_argument("--arms", nargs="+", choices=CONVERTER_ARMS, default=list(CONVERTER_ARMS))
    p.add_argument("--vmo2-limit", type=int, default=3)
    p.add_argument("--skip-ocr-stress", action="store_true")
    p.add_argument("--skip-parallel-check", action="store_true")


def _add_compare_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = sub.add_parser("compare", help="Compare retained runs against telemetry & goldens.")
    p.add_argument("--runs", nargs="+", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--module-golden", type=Path, default=None)


def _decimal_arg(text: str) -> Decimal:
    try:
        return Decimal(text)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"{text!r} is not a valid decimal amount") from None


def _add_live_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = sub.add_parser("live", help="Run gated multi-arm live Copilot benchmarks.")
    p.add_argument("--context", type=Path, required=True)
    p.add_argument("--sources", type=Path, required=True)
    p.add_argument("--config", choices=tuple(CONFIGS), required=True)
    p.add_argument("--ruling", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--arms", nargs="+", choices=CONVERTER_ARMS, default=["pypdf-baseline"])
    p.add_argument("--cap", type=_decimal_arg, default=None)
    p.add_argument("--trial-cap", type=_decimal_arg, default=None)
    p.add_argument("--modules", nargs="+", default=list(BENCHMARK_MODULES))
    p.add_argument("--max-turns", type=int, default=32)
    p.add_argument(
        "--parallel-modules", type=int, choices=range(1, MAX_MODULE_WIDTH + 1), default=1
    )
    p.add_argument("--web-lookup", choices=("default", "on", "off"), default="off")
    p.add_argument("--prior", default="none")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m tools.ocr_benchmark")
    sub = parser.add_subparsers(dest="command", required=True)
    _add_offline_parser(sub)
    _add_compare_parser(sub)
    _add_live_parser(sub)
    return parser


def _offline_from_args(args: argparse.Namespace) -> OfflineConfig:
    return OfflineConfig(
        out=args.out,
        tdg_pdf=args.tdg_pdf,
        tdg_ocr_pdf=args.tdg_ocr_pdf,
        tdg_pack=args.tdg_pack,
        tdg_context=args.tdg_context,
        caesars_pdf=args.caesars_pdf,
        caesars_golden=args.caesars_golden,
        tdg_financial_gold=args.tdg_financial_gold,
        tdg_module_golden=args.tdg_module_golden,
        vmo2_dir=args.vmo2_dir,
        msft_docx=args.msft_docx,
        pptx=args.pptx,
        arms=tuple(args.arms),
        vmo2_limit=args.vmo2_limit,
        skip_ocr_stress=args.skip_ocr_stress,
        skip_parallel_check=args.skip_parallel_check,
    )


def _live_from_args(args: argparse.Namespace) -> LiveOptions:
    return LiveOptions(
        context=args.context,
        sources=args.sources,
        config=args.config,
        ruling=args.ruling,
        out=args.out,
        arms=tuple(args.arms),
        cap=args.cap,
        trial_cap=args.trial_cap,
        modules=tuple(args.modules),
        max_turns=args.max_turns,
        parallel_modules=args.parallel_modules,
        web_lookup=args.web_lookup,
        prior=args.prior,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    args = _build_parser().parse_args(argv)
    if args.command == "offline":
        run_offline_benchmark(_offline_from_args(args))
        return 0
    if args.command == "compare":
        report = compare_runs(args.runs, module_golden=args.module_golden)
        write_comparison_report(report, args.out)
        return 0
    try:
        run_live_benchmark(_live_from_args(args))
    except (LaunchRefused, ValueError, OSError, LivePauseInForce) as exc:
        print(exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
