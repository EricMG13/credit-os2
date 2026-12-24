"""Validation of an explicitly configured OCR installation."""

from __future__ import annotations

import io
import re
import stat
import subprocess
import tempfile
from pathlib import Path

from pypdf import PdfWriter

from deploy_vii.ocr_runtime import OCR_SETTINGS_VERSION, OcrComponent, OcrReadiness, OcrSettings

OCR_UNAVAILABLE_MARK = "OCR unavailable:"


def _failure(error: Exception, component: OcrComponent) -> OcrReadiness:
    if isinstance(error, PermissionError):
        return OcrReadiness(state="denied", component=component)
    if isinstance(error, FileNotFoundError):
        return OcrReadiness(state="missing", component=component)
    if isinstance(error, subprocess.TimeoutExpired):
        return OcrReadiness(state="timed_out", component=component)
    return OcrReadiness(state="probe_failed", component=component)


def _version(path: Path, option: str) -> str:
    result = subprocess.run([str(path), option], check=True, capture_output=True, timeout=30)
    lines = (result.stdout or result.stderr).decode("utf-8", errors="replace").splitlines()
    if not lines or not lines[0].strip():
        raise ValueError("version unavailable")
    return lines[0].strip()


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


def _render_sample(settings: OcrSettings, root: Path) -> Path:
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    sample = io.BytesIO()
    writer.write(sample)
    pdf = root / "sample.pdf"
    pdf.write_bytes(sample.getvalue())
    image = root / "sample"
    subprocess.run(
        [
            str(settings.pdftoppm),
            "-f",
            "1",
            "-l",
            "1",
            "-png",
            "-singlefile",
            str(pdf),
            str(image),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    return image.with_suffix(".png")


def _read_sample(settings: OcrSettings, image: Path) -> None:
    subprocess.run(
        [
            str(settings.tesseract),
            str(image),
            "stdout",
            "--tessdata-dir",
            str(settings.tessdata_dir),
            "-l",
            settings.language,
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )


def check_ocr(settings: OcrSettings) -> OcrReadiness:
    """Probe configured executables, their libraries and the selected language data."""
    invalid = _configured(settings)
    if invalid is not None:
        return invalid
    assert settings.pdftoppm is not None and settings.tesseract is not None
    assert settings.tessdata_dir is not None
    component: OcrComponent = "language_data"
    try:
        language_file = settings.tessdata_dir / f"{settings.language}.traineddata"
        if not stat.S_ISREG(language_file.stat().st_mode):
            return OcrReadiness(state="missing", component="language_data")
        component = "pdftoppm"
        pdf_version = _version(settings.pdftoppm, "-v")
        component = "tesseract"
        tess_version = _version(settings.tesseract, "--version")
        component = "pdftoppm"
        with tempfile.TemporaryDirectory() as directory:
            image = _render_sample(settings, Path(directory))
            component = "tesseract"
            _read_sample(settings, image)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        return _failure(error, component)
    return OcrReadiness(state="ready", pdftoppm_version=pdf_version, tesseract_version=tess_version)


def limitation(readiness: OcrReadiness) -> str:
    """Return a path-free reason suitable for page coverage."""
    state = readiness.state.replace("_", " ")
    return f"{OCR_UNAVAILABLE_MARK} {readiness.component or 'settings'} {state}"
