"""Shared settings and readiness types for the Windows OCR readers and launcher."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

OCR_SETTINGS_VERSION = 1

type OcrComponent = Literal["pdftoppm", "tesseract", "language_data"]
type OcrState = Literal[
    "unchecked", "unconfigured", "missing", "denied", "timed_out", "probe_failed", "ready", "path"
]


@dataclass(frozen=True)
class OcrSettings:
    """Paths from external installation settings. A missing entry has no PATH fallback."""

    pdftoppm: Path | None
    tesseract: Path | None
    tessdata_dir: Path | None
    language: str = "eng"
    version: int = OCR_SETTINGS_VERSION


@dataclass(frozen=True)
class OcrReadiness:
    """Path-free result. Ready requires both tools, their libraries and a successful sample."""

    state: OcrState
    component: OcrComponent | None = None
    pdftoppm_version: str | None = None
    tesseract_version: str | None = None

    @property
    def ready(self) -> bool:
        return self.state == "ready"
