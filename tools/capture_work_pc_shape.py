"""Capture Work PC compatibility information without local paths or configuration secrets."""

from __future__ import annotations

import argparse
import ctypes
import json
import platform
import shutil
import sqlite3
import sys
from contextlib import closing
from importlib import metadata
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
PROFILE = PROJECT / "config/deployment_profile.json"
OCR_TOOLS = ("pdftoppm", "tesseract")
PDF_MODULES = ("pypdf", "pypdfium2")
_PACKAGES = ("deploy-workflow", "github-copilot-sdk", "pydantic", *PDF_MODULES)


def windows_drive_type(path: Path) -> int | None:
    loader = getattr(ctypes, "windll", None)
    if loader is None:
        return None
    return int(loader.kernel32.GetDriveTypeW(path.resolve().anchor))


def fts5_enabled() -> bool:
    with closing(sqlite3.connect(":memory:")) as db:
        row = db.execute("SELECT sqlite_compileoption_used('ENABLE_FTS5')").fetchone()
        return bool(row == (1,))


def _package_version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def _setting(profile: dict[str, object], section: str, key: str) -> object:
    value = profile.get(section)
    return value.get(key) if isinstance(value, dict) else None


def _profile_flags(path: Path) -> dict[str, object]:
    profile = json.loads(path.read_text(encoding="utf-8"))
    if type(profile) is not dict:
        raise ValueError("deployment profile must be a JSON object")
    web = _setting(profile, "WebSearchProvider", "provider")
    overlay = _setting(profile, "ModelConfigOverlay", "enabled")
    refresh = _setting(profile, "SectorRvRefresher", "provider")
    return {
        "WebSearchProvider": web if web in ("disabled", "tavily", "fusion", "command") else None,
        "ModelConfigOverlay": overlay if isinstance(overlay, bool) else None,
        "SectorRvRefresher": refresh if refresh in ("disabled", "command") else None,
    }


def capture(root: Path, profile: Path) -> dict[str, object]:
    return {
        "os": platform.system(),
        "architecture": platform.machine(),
        "python_version": platform.python_version(),
        "sqlite_version": sqlite3.sqlite_version,
        "fts5": fts5_enabled(),
        "drive_type": windows_drive_type(root),
        "tools": {name: shutil.which(name) is not None for name in OCR_TOOLS},
        "packages": {name: _package_version(name) for name in _PACKAGES},
        "deployment_profile": _profile_flags(profile),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=PROJECT, help="data location to check")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        result = json.dumps(capture(args.root, PROFILE), indent=2, sort_keys=True) + "\n"
        if args.output is None:
            sys.stdout.write(result)
        else:
            args.output.write_text(result, encoding="utf-8", newline="\n")
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"Could not capture Work PC shape ({type(error).__name__}).\n")


if __name__ == "__main__":
    main()
