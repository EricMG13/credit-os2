"""Read the explicit OCR configuration inherited from the Windows release entry."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import TypedDict

from deploy_vii.ocr_runtime import OcrSettings

# hold_writer sets this in the installed server, and run children inherit it.
INSTALLED_VARIABLE = "CREDIT_OS_INSTALL_LEASE_PAIR"
OCR_ENVIRONMENT = {
    "pdftoppm": "CREDIT_OS_OCR_PDFTOPPM",
    "tesseract": "CREDIT_OS_OCR_TESSERACT",
    "tessdata_dir": "CREDIT_OS_OCR_TESSDATA_DIR",
}


def _path(environment: Mapping[str, str], variable: str) -> Path | None:
    value = environment.get(variable)
    if value is None:
        return None
    path = Path(value)
    if not path.is_absolute() or any(character in value for character in "\0\r\n"):
        raise ValueError("OCR paths must be absolute. Restore the external OCR settings.")
    return path


def settings_from_environment(environ: Mapping[str, str] | None = None) -> OcrSettings:
    environment = os.environ if environ is None else environ
    return OcrSettings(
        _path(environment, OCR_ENVIRONMENT["pdftoppm"]),
        _path(environment, OCR_ENVIRONMENT["tesseract"]),
        _path(environment, OCR_ENVIRONMENT["tessdata_dir"]),
    )


class OcrOptions(TypedDict, total=False):
    settings: OcrSettings


def configured_ocr_options() -> OcrOptions:
    """Require explicit OCR paths in installed releases or when an OCR variable is set."""
    if any(name in os.environ for name in (*OCR_ENVIRONMENT.values(), INSTALLED_VARIABLE)):
        return {"settings": settings_from_environment()}
    return {}
