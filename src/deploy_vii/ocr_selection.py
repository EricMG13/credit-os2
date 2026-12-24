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
    if settings.language != "eng":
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


def tesseract_version_number(banner: str) -> str:
    version = re.sub(r"^tesseract\b", "", banner.strip(), flags=re.IGNORECASE).strip()
    return re.sub(r"^[vV](?=\d)", "", version)


def _probe_failure(error: Exception, component: OcrComponent | None) -> OcrReadiness:
    from deploy_vii import preparation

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


def _check_sample(
    root: Path, pdftoppm: Path, tesseract: Path, tessdata: Path, language: str
) -> OcrReadiness | None:
    from deploy_vii import preparation

    sample = root / "sample"
    pdf, image = sample.with_suffix(".pdf"), sample.with_suffix(".png")
    _sample_pdf(pdf)
    component: OcrComponent = "pdftoppm"
    try:
        preparation._run_pdftoppm(
            [str(pdftoppm), "-f", "1", "-l", "1", "-png", "-singlefile", str(pdf), str(sample)]
        )
        if not image.is_file():
            raise ValueError("rendered image missing")
        try:
            with image.open("rb") as rendered:
                signature = rendered.read(8)
        except OSError as error:
            failed_component = component if isinstance(error, FileNotFoundError) else None
            return _probe_failure(error, failed_component)
        if signature != b"\x89PNG\r\n\x1a\n":
            raise ValueError("invalid rendered image")
        component = "tesseract"
        result = preparation._run_tesseract(
            [str(tesseract), str(image), "stdout", "--tessdata-dir", str(tessdata), "-l", language]
        )
        if "12345" not in result.stdout.decode("utf-8", errors="replace"):
            raise ValueError("sample text was not recognized")
    except (OSError, ValueError, preparation.SubprocessError) as error:
        return _probe_failure(error, component)
    return None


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
    component: OcrComponent | None = "language_data"
    try:
        language_file = tessdata / f"{settings.language}.traineddata"
        if not stat.S_ISREG(language_file.stat().st_mode):
            return OcrReadiness(state="missing", component=component)
        with language_file.open("rb") as data:
            if not data.read(1):
                raise ValueError("empty language file")
        component = "pdftoppm"
        pdf_result = preparation._run_pdftoppm([str(pdftoppm), "-v"], timeout=30)
        pdf_version = _version_line(
            pdf_result.stdout or pdf_result.stderr, r"^pdftoppm version\s+\d"
        )
        component = "tesseract"
        tess_result = preparation._run_tesseract([str(tesseract), "--version"], timeout=30)
        tess_version = tesseract_version_number(
            _version_line(tess_result.stdout or tess_result.stderr, r"^tesseract\s+v?\d")
        )
        component = None
        with tempfile.TemporaryDirectory() as directory:
            failure = _check_sample(
                Path(directory), pdftoppm, tesseract, tessdata, settings.language
            )
    except (OSError, ValueError, preparation.SubprocessError) as error:
        return _probe_failure(error, component)
    if failure is not None:
        return failure
    return OcrReadiness(state="ready", pdftoppm_version=pdf_version, tesseract_version=tess_version)


def limitation(readiness: OcrReadiness) -> str:
    """Return a path-free reason suitable for page coverage."""
    state = readiness.state.replace("_", " ")
    return f"{OCR_UNAVAILABLE_MARK} {readiness.component or 'settings'} {state}"
