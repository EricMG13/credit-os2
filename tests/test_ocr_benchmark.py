"""Fast offline tests for OCR/PDF converters, comparison telemetry, and gated live runner."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
)

from deploy_workflow.model import adapter as adapter_mod
from deploy_workflow.model import handoff
from deploy_workflow.model.adapter import LivePauseInForce
from deploy_workflow.model.budget import Budget
from deploy_workflow.owners import cpos, cpos_launch
from deploy_workflow.owners.cpos_launch import LaunchRefused
from tools import ocr_benchmark, ocr_benchmark_compare, ocr_benchmark_converters
from tools.ocr_benchmark import (
    LiveOptions,
    OfflineConfig,
    run_live_benchmark,
    run_offline_benchmark,
    stage_option1_sources,
    verify_priority1_pdf,
    verify_priority2_parallel,
)
from tools.ocr_benchmark_compare import (
    BENCHMARK_MODULES,
    _value_matches_text,
    can_overlap_matrix,
    compare_runs,
    normalize_source_name,
    parse_run_telemetry,
    project_parallel_schedule,
    run_repo_checks_on_handoffs,
    score_extraction_against_caesars_golden,
    score_extraction_against_tdg_financial_gold,
    score_run_against_module_golden,
    write_comparison_report,
)
from tools.ocr_benchmark_converters import (
    CONVERTER_ARMS,
    ConversionResult,
    benchmark_non_pdf_formats,
    convert_pdf,
    filter_relevant_pages,
    pages_to_jsonl,
)

ROOT = Path(__file__).resolve().parents[1]


def _make_pdf_bytes(page_texts: list[str], *, include_form_page: bool = False) -> bytes:
    writer = PdfWriter()
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
    )
    fonts = DictionaryObject({NameObject("/F1"): font})
    for idx, text in enumerate(page_texts):
        page = writer.add_blank_page(612, 792)
        resources = DictionaryObject({NameObject("/Font"): fonts})
        if include_form_page and idx == 0:
            form = DecodedStreamObject()
            form.set_data(b"BT /F1 12 Tf 72 600 Td (Form XObject 4,275.5) Tj ET")
            form.update(
                {
                    NameObject("/Type"): NameObject("/XObject"),
                    NameObject("/Subtype"): NameObject("/Form"),
                    NameObject("/BBox"): ArrayObject([FloatObject(v) for v in (0, 0, 612, 792)]),
                    NameObject("/Resources"): DictionaryObject({NameObject("/Font"): fonts}),
                }
            )
            resources[NameObject("/XObject")] = DictionaryObject(
                {NameObject("/Fm0"): writer._add_object(form)}
            )
            stream_bytes = f"BT /F1 12 Tf 72 700 Td ({text}) Tj ET q /Fm0 Do Q".encode()
        elif text:
            stream_bytes = f"BT /F1 12 Tf 72 700 Td ({text}) Tj ET".encode()
        else:
            stream_bytes = b""
        if stream_bytes:
            content = DecodedStreamObject()
            content.set_data(stream_bytes)
            page[NameObject("/Contents")] = writer._add_object(content)
        page[NameObject("/Resources")] = resources
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_pages_to_jsonl_roundtrip_preserves_blank_pages() -> None:
    pages = ["FORM 10-K\nRevenue 1,234", "", "Balance Sheet\nCash (500)"]
    raw = pages_to_jsonl(pages)
    assert raw.endswith(b"\n")
    loaded = handoff._pages("doc.pdf.jsonl", raw)
    assert loaded == pages
    assert pages_to_jsonl(()) == b""


def test_convert_pdf_pypdf_baseline_and_worker_bounds(tmp_path: Path) -> None:
    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(_make_pdf_bytes(["FORM 10-K", "", "Revenue 100"], include_form_page=True))
    res = convert_pdf(pdf_path, "pypdf-baseline")
    assert res.error is None
    assert res.page_count == 3
    assert res.non_empty_pages == 2
    assert "FORM 10-K" in res.pages[0]
    assert res.pages[1] == ""
    assert "Revenue 100" in res.pages[2]
    assert res.jsonl_bytes == len(pages_to_jsonl(res.pages))

    with pytest.raises(ValueError, match="max_workers"):
        convert_pdf(pdf_path, "pypdf-baseline", max_workers=0)
    with pytest.raises(ValueError, match="max_workers"):
        convert_pdf(pdf_path, "pypdf-baseline", max_workers=5)


def test_convert_pdf_mocked_pypdfium2_and_pdfplumber(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_path = tmp_path / "doc.pdf"
    pdf_path.write_bytes(_make_pdf_bytes(["Header", ""]))

    def fake_which(name: str) -> str | None:
        return f"/usr/bin/{name}"

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        exe = Path(cmd[0]).name
        if exe == "uv" and "pypdfium2" in cmd:
            png_dir = Path(cmd[-1])
            (png_dir / "page_0002.png").write_bytes(b"PNG")
            out = {
                "pages": [
                    "CONSOLIDATED INCOME STATEMENT\nRevenue    100    200\nEBITDA    30    60",
                    "",
                ],
                "blank_pages": [2],
            }
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(out), stderr="")
        if exe == "uv" and "pdfplumber" in cmd:
            out = {
                "pages": ["| Metric | FY24 |\n| --- | --- |\n| Rev | 100 |", ""],
                "blank_pages": [2],
            }
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(out), stderr="")
        if exe == "pdftoppm":
            prefix = Path(cmd[-1])
            prefix.with_name(f"{prefix.name}-2.png").write_bytes(b"PNG")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if exe == "tesseract":
            return subprocess.CompletedProcess(cmd, 0, stdout="OCR page 2 text", stderr="")
        raise AssertionError(f"unexpected command: {cmd}")

    monkeypatch.setattr(ocr_benchmark_converters.shutil, "which", fake_which)
    monkeypatch.setattr(ocr_benchmark_converters.subprocess, "run", fake_run)

    r1 = convert_pdf(pdf_path, "pypdfium2-md", max_workers=2)
    assert r1.error is None
    assert "| Revenue | 100 | 200 |" in r1.pages[0]
    assert r1.pages[1] == "OCR page 2 text"
    assert r1.ocr_pages == (2,)

    r2 = convert_pdf(pdf_path, "pdfplumber-hybrid", max_workers=2)
    assert r2.error is None
    assert "| Metric | FY24 |" in r2.pages[0]
    assert r2.pages[1] == "OCR page 2 text"
    assert r2.ocr_pages == (2,)


def test_convert_pdf_mocked_docling_tesseract_and_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_path = tmp_path / "scan.pdf"
    pdf_path.write_bytes(_make_pdf_bytes(["P1", "P2"]))

    monkeypatch.setattr(ocr_benchmark_converters.shutil, "which", lambda n: f"/usr/bin/{n}")

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        exe = Path(cmd[0]).name
        if exe == "uv" and "docling" in cmd:
            force_ocr = cmd[-2]
            ocr = [1, 2] if force_ocr == "1" else []
            return subprocess.CompletedProcess(
                cmd, 0, stdout=json.dumps({"pages": ["Doc1", "Doc2"], "ocr_pages": ocr}), stderr=""
            )
        if exe == "pdftoppm":
            prefix = Path(cmd[-1])
            prefix.with_name("page-1.png").write_bytes(b"PNG")
            prefix.with_name("page-2.png").write_bytes(b"PNG")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if exe == "tesseract":
            pno = 1 if "page-1" in cmd[1] else 2
            return subprocess.CompletedProcess(cmd, 0, stdout=f"Tess {pno}", stderr="")
        raise AssertionError(f"unexpected cmd: {cmd}")

    monkeypatch.setattr(ocr_benchmark_converters.subprocess, "run", fake_run)
    dh = convert_pdf(pdf_path, "docling-hybrid")
    assert dh.pages == ("Doc1", "Doc2") and dh.ocr_pages == ()
    do = convert_pdf(pdf_path, "docling-ocr")
    assert do.pages == ("Doc1", "Doc2") and do.ocr_pages == (1, 2)
    te = convert_pdf(pdf_path, "tesseract-ocr", max_workers=2)
    assert te.pages == ("Tess 1", "Tess 2") and te.ocr_pages == (1, 2)

    # Error cases: non-zero exit, timeout, invalid JSON, missing uv
    monkeypatch.setattr(
        ocr_benchmark_converters.subprocess,
        "run",
        lambda cmd, **_: subprocess.CompletedProcess(cmd, 1, stdout="", stderr="boom"),
    )
    err1 = convert_pdf(pdf_path, "docling-hybrid")
    assert err1.pages == () and err1.error is not None and "exited 1" in err1.error

    def raise_timeout(*_a: Any, **_k: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd="uv", timeout=1)

    monkeypatch.setattr(ocr_benchmark_converters.subprocess, "run", raise_timeout)
    err2 = convert_pdf(pdf_path, "pypdfium2-md")
    assert err2.pages == () and err2.error is not None

    monkeypatch.setattr(
        ocr_benchmark_converters.subprocess,
        "run",
        lambda cmd, **_: subprocess.CompletedProcess(cmd, 0, stdout="not-json", stderr=""),
    )
    err3 = convert_pdf(pdf_path, "pdfplumber-hybrid")
    assert err3.pages == () and err3.error is not None and "invalid JSON" in err3.error

    monkeypatch.setattr(ocr_benchmark_converters.shutil, "which", lambda _n: None)
    err4 = convert_pdf(pdf_path, "pypdfium2-md")
    assert err4.pages == () and err4.error == "uv not found"


def _make_pptx_bytes(slides: list[tuple[str, bool]]) -> bytes:
    """Build a minimal valid .pptx archive from (text, hidden) tuples."""
    import zipfile

    ns_p = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
    ns_a = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    ns_r = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    ns_rel = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'
    type_slide = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        sld_ids = "".join(
            f'<p:sldId id="{256 + i}" r:id="rId{i + 1}"/>' for i in range(len(slides))
        )
        zf.writestr(
            "ppt/presentation.xml",
            f"<p:presentation {ns_p} {ns_r}><p:sldIdLst>{sld_ids}</p:sldIdLst></p:presentation>",
        )
        rels = "".join(
            f'<Relationship Id="rId{i + 1}" Type="{type_slide}" Target="slides/slide{i + 1}.xml"/>'
            for i in range(len(slides))
        )
        zf.writestr(
            "ppt/_rels/presentation.xml.rels",
            f"<Relationships {ns_rel}>{rels}</Relationships>",
        )
        for i, (text, hidden) in enumerate(slides, 1):
            show_attr = ' show="0"' if hidden else ""
            zf.writestr(
                f"ppt/slides/slide{i}.xml",
                f"<p:sld {ns_p} {ns_a} {ns_r}{show_attr}>"
                "<p:cSld><p:spTree><p:sp>"
                '<p:nvSpPr><p:cNvPr id="1" name="s"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                f"<p:txBody><a:bodyPr/><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:txBody>"
                "</p:sp></p:spTree></p:cSld></p:sld>",
            )
    return buf.getvalue()


def test_benchmark_non_pdf_formats_records_pptx_supported(tmp_path: Path) -> None:
    res = benchmark_non_pdf_formats(docx_path=None, xlsx_path=None)
    assert res["docx"]["status"] == "skipped"
    assert res["xlsx"]["status"] == "skipped"
    assert res["pptx"]["status"] == "skipped"
    assert res["pptx"]["pptx_supported"] is True

    pptx_path = tmp_path / "deck.pptx"
    pptx_path.write_bytes(_make_pptx_bytes([("Q4 Revenue $7,940M", False), ("Appendix", True)]))
    res_with_pptx = benchmark_non_pdf_formats(docx_path=None, xlsx_path=None, pptx_path=pptx_path)
    assert res_with_pptx["pptx"]["status"] == "ok"
    assert res_with_pptx["pptx"]["pptx_supported"] is True
    assert res_with_pptx["pptx"]["slide_count"] == 2
    assert res_with_pptx["pptx"]["hidden_slides"] == 1
    assert res_with_pptx["pptx"]["chars"] > 0


def test_normalize_source_name() -> None:
    assert normalize_source_name("tdg_10k.pdf.jsonl") == "tdg_10k.pdf"
    assert normalize_source_name("tdg_10k.htm.jsonl") == "tdg_10k.htm"
    assert normalize_source_name("filing.HTML.jsonl") == "filing.HTML"
    assert normalize_source_name("memo.docx.jsonl") == "memo.docx"
    assert normalize_source_name("deck.pptx.jsonl") == "deck.pptx"
    assert normalize_source_name("DECK.PPTX.jsonl") == "DECK.PPTX"
    assert normalize_source_name("notes.md") == "notes.md"
    assert normalize_source_name("plain.jsonl") == "plain.jsonl"


def _write_synthetic_run(run_dir: Path) -> None:
    (run_dir / "live" / "modules" / "dig0").mkdir(parents=True)
    (run_dir / "live" / "modules" / "dig1").mkdir(parents=True)
    workflow = {
        "run": {"run_id": "run-1", "as_of": "2024-09-30", "pathway": "credit_snapshot"},
        "sources": {"TDG_10-K.pdf.jsonl": {"sha256": "abc"}, "notes.md": {"sha256": "def"}},
        "instructions": {m: {} for m in (*BENCHMARK_MODULES, "CP-2E")},
    }
    (run_dir / "workflow.json").write_text(json.dumps(workflow), encoding="utf-8")
    (run_dir / "live" / "loop.json").write_text(
        json.dumps({"config": "copilot-sol-medium"}), encoding="utf-8"
    )
    calls = [
        {
            "module_id": "CP-0",
            "config_id": "copilot-sol-medium",
            "invocation_digest": "dig0",
            "call_index": 0,
            "started_at": "2026-11-28T00:00:00+00:00",
            "finished_at": "2026-11-28T00:00:10+00:00",
            "settled_usd": "0.125",
            "cost_status": "billed",
            "input_tokens": 100,
            "cached_read_tokens": 20,
            "cache_write_tokens": 10,
            "output_tokens": 40,
            "reasoning_tokens": 5,
        },
        {
            "module_id": "CP-1",
            "config_id": "copilot-sol-medium",
            "invocation_digest": "dig1",
            "call_index": 0,
            "started_at": "2026-11-28T00:00:10+00:00",
            "finished_at": "2026-11-28T00:00:35+00:00",
            "settled_usd": None,
            "cost_status": "unknown",
            "input_tokens": 200,
            "output_tokens": 80,
        },
    ]
    (run_dir / "live" / "calls.jsonl").write_text(
        "\n".join(json.dumps(c) for c in calls) + "\n", encoding="utf-8"
    )
    resp0 = {
        "turn": {
            "tool_calls": [
                {
                    "name": "read_pages",
                    "arguments": json.dumps({"source_id": "TDG_10-K.pdf.jsonl"}),
                },
                {
                    "name": "search_source",
                    "arguments": json.dumps({"source_id": "TDG_10-K.htm.jsonl"}),
                },
            ]
        }
    }
    (run_dir / "live" / "modules" / "dig0" / "0.response.json").write_text(
        json.dumps(resp0), encoding="utf-8"
    )
    events = [
        {"at": "2026-11-28T00:00:00Z", "event": "module_started", "module": "CP-0"},
        {"at": "2026-11-28T00:00:10Z", "event": "module_accepted", "module": "CP-0"},
        {"at": "2026-11-28T00:00:10Z", "event": "module_started", "module": "CP-1"},
        {"at": "2026-11-28T00:00:35Z", "event": "module_accepted", "module": "CP-1"},
        {"at": "2026-11-28T00:00:40Z", "event": "module_started", "module": "CP-2E"},
        {"at": "2026-11-28T00:00:50Z", "event": "stopped", "reason": "budget"},
    ]
    (run_dir / "events.jsonl").write_text(
        "\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8"
    )
    for mod, body in (("CP-0", "Net income was -6,290."), ("CP-1", "Revenue was 7,940.")):
        req_dir = run_dir / "requests" / mod / "fp1"
        req_dir.mkdir(parents=True)
        (req_dir / "1.response.md").write_text(body, encoding="utf-8")
        (req_dir / "1.review.json").write_text(json.dumps({"issues": []}), encoding="utf-8")
    cp2e_dir = run_dir / "requests" / "CP-2E" / "fp1"
    cp2e_dir.mkdir(parents=True)
    (cp2e_dir / "1.response.md").write_text("Draft", encoding="utf-8")
    (cp2e_dir / "1.review.json").write_text(json.dumps({"issues": ["bad"]}), encoding="utf-8")


def test_parse_run_telemetry_and_compare_report(tmp_path: Path) -> None:
    run_dir = tmp_path / "run1"
    _write_synthetic_run(run_dir)
    tel = parse_run_telemetry(run_dir)
    assert tel["run_id"] == "run-1"
    assert tel["totals"]["settled_usd"] == "0.125"
    assert tel["totals"]["unknown_cost_calls"] == 1
    assert tel["totals"]["ten_k_pdf_reads"] == 1
    assert tel["totals"]["ten_k_htm_searches"] == 1
    assert tel["modules"]["CP-0"]["tool_calls"]["reads_by_source_normalized"] == {"TDG_10-K.pdf": 1}
    assert tel["incomplete_tail_modules"] == ["CP-1A", "CP-1B", "CP-DR", "CP-1C", "CP-1D", "CP-2E"]
    assert tel["stop_reason"] == "budget"

    report = compare_runs([run_dir])
    json_path, md_path = write_comparison_report(report, tmp_path / "cmp")
    assert json_path.is_file() and md_path.is_file()


def test_project_parallel_schedule_and_can_overlap_matrix() -> None:
    durations = {
        "CP-0": 10.0,
        "CP-1": 20.0,
        "CP-1A": 18.0,
        "CP-1B": 15.0,
        "CP-DR": 25.0,
        "CP-1C": 12.0,
        "CP-1D": 10.0,
    }
    proj = project_parallel_schedule(durations, BENCHMARK_MODULES, width=2)
    assert proj["serial_seconds"] == 110.0
    assert proj["projected_seconds"] < 110.0
    sched = {item["module"]: item for item in proj["schedule"]}
    # CP-1 and CP-1A both start right after CP-0 finishes at t=10.0
    assert sched["CP-1"]["start"] == 10.0
    assert sched["CP-1A"]["start"] == 10.0

    matrix = {row["config"]: row for row in can_overlap_matrix()}
    assert matrix["copilot-sol-medium"]["allows_overlap_by_cap"] == {"25": False, "40": False}
    assert matrix["copilot-luna-xhigh"]["allows_overlap_by_cap"] == {"25": True, "40": True}
    assert matrix["copilot-opus-medium"]["allows_overlap_by_cap"] == {"25": False, "40": False}
    assert matrix["copilot-opus-medium"]["reservation_context_tokens"] is None


def test_golden_scorers_cutoff_sign_awareness_and_source_filtering(tmp_path: Path) -> None:
    # 1. module_golden.json with cutoff filtering & sign awareness
    run_dir = tmp_path / "run_gold"
    _write_synthetic_run(run_dir)
    # CP-0 has "Net income was -6,290."; CP-1 has "Revenue was 7,940."
    # Add a third CP-1 fact whose positive 5,000 must NOT match -5,000, and 3 post-cutoff facts
    (run_dir / "requests" / "CP-1" / "fp1" / "1.response.md").write_text(
        "Revenue was 7,940 and loss was 5,000.", encoding="utf-8"
    )
    mod_gold = tmp_path / "module_golden.json"
    mod_gold.write_text(
        json.dumps(
            {
                "facts": [
                    {"fact_id": "f_neg_ok", "module": "CP-0", "status": "known", "value": -6290},
                    {"fact_id": "f_pos_ok", "module": "CP-1", "status": "known", "value": 7940},
                    {"fact_id": "f_neg_miss", "module": "CP-1", "status": "known", "value": -5000},
                    {
                        "fact_id": "f_post_period",
                        "module": "CP-1",
                        "status": "known",
                        "period_end": "2024-12-28",
                        "value": 999,
                    },
                    {
                        "fact_id": "f_post_q1",
                        "module": "CP-1",
                        "status": "known",
                        "subject": "Q1FY25 revenue",
                        "value": 999,
                    },
                    {
                        "fact_id": "f_post_ev",
                        "module": "CP-1",
                        "status": "known",
                        "period_end": "2024-09-30",
                        "evidence": [{"source_id": "Q1FY25"}],
                        "value": 999,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    mscore = score_run_against_module_golden(run_dir, mod_gold)
    assert mscore["excluded_post_cutoff"] == 3
    assert mscore["in_scope_total"] == 3
    assert mscore["in_scope_matched"] == 2
    assert mscore["missed_fact_ids"] == ["f_neg_miss"]

    # 2. financial_gold.json: exclude derived & non-FY2024; enforce negative sign
    fin_gold = tmp_path / "financial_gold.json"
    fin_gold.write_text(
        json.dumps(
            {
                "facts": [
                    {"fact_id": "rev", "period_id": "FY2024", "status": "known", "value": 7940},
                    {"fact_id": "ebitda", "period_id": "FY2024", "status": "known", "value": -6290},
                    {"fact_id": "loss", "period_id": "FY2024", "status": "known", "value": -150},
                    {
                        "fact_id": "derived_skip",
                        "period_id": "FY2024",
                        "status": "known",
                        "derivation": "a+b",
                        "value": 9999,
                    },
                    {"fact_id": "q1_skip", "period_id": "Q1FY25", "status": "known", "value": 888},
                ]
            }
        ),
        encoding="utf-8",
    )
    pages = [
        "Cover page",
        "CONSOLIDATED STATEMENTS OF OPERATIONS\nRevenue 7,940\nLoss (6,290)\nOther 150",
    ]
    fscore = score_extraction_against_tdg_financial_gold(pages, fin_gold)
    assert fscore["facts_total"] == 3
    assert fscore["statement_pages"] == [2]
    assert fscore["full_doc_matched"] == 2
    assert fscore["negative_facts_total"] == 2
    assert fscore["negative_facts_sign_preserved"] == 1
    assert fscore["missed_negative_fact_ids"] == ["loss"]

    # 3. czr_extract_golden.json: strict source_id == czr-fy2025-10k
    czr_gold = tmp_path / "czr_extract_golden.json"
    czr_gold.write_text(
        json.dumps(
            [
                {
                    "source_id": "czr-fy2025-10k",
                    "locator": "page:2",
                    "rows": [
                        {"label": "Net revenues", "raw_values": ["11,200", "-450"]},
                    ],
                },
                {
                    "source_id": "czr-q2-2026-10q",
                    "locator": "page:1",
                    "rows": [{"label": "Ignored", "raw_values": ["999"]}],
                },
                {
                    "source_id": "czr-q2-2026-release",
                    "locator": "page:1",
                    "rows": [{"label": "Ignored2", "raw_values": ["888"]}],
                },
            ]
        ),
        encoding="utf-8",
    )
    czr_pages = ["Cover", "Net revenues    11,200    (450)"]
    cscore = score_extraction_against_caesars_golden(czr_pages, czr_gold)
    assert cscore["entries_total"] == 1
    assert cscore["ignored_entries_count"] == 2
    assert cscore["exact_page_matched_lines"] == 1
    assert cscore["negative_values_sign_preserved"] == 1


def test_run_repo_checks_on_handoffs_passes_bytes_upstream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir = tmp_path / "run_checks"
    _write_synthetic_run(run_dir)
    for mod in ("CP-1", "CP-1B"):
        req_dir = run_dir / "requests" / mod / "fp1"
        req_dir.mkdir(parents=True, exist_ok=True)
        (req_dir / "1.response.md").write_text(f"# {mod}\n\n## Findings\nOK\n", encoding="utf-8")
        (req_dir / "1.review.json").write_text(json.dumps({"issues": []}), encoding="utf-8")

    seen: list[tuple[str, type[bytes], dict[str, type[bytes]]]] = []
    real_record = ocr_benchmark_compare.method_scripts.record

    def spy_record(
        module: str, raw: bytes, upstream: dict[str, bytes] | None = None
    ) -> dict[str, Any] | None:
        assert isinstance(raw, bytes)
        assert upstream is not None and all(isinstance(v, bytes) for v in upstream.values())
        seen.append((module, type(raw), {k: type(v) for k, v in upstream.items()}))
        return real_record(module, raw, upstream)

    monkeypatch.setattr(ocr_benchmark_compare.method_scripts, "record", spy_record)

    res = run_repo_checks_on_handoffs(run_dir, ("CP-0", "CP-1", "CP-1B"))
    assert isinstance(res["cp1_issue_count"], int)
    assert any(mod == "CP-1B" and "CP-1" in ups for mod, _, ups in seen)
    assert "CP-1B" in res["method_script_summary"]
    assert sum(res["method_script_summary"]["CP-1B"].values()) >= 1


def test_priority1_and_option1_staging_and_priority2_offline(tmp_path: Path) -> None:
    # 1. Priority 1 verification
    pdf_path = tmp_path / "p1.pdf"
    pdf_path.write_bytes(
        _make_pdf_bytes(
            ["FORM 10-K\nFor the fiscal year ended September 30, 2024", "", "Body text"],
            include_form_page=True,
        )
    )
    p1 = verify_priority1_pdf(pdf_path)
    assert p1["byte_mismatches"] == 0
    assert p1["form_xobject_pages"] == 1

    # 2. Option-1 staging + read_documents vs prepare
    pack = tmp_path / "tdg_pack"
    pack.mkdir()
    htm_name = "TDG_2024-09-30_10-K_0001260221-24-000083_tdg-20240930.htm"
    (pack / htm_name).write_text("<html>10-K</html>", encoding="utf-8")
    (pack / f"{htm_name}.jsonl").write_text('{"page": 1, "text": "x"}\n', encoding="utf-8")
    (pack / "extra.txt").write_text("Notes", encoding="utf-8")
    tdg_pdf = tmp_path / "TDG_10-K.pdf"
    tdg_pdf.write_bytes(
        _make_pdf_bytes(["FORM 10-K\nFor the fiscal year ended September 30, 2024", "Page 2"])
    )
    (pack / tdg_pdf.name).write_bytes(tdg_pdf.read_bytes())

    ctx_data = json.loads((ROOT / "cases" / "cpdr-context-cutoff" / "context.json").read_text())
    ctx_path = tmp_path / "ctx.json"
    ctx_path.write_text(json.dumps(ctx_data), encoding="utf-8")

    staged_base = stage_option1_sources(
        pack, tdg_pdf, tmp_path / "staged" / "pypdf-baseline", "pypdf-baseline"
    )
    assert not (staged_base / htm_name).exists()
    assert not (staged_base / f"{htm_name}.jsonl").exists()
    assert (staged_base / tdg_pdf.name).is_file()

    staged_md = stage_option1_sources(
        pack,
        tdg_pdf,
        tmp_path / "staged" / "pypdfium2-md",
        "pypdfium2-md",
        pages=["# FORM 10-K\nFor the fiscal year ended September 30, 2024", "Page 2"],
    )
    assert not (staged_md / tdg_pdf.name).exists()
    assert (staged_md / f"{tdg_pdf.name}.jsonl").is_file()

    reading = cpos_launch.read_documents(staged_md)
    prepared = cpos_launch.prepare(
        ctx_path,
        staged_md,
        tmp_path / "prep",
        config="copilot-sol-medium",
        cap="25",
        modules=BENCHMARK_MODULES,
        prior="none",
    )
    assert reading.documents == prepared.documents
    assert any(d["kind"] == "financial_report" for d in prepared.documents)

    # 3. Priority 2 offline verification
    p2 = verify_priority2_parallel(tmp_path / "p2_out")
    assert p2["sol_medium_can_overlap"] is False
    assert p2["sol_medium_serial_verified"] is True
    assert p2["luna_xhigh_can_overlap"] is True
    assert p2["luna_xhigh_modules_at_once"] == 2
    assert p2["luna_xhigh_overlap_verified"] is True
    assert p2["width1_vs_width2_byte_identical"] is True


def _setup_live_gate_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Path, Path]:
    ctx_path = ROOT / "cases" / "cpdr-context-cutoff" / "context.json"
    sources = tmp_path / "sources"
    sources.mkdir()
    (sources / "doc.pdf").write_bytes(_make_pdf_bytes(["FORM 10-K\nSeptember 30, 2024"]))
    ruling = tmp_path / "ruling.md"
    ruling.write_text(
        "lifts: live-provider-pause\nby: user\ndate: 2026-11-28\nconfigs: copilot-luna-xhigh\n",
        encoding="utf-8",
    )
    cli_bin = tmp_path / "copilot"
    cli_bin.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    monkeypatch.setattr(adapter_mod, "LIVE_RULINGS_ROOT", tmp_path)
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "test-token-value")
    monkeypatch.setenv("COPILOT_CLI_PATH", str(cli_bin))
    return ctx_path, sources, ruling


def test_live_security_and_cap_validation_refusals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx_path, sources, ruling = _setup_live_gate_env(tmp_path, monkeypatch)

    existing_out = tmp_path / "already_exists"
    existing_out.mkdir()
    with pytest.raises(LaunchRefused, match="already exists"):
        run_live_benchmark(
            LiveOptions(ctx_path, sources, "copilot-luna-xhigh", ruling, existing_out)
        )

    with pytest.raises(LivePauseInForce):
        run_live_benchmark(
            LiveOptions(
                ctx_path, sources, "copilot-luna-xhigh", tmp_path / "missing.md", tmp_path / "o1"
            )
        )

    with pytest.raises((LaunchRefused, ValueError)):
        run_live_benchmark(LiveOptions(ctx_path, sources, "sol-medium", ruling, tmp_path / "o2"))

    for bad_cap in (Decimal(0), Decimal(-1), Decimal("NaN"), Decimal("Infinity"), Decimal(999)):
        with pytest.raises(LaunchRefused):
            run_live_benchmark(
                LiveOptions(
                    ctx_path, sources, "copilot-luna-xhigh", ruling, tmp_path / "o3", cap=bad_cap
                )
            )

    for bad_tcap in (Decimal(0), Decimal(-2), Decimal("NaN"), Decimal("Infinity")):
        with pytest.raises(LaunchRefused):
            run_live_benchmark(
                LiveOptions(
                    ctx_path,
                    sources,
                    "copilot-luna-xhigh",
                    ruling,
                    tmp_path / "o4",
                    trial_cap=bad_tcap,
                )
            )


def test_live_trial_cap_unknown_charge_and_open_hold_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx_path, sources, ruling = _setup_live_gate_env(tmp_path, monkeypatch)

    def write_unknown_charge(manifest: Path, directory: Path, **_kwargs: Any) -> Path:
        live_dir = directory / "live"
        live_dir.mkdir(parents=True, exist_ok=True)
        (live_dir / "calls.jsonl").write_text(
            json.dumps({"settled_usd": None, "cost_status": "unknown"}) + "\n", encoding="utf-8"
        )
        return manifest

    with (
        patch.object(cpos, "run_live_handoffs", side_effect=write_unknown_charge),
        pytest.raises(LaunchRefused, match="unknown charge"),
    ):
        run_live_benchmark(
            LiveOptions(
                ctx_path,
                sources,
                "copilot-luna-xhigh",
                ruling,
                tmp_path / "out_unknown",
                arms=("pypdf-baseline", "pypdfium2-md"),
                trial_cap=Decimal(5),
            )
        )

    def write_open_hold(manifest: Path, directory: Path, **_kwargs: Any) -> Path:
        live_dir = directory / "live"
        live_dir.mkdir(parents=True, exist_ok=True)
        (live_dir / "calls.jsonl").write_text(
            json.dumps({"settled_usd": "1.00", "cost_status": "billed"}) + "\n", encoding="utf-8"
        )
        budget = Budget(Decimal(5), live_dir)
        budget.reserve("call-open", Decimal("0.50"), config_id="copilot-luna-xhigh")
        return manifest

    with (
        patch.object(cpos, "run_live_handoffs", side_effect=write_open_hold),
        pytest.raises(LaunchRefused, match="unsettled reservation hold"),
    ):
        run_live_benchmark(
            LiveOptions(
                ctx_path,
                sources,
                "copilot-luna-xhigh",
                ruling,
                tmp_path / "out_hold",
                arms=("pypdf-baseline", "pypdfium2-md"),
                trial_cap=Decimal(5),
            )
        )


def test_live_trial_cap_stops_cleanly_or_passes_exact_remaining_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx_path, sources, ruling = _setup_live_gate_env(tmp_path, monkeypatch)
    monkeypatch.setattr(
        ocr_benchmark,
        "convert_pdf",
        lambda pdf, arm, **_k: ConversionResult(
            arm, str(pdf), ("FORM 10-K\nSeptember 30, 2024",), 0.01, 1, 1, (), 30, 40
        ),
    )

    launched_caps: list[tuple[str, str]] = []

    def fake_live_spend(spend: str):
        def _run(manifest: Path, directory: Path, **_kwargs: Any) -> Path:
            plan = json.loads(manifest.read_text(encoding="utf-8"))
            launched_caps.append((directory.parent.name, str(plan["provider_cap_usd"])))
            live_dir = directory / "live"
            live_dir.mkdir(parents=True, exist_ok=True)
            (live_dir / "calls.jsonl").write_text(
                json.dumps({"settled_usd": spend, "cost_status": "billed"}) + "\n",
                encoding="utf-8",
            )
            return manifest

        return _run

    # Case A: Arm 1 spends >= trial_cap -> Arm 2 must NOT launch
    with patch.object(cpos, "run_live_handoffs", side_effect=fake_live_spend("5.00")):
        res_stop = run_live_benchmark(
            LiveOptions(
                ctx_path,
                sources,
                "copilot-luna-xhigh",
                ruling,
                tmp_path / "out_stop",
                arms=("pypdf-baseline", "pypdfium2-md"),
                cap=Decimal(5),
                trial_cap=Decimal(5),
            )
        )
    assert res_stop["halted_reason"] == "trial_cap_reached"
    assert len(res_stop["arms"]) == 1
    assert launched_caps == [("pypdf-baseline", "5")]

    # Case B: Arm 1 spends 1.75 under trial_cap 5.00 -> Arm 2 gets exact remaining 3.25
    launched_caps.clear()
    with patch.object(cpos, "run_live_handoffs", side_effect=fake_live_spend("1.75")):
        res_cont = run_live_benchmark(
            LiveOptions(
                ctx_path,
                sources,
                "copilot-luna-xhigh",
                ruling,
                tmp_path / "out_cont",
                arms=("pypdf-baseline", "pypdfium2-md"),
                cap=Decimal(5),
                trial_cap=Decimal(5),
            )
        )
    assert res_cont["halted_reason"] is None
    assert len(res_cont["arms"]) == 2
    assert launched_caps == [("pypdf-baseline", "5"), ("pypdfium2-md", "3.25")]


def test_rasterize_pdf_pages_and_non_pdf_and_cli_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_path = tmp_path / "src.pdf"
    pdf_path.write_bytes(_make_pdf_bytes(["FORM 10-K\nSeptember 30, 2024", "Balance Sheet"]))
    monkeypatch.setattr(ocr_benchmark_converters.shutil, "which", lambda n: f"/usr/bin/{n}")

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        exe = Path(cmd[0]).name
        if exe == "pdftoppm":
            prefix = Path(cmd[-1])
            prefix.with_name(f"{prefix.name}-1.png").write_bytes(b"PNG")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if exe == "uv":
            Path(cmd[cmd.index("-c") + 2]).write_bytes(b"%PDF-1.4\n")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        raise AssertionError(f"unexpected cmd: {cmd}")

    monkeypatch.setattr(ocr_benchmark_converters.subprocess, "run", fake_run)
    out_pdf = ocr_benchmark_converters.rasterize_pdf_pages(
        pdf_path, [1, 2], tmp_path / "rast" / "out.pdf"
    )
    assert out_pdf.is_file()

    # Non-PDF formats with real proof workbook and synthetic docx
    import zipfile

    docx_path = tmp_path / "memo.docx"
    with zipfile.ZipFile(docx_path, "w") as zf:
        zf.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t>Credit Memo</w:t></w:r></w:p></w:body></w:document>",
        )
    xlsx_path = ROOT / "proof" / "northbridge-portfolio.xlsx"
    non_pdf = benchmark_non_pdf_formats(docx_path=docx_path, xlsx_path=xlsx_path)
    assert non_pdf["docx"]["status"] == "ok" and non_pdf["docx"]["chars"] > 0
    assert non_pdf["xlsx"]["status"] == "ok" and non_pdf["xlsx"]["page_count"] >= 1
    assert non_pdf["pptx"]["pptx_supported"] is True

    # CLI offline & compare entry points
    off_out = tmp_path / "cli_off"
    rc_off = ocr_benchmark.main(
        [
            "offline",
            "--out",
            str(off_out),
            "--tdg-pdf",
            str(pdf_path),
            "--arms",
            "pypdf-baseline",
            "--skip-ocr-stress",
            "--skip-parallel-check",
        ]
    )
    assert rc_off == 0
    assert (off_out / "offline_benchmark.json").is_file()
    assert (off_out / "offline_benchmark.md").is_file()

    run_dir = tmp_path / "cli_run"
    _write_synthetic_run(run_dir)
    cmp_out = tmp_path / "cli_cmp"
    rc_cmp = ocr_benchmark.main(["compare", "--runs", str(run_dir), "--out", str(cmp_out)])
    assert rc_cmp == 0
    assert (cmp_out / "comparison.json").is_file()
    assert (cmp_out / "comparison.md").is_file()

    # CLI live refusal returns exit code 2
    live_cli = tmp_path / "live_cli"
    live_cli.mkdir()
    ctx_path, sources, ruling = _setup_live_gate_env(live_cli, monkeypatch)
    rc_live = ocr_benchmark.main(
        [
            "live",
            "--context",
            str(ctx_path),
            "--sources",
            str(sources),
            "--config",
            "copilot-luna-xhigh",
            "--ruling",
            str(ruling),
            "--out",
            str(tmp_path / "bad_live"),
            "--cap",
            "NaN",
        ]
    )
    assert rc_live == 2


def test_converter_error_propagation_env_scrubbing_and_resolved_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_path = tmp_path / "-r"
    pdf_path.write_bytes(_make_pdf_bytes([""]))
    seen_cmds: list[list[str]] = []
    seen_envs: list[dict[str, str] | None] = []

    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "ghp_secret_tok")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-key")
    monkeypatch.setattr(ocr_benchmark_converters.shutil, "which", lambda n: f"/usr/bin/{n}")

    # 1. tesseract-ocr timeout returns error and empty pages
    def tess_timeout(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        seen_cmds.append(cmd)
        seen_envs.append(kw.get("env"))
        if Path(cmd[0]).name == "pdftoppm":
            prefix = Path(cmd[-1])
            prefix.with_name(f"{prefix.name}-1.png").write_bytes(b"PNG")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=1)

    monkeypatch.setattr(ocr_benchmark_converters.subprocess, "run", tess_timeout)
    r_tess = convert_pdf(pdf_path, "tesseract-ocr")
    assert r_tess.error is not None and r_tess.pages == ()
    assert Path(seen_cmds[0][-2]).is_absolute()
    assert seen_envs and seen_envs[0] is not None
    assert "COPILOT_GITHUB_TOKEN" not in seen_envs[0]
    assert "OPENAI_API_KEY" not in seen_envs[0]

    # 2. pdfplumber-hybrid pdftoppm timeout & TypeError on invalid pages JSON
    def ppm_timeout(cmd: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
        if Path(cmd[0]).name == "uv":
            return subprocess.CompletedProcess(
                cmd, 0, stdout=json.dumps({"pages": [""], "blank_pages": [1]}), stderr=""
            )
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=1)

    monkeypatch.setattr(ocr_benchmark_converters.subprocess, "run", ppm_timeout)
    r_ppm = convert_pdf(pdf_path, "pdfplumber-hybrid")
    assert r_ppm.error is not None and r_ppm.pages == ()

    monkeypatch.setattr(
        ocr_benchmark_converters.subprocess,
        "run",
        lambda cmd, **_: subprocess.CompletedProcess(
            cmd, 0, stdout='{"pages": "not-a-list"}', stderr=""
        ),
    )
    for arm in ("pdfplumber-hybrid", "docling-hybrid", "pypdfium2-md"):
        r_bad = convert_pdf(pdf_path, arm)
        assert r_bad.error is not None and r_bad.pages == ()


def test_pdfplumber_prose_blocks_sorts_words_before_cur_top() -> None:
    runner = (
        "import json, sys, types\n"
        "class FakeFiltered:\n"
        "    def extract_words(self, **_kw):\n"
        "        return [\n"
        "            {'text': 'bottom', 'top': 200.0, 'bottom': 210.0, 'x0': 10.0, 'x1': 50.0},\n"
        "            {'text': 'top-left', 'top': 10.0, 'bottom': 20.0, 'x0': 10.0, 'x1': 50.0},\n"
        "            {'text': 'top-right', 'top': 10.5, 'bottom': 20.5, 'x0': 60.0, 'x1': 100.0},\n"
        "        ]\n"
        "class FakeTbl:\n"
        "    bbox = (0.0, 300.0, 100.0, 350.0)\n"
        "    def extract(self, **_kw):\n"
        "        return [['H1', 'H2'], ['a', 'b']]\n"
        "class FakePage:\n"
        "    def find_tables(self, *_a): return [FakeTbl()]\n"
        "    def filter(self, _p): return FakeFiltered()\n"
        "    def extract_text(self, **_kw): return ''\n"
        "class FakePDF:\n"
        "    pages = [FakePage()]\n"
        "    def __enter__(self): return self\n"
        "    def __exit__(self, *_a): return False\n"
        "sys.modules['pdfplumber'] = types.SimpleNamespace(open=lambda _p: FakePDF())\n"
        + ocr_benchmark_converters._PDFPLUMBER_SCRIPT
    )
    proc = subprocess.run(
        [sys.executable, "-c", runner, "dummy.pdf"],
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    pages = json.loads(proc.stdout)["pages"]
    assert pages[0].splitlines()[:2] == ["top-left top-right", "bottom"]


def test_rejected_draft_not_scored_and_live_rejections_counted(tmp_path: Path) -> None:
    run_dir = tmp_path / "run_rej"
    _write_synthetic_run(run_dir)
    # Replace CP-1 accepted review with a rejected review containing the golden value
    cp1_rev = run_dir / "requests" / "CP-1" / "fp1" / "1.review.json"
    cp1_resp = run_dir / "requests" / "CP-1" / "fp1" / "1.response.md"
    cp1_resp.write_text("# CP-1\n\nRevenue was 7,940.\n", encoding="utf-8")
    cp1_rev.write_text(json.dumps({"issues": ["missing basis"]}), encoding="utf-8")

    # Add 1 live draft_rejected event + matching live/modules/dig1/1.review.json for CP-0
    (run_dir / "live" / "modules" / "dig0" / "1.review.json").write_text(
        json.dumps({"issues": ["format"]}), encoding="utf-8"
    )
    events = [
        {"at": "2026-11-28T00:00:00Z", "event": "module_started", "module": "CP-0"},
        {"at": "2026-11-28T00:00:05Z", "event": "draft_rejected", "module": "CP-0"},
        {"at": "2026-11-28T00:00:10Z", "event": "module_accepted", "module": "CP-0"},
    ]
    (run_dir / "events.jsonl").write_text(
        "\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8"
    )

    tel = parse_run_telemetry(run_dir)
    assert tel["modules"]["CP-0"]["rejected_drafts"] == 1
    assert tel["modules"]["CP-1"]["accepted"] is False
    assert tel["modules"]["CP-1"]["handoff_words"] == 0
    assert tel["modules"]["CP-1"]["handoff_bytes"] == 0

    mod_gold = tmp_path / "mg.json"
    mod_gold.write_text(
        json.dumps(
            {"facts": [{"fact_id": "r1", "module": "CP-1", "status": "known", "value": 7940}]}
        ),
        encoding="utf-8",
    )
    score = score_run_against_module_golden(run_dir, mod_gold)
    assert score["in_scope_matched"] == 0
    checks = run_repo_checks_on_handoffs(run_dir, ("CP-0", "CP-1"))
    assert "CP-1" not in checks["method_script_summary"]


def test_numeric_matcher_boundaries_and_caesars_partial_map(tmp_path: Path) -> None:
    assert not _value_matches_text(500, "Net income was - 500.")
    assert not _value_matches_text(500, "Loss was -$ 500.")
    assert not _value_matches_text(500, "Loss was ($ 500).")
    assert not _value_matches_text(-19, "Impact of COVID-19 on operations.")
    assert not _value_matches_text(-842, "Adopted ASC-842 leases.")
    assert not _value_matches_text("10%", "See Note 10 for details.")
    assert not _value_matches_text("-$5", "Costs were -$500.")
    assert _value_matches_text("$(450)", "Loss was ($450).")
    assert _value_matches_text("-$ 6,290", "Loss was - $6,290.")
    assert _value_matches_text("(5)%", "Margin fell (5)%.")
    assert _value_matches_text("−5", "Decline of -5.")
    assert _value_matches_text("10%", "Growth was 10.0% YoY.")

    czr_gold = tmp_path / "czr.json"
    czr_gold.write_text(
        json.dumps(
            [
                {
                    "source_id": "czr-fy2025-10k",
                    "locator": "page:5",
                    "rows": [
                        {"label": "Net revenues", "raw_values": ["11,200"]},
                        {"label": "Adjusted EBITDA", "raw_values": ["3,900"]},
                    ],
                }
            ]
        ),
        encoding="utf-8",
    )
    partial_pages = ["p1", "p2", "p3", "p4", "Net revenues 11,200", "p6"]
    partial = score_extraction_against_caesars_golden(partial_pages, czr_gold)
    assert partial["matched_page_map"] == {"page:5": 5}

    tagged_pages = [
        "Cover 1",
        "Cover 2",
        "Cover 3",
        "[Relevant Page Map for czr.pdf]",
        "[Original PDF page 5 of 10]\nNet revenues 11,200\nAdjusted EBITDA 3,900",
    ]
    tagged = score_extraction_against_caesars_golden(tagged_pages, czr_gold)
    assert tagged["exact_page_matched_lines"] == 2
    assert tagged["matched_page_map"] == {"page:5": 5}


def test_trial_cap_events_readonly_and_live_guards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx_path, sources, ruling = _setup_live_gate_env(tmp_path, monkeypatch)
    monkeypatch.setattr(
        ocr_benchmark,
        "convert_pdf",
        lambda pdf, arm, **_k: ConversionResult(
            arm, str(pdf), ("FORM 10-K\nSeptember 30, 2024",), 0.01, 1, 1, (), 30, 40
        ),
    )

    # Read-only snapshot check must NOT create owner-run-audit directory
    def run_no_audit(manifest: Path, directory: Path, **_kw: Any) -> Path:
        live_dir = directory / "live"
        live_dir.mkdir(parents=True, exist_ok=True)
        (live_dir / "calls.jsonl").write_text(
            json.dumps({"settled_usd": "1.00", "cost_status": "billed"}) + "\n", encoding="utf-8"
        )
        return manifest

    seen_cutoffs: list[date | None] = []

    def capture_cutoff(manifest: Path, directory: Path, **kw: Any) -> Path:
        seen_cutoffs.append(kw.get("lookup_cutoff"))
        return run_no_audit(manifest, directory)

    with patch.object(cpos, "run_live_handoffs", side_effect=capture_cutoff):
        res = run_live_benchmark(
            LiveOptions(
                ctx_path,
                sources,
                "copilot-luna-xhigh",
                ruling,
                tmp_path / "out_ro",
                arms=("pypdf-baseline", "pypdfium2-md"),
                cap=Decimal(5),
                trial_cap=Decimal(5),
            )
        )
    assert not (Path(res["arms"][0]["run_dir"]) / "live" / "owner-run-audit").exists()
    assert seen_cutoffs and all(isinstance(c, date) for c in seen_cutoffs)

    # Unmatched context_compaction_started fails closed
    def run_unmatched_compact(manifest: Path, directory: Path, **_kw: Any) -> Path:
        run_no_audit(manifest, directory)
        (directory / "events.jsonl").write_text(
            json.dumps({"event": "context_compaction_started", "module": "CP-0"}) + "\n",
            encoding="utf-8",
        )
        return manifest

    with (
        patch.object(cpos, "run_live_handoffs", side_effect=run_unmatched_compact),
        pytest.raises(LaunchRefused, match="uncharged compaction"),
    ):
        run_live_benchmark(
            LiveOptions(
                ctx_path,
                sources,
                "copilot-luna-xhigh",
                ruling,
                tmp_path / "out_unmatched",
                arms=("pypdf-baseline", "pypdfium2-md"),
                trial_cap=Decimal(5),
            )
        )

    # Corrupt events.jsonl fails closed
    def run_bad_events(manifest: Path, directory: Path, **_kw: Any) -> Path:
        run_no_audit(manifest, directory)
        (directory / "events.jsonl").write_text("{corrupt\n", encoding="utf-8")
        return manifest

    with (
        patch.object(cpos, "run_live_handoffs", side_effect=run_bad_events),
        pytest.raises(LaunchRefused, match="invalid JSON"),
    ):
        run_live_benchmark(
            LiveOptions(
                ctx_path,
                sources,
                "copilot-luna-xhigh",
                ruling,
                tmp_path / "out_bad_ev",
                arms=("pypdf-baseline", "pypdfium2-md"),
                trial_cap=Decimal(5),
            )
        )

    # Dangling symlink, unknown arm, duplicate arms, and non-decimal CLI --cap
    dangling = tmp_path / "dangling_out"
    dangling.symlink_to(tmp_path / "nonexistent_target")
    with pytest.raises(LaunchRefused, match="symlink"):
        run_live_benchmark(LiveOptions(ctx_path, sources, "copilot-luna-xhigh", ruling, dangling))
    with pytest.raises(LaunchRefused, match="unknown --arms"):
        run_live_benchmark(
            LiveOptions(
                ctx_path, sources, "copilot-luna-xhigh", ruling, tmp_path / "bad_arm", arms=("x",)
            )
        )
    with pytest.raises(LaunchRefused, match="unique"):
        run_live_benchmark(
            LiveOptions(
                ctx_path,
                sources,
                "copilot-luna-xhigh",
                ruling,
                tmp_path / "dup_arm",
                arms=("pypdf-baseline", "pypdf-baseline"),
            )
        )
    with pytest.raises(SystemExit) as exc_info:
        ocr_benchmark.main(
            [
                "live",
                "--context",
                str(ctx_path),
                "--sources",
                str(sources),
                "--config",
                "copilot-luna-xhigh",
                "--ruling",
                str(ruling),
                "--out",
                str(tmp_path / "bad_cli_cap"),
                "--cap",
                "not-a-number",
            ]
        )
    assert exc_info.value.code == 2


def test_ocr_relevant_text_arm_filtering_golden_and_option1_parity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert "ocr-relevant-text" in CONVERTER_ARMS
    raw_pages = [
        "FORM 10-K\nFor the fiscal year ended September 30, 2024",
        "Table of Contents\nItem 1 Business",
        "Forward-Looking Statements",
        "CONSOLIDATED STATEMENTS OF OPERATIONS\nNet sales 7,940\nInterest expense (1,200)",
        "Note 8. Long-Term Debt and Credit Agreement\nTerm Loan B maturity 2028\nLeverage ratio",
        "POWER OF ATTORNEY\nPursuant to the requirements of Section 13 of the Exchange Act",
        "EXHIBIT INDEX\nItem 15 Exhibits and Financial Statement Schedules",
        "Stock-Based Compensation\nRestricted stock units granted under equity plan",
        "",
    ]
    filtered, kept, reduction = filter_relevant_pages(raw_pages, source_name="tdg.pdf")
    assert kept == (1, 2, 3, 4, 5)
    assert reduction > 0.0
    assert filtered[:3] == tuple(raw_pages[:3])
    assert "[Relevant Page Map for tdg.pdf]" in filtered[3]
    assert filtered[4].startswith("[Original PDF page 4 of 9]\n")
    assert filtered[5].startswith("[Original PDF page 5 of 9]\n")

    pdf_path = tmp_path / "TDG_10-K.pdf"
    pdf_path.write_bytes(_make_pdf_bytes(raw_pages))
    monkeypatch.setattr(ocr_benchmark_converters.shutil, "which", lambda n: f"/usr/bin/{n}")
    monkeypatch.setattr(
        ocr_benchmark_converters.subprocess,
        "run",
        lambda cmd, **_: subprocess.CompletedProcess(
            cmd, 0, stdout=json.dumps({"pages": raw_pages, "blank_pages": []}), stderr=""
        ),
    )
    res = convert_pdf(pdf_path, "ocr-relevant-text")
    assert res.error is None
    assert res.source_page_count == 9
    assert res.kept_pages == (1, 2, 3, 4, 5)
    assert res.char_reduction_pct > 0.0

    # Option-1 read_documents vs prepare parity
    pack = tmp_path / "pack"
    pack.mkdir()
    (pack / "notes.txt").write_text("Background", encoding="utf-8")
    staged = stage_option1_sources(
        pack, pdf_path, tmp_path / "staged" / "ocr-relevant-text", "ocr-relevant-text", res.pages
    )
    ctx_data = json.loads((ROOT / "cases" / "cpdr-context-cutoff" / "context.json").read_text())
    ctx_path = tmp_path / "ctx.json"
    ctx_path.write_text(json.dumps(ctx_data), encoding="utf-8")
    reading = cpos_launch.read_documents(staged)
    prepared = cpos_launch.prepare(
        ctx_path,
        staged,
        tmp_path / "prep",
        config="copilot-luna-xhigh",
        cap="25",
        modules=BENCHMARK_MODULES,
        prior="none",
    )
    assert reading.documents == prepared.documents
    assert any(d["kind"] == "financial_report" for d in prepared.documents)

    # Offline benchmark summary records pairing + relevant_text_summary
    fin_gold = tmp_path / "fin_gold.json"
    fin_gold.write_text(
        json.dumps(
            {
                "facts": [
                    {"fact_id": "sales", "period_id": "FY2024", "status": "known", "value": 7940},
                    {"fact_id": "int", "period_id": "FY2024", "status": "known", "value": -1200},
                ]
            }
        ),
        encoding="utf-8",
    )
    off = run_offline_benchmark(
        OfflineConfig(
            out=tmp_path / "off_rel",
            tdg_pdf=pdf_path,
            tdg_financial_gold=fin_gold,
            arms=("ocr-relevant-text",),
            skip_ocr_stress=True,
        )
    )
    assert off["phase2"]["tdg"][0]["financial_gold"]["full_doc_matched"] == 2
    assert off["relevant_text_summary"]["arm"] == "ocr-relevant-text"
    assert off["priority2"]["fast_text_llm_pairing"]["config"] == "copilot-luna-xhigh"
    assert (tmp_path / "off_rel" / "offline_benchmark.md").is_file()


def test_polish_annual_report_classify_case_collision_tilde_out_and_corrupt_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (
        ocr_benchmark_compare._classify_10k_source("TDG_FY2024_annual-report_SEC-PDF_123.pdf.jsonl")
        == "pdf"
    )

    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    (sources_dir / "doc.PDF").write_bytes(_make_pdf_bytes(["Page 1"]))
    (sources_dir / "doc.pdf.jsonl").write_text('{"page": 1, "text": "x"}\n', encoding="utf-8")
    monkeypatch.setattr(
        ocr_benchmark,
        "convert_pdf",
        lambda pdf, arm, **_k: ConversionResult(arm, str(pdf), ("Page 1",), 0.01, 1, 1, (), 6, 6),
    )
    with pytest.raises(LaunchRefused, match="collision"):
        ocr_benchmark._stage_live_sources(sources_dir, tmp_path / "staged", "pypdfium2-md")

    home_dir = tmp_path / "home"
    home_dir.mkdir()
    monkeypatch.setenv("HOME", str(home_dir))
    pack = tmp_path / "pack"
    pack.mkdir()
    (pack / "notes.txt").write_text("Background", encoding="utf-8")
    tdg_pdf = tmp_path / "TDG_10-K.pdf"
    tdg_pdf.write_bytes(_make_pdf_bytes(["FORM 10-K\nNet sales 100"]))
    ctx_data = json.loads((ROOT / "cases" / "cpdr-context-cutoff" / "context.json").read_text())
    ctx_path = tmp_path / "ctx.json"
    ctx_path.write_text(json.dumps(ctx_data), encoding="utf-8")
    off = run_offline_benchmark(
        OfflineConfig(
            out=Path("~/off_tilde"),
            tdg_pdf=tdg_pdf,
            tdg_pack=pack,
            tdg_context=ctx_path,
            arms=("pypdf-baseline",),
            skip_ocr_stress=True,
            skip_parallel_check=True,
        )
    )
    assert off["phase3_staging"]["skipped"] is False
    expanded_out = home_dir.resolve() / "off_tilde"
    assert (expanded_out / "offline_benchmark.json").is_file()
    assert (expanded_out / "staged" / "pypdf-baseline" / "sources").is_dir()
    assert (expanded_out / "prepared" / "pypdf-baseline").is_dir()

    bad_arm_dir = tmp_path / "bad_arm_dir"
    bad_arm_dir.mkdir()
    (bad_arm_dir / "events.jsonl").write_text(
        json.dumps({"event": "compaction_charge_late", "module": ["CP-0"], "usd": "0.01"}) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(LaunchRefused, match="invalid compaction event"):
        ocr_benchmark._inspect_prior_arm_spend(bad_arm_dir)


def test_m1_all_blank_pages_filter_relevant_pages_and_refuse_scanned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    blank_pages = ["", "  \n", "\t", "", ""]
    filtered, kept, reduction = filter_relevant_pages(blank_pages, source_name="scanned.pdf")
    assert filtered == tuple(blank_pages)
    assert kept == ()
    assert reduction == 0.0
    assert not any("[Relevant Page Map" in p for p in filtered)

    pdf_path = tmp_path / "scanned.pdf"
    pdf_path.write_bytes(_make_pdf_bytes(blank_pages))
    monkeypatch.setattr(ocr_benchmark_converters.shutil, "which", lambda n: f"/usr/bin/{n}")
    monkeypatch.setattr(
        ocr_benchmark_converters.subprocess,
        "run",
        lambda cmd, **_: subprocess.CompletedProcess(
            cmd, 0, stdout=json.dumps({"pages": blank_pages, "blank_pages": []}), stderr=""
        ),
    )
    res = convert_pdf(pdf_path, "ocr-relevant-text")
    assert res.error is None
    assert res.non_empty_pages == 0
    assert res.kept_pages == ()

    staged = tmp_path / "staged"
    staged.mkdir()
    (staged / "scanned.pdf.jsonl").write_bytes(pages_to_jsonl(res.pages))
    with pytest.raises(LaunchRefused, match="scanned image"):
        cpos_launch.read_documents(staged)


def test_m2_stage_live_sources_mirrors_cpos_launch_ignore_rules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    (sources_dir / "valid.pdf").write_bytes(_make_pdf_bytes(["FORM 10-K\nSeptember 30, 2024"]))
    (sources_dir / "~$lock.pdf").write_bytes(b"office-lock")
    (sources_dir / "_hidden.pdf").write_bytes(b"underscore-prefixed")
    (sources_dir / "_private").mkdir()
    (sources_dir / "_private" / "nested.pdf").write_bytes(b"nested-underscore")
    (sources_dir / "slides.pptx").write_bytes(b"valid-pptx-bytes")
    (sources_dir / "legacy.ppt").write_bytes(b"unsupported-suffix")

    seen_converted: list[str] = []

    def fake_convert(pdf: Path, arm: str, **_k: Any) -> ConversionResult:
        seen_converted.append(pdf.name)
        return ConversionResult(
            arm, str(pdf), ("FORM 10-K\nSeptember 30, 2024",), 0.01, 1, 1, (), 30, 40
        )

    monkeypatch.setattr(ocr_benchmark, "convert_pdf", fake_convert)

    staged_base = ocr_benchmark._stage_live_sources(
        sources_dir, tmp_path / "staged_base", "pypdf-baseline"
    )
    assert sorted(
        p.relative_to(staged_base).as_posix() for p in staged_base.rglob("*") if p.is_file()
    ) == ["slides.pptx", "valid.pdf"]
    assert seen_converted == []

    staged_md = ocr_benchmark._stage_live_sources(
        sources_dir, tmp_path / "staged_md", "pypdfium2-md"
    )
    assert sorted(
        p.relative_to(staged_md).as_posix() for p in staged_md.rglob("*") if p.is_file()
    ) == ["slides.pptx", "valid.pdf.jsonl"]
    assert seen_converted == ["valid.pdf"]


def test_m3_live_trial_cap_insufficient_for_hold_halts_cleanly_on_arm2_plus(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx_path, sources, _ = _setup_live_gate_env(tmp_path, monkeypatch)
    ruling = tmp_path / "ruling_sol.md"
    ruling.write_text(
        "lifts: live-provider-pause\nby: user\ndate: 2026-11-28\nconfigs: copilot-sol-medium\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        ocr_benchmark,
        "convert_pdf",
        lambda pdf, arm, **_k: ConversionResult(
            arm, str(pdf), ("FORM 10-K\nSeptember 30, 2024",), 0.01, 1, 1, (), 30, 40
        ),
    )

    def spend_22(manifest: Path, directory: Path, **_kwargs: Any) -> Path:
        live_dir = directory / "live"
        live_dir.mkdir(parents=True, exist_ok=True)
        (live_dir / "calls.jsonl").write_text(
            json.dumps({"settled_usd": "22.00", "cost_status": "billed"}) + "\n",
            encoding="utf-8",
        )
        return manifest

    # Arm 1 spends $22.00 of $25.00 trial_cap -> remaining $3.00 < sol-medium single-call hold
    out_dir = tmp_path / "out_hold_halt"
    with patch.object(cpos, "run_live_handoffs", side_effect=spend_22):
        rc = ocr_benchmark.main(
            [
                "live",
                "--context",
                str(ctx_path),
                "--sources",
                str(sources),
                "--config",
                "copilot-sol-medium",
                "--ruling",
                str(ruling),
                "--out",
                str(out_dir),
                "--arms",
                "pypdf-baseline",
                "pypdfium2-md",
                "--trial-cap",
                "25",
            ]
        )
    assert rc == 0
    summary = json.loads((out_dir / "live_benchmark.json").read_text(encoding="utf-8"))
    assert summary["halted_reason"] == "trial_cap_insufficient_for_hold"
    assert len(summary["arms"]) == 1
    assert summary["arms"][0]["arm"] == "pypdf-baseline"

    # Arm 1 itself with cap=$3.00 still propagates LaunchRefused
    with pytest.raises(LaunchRefused, match="call holds up to USD"):
        run_live_benchmark(
            LiveOptions(
                ctx_path,
                sources,
                "copilot-sol-medium",
                ruling,
                tmp_path / "out_arm1_fail",
                arms=("pypdf-baseline",),
                cap=Decimal(3),
            )
        )


def test_low1_low2_low3_regressions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Low 1: None cells in raw_values are not coerced to literal "None"
    czr_gold = tmp_path / "czr_none.json"
    czr_gold.write_text(
        json.dumps(
            [
                {
                    "source_id": "czr-fy2025-10k",
                    "locator": "page:1",
                    "rows": [{"label": "Net revenues", "raw_values": ["11,200", None]}],
                }
            ]
        ),
        encoding="utf-8",
    )
    score = score_extraction_against_caesars_golden(["Net revenues 11,200"], czr_gold)
    assert score["exact_page_matched_lines"] == 1

    # Low 2: linear O(N) token-based _split_table_cells without regex backtracking
    assert ocr_benchmark_converters._split_table_cells("Net revenues 1,200 1,100") == [
        "Net revenues",
        "1,200",
        "1,100",
    ]
    assert ocr_benchmark_converters._split_table_cells("2024 100 200") == ["2024", "100", "200"]
    assert ocr_benchmark_converters._split_table_cells("100 200") is None
    long_non_row = "Item" + " 100" * 500 + " end"
    assert ocr_benchmark_converters._split_table_cells(long_non_row) is None

    # Low 3: KeyError and TypeError from PdfReader return error ConversionResult cleanly
    pdf_path = tmp_path / "corrupt.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n")
    for exc in (KeyError("missing"), TypeError("bad xref")):
        monkeypatch.setattr(
            ocr_benchmark_converters,
            "PdfReader",
            lambda *_a, _e=exc, **_k: (_ for _ in ()).throw(_e),
        )
        res = convert_pdf(pdf_path, "pypdf-baseline")
        assert res.error is not None and res.pages == ()


def test_direct_http_testing_opt_in_for_live_benchmark(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx_path, sources, _ = _setup_live_gate_env(tmp_path, monkeypatch)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    no_grant = tmp_path / "no_grant.md"
    no_grant.write_text(
        "lifts: live-provider-pause\nby: user\ndate: 2026-11-29\nconfigs: sol-medium\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="require a Copilot configuration"):
        run_live_benchmark(
            LiveOptions(
                ctx_path,
                sources,
                "sol-medium",
                no_grant,
                tmp_path / "out_no_grant",
                arms=("pypdf-baseline",),
            )
        )

    granted = tmp_path / "direct_http.md"
    granted.write_text(
        "lifts: live-provider-pause\nby: user\ndate: 2026-11-29\n"
        "configs: deepseek-max direct-http-testing\n",
        encoding="utf-8",
    )
    with pytest.raises(LaunchRefused, match="OPENROUTER_API_KEY"):
        run_live_benchmark(
            LiveOptions(
                ctx_path,
                sources,
                "deepseek-max",
                granted,
                tmp_path / "out_missing_key",
                arms=("pypdf-baseline",),
            )
        )

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-fake-0123")
    seen_configs: list[str] = []

    def fake_live(manifest: Path, directory: Path, **kwargs: Any) -> Path:
        seen_configs.append(str(kwargs.get("config")))
        live_dir = directory / "live"
        live_dir.mkdir(parents=True, exist_ok=True)
        (live_dir / "calls.jsonl").write_text(
            json.dumps({"settled_usd": "0.25", "cost_status": "billed"}) + "\n",
            encoding="utf-8",
        )
        return manifest

    with patch.object(cpos, "run_live_handoffs", side_effect=fake_live):
        res = run_live_benchmark(
            LiveOptions(
                ctx_path,
                sources,
                "deepseek-max",
                granted,
                tmp_path / "out_direct_ok",
                arms=("pypdf-baseline",),
                cap=Decimal(5),
                trial_cap=Decimal(5),
            )
        )
    assert seen_configs == ["deepseek-max"]
    assert res["arms"][0]["arm"] == "pypdf-baseline"


def test_direct_http_route_and_adapter_hardening(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow.model.adapter import LiveAdapter
    from deploy_workflow.model.copilot_adapter import CopilotAdapter
    from deploy_workflow.model.transport import https_transport
    from deploy_workflow.model.turn import ModelSpec

    ctx_path, sources, _ = _setup_live_gate_env(tmp_path, monkeypatch)
    granted = tmp_path / "direct_http.md"
    granted.write_text(
        "lifts: live-provider-pause\nby: user\ndate: 2026-11-29\n"
        "configs: deepseek-max direct-http-testing\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="require a Copilot configuration"):
        cpos._require_live_route("sol-medium", granted, rulings_root=tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-test-fake-0123")
    with pytest.raises((ValueError, LivePauseInForce)):
        run_live_benchmark(
            LiveOptions(
                ctx_path,
                sources,
                "sol-medium",
                granted,
                tmp_path / "out_wrong_cfg",
                arms=("pypdf-baseline",),
            )
        )

    rulings_dir = tmp_path / "rulings_root"
    rulings_dir.mkdir()
    monkeypatch.setattr(adapter_mod, "LIVE_RULINGS_ROOT", rulings_dir)
    outside_root = tmp_path / "outside_rulings"
    outside_root.mkdir()
    outside_ruling = outside_root / "outside.md"
    outside_ruling.write_text(
        "lifts: live-provider-pause\nby: user\ndate: 2026-11-29\n"
        "configs: sol-medium direct-http-testing\n",
        encoding="utf-8",
    )
    sol_spec = ModelSpec("sol-medium", "openai", "gpt-6.1-sol", "medium")
    with pytest.raises(ValueError, match="CopilotAdapter requires a Copilot configuration"):
        CopilotAdapter(sol_spec, outside_ruling, environ={}, rulings_root=outside_root)

    def _attempt_set(obj: object, attr: str, value: object) -> None:
        setattr(obj, attr, value)

    la_outside = LiveAdapter(
        sol_spec,
        outside_ruling,
        transport=https_transport,
        environ={},
        rulings_root=outside_root,
    )
    with pytest.raises(AttributeError):
        _attempt_set(la_outside, "config_id", "copilot-sol-medium")

    prepared = cpos_launch.prepare(
        ctx_path,
        sources,
        tmp_path / "prep_guard",
        config="sol-medium",
        cap="25",
        prior="none",
    )
    chk = cpos_launch.checker(prepared.layout)
    ex_outside = handoff.HandoffExecutor(
        tmp_path / "run_outside/live",
        adapter=la_outside,
        cap_usd=Decimal(25),
        check=chk,
    )
    with pytest.raises(AttributeError):
        _attempt_set(ex_outside, "adapter", la_outside)
    with pytest.raises(ValueError, match="require a Copilot configuration"):
        cpos.run_handoffs(
            prepared.manifest, tmp_path / "run_outside", execute=ex_outside, check=chk
        )

    class SubAdapter(LiveAdapter):
        def __init__(self) -> None:
            self._model = sol_spec

        @property
        def ruling(self) -> Path | None:
            return granted

    ex_sub = handoff.HandoffExecutor(
        tmp_path / "run_sub/live",
        adapter=SubAdapter(),
        cap_usd=Decimal(25),
        check=chk,
    )
    with pytest.raises(ValueError, match="cpos_execution_mode"):
        cpos.run_handoffs(prepared.manifest, tmp_path / "run_sub", execute=ex_sub, check=chk)


def test_caesars_golden_matches_unicode_dashes_and_curly_quotes(tmp_path: Path) -> None:
    golden = tmp_path / "caesars_unicode.json"
    golden.write_text(
        json.dumps(
            [
                {
                    "source_id": "czr-fy2025-10k",
                    "locator": "page 1",
                    "rows": [
                        {
                            "label": "Total stockholders\u2019 equity",
                            "raw_values": ["\u2014", "\u2014"],
                        },
                        {
                            "label": "\u201cAdjusted\u201d EBITDA",
                            "raw_values": ["\u2013"],
                        },
                    ],
                }
            ]
        ),
        encoding="utf-8",
    )
    pages = ['| Total stockholders\' equity | - | - |\n| "Adjusted" EBITDA | - |']
    res = score_extraction_against_caesars_golden(pages, golden)
    assert res["lines_total"] == 2
    assert res["exact_page_matched_lines"] == 2
    assert res["exact_page_recall"] == 1.0


def test_statement_keywords_and_locate_tdg_statement_pages(tmp_path: Path) -> None:
    pages = [
        (
            "Table of Contents\nConsolidated Statements of Income ..... 106\n"
            "Consolidated Statements of Cash Flows ..... 109"
        ),
        (
            "Report of Independent Registered Public Accounting Firm\n"
            "We have audited the accompanying consolidated balance sheets as of September 30, 2024 "
            "and consolidated statements of income."
        ),
        (
            "CONSOLIDATED STATEMENTS OF INCOME\n(in millions)\nFor the fiscal year ended "
            "September 30, 2024\nNet sales $7,940"
        ),
        (
            "CONSOLIDATED STATEMENTS OF CASH FLOWS\n(in millions)\nSeptember 30, 2024\n"
            "Operating cash flow $2,045"
        ),
        "RECONCILIATION OF NET INCOME TO EBITDA\n(in millions)\nSeptember 30, 2024\nEBITDA $4,173",
        (
            "RECONCILIATION OF NET CASH PROVIDED BY OPERATING ACTIVITIES TO EBITDA\n"
            "(in millions)\nSeptember 30, 2024\nAdjusted EBITDA $4,173"
        ),
        "See Consolidated Statements of Income in Item 8.",
    ]
    assert ocr_benchmark._locate_tdg_statement_pages(pages) == [3, 4, 5, 6]

    many_pages = [
        f"CONSOLIDATED BALANCE SHEETS\n(in millions)\nSeptember 30, 2024\nCash ${idx}00"
        for idx in range(1, 15)
    ]
    assert len(ocr_benchmark._locate_tdg_statement_pages(many_pages)) == 10

    fin_gold = tmp_path / "tdg_income_gold.json"
    fin_gold.write_text(
        json.dumps(
            {
                "facts": [
                    {
                        "fact_id": "f-inc",
                        "period_id": "FY2024",
                        "status": "known",
                        "value": 7940,
                    },
                    {
                        "fact_id": "f-cf",
                        "period_id": "FY2024",
                        "status": "known",
                        "value": 2045,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    score = score_extraction_against_tdg_financial_gold(
        [
            "Cover Page",
            "Consolidated Statements of Income\nNet sales 7,940",
            "Consolidated Statements of Cash Flows\nOperating cash flow 2,045",
        ],
        fin_gold,
    )
    assert score["statement_pages"] == [2, 3]
    assert score["statement_page_matched"] == 2
    assert score["statement_page_recall"] == 1.0


def test_locate_tdg_statement_pages_retains_dot_leader_tables_and_excludes_index() -> None:
    pages = [
        (
            "TABLE OF CONTENTS\n"
            "Consolidated Statements of Income .............................. 106\n"
            "Consolidated Statements of Cash Flows .......................... 109"
        ),
        (
            "INDEX TO CONSOLIDATED FINANCIAL STATEMENTS\n"
            "Consolidated Balance Sheets as of September 30, 2024 ........... 105\n"
            "Consolidated Statements of Income .............................. 106\n"
            "Consolidated Statements of Cash Flows .......................... 109"
        ),
        (
            "Report of Independent Registered Public Accounting Firm\n"
            "We have audited the accompanying consolidated balance sheets as of September 30, 2024 "
            "and consolidated statements of income."
        ),
        (
            "The following table sets forth a reconciliation of net income to EBITDA and EBITDA "
            "As Defined (in millions):\nFiscal Years Ended September 30, 2024\n"
            "Net Income ..................................................... $1,715\n"
            "EBITDA As Defined .............................................. $4,173"
        ),
        (
            "The following table sets forth a reconciliation of net cash provided by operating "
            "activities to EBITDA (in millions):\nFiscal Years Ended September 30, 2024\n"
            "Net cash provided by operating activities ........................ $2,045"
        ),
        (
            "TRANSDIGM GROUP INCORPORATED\nCONSOLIDATED BALANCE SHEETS\n"
            "AS OF SEPTEMBER 30, 2024 AND 2023\n(Amounts in millions)\n"
            "Cash and cash equivalents ....................................... $6,261"
        ),
        (
            "TRANSDIGM GROUP INCORPORATED\nCONSOLIDATED STATEMENTS OF INCOME\n"
            "(Amounts in millions)\nFiscal Years Ended September 30, 2024\n"
            "NET SALES ...................................................... $7,940"
        ),
        (
            "TRANSDIGM GROUP INCORPORATED\nCONSOLIDATED STATEMENTS OF CASH FLOWS\n"
            "(Amounts in millions)\nFiscal Years Ended September 30, 2024\n"
            "Net income ..................................................... $1,715"
        ),
        "See Consolidated Statements of Income in Item 8.",
    ]
    assert ocr_benchmark._locate_tdg_statement_pages(pages) == [4, 5, 6, 7, 8]


def test_compact_markdown_tables_and_docling_hybrid_no_ocr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    padded = (
        "# Balance Sheet\n\n"
        "|  Line Item                  |   FY2024 |   FY2023 |\n"
        "|:----------------------------|---------:|:--------:|\n"
        "|  Total stockholders' equity |  -       |  -       |\n"
        "|  Escaped \\| pipe            |  100     |  200     |\n"
        "Prose with | pipe stays untouched.\n"
    )
    compacted = ocr_benchmark_converters._compact_markdown_tables(padded)
    assert compacted == (
        "# Balance Sheet\n\n"
        "| Line Item | FY2024 | FY2023 |\n"
        "| :--- | ---: | :---: |\n"
        "| Total stockholders' equity | - | - |\n"
        "| Escaped \\| pipe | 100 | 200 |\n"
        "Prose with | pipe stays untouched.\n"
    )

    pdf_path = tmp_path / "doc.pdf"
    pdf_path.write_bytes(_make_pdf_bytes(["P1"]))
    monkeypatch.setattr(ocr_benchmark_converters.shutil, "which", lambda n: f"/usr/bin/{n}")
    monkeypatch.setattr(
        ocr_benchmark_converters.subprocess,
        "run",
        lambda cmd, **_: subprocess.CompletedProcess(
            cmd,
            0,
            stdout=json.dumps({"pages": [padded], "ocr_pages": []}),
            stderr="",
        ),
    )
    res = convert_pdf(pdf_path, "docling-hybrid")
    assert res.pages == (compacted,)
    assert "do_ocr=is_ocr" in ocr_benchmark_converters._DOCLING_SCRIPT
    assert "x_tolerance=1.5" in ocr_benchmark_converters._PDFPLUMBER_SCRIPT
    assert '"text_x_tolerance": 1.5' in ocr_benchmark_converters._PDFPLUMBER_SCRIPT


def test_offline_cli_accepts_pptx_flag(tmp_path: Path) -> None:
    pptx_path = tmp_path / "issuer_deck.pptx"
    pptx_path.write_bytes(_make_pptx_bytes([("Issuer Presentation $500M", False)]))
    out_dir = tmp_path / "off_pptx"
    rc = ocr_benchmark.main(
        [
            "offline",
            "--out",
            str(out_dir),
            "--pptx",
            str(pptx_path),
            "--skip-ocr-stress",
            "--skip-parallel-check",
        ]
    )
    assert rc == 0
    report = json.loads((out_dir / "offline_benchmark.json").read_text(encoding="utf-8"))
    pptx_rep = report["phase2"]["non_pdf"]["pptx"]
    assert pptx_rep["status"] == "ok"
    assert pptx_rep["pptx_supported"] is True
    assert pptx_rep["slide_count"] == 1
    assert pptx_rep["chars"] > 0
