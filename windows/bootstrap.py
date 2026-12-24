"""Stable, standard-library entry installed beside the installation settings.

The updater verifies compatibility before publishing the external UTF-8 active-pair.json marker.
"""

import json
import os
import re
import subprocess
import sys
import traceback
from pathlib import Path
from typing import cast

BOOTSTRAP_VERSION = 1
ACTIVE_PAIR_VERSION = 1

_SETTINGS = "Installation settings are missing or invalid. Restore the external settings."
_PAIR = "The active pair is missing or invalid. Restore the verified active pair."
_INTERPRETER = "The interpreter differs from the active pair. Restore the managed interpreter."
_RELEASE = "The release folder is missing or invalid. Restore the verified active pair."
_RELEASE_FOLDER = r"[A-Za-z0-9](?:[A-Za-z0-9 ._-]*[A-Za-z0-9_-])?"
_OCR = {"pdftoppm", "tesseract", "tessdata_dir"}


class StartRefused(ValueError):
    """A startup failure with a path-free operator message."""


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON member")
    return result


def _read_object(path: Path, refusal: str) -> dict[str, object]:
    try:
        data: object = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique)
    except (OSError, ValueError, RecursionError) as error:
        raise StartRefused(refusal) from error
    if isinstance(data, dict):
        return cast(dict[str, object], data)
    raise StartRefused(refusal)


def _absolute_path(value: object) -> Path | None:
    if not isinstance(value, str) or any(ch in value for ch in ('"', "\0", "\r", "\n")):
        return None
    path = Path(value)
    return path if path.is_absolute() else None


def _read_settings(home: Path) -> dict[str, object]:
    settings = _read_object(home / "settings.json", _SETTINGS)
    version = settings.get("version")
    if type(version) is not int or version != BOOTSTRAP_VERSION:
        raise StartRefused("The settings version is unsupported. Restore compatible settings.")
    paths = {"workspace_root", "accounts_directory"}
    allowed = paths | {"version", "port", "ocr", "copilot_preflight"}
    if not paths <= settings.keys() <= allowed:
        raise StartRefused(_SETTINGS)
    if any(_absolute_path(settings[key]) is None for key in paths):
        raise StartRefused(_SETTINGS)
    port = settings.get("port", 8765)
    if type(port) is not int or not 1 <= port <= 65535:
        raise StartRefused(_SETTINGS)
    if not isinstance(settings.get("copilot_preflight", False), bool):
        raise StartRefused(_SETTINGS)
    ocr = settings.get("ocr", {})
    if not isinstance(ocr, dict) or not ocr.keys() <= _OCR:
        raise StartRefused(_SETTINGS)
    if any(_absolute_path(value) is None for value in ocr.values()):
        raise StartRefused(_SETTINGS)
    return settings


def _matches(pattern: str, value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def _check_pair(marker: dict[str, object]) -> dict[str, object]:
    version = marker.get("version")
    if type(version) is not int or version != ACTIVE_PAIR_VERSION:
        raise StartRefused("The active-pair version is unsupported. Restore a supported pair.")
    lengths = {"source_revision": 40, "archive_sha256": 64, "runtime_identity": 64}
    if marker.keys() != lengths.keys() | {"version", "release_folder", "interpreter"}:
        raise StartRefused(_PAIR)
    if any(not _matches(rf"[0-9a-f]{{{size}}}", marker[key]) for key, size in lengths.items()):
        raise StartRefused(_PAIR)
    if not _matches(_RELEASE_FOLDER, marker["release_folder"]):
        raise StartRefused(_RELEASE)
    if _absolute_path(marker["interpreter"]) is None:
        raise StartRefused(_INTERPRETER)
    return marker


def _pair_object(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise StartRefused(_PAIR)
    return cast(dict[str, object], value)


def _with_previous(marker: dict[str, object]) -> dict[str, object]:
    previous = _pair_object(marker.pop("previous")) if "previous" in marker else None
    _check_pair(marker)
    if previous is not None:
        marker["previous"] = _check_pair(previous)
    return marker


def read_pair(home: Path) -> dict[str, object]:
    """Return the committed launch pair, including its own rollback target."""
    marker = _read_object(home / "active-pair.json", _PAIR)
    if "pending" not in marker:
        return _with_previous(marker)
    committed = _with_previous(_pair_object(marker.pop("pending")))
    plain = {key: value for key, value in committed.items() if key != "previous"}
    if _with_previous(marker).get("previous") != plain:
        raise StartRefused(_PAIR)
    return committed


def _interpreter(home: Path, marker: dict[str, object]) -> Path:
    try:
        lines = (home / "python-path.txt").read_text(encoding="utf-8-sig").splitlines()
    except (OSError, ValueError) as error:
        raise StartRefused(_INTERPRETER) from error
    configured = _absolute_path(lines[0]) if len(lines) == 1 else None
    selected = _absolute_path(marker["interpreter"])
    running = Path(sys.executable)
    if configured is None or selected is None:
        raise StartRefused(_INTERPRETER)
    if {Path(os.path.abspath(path)) for path in (configured, selected, running)} != {running}:
        raise StartRefused(_INTERPRETER)
    return running


def _entry(home: Path, folder: str) -> Path:
    entry = home / "releases" / folder / "react_frontend/windows_entry.py"
    try:
        if entry.resolve(strict=True) != entry or not entry.is_file():
            raise StartRefused(_RELEASE)
    except (OSError, RuntimeError) as error:
        raise StartRefused(_RELEASE) from error
    return entry


def main() -> int:
    try:
        if not (sys.flags.isolated and sys.dont_write_bytecode):
            message = "Python isolation is required. Start Credit OS from the installed command."
            raise StartRefused(message)
        home = Path(__file__).resolve().parent
        settings = _read_settings(home)
        marker = read_pair(home)
        interpreter = _interpreter(home, marker)
        entry = _entry(home, cast(str, marker["release_folder"]))
        return subprocess.run(
            [str(interpreter), "-I", "-B", str(entry)],
            input=json.dumps({"settings": settings, "pair": marker}).encode("ascii"),
            cwd=entry.parents[1],
            check=False,
        ).returncode
    except StartRefused as error:
        print(error, flush=True)
        traceback.print_exception(error, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
