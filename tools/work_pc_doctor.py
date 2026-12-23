"""Check Work PC prerequisites without launching providers, the refresher, or external tools."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
from collections.abc import Mapping
from importlib import import_module
from pathlib import Path
from typing import Literal, TypedDict

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tools.capture_work_pc_shape import (
    OCR_TOOLS,
    PDF_MODULES,
    PROJECT,
    fts5_enabled,
    windows_drive_type,
)


class Check(TypedDict):
    name: str
    status: Literal["pass", "fail"]
    detail: str


def _result(name: str, ok: bool, detail: str) -> Check:
    return {"name": name, "status": "pass" if ok else "fail", "detail": detail}


def _drive(root: Path) -> Check:
    try:
        drive = windows_drive_type(root)
    except (AttributeError, OSError, ValueError) as error:
        return _result("drive", False, f"Could not query the drive type ({type(error).__name__}).")
    if drive is None:
        if sys.platform == "win32":
            return _result("drive", False, "Windows drive type is unavailable.")
        return _result("drive", True, "Windows drive types do not apply on this platform.")
    if drive in (0, 1, 4):
        return _result("drive", False, f"Drive type {drive} is unsuitable for local storage.")
    return _result("drive", True, f"Drive type {drive} is local.")


def _refresh() -> Check:
    try:
        from deploy_workflow.sector_rv_refresh import REFRESH_CMD_ENV, _parse_cmd_env

        argv, problem = _parse_cmd_env(os.environ)
    except (ImportError, OSError, RecursionError) as error:
        return _result("refresh", False, f"Could not check the refresher ({type(error).__name__}).")
    if argv is None:
        return _result("refresh", False, problem)
    if shutil.which(argv[0]) is None:
        return _result("refresh", False, f"{REFRESH_CMD_ENV} executable could not be resolved.")
    return _result("refresh", True, "The configured refresher executable is available.")


def _fts5() -> Check:
    try:
        enabled = fts5_enabled()
    except sqlite3.Error as error:
        return _result("fts5", False, f"SQLite probe failed ({type(error).__name__}).")
    detail = "SQLite has ENABLE_FTS5." if enabled else "SQLite must have ENABLE_FTS5."
    return _result("fts5", enabled, detail)


def _pdf() -> Check:
    unavailable = []
    for name in PDF_MODULES:
        try:
            import_module(name)
        except (ImportError, OSError) as error:
            unavailable.append(f"{name} ({type(error).__name__})")
    detail = f"Cannot import {', '.join(unavailable)}." if unavailable else "PDF readers import."
    return _result("pdf", not unavailable, detail)


def _ocr() -> Check:
    missing = [name for name in OCR_TOOLS if shutil.which(name) is None]
    detail = f"Missing on PATH: {', '.join(missing)}." if missing else "OCR tools are on PATH."
    return _result("ocr", not missing, detail)


def _iq() -> Check:
    try:
        runtime = import_module("deploy_workflow.iq.runtime")
    except (ImportError, OSError) as error:
        return _result("iq", False, f"Could not import IQ runtime ({type(error).__name__}).")
    restrictions = getattr(runtime, "RESTRICTIONS", None)
    if not isinstance(restrictions, Mapping) or not restrictions:
        return _result("iq", False, "IQ runtime restrictions are unavailable.")
    return _result("iq", True, "IQ runtime restrictions are available.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit machine-readable check results")
    parser.add_argument("--root", type=Path, default=PROJECT, help="data location to check")
    args = parser.parse_args()
    checks = [_drive(args.root), _refresh(), _fts5(), _pdf(), _ocr(), _iq()]
    if args.json:
        print(json.dumps({"checks": checks}))
    else:
        for check in checks:
            print(f"{check['name']} {check['status']} — {check['detail']}")
    return int(any(check["status"] == "fail" for check in checks))


if __name__ == "__main__":
    raise SystemExit(main())
