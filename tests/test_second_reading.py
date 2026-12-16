"""Tesseract's second reading of every PDF page (D1119): a record beside the pack, never content."""

from __future__ import annotations

import io
import json
import logging
import os
import shutil
import subprocess
import time
import zlib
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from pypdf.errors import DependencyError

from deploy_vii import preparation, second_reading
from deploy_vii.contracts import Run
from deploy_vii.preparation import PreparationRequest, SourceRequest
from deploy_vii.second_reading import SECOND_READING_FILE, Limits
from tests.test_pdf_text import _blank_image_pdf, _make_pdf, _text_stream

_RUN = Run(
    run_id="second-reading",
    issuer_id="issuer",
    issuer_name="Synthetic issuer",
    as_of=date(2026, 12, 15),
    case_kind="synthetic",
)
PARSED = "Revenue 1,003.0 EBITDA margin 60.45% in 2025"


def _pack(tmp_path: Path, raw: bytes) -> Path:
    root = tmp_path / "in"
    root.mkdir(parents=True)
    (root / "report.pdf").write_bytes(raw)
    request = PreparationRequest(
        run=_RUN,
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
        {"1003.0": 2, "2025": 1, "-12": 1, "60.45": 1}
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
            "parser_empty": False,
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
        "parser_empty": False,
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

    ticks = iter([0.0, 99.0, 99.0])  # page 1 starts in time, then the time is spent
    pack = preparation.load_pack(destination)
    found = second_reading.read_source(
        pack.sources[0],
        (destination / "originals" / str(pack.sources[0].sha256)).read_bytes(),
        Limits(workers=1),
        deadline=10.0,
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


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1.003.250,00", {"1.003.250": 1, "00": 1}),  # European: no digit is lost
        ("31.12.2025", {"31.12.2025": 1}),
        ("2024,2025", {"2024": 1, "2025": 1}),  # the same as "2024, 2025"
        ("2024, 2025", {"2024": 1, "2025": 1}),
        ("1,234,567.5", {"1234567.5": 1}),
        ("(1,003.0) -12 12 (see note 7)", {"-1003.0": 1, "-12": 1, "12": 1, "7": 1}),
        ("2024-2025", {"2024": 1, "2025": 1}),
        ("EBITDA,1,003 p.12", {"1003": 1, "12": 1}),
        ("\u221212 \u20137", {"-12": 1, "-7": 1}),  # minus sign, en dash
        ("COVID-19 Tier-1 x(1)", {"19": 1, "1": 2}),
        ("( 12 ) (12)", {"-12": 2}),
        ("($1,003.0) -$1,003.0 -\u20ac12.5 -\u00a34", {"-1003.0": 2, "-12.5": 1, "-4": 1}),
        (
            "\u2212$7 \u2013\u20ac8 -US$9 (\u20ac 6) (-$5)",
            {"-7": 1, "-8": 1, "-9": 1, "-6": 1, "-5": 1},
        ),
        ("($12.5m) ($250mm) ($3.2bn)", {"-12.5": 1, "-250": 1, "-3.2": 1}),
        ("(12.5%) (13.5 %) ($14%)", {"-12.5": 1, "-13.5": 1, "-14": 1}),
        ("(  1,003.0) (12    ) (   $  5   )", {"-1003.0": 1, "-12": 1, "-5": 1}),
        (".5 -.6 (.7) $.8 -$.9", {".5": 1, "-.6": 1, "-.7": 1, ".8": 1, "-.9": 1}),
        ("p.12 No.5 ...4", {"12": 1, "5": 1, "4": 1}),
        ("$12-$15 (12m) 1.2x-$3", {"12": 1, "-12": 1, "15": 1, "1.2": 1, "3": 1}),
        (
            "(USD 1,003.0) (EUR 12.5) (CAD$12m) (12m) (12mo)",
            {"-1003.0": 1, "-12.5": 1, "-12": 2, "12": 1},
        ),
        ("(DUE 2027) (SEE 12)", {"2027": 1, "12": 1}),
    ],
)
def test_figures_keep_every_digit_group_and_the_sign(text: str, expected: dict[str, int]) -> None:
    assert second_reading.figures(text) == Counter(expected)


def test_figures_avoids_catastrophic_backtracking_on_currency_spaces() -> None:
    start = time.monotonic()
    assert second_reading.figures("USD" + " " * 4000 + "x") == Counter()
    assert time.monotonic() - start < 2.0


def test_appended_reading_order_text_is_not_counted_twice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A page whose layout text missed form text holds layout plus reading-order text: each
    figure once from whichever part has it more often."""
    from tests.test_pdf_form_text import WITH_FORM, make  # form text: "Revenue 4,275.5"

    destination = _pack(tmp_path, make(WITH_FORM))
    source = preparation.load_pack(destination).sources[0]
    assert preparation.PLAIN_HEADER in source.spans[0].text
    _ocr(monkeypatch, {1: "Page heading 2026\nRevenue 4,275.5\n"})
    page = _record(destination)["pages"][0]
    assert page["both"] == {"2026": 1, "4275.5": 1}
    assert page["parser_only"] == {}


def test_one_time_limit_covers_the_whole_pack_and_is_logged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    root = tmp_path / "in"
    root.mkdir()
    for name in ("a.pdf", "b.pdf"):
        (root / name).write_bytes(_make_pdf([_text_stream("Page 1")]))
    request = PreparationRequest(
        run=_RUN,
        sources=tuple(
            SourceRequest(source_id=name[0], path=name, media_type="application/pdf")
            for name in ("a.pdf", "b.pdf")
        ),
    )
    preparation.prepare(request, root, tmp_path / "pack")
    _ocr(monkeypatch, {1: "Page 1"})
    ticks = iter([0.0, 0.0, 99.0])  # the deadline is set, a's page starts, then time is spent
    pack = preparation.load_pack(tmp_path / "pack")
    originals = tmp_path / "pack" / "originals"
    with caplog.at_level(logging.WARNING, logger=second_reading.LOGGER.name):
        found = second_reading.record(
            pack,
            lambda sha: (originals / sha).read_bytes(),
            Limits(seconds=10, workers=1),
            clock=lambda: next(ticks),
        )
    a, b = found["sources"]
    assert [page["locator"] for page in a["pages"]] == ["page:1"]
    assert b["pages"] == []
    assert b["not_read"] == [{"locator": "page:1", "reason": "time limit reached"}]
    assert "time limit reached" in caplog.text


def test_page_images_are_removed_as_each_page_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = _pack(tmp_path, _make_pdf([_text_stream(f"Page {n}") for n in (1, 2, 3)]))
    seen: list[int] = []

    def ocr_page(source: Path, number: int, dpi: int) -> str:
        seen.append(len(list(source.parent.glob("page-*.png"))))
        (source.parent / f"page-{number}.png").write_bytes(b"png")
        return f"Page {number}"

    _ocr(monkeypatch, {})
    monkeypatch.setattr(preparation, "_ocr_page", ocr_page)
    _record(destination, Limits(workers=1))
    assert seen == [0, 0, 0]


def test_a_page_whose_size_cannot_be_read_is_the_only_page_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = _pack(tmp_path, _make_pdf([_text_stream("Page 1"), _text_stream("Page 2")]))
    dpi = preparation._dpi
    calls = iter([ValueError("bad mediabox"), None])

    def flaky(page: object) -> int:
        failure = next(calls)
        if failure is not None:
            raise failure
        return dpi(page)  # type: ignore[arg-type]

    _ocr(monkeypatch, {2: "Page 2"})
    monkeypatch.setattr(preparation, "_dpi", flaky)
    source = _record(destination)
    assert [page["locator"] for page in source["pages"]] == ["page:2"]
    assert source["not_read"] == [{"locator": "page:1", "reason": "OCR failed: ValueError"}]


def test_a_page_with_no_parser_text_is_marked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = _pack(tmp_path, _make_pdf([b"", _text_stream("Page 2")]))
    _ocr(monkeypatch, {1: "Scanned 7", 2: "Page 2"})
    monkeypatch.setattr(
        preparation, "_ocr_page", lambda _s, n, _d: {1: "Scanned 7", 2: "Page 2"}[n]
    )
    pages = _record(destination)["pages"]
    assert [(page["locator"], page["parser_empty"]) for page in pages] == [
        ("page:1", True),
        ("page:2", False),
    ]


def test_unready_and_encrypted_sources_skip_pdfreader_and_ocr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Encrypted and status!='ready' PDFs never reach pdftoppm and do not drop ready sources."""
    root = tmp_path / "in"
    root.mkdir()
    (root / "bad.pdf").write_bytes(b"%PDF-not-valid")
    (root / "good.pdf").write_bytes(_make_pdf([_text_stream("Page 1")]))
    request = PreparationRequest(
        run=_RUN,
        sources=(
            SourceRequest(source_id="bad", path="bad.pdf", media_type="application/pdf"),
            SourceRequest(source_id="good", path="good.pdf", media_type="application/pdf"),
        ),
    )
    destination = tmp_path / "pack"
    preparation.prepare(request, root, destination)
    _ocr(monkeypatch, {1: "Page 1"})
    orig_reader = second_reading.PdfReader
    seen_bytes: list[bytes] = []

    def tracking_reader(stream: io.BytesIO) -> second_reading.PdfReader:
        seen_bytes.append(stream.getvalue())
        return orig_reader(stream)

    monkeypatch.setattr(second_reading, "PdfReader", tracking_reader)
    second_reading.write(destination)
    found = json.loads((destination / SECOND_READING_FILE).read_text(encoding="utf-8"))
    bad_entry, good_entry = found["sources"]
    assert "not_checked" in bad_entry
    assert good_entry["pages"][0]["locator"] == "page:1"
    assert len(seen_bytes) == 1

    encrypted = _make_pdf([_text_stream("Secret")], user_password="pw")
    ready_source = preparation.load_pack(destination).sources[1]
    enc_entry = second_reading.read_source(ready_source, encrypted, Limits(), deadline=99999.0)
    assert enc_entry["not_checked"] == "PDF not readable: ValueError"
    assert enc_entry["pages"] == []


@pytest.mark.parametrize(
    "error",
    [
        zlib.error("corrupt"),
        EOFError("truncated"),
        IndexError("bad xref"),
        DependencyError("cryptography"),
        RecursionError("loop"),
        NotImplementedError("unsupported"),
    ],
)
def test_read_source_and_write_handle_broad_pdf_errors_per_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    destination = _pack(tmp_path, _make_pdf([_text_stream("Page 1")]))
    pack = preparation.load_pack(destination)

    def fail_dpis(_raw: bytes) -> list[int | str]:
        raise error

    def fail_record(*_args: object, **_kwargs: object) -> dict[str, Any]:
        raise error

    monkeypatch.setattr(second_reading, "_dpis", fail_dpis)
    entry = second_reading.read_source(pack.sources[0], b"%PDF", Limits(), deadline=99999.0)
    assert entry["not_checked"] == f"PDF not readable: {type(error).__name__}"

    monkeypatch.setattr(second_reading, "record", fail_record)
    second_reading.write(destination)
    assert not (destination / SECOND_READING_FILE).exists()


def test_write_replaces_atomically_and_cleans_temp_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = _pack(tmp_path, _make_pdf([_text_stream("Page 1")]))
    target = destination / SECOND_READING_FILE
    _ocr(monkeypatch, {1: "Page 1"})
    second_reading.write(destination)
    assert target.stat().st_mode == (destination / "pack.json").stat().st_mode

    target.write_text('{"prior": true}\n', encoding="utf-8")

    def fail_replace(_src: object, _dst: object) -> None:
        raise OSError("replace failed")

    monkeypatch.setattr(os, "replace", fail_replace)
    second_reading.write(destination)
    assert json.loads(target.read_text(encoding="utf-8")) == {"prior": True}
    assert list(destination.glob(f".{SECOND_READING_FILE}.*.tmp")) == []
