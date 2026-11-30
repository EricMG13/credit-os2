"""Where a source file fetched from a public filing system came from: one record per file.

The start page writes these records when it fetches a filing into a submission
(``run_start.public_sources``), keeps them for the run at Submit, and the Evidence page reads them
(``credit_os.evidence``). Ruling: ``docs/rulings/2026-11-30-public-filings-at-run-start.md``.

A record is a claim about bytes: it names the stored file and the SHA-256 of the bytes fetched. A
reader shows it only while the stored file still has those bytes, so a file replaced, removed or
changed after the fetch has no origin, never a wrong one. A record that is not well formed is not
read (it is left out, never repaired).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from typing import Any

SCHEMA = "public-sources/1"
FOLDER = "public_sources"  # under the engine folder: <run id>.json, one per run
SUBMISSION_FILE = "public_sources.json"  # beside a submission's files, never among them
PROVIDER_SEC = "SEC EDGAR"
_CHUNK = 1024 * 1024
_SHA256 = re.compile(r"[0-9a-f]{64}")
_CIK = re.compile(r"[0-9]{10}")
_ACCESSION = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_INSTANT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_SEC_ADDRESS = re.compile(
    r"https://www\.sec\.gov/Archives/edgar/data/[0-9]{1,10}/[0-9]{18}/[A-Za-z0-9][A-Za-z0-9._-]{0,150}"
)
# What the launcher reads as text pages and pins as ``<name>.jsonl`` (a subset of
# ``owners.cpos_launch.CONVERTED_SUFFIXES``, the suffixes a fetched filing can have).
CONVERTED_SUFFIXES = frozenset({".htm", ".html"})
_TEXT = re.compile(r"[\x20-\x7e]{1,40}")
_RUN_ID = re.compile(r"[0-9A-Za-z][0-9A-Za-z._-]{0,79}")


@dataclass(frozen=True)
class Origin:
    """One fetched file: its stored name, the SHA-256 of its bytes and where they came from."""

    name: str  # the file's name in the submission and in the run's drop folder
    sha256: str
    provider: str
    url: str
    cik: str  # ten digits
    accession: str  # 0001590895-26-000010
    form: str  # the filing's form: 10-K, 8-K
    filed: str  # the filing date, YYYY-MM-DD
    document: str  # the file's name at the provider
    document_type: str  # the document's type in the filing: 10-K, EX-99.1, EX-10.1
    fetched_at: str  # UTC, YYYY-MM-DDTHH:MM:SSZ

    def as_json(self) -> dict[str, str]:
        return asdict(self)

    def shown(self) -> dict[str, str]:
        """The record as the pages draw it, without the stored name (the row has it). The hash is
        the fetched bytes'; for an HTML filing the row's own hash is of the converted text."""
        return {
            "sha256": self.sha256,
            "provider": self.provider,
            "url": self.url,
            "accession": self.accession,
            "form": self.form,
            "filed": self.filed,
            "documentType": self.document_type,
            "fetchedAt": self.fetched_at,
        }


def _well_formed(origin: Origin) -> bool:
    return all(
        (
            bool(origin.name) and len(origin.name) <= 400 and "\\" not in origin.name,
            not any(part in ("", ".", "..") for part in origin.name.split("/")),
            _SHA256.fullmatch(origin.sha256) is not None,
            origin.provider == PROVIDER_SEC,
            _SEC_ADDRESS.fullmatch(origin.url) is not None,
            _CIK.fullmatch(origin.cik) is not None,
            _ACCESSION.fullmatch(origin.accession) is not None,
            _TEXT.fullmatch(origin.form) is not None,
            _DAY.fullmatch(origin.filed) is not None,
            _TEXT.fullmatch(origin.document_type) is not None,
            0 < len(origin.document) <= 200 and origin.url.endswith("/" + origin.document),
            _INSTANT.fullmatch(origin.fetched_at) is not None,
        )
    )


def parse(row: object) -> Origin | None:
    """A record from its JSON object, or None when it is not exactly a well-formed record."""
    if not isinstance(row, dict) or set(row) != set(Origin.__dataclass_fields__):
        return None
    if not all(isinstance(value, str) for value in row.values()):
        return None
    origin = Origin(**row)
    return origin if _well_formed(origin) else None


def dumps(origins: list[Origin]) -> bytes:
    """The records as one JSON document, sorted by stored name."""
    rows = [origin.as_json() for origin in sorted(origins, key=lambda item: item.name)]
    text = json.dumps({"schema": SCHEMA, "files": rows}, indent=2, sort_keys=True)
    return (text + "\n").encode("utf-8")


def loads(raw: bytes) -> list[Origin]:
    """The well-formed records of a document ``dumps`` wrote; [] for anything else."""
    try:
        document: Any = json.loads(raw)
    except (ValueError, RecursionError):
        return []
    if not isinstance(document, dict) or document.get("schema") != SCHEMA:
        return []
    rows = document.get("files")
    found = [parse(row) for row in rows] if isinstance(rows, list) else []
    return [origin for origin in found if origin is not None]


def file_sha256(path: Path) -> str | None:
    """The SHA-256 of a regular file's bytes; None when it is not one or cannot be read."""
    if path.is_symlink() or not path.is_file():
        return None
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            while chunk := stream.read(_CHUNK):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def still_held(origins: list[Origin], folder: Path) -> list[Origin]:
    """The records whose stored file under ``folder`` still has the bytes that were fetched."""
    return [o for o in origins if file_sha256(folder.joinpath(*o.name.split("/"))) == o.sha256]


def pinned_name(origin: Origin) -> str:
    """The name the launcher pins the fetched file under: ``<name>.jsonl`` for a file it reads as
    text pages, the stored name otherwise."""
    converted = PurePosixPath(origin.name).suffix.lower() in CONVERTED_SUFFIXES
    return f"{origin.name}.jsonl" if converted else origin.name


def read_file(path: Path) -> list[Origin]:
    """The well-formed records of a record file; [] when there is none or it cannot be read."""
    if path.is_symlink() or not path.is_file():
        return []
    try:
        return loads(path.read_bytes())
    except OSError:
        return []


def submission_records(files: Path) -> list[Origin]:
    """The records of a submission's files (``files``: its ``files`` or ``sealed`` folder) whose
    stored file still has the fetched bytes."""
    return still_held(read_file(files.parent / SUBMISSION_FILE), files)


def run_file(engine: Path, run_id: str) -> Path:
    """Where a run's records are kept: ``<engine>/public_sources/<run id>.json``."""
    if not _RUN_ID.fullmatch(run_id) or run_id in (".", ".."):
        raise ValueError(f"not a run id: {run_id!r}")
    return engine / FOLDER / f"{run_id}.json"


def write_atomic(path: Path, data: bytes) -> None:
    """Write ``data`` to ``path`` through a temporary name beside it, renamed into place."""
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temp.write_bytes(data)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def copy_run(engine: Path, earlier: str, later: str) -> None:
    """Keep an earlier run's records for a run made from it (a resume, whose drop folder is a
    verified copy of the earlier one). Nothing is written when the earlier run has none; the
    records are checked against the later run's own drop folder whenever they are read."""
    source = run_file(engine, earlier)
    if source.is_symlink() or not source.is_file():
        return
    origins = loads(source.read_bytes())
    if origins:
        target = run_file(engine, later)
        target.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(target, dumps(origins))


def read_run(engine: Path, run_id: str) -> list[Origin]:
    """A run's records whose file in the run's drop folder still has the fetched bytes; [] when
    the run has none, or its record file cannot be read."""
    try:
        path = run_file(engine, run_id)
    except ValueError:
        return []
    return still_held(read_file(path), engine / "drops" / run_id)
