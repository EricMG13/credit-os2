"""Tesseract's second reading of every PDF page (D1119): a record beside the pack, never content."""

from __future__ import annotations

import json
import shutil
import subprocess
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from deploy_vii import preparation, second_reading
from deploy_vii.contracts import Run
from deploy_vii.preparation import PreparationRequest, SourceRequest
from deploy_vii.second_reading import SECOND_READING_FILE, Limits
from tests.test_pdf_text import _blank_image_pdf, _make_pdf, _text_stream

PARSED = "Revenue 1,003.0 EBITDA margin 60.45% in 2025"


def _pack(tmp_path: Path, raw: bytes) -> Path:
    root = tmp_path / "in"
    root.mkdir(parents=True)
    (root / "report.pdf").write_bytes(raw)
    request = PreparationRequest(
        run=Run(
            run_id="second-reading",
            issuer_id="issuer",
            issuer_name="Synthetic issuer",
            as_of=date(2026, 12, 15),
            case_kind="synthetic",
        ),
        sources=(
            SourceRequest(source_id="report", path="report.pdf", media_type="application/pdf"),
        ),
    )
    destination = tmp_path / "pack"
    preparation.prepare(request, root, destination)
    return destination


def _record(destination: Path, limits: Limits | None = None) -> dict:
    before = {name: (destination / name).read_bytes() for name in ("pack.json", "complete.json")}
    second_reading.write(destination, limits)
    # The pack, its hash and the parser's text are untouched; the pack still loads.
    assert {name: (destination / name).read_bytes() for name in before} == before
    preparation.load_pack(destination)
    found = json.loads((destination / SECOND_READING_FILE).read_text(encoding="utf-8"))
    assert found["pack_sha256"] == json.loads(before["complete.json"])["pack_sha256"]
    return found["sources"][0]


def _ocr(monkeypatch: pytest.MonkeyPatch, pages: dict[int, str | Exception]) -> None:
    def ocr_page(source: Path, number: int, dpi: int) -> str:
        found = pages[number]
        if isinstance(found, Exception):
            raise found
        return found

    monkeypatch.setattr(second_reading.shutil, "which", lambda cmd: f"/usr/bin/{cmd}")
    monkeypatch.setattr(preparation, "_tesseract_version", lambda: "5.5.0")
    monkeypatch.setattr(preparation, "_ocr_page", ocr_page)


def test_figures_counts_each_occurrence_without_thousands_commas() -> None:
    assert second_reading.figures("1,003.0 and 1,003.0; 2025, (12) 60.45%") == Counter(
        {"1003.0": 2, "2025": 1, "12": 1, "60.45": 1}
    )


def test_ordinary_page_where_both_readings_agree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = _pack(tmp_path, _make_pdf([_text_stream(PARSED)]))
    _ocr(monkeypatch, {1: "Revenue 1,003.0 EBITDA margin 60.45 % in 2025\n"})
    source = _record(destination)
    assert source["pages"] == [
        {
            "locator": "page:1",
            "both": {"1003.0": 1, "2025": 1, "60.45": 1},
            "parser_only": {},
            "ocr_only": {},
        }
    ]
    assert source["not_read"] == []


def test_ocr_misread_is_recorded_and_the_parser_text_is_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = _pack(tmp_path, _make_pdf([_text_stream(PARSED)]))
    spans = preparation.load_pack(destination).sources[0].spans
    _ocr(monkeypatch, {1: "Revenue 4,003.0 EBITDA margin 69.45% in 2025\n"})
    source = _record(destination)
    assert source["pages"][0] == {
        "locator": "page:1",
        "both": {"2025": 1},
        "parser_only": {"1003.0": 1, "60.45": 1},
        "ocr_only": {"4003.0": 1, "69.45": 1},
    }
    assert preparation.load_pack(destination).sources[0].spans == spans
    assert PARSED in spans[0].text


def test_page_and_time_limits_record_what_was_left_unread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = _pack(tmp_path, _make_pdf([_text_stream(f"Page {n}") for n in (1, 2, 3)]))
    _ocr(monkeypatch, {1: "Page 1", 2: "Page 2", 3: "Page 3"})
    source = _record(destination, Limits(pages=1))
    assert [page["locator"] for page in source["pages"]] == ["page:1"]
    assert source["not_read"] == [
        {"locator": "page:2", "reason": "page limit reached"},
        {"locator": "page:3", "reason": "page limit reached"},
    ]

    ticks = iter([0.0, 0.0, 99.0, 99.0])  # the deadline is set, page 1 starts, then time is spent
    pack = preparation.load_pack(destination)
    found = second_reading.read_source(
        pack.sources[0],
        (destination / "originals" / str(pack.sources[0].sha256)).read_bytes(),
        Limits(seconds=10, workers=1),
        clock=lambda: next(ticks),
    )
    assert [page["locator"] for page in found["pages"]] == ["page:1"]
    assert found["not_read"] == [
        {"locator": "page:2", "reason": "time limit reached"},
        {"locator": "page:3", "reason": "time limit reached"},
    ]


def test_missing_tools_or_a_failure_never_stop_preparation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = _pack(tmp_path, _make_pdf([_text_stream(PARSED), _text_stream("Page 2")]))
    monkeypatch.setattr(second_reading.shutil, "which", lambda _cmd: None)
    source = _record(destination)
    assert source["pages"] == []
    assert source["not_read"] == [
        {"locator": "page:1", "reason": preparation.OCR_MISSING},
        {"locator": "page:2", "reason": preparation.OCR_MISSING},
    ]

    (destination / SECOND_READING_FILE).unlink()
    _ocr(monkeypatch, {1: subprocess.CalledProcessError(1, ["tesseract"]), 2: "Page 2"})
    source = _record(destination)
    assert [page["locator"] for page in source["pages"]] == ["page:2"]
    assert source["not_read"] == [{"locator": "page:1", "reason": "OCR failed: CalledProcessError"}]


def test_parser_text_leaves_out_ocr_the_pack_already_holds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An image page's added OCR block and a no-text page's OCR text are not the parser's."""
    monkeypatch.setattr(preparation.shutil, "which", lambda cmd: f"/usr/bin/{cmd}")
    monkeypatch.setattr(preparation, "_tesseract_version", lambda: "5.5.0")
    monkeypatch.setattr(preparation, "_ocr_page", lambda *_: "Opco GmbH 75%\n")
    destination = _pack(tmp_path, _blank_image_pdf(1000, 700))
    source = preparation.load_pack(destination).sources[0]
    assert "Opco" in source.spans[0].text
    assert "Opco" not in second_reading.parser_text(source, "page:1")
    assert "146" in second_reading.parser_text(source, "page:1")

    blank = _pack(tmp_path / "blank", _make_pdf([b""]))
    source = preparation.load_pack(blank).sources[0]
    assert source.spans[0].text == "Opco GmbH 75%\n"
    assert second_reading.parser_text(source, "page:1") == ""


@pytest.mark.skipif(
    not (shutil.which("pdftoppm") and shutil.which("tesseract")),
    reason="pdftoppm and tesseract are needed for a real second reading",
)
def test_real_second_reading_of_a_text_page(tmp_path: Path) -> None:
    stream = b"BT /F1 24 Tf 72 700 Td (Revenue 1,003.0 in 2025) Tj ET"
    source = _record(_pack(tmp_path, _make_pdf([stream])))
    assert source["pages"][0]["both"] == {"1003.0": 1, "2025": 1}
    assert source["not_read"] == []
