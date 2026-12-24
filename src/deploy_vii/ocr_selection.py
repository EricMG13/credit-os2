"""Validation of an explicitly configured OCR installation."""

from __future__ import annotations

import re
import stat
import tempfile
from pathlib import Path

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from deploy_vii.ocr_runtime import (
    OCR_SETTINGS_VERSION,
    OcrComponent,
    OcrReadiness,
    OcrSettings,
    OcrState,
)

OCR_UNAVAILABLE_MARK = "OCR unavailable:"


def _configured(settings: OcrSettings) -> OcrReadiness | None:
    if settings.version != OCR_SETTINGS_VERSION:
        return OcrReadiness(state="probe_failed")
    paths: tuple[tuple[OcrComponent, Path | None], ...] = (
        ("pdftoppm", settings.pdftoppm),
        ("tesseract", settings.tesseract),
        ("language_data", settings.tessdata_dir),
    )
    for component, path in paths:
        if path is None or not path.is_absolute():
            return OcrReadiness(state="unconfigured", component=component)
    if not re.fullmatch(r"[A-Za-z0-9_]+", settings.language):
        return OcrReadiness(state="unconfigured", component="language_data")
    return None


def _sample_pdf(path: Path) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 36 Tf 72 700 Td (CREDIT 12345) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    with path.open("wb") as output:
        writer.write(output)


def _version_line(output: bytes, signature: str) -> str:
    lines = output.decode("utf-8", errors="replace").splitlines()
    if not lines or not re.match(signature, lines[0], re.IGNORECASE):
        raise ValueError("unexpected tool version")
    return lines[0].strip()


def check_ocr(settings: OcrSettings) -> OcrReadiness:
    """Probe the selected tools, native libraries and readable language data."""
    invalid = _configured(settings)
    if invalid is not None:
        return invalid
    # Preparation owns the two process boundaries and imports this module.
    from deploy_vii import preparation

    pdftoppm, tesseract, tessdata = settings.pdftoppm, settings.tesseract, settings.tessdata_dir
    if pdftoppm is None or tesseract is None or tessdata is None:
        return OcrReadiness(state="unconfigured")
    component: OcrComponent = "language_data"
    try:
        language_file = tessdata / f"{settings.language}.traineddata"
        if not stat.S_ISREG(language_file.stat().st_mode):
            return OcrReadiness(state="missing", component=component)
        with language_file.open("rb") as data:
            data.read(1)
        component = "pdftoppm"
        pdf_result = preparation._run_pdftoppm([str(pdftoppm), "-v"])
        pdf_version = _version_line(
            pdf_result.stdout or pdf_result.stderr, r"^pdftoppm version\s+\d"
        )
        component = "tesseract"
        tess_result = preparation._run_tesseract([str(tesseract), "--version"])
        tess_version = _version_line(tess_result.stdout or tess_result.stderr, r"^tesseract\s+\d")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pdf, image = root / "sample.pdf", root / "sample.png"
            component = "pdftoppm"
            _sample_pdf(pdf)
            preparation._run_pdftoppm(
                [
                    str(pdftoppm),
                    "-f",
                    "1",
                    "-l",
                    "1",
                    "-png",
                    "-singlefile",
                    str(pdf),
                    str(root / "sample"),
                ]
            )
            if not image.is_file():
                raise ValueError("rendered image missing")
            with image.open("rb") as rendered:
                if rendered.read(8) != b"\x89PNG\r\n\x1a\n":
                    raise ValueError("invalid rendered image")
            component = "tesseract"
            result = preparation._run_tesseract(
                [
                    str(tesseract),
                    str(image),
                    "stdout",
                    "--tessdata-dir",
                    str(tessdata),
                    "-l",
                    settings.language,
                ]
            )
            if "12345" not in result.stdout.decode("utf-8", errors="replace"):
                raise ValueError("sample text was not recognized")
    except (OSError, ValueError, preparation.SubprocessError) as error:
        state: OcrState
        if isinstance(error, PermissionError):
            state = "denied"
        elif isinstance(error, FileNotFoundError):
            state = "missing"
        elif isinstance(error, preparation.TimeoutExpired):
            state = "timed_out"
        else:
            state = "probe_failed"
        return OcrReadiness(state=state, component=component)
    return OcrReadiness(state="ready", pdftoppm_version=pdf_version, tesseract_version=tess_version)


def limitation(readiness: OcrReadiness) -> str:
    """Return a path-free reason suitable for page coverage."""
    state = readiness.state.replace("_", " ")
    return f"{OCR_UNAVAILABLE_MARK} {readiness.component or 'settings'} {state}"
