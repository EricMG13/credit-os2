"""Where a source file fetched from a public filing system came from: one record per file.

The start page writes these records when it fetches a filing into a submission
(``run_start.public_sources``), keeps them for the run at Submit, and the Evidence page reads them
(``credit_os.evidence``). Ruling: ``docs/rulings/2026-11-30-public-filings-at-run-start.md``.

A record is a claim about bytes: it names the stored file and the SHA-256 of the bytes fetched. A
reader shows it only while the stored file still has those bytes, so a file replaced, removed or
changed after the fetch has no origin, never a wrong one. A record that is not well formed is not
read (it is left out, never repaired).

Two kinds of record (``public-sources/2``; every row carries ``kind``; a ``public-sources/1`` file,
whose rows have no ``kind``, still reads as ``sec``):

- ``Origin`` (``KIND_SEC``): a filing fetched from the SEC, as above.
- ``Written`` (``KIND_WRITTEN``): a file Credit OS wrote from publishers' answers (a ``Reference
  rates`` file or a ``GLEIF`` record, ruling 2026-12-02-free-market-sources, R-1). It lists its
  ``Answer`` rows, one per answer whose bytes were received (a 404 is not an answer): the fixed-host
  ``https`` URL, the SHA-256 of the answer's bytes and when it was fetched. A written record is held
  only while its file has the recorded bytes and every answer's bytes are kept (``read_verified``)
  under the answers folder: ``SUBMISSION_ANSWERS`` beside a submission's record file
  (``submission_answers``), ``answers_folder(engine, run id)`` for a run. Answers may share a hash.

Public names: ``Origin``, ``Written``, ``Answer``, ``Record``, ``KIND_SEC``, ``KIND_WRITTEN``,
``PROVIDER_SEC``, ``PROVIDER_RATES``, ``PROVIDER_GLEIF``, ``WRITTEN_HOSTS``, ``SCHEMA``, ``FOLDER``,
``SUBMISSION_FILE``, ``SUBMISSION_ANSWERS``, ``parse``, ``dumps``, ``loads``, ``loads_all``,
``read_file``, ``file_sha256``, ``read_verified``, ``still_held``, ``sec_only``, ``pinned_name``,
``submission_records``, ``submission_answers``, ``run_file``, ``answers_folder``, ``write_atomic``,
``plain_folder``, ``copy_answers``, ``copy_run``, ``run_bytes``, ``read_run``;
errors ``RecordsUnreadable`` and ``AnswersChanged``.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit

SCHEMA = "public-sources/2"
_SCHEMA_V1 = "public-sources/1"  # rows without ``kind``: all ``sec``
KIND_SEC = "sec"
KIND_WRITTEN = "written"
FOLDER = "public_sources"  # under the engine folder: <run id>.json, one per run
SUBMISSION_FILE = "public_sources.json"  # beside a submission's files, never among them
SUBMISSION_ANSWERS = "public_sources_answers"  # beside SUBMISSION_FILE: <sha256> per answer
PROVIDER_SEC = "SEC EDGAR"
PROVIDER_RATES = "Reference rates"
PROVIDER_GLEIF = "GLEIF"
WRITTEN_HOSTS = {
    PROVIDER_RATES: frozenset(
        {"markets.newyorkfed.org", "data-api.ecb.europa.eu", "www.bankofengland.co.uk"}
    ),
    PROVIDER_GLEIF: frozenset({"api.gleif.org"}),
}
MAX_ANSWERS = 30
_URL_CHARS = re.compile(r"[\x21-\x7e]{1,2048}")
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


@dataclass(frozen=True)
class Answer:
    """One publisher answer a written file was made from: its URL, bytes' SHA-256 and instant."""

    url: str
    sha256: str
    fetched_at: str


@dataclass(frozen=True)
class Written:
    """One file Credit OS wrote from publishers' answers (``provider``: PROVIDER_RATES/GLEIF)."""

    name: str
    sha256: str
    provider: str
    as_of: str  # the run date the file was written for, YYYY-MM-DD
    answers: tuple[Answer, ...]
    # fetched_at: the instant written in the file's own Fetched line; Evidence draws it as the
    # file's fetch time.
    fetched_at: str
    title: str

    def as_json(self) -> dict[str, Any]:
        return asdict(self) | {"kind": KIND_WRITTEN}


Record = Origin | Written


def _name_ok(name: str) -> bool:
    return (
        bool(name)
        and len(name) <= 400
        and "\\" not in name
        and not any(part in ("", ".", "..") for part in name.split("/"))
    )


def _url_ok(url: str, hosts: frozenset[str]) -> bool:
    if _URL_CHARS.fullmatch(url) is None:
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme == "https" and parts.netloc in hosts and not parts.fragment


def _day_ok(text: str) -> bool:
    try:
        return _DAY.fullmatch(text) is not None and date.fromisoformat(text) is not None
    except ValueError:
        return False


def _written_ok(w: Written) -> bool:
    hosts = WRITTEN_HOSTS.get(w.provider, frozenset())
    return all(
        (
            _name_ok(w.name),
            _SHA256.fullmatch(w.sha256) is not None,
            bool(hosts),
            _day_ok(w.as_of),
            _INSTANT.fullmatch(w.fetched_at) is not None,
            1 <= len(w.title) <= 200 and w.title.isprintable() and w.title == w.title.strip(),
            1 <= len(w.answers) <= MAX_ANSWERS,
            *(
                _url_ok(a.url, hosts)
                and _SHA256.fullmatch(a.sha256) is not None
                and _INSTANT.fullmatch(a.fetched_at) is not None
                for a in w.answers
            ),
        )
    )


def _well_formed(origin: Origin) -> bool:
    return all(
        (
            _name_ok(origin.name),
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


def _written(row: dict[str, Any]) -> Written | None:
    if set(row) != {*Written.__dataclass_fields__, "kind"}:
        return None
    raw = row["answers"]
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_ANSWERS:
        return None
    if not all(isinstance(a, dict) and set(a) == set(Answer.__dataclass_fields__) for a in raw):
        return None
    if not all(isinstance(v, str) for a in raw for v in a.values()):
        return None
    scalars = {k: v for k, v in row.items() if k not in ("kind", "answers")}
    if not all(isinstance(v, str) for v in scalars.values()):
        return None
    written = Written(answers=tuple(Answer(**a) for a in raw), **scalars)
    return written if _written_ok(written) else None


def _sec(row: dict[str, Any]) -> Origin | None:
    fields = {k: v for k, v in row.items() if k != "kind"}
    if set(fields) != set(Origin.__dataclass_fields__):
        return None
    if not all(isinstance(value, str) for value in fields.values()):
        return None
    origin = Origin(**fields)
    return origin if _well_formed(origin) else None


def parse(row: object, *, legacy: bool = False) -> Record | None:
    """A record from its JSON object, or None when it is not exactly a well-formed record.
    ``legacy``: a ``public-sources/1`` row, which has no ``kind`` (and is a ``sec`` record)."""
    if not isinstance(row, dict) or legacy == ("kind" in row):  # /2 rows must have a kind
        return None
    kind = row.get("kind", KIND_SEC)
    if kind == KIND_WRITTEN:
        return _written(row)
    return _sec(row) if kind == KIND_SEC else None


def dumps(origins: Sequence[Record]) -> bytes:
    """The records as one JSON document, sorted by stored name."""
    rows = [
        o.as_json() if isinstance(o, Written) else o.as_json() | {"kind": KIND_SEC}
        for o in sorted(origins, key=lambda item: item.name)
    ]
    text = json.dumps({"schema": SCHEMA, "files": rows}, indent=2, sort_keys=True)
    return (text + "\n").encode("utf-8")


def loads(raw: bytes) -> list[Record]:
    """The well-formed records of a document ``dumps`` wrote (or of a ``public-sources/1`` one);
    [] for anything else. Every record of a name that appears more than once is left out."""
    try:
        document: Any = json.loads(raw)
    except (ValueError, RecursionError):
        return []
    if not isinstance(document, dict) or document.get("schema") not in (SCHEMA, _SCHEMA_V1):
        return []
    legacy = document["schema"] == _SCHEMA_V1
    rows = document.get("files")
    found = [parse(row, legacy=legacy) for row in rows] if isinstance(rows, list) else []
    records = [origin for origin in found if origin is not None]
    names = [origin.name for origin in records]
    return [origin for origin in records if names.count(origin.name) == 1]  # a name twice: neither


def loads_all(raw: bytes) -> list[Record]:
    """The records of a document, as ``loads`` reads them; ``RecordsUnreadable`` unless every row
    is read (a row not well formed, or a name that appears twice, is not left out silently)."""
    try:
        document: Any = json.loads(raw)
    except (ValueError, RecursionError):
        raise RecordsUnreadable("the records are not a records document") from None
    rows = document.get("files") if isinstance(document, dict) else None
    records = loads(raw)
    if not isinstance(rows, list) or len(records) != len(rows):
        raise RecordsUnreadable("a record cannot be read")
    return records


def sec_only(records: Sequence[Record]) -> list[Origin]:
    """The ``sec`` records among ``records``."""
    return [r for r in records if isinstance(r, Origin)]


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


def read_verified(path: Path, sha256: str) -> bytes | None:
    """The bytes of a regular, non-link file when their SHA-256 is ``sha256``; else None."""
    if path.is_symlink() or not path.is_file():
        return None
    try:
        data = path.read_bytes()
    except OSError:
        return None
    return data if hashlib.sha256(data).hexdigest() == sha256 else None


def _answers_held(record: Record, answers: Path | None) -> bool:
    if isinstance(record, Origin):
        return True
    if answers is None or answers.is_symlink() or answers.parent.is_symlink():
        return False
    return all(file_sha256(answers / a.sha256) == a.sha256 for a in record.answers)


def file_held[R: Record](records: list[R], folder: Path) -> list[R]:
    """The records whose stored file under ``folder`` still has the recorded bytes."""
    return [r for r in records if file_sha256(folder.joinpath(*r.name.split("/"))) == r.sha256]


def still_held[R: Record](records: list[R], folder: Path, answers: Path | None = None) -> list[R]:
    """The records whose stored file under ``folder`` still has the bytes that were fetched or
    written; a ``written`` one also needs every answer held under ``answers``."""
    return [r for r in file_held(records, folder) if _answers_held(r, answers)]


def pinned_name(origin: Origin) -> str:
    """The name the launcher pins the fetched file under: ``<name>.jsonl`` for a file it reads as
    text pages, the stored name otherwise."""
    converted = PurePosixPath(origin.name).suffix.lower() in CONVERTED_SUFFIXES
    return f"{origin.name}.jsonl" if converted else origin.name


def read_file(path: Path) -> list[Record]:
    """The well-formed records of a record file; [] when there is none or it cannot be read."""
    if path.is_symlink() or not path.is_file():
        return []
    try:
        return loads(path.read_bytes())
    except OSError:
        return []


def submission_answers(files: Path) -> Path:
    """Where a submission keeps answer bytes: beside its record file, never among its files."""
    return files.parent / SUBMISSION_ANSWERS


def submission_records(files: Path, *, answers: bool = True) -> list[Record]:
    """The records of a submission's files (``files``: its ``files`` or ``sealed`` folder) whose
    stored file still has the recorded bytes and, unless ``answers`` is False, whose answers are
    kept."""
    records = read_file(files.parent / SUBMISSION_FILE)
    if answers:
        return still_held(records, files, submission_answers(files))
    return file_held(records, files)


def run_file(engine: Path, run_id: str) -> Path:
    """Where a run's records are kept: ``<engine>/public_sources/<run id>.json``."""
    if not _RUN_ID.fullmatch(run_id) or run_id in (".", "..") or run_id.endswith(".json"):
        raise ValueError(f"not a run id: {run_id!r}")
    return engine / FOLDER / f"{run_id}.json"


def answers_folder(engine: Path, run_id: str) -> Path:
    """Where a run keeps its answer bytes: ``<engine>/public_sources/<run id>/answers``."""
    return run_file(engine, run_id).with_suffix("") / "answers"


def write_atomic(path: Path, data: bytes) -> None:
    """Write ``data`` to ``path`` through a temporary name beside it, renamed into place."""
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temp.write_bytes(data)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def plain_folder(path: Path) -> Path:
    """``path`` made (with its parent) for writing; ``OSError`` when it or its parent is a link."""
    if path.is_symlink() or path.parent.is_symlink():
        raise OSError(f"a kept-answers folder is a link: {path}")
    path.mkdir(parents=True, exist_ok=True)
    return path


def copy_answers(record: Record, source: Path, target: Path) -> None:
    """Copy a written record's answer files from ``source`` to ``target``, each verified (a regular
    file, no link on the way, SHA-256 equal to its name). ``OSError`` when one is missing, linked or
    changed, or a folder is a link. A ``sec`` record has none."""
    if not isinstance(record, Written):
        return
    if source.is_symlink() or source.parent.is_symlink():
        raise AnswersChanged(f"the kept answers of {record.name} are a link: {source}")
    for answer in record.answers:
        data = read_verified(source / answer.sha256, answer.sha256)
        if data is None:
            raise AnswersChanged(
                f"an answer of {record.name} is missing or changed: {answer.sha256}"
            )
        write_atomic(plain_folder(target) / answer.sha256, data)


class AnswersChanged(OSError):
    """A kept answer is missing, linked or not the bytes its name says (not a write failure)."""


class RecordsUnreadable(OSError):
    """A run's record file is a link or cannot be read (not an answer problem)."""


def run_bytes(engine: Path, run_id: str) -> bytes | None:
    """The bytes of a run's record file; None when it has none. ``RecordsUnreadable`` when it is
    a link or cannot be read."""
    source = run_file(engine, run_id)
    if source.is_symlink():
        raise RecordsUnreadable(f"the run's records are a link: {source.name}")
    if not source.is_file():
        return None
    try:
        return source.read_bytes()
    except OSError as error:
        raise RecordsUnreadable(f"the run's records cannot be read: {error}") from error


def copy_run(engine: Path, earlier: str, later: str) -> None:
    """Keep an earlier run's records for a run made from it (a resume, whose drop folder is a
    verified copy of the earlier one). Nothing is written when the earlier run has none. Each
    written record's answers are copied first (``copy_answers``); one missing, linked or changed
    raises ``OSError`` (the resume is refused); a record file that is a link or cannot be read
    raises its subclass ``RecordsUnreadable``. The record file is copied last, byte for byte; its
    records are checked against the later run's own drop folder whenever they are read."""
    raw = run_bytes(engine, earlier)
    records = loads(raw or b"")
    if raw is None or not records:
        return
    target = run_file(engine, later)
    target.parent.mkdir(parents=True, exist_ok=True)
    for record in records:
        copy_answers(record, answers_folder(engine, earlier), answers_folder(engine, later))
    write_atomic(target, raw)


def read_run(engine: Path, run_id: str, *, answers: bool = True) -> list[Record]:
    """A run's records whose file in the run's drop folder still has the recorded bytes (and, for
    a written one, whose answers are kept); [] when the run has none, or its record file cannot be
    read."""
    try:
        path = run_file(engine, run_id)
    except ValueError:
        return []
    drop = engine / "drops" / run_id
    if not answers:
        return file_held(read_file(path), drop)
    return still_held(read_file(path), drop, answers_folder(engine, run_id))
