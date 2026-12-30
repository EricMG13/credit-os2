"""Verify rollback against a quiescent snapshot using code from the trusted N-1 ZIP."""

import argparse
import hashlib
import importlib.util
import json
import logging
import re
import shutil
import sqlite3
import sys
from collections.abc import Iterator, Mapping
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from stat import S_IFMT, S_IFREG, S_ISREG
from tempfile import TemporaryDirectory, TemporaryFile
from typing import cast
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipExtFile, ZipFile, ZipInfo
from zlib import error as ZlibError

from deploy_workflow.accounts.watchlists import _JOURNAL_FIELDS
from deploy_workflow.storage_core import external_authority as ar
from deploy_workflow.storage_core.ops_health import STORE_SCHEMA_CHECKS, evaluate_ops_health

_LOG = logging.getLogger(__name__)
_TEXT_LIMIT, _MEMBER_LIMIT, _ARCHIVE_LIMIT = 16 * 1024**2, 256 * 1024**2, 1024**3
_COMMIT, _MANIFEST, _ROLLBACK = "SOURCE-COMMIT.txt", "bundle-manifest.json", "rollback.json"
_READER = "src/n1_rollback_reader.py"
_SCHEMA_VERSION = "SELECT value FROM meta WHERE key='schema_version'"
_ADDITIVE = {"watchlists.db", "screens.db"}
_USER_VERSION = {"host_private.db", "shared_catalog.db", "_engine/market.sqlite"}
_R6_FIELDS = (
    "revoked_grants",
    "disabled_accounts",
    "invalidated_sessions_before",
    "invalidated_previews_before",
    "withdrawn_notes",
    "revoked_desk_memberships",
    "suspended_connectors",
    "revoked_feature_grants",
    "revoked_signal_sources",
)
_INPUT_ERRORS = (OSError, EOFError, ValueError, TypeError, RuntimeError, ImportError, SyntaxError)
type _Revocation = int | str | tuple[int, str] | datetime
type _BundleLink = dict[str, object] | None


class Reason(StrEnum):
    DIGEST = "digest_mismatch"
    LINK = "missing_rollback_link"
    UNKNOWN = "unknown_n1_compatibility"
    SCHEMA = "incompatible_schema_downgrade"
    AUTHORITY = "authority_incomplete"
    UNSUPPORTED = "unsupported_n1_revocation"
    PROBE = "n1_revocation_enforcement_failed"


class _Refused(Exception):
    """A verification phase refused the inputs with a Reason."""


@dataclass(frozen=True)
class RollbackInputs:
    candidate_zip: Path
    previous_zip: Path
    stores_dir: Path
    n1_compat_spec: Path
    authority: Path


@dataclass(frozen=True)
class RollbackVerificationResult:
    passed: bool
    reason_code: Reason | None = None


def _regular(path: Path) -> None:
    if not S_ISREG(path.lstat().st_mode):
        raise OSError("Expected a regular file")


def _read_small(path: Path) -> bytes:
    _regular(path)
    with path.open("rb") as stream:
        data = stream.read(_TEXT_LIMIT + 1)
    if len(data) > _TEXT_LIMIT:
        raise ValueError("Oversized metadata")
    return data


def _object(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise TypeError("Expected a JSON object")
    return value


def _decode(data: bytes) -> dict[str, object]:
    value = json.loads(
        data.decode(),
        object_pairs_hook=ar._unique_json_object,
        parse_constant=ar._reject_json_constant,
    )
    return _object(value)


def _safe_path(name: str) -> bool:
    return re.search(r"[\x00-\x1f\x7f\\:]", name) is None and all(
        part and not part.endswith((".", " ")) for part in name.split("/")
    )


def _safe_member(entry: ZipInfo) -> bool:
    # These compression methods support bounded decompression in ZipExtFile.
    regular = S_IFMT(entry.external_attr >> 16) in (0, S_IFREG)
    supported = entry.compress_type in (ZIP_STORED, ZIP_DEFLATED)
    name = entry.filename
    return regular and supported and entry.orig_filename == name and _safe_path(name)


def _read_bundle(archive: ZipFile) -> tuple[str, _BundleLink, bytes]:
    entries = archive.infolist()
    if (
        len(entries) > 10_000
        or len({entry.filename.casefold() for entry in entries}) != len(entries)
        or sum(e.file_size for e in entries) > _ARCHIVE_LIMIT
        or not all(map(_safe_member, entries))
    ):
        raise ValueError("Invalid archive inventory")
    hashes: dict[str, str] = {}
    metadata = dict.fromkeys((_COMMIT, _MANIFEST, _ROLLBACK, _READER), b"")
    for entry in entries:
        name = entry.filename
        textual = name in metadata or name.lower().endswith((".json", ".txt"))
        member_limit = _TEXT_LIMIT if textual else _MEMBER_LIMIT
        if entry.file_size > member_limit:
            raise ValueError("Oversized archive member")
        with archive.open(entry) as member:
            if name in metadata:
                metadata[name] = member.read(entry.file_size + 1)
                hashes[name] = hashlib.sha256(metadata[name]).hexdigest()
            else:
                hashes[name] = hashlib.file_digest(cast(ZipExtFile, member), "sha256").hexdigest()
            if member.tell() != entry.file_size:
                raise ValueError("Archive member size mismatch")
    if not re.fullmatch(rb"[0-9a-f]{40}\n", source := metadata[_COMMIT]):
        raise ValueError("Invalid bundle commit")
    commit = source[:-1].decode("ascii")
    manifest, rollback = _decode(metadata[_MANIFEST]), _decode(metadata[_ROLLBACK])
    if manifest.get("source_commit") != commit or rollback.get("source_commit") != commit:
        raise ValueError("Conflicting bundle commits")
    hashes.pop(_MANIFEST, None)
    if manifest.get("files") != hashes:
        raise ValueError("Manifest inventory or digest mismatch")
    match rollback.get("previous_bundle", False):
        case None:
            return commit, None, metadata[_READER]
        case {"name": str(name), "sha256": str(link_sha), **extra}:
            safe = _safe_path(name) and not re.search(r"/|\.\.", name)
            if not extra and safe and re.fullmatch(r"[0-9a-f]{64}", link_sha):
                return commit, {"name": name, "sha256": link_sha}, metadata[_READER]
    raise ValueError("Invalid previous bundle link")


def _verified_bundle(path: Path) -> tuple[str, tuple[str, _BundleLink, bytes]]:
    _regular(path)
    checksum = _read_small(path.with_name(f"{path.name}.sha256"))
    # Hash and inspect the same private archive bytes before any bundled code runs.
    with path.open("rb") as source, TemporaryFile() as stream:
        hasher = hashlib.sha256()
        while chunk := source.read(65536):
            if stream.tell() + len(chunk) > _ARCHIVE_LIMIT + _TEXT_LIMIT:
                raise ValueError("Oversized bundle")
            hasher.update(chunk)
            stream.write(chunk)
        digest = hasher.hexdigest()
        if checksum != f"{digest}  {path.name}\n".encode():
            raise ValueError("Bundle checksum mismatch")
        with ZipFile(stream) as archive:
            return digest, _read_bundle(archive)


def _strings(value: object, *, reason: Reason = Reason.UNKNOWN) -> set[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise _Refused(reason)
    return set(value)


def _compatibility(path: Path, commit: str) -> tuple[dict[str, dict[str, object]], set[str]]:
    spec = _decode(_read_small(path))
    entries = _object(spec.get("stores"))
    if spec.get("source_commit") != commit or entries.keys() != STORE_SCHEMA_CHECKS.keys():
        raise ValueError("Compatibility does not cover this revision and all nine stores")
    caps = {name: _object(entry) for name, entry in entries.items()}
    if caps["iq.db"].get("journal_mode") != STORE_SCHEMA_CHECKS["iq.db"][0]:
        raise ValueError("Incomplete IQ capabilities")
    return caps, _strings(spec.get("supported_r6_fields"))


def _version(value: object) -> int:
    if type(value) is not int or value < 0:
        raise _Refused(Reason.UNKNOWN)
    return value


def _check_versioned(db: sqlite3.Connection, name: str, cap: dict[str, object]) -> None:
    query = "PRAGMA user_version" if name in _USER_VERSION else _SCHEMA_VERSION
    version = int(db.execute(query).fetchone()[0])
    if version > _version(cap.get("max_version")):
        raise ValueError("Reader does not support store version")
    if name != "iq.db":
        return
    rows = db.execute("SELECT key,value FROM meta WHERE key GLOB '*_schema_version'")
    actual = {key.removesuffix("_schema_version"): int(value) for key, value in rows}
    families = cap.get("families")
    if not isinstance(families, dict) or actual.keys() - families.keys():
        raise _Refused(Reason.UNKNOWN)
    if any(version > _version(families[key]) for key, version in actual.items()):
        raise ValueError("Reader does not support IQ family versions")


def _check_additive(db: sqlite3.Connection, name: str, cap: dict[str, object]) -> None:
    columns = {row[0] for row in db.execute("SELECT name FROM pragma_table_info(?)", (name[:-3],))}
    if not set(_JOURNAL_FIELDS) <= _strings(cap.get("required_columns")) <= columns:
        raise ValueError("Reader does not support the additive store schema")
    receipts = _strings(cap.get("receipt_columns"), reason=Reason.SCHEMA)
    actual = {row[0] for row in db.execute("SELECT name FROM pragma_table_info('save_operations')")}
    if "binding_digest" not in receipts or not receipts <= actual:
        raise ValueError("Reader does not support the save operation receipts")
    if name == "screens.db":
        sql = "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT GLOB 'sqlite_*'"
        if _strings(cap.get("required_tables")) != {row[0] for row in db.execute(sql)}:
            raise ValueError("Reader does not support the screen tables")


def _fingerprint(parts: Mapping[str, str]) -> str:
    canonical = json.dumps(sorted(parts.items()), separators=(",", ":")).encode()
    return hashlib.sha256(canonical).hexdigest()


def _copy_snapshot(root: Path, scratch: Path) -> str:
    parts: dict[str, str] = {}
    if root.is_symlink() or (root / "_engine").is_symlink():
        raise OSError("Linked snapshot directory")
    (scratch / "_engine").mkdir(parents=True)
    for name in STORE_SCHEMA_CHECKS:
        files: dict[str, str] = {}
        for suffix in ("", "-wal", "-journal"):
            source = root / (name + suffix)
            if suffix and not (source.exists() or source.is_symlink()):
                continue
            _regular(source)
            with shutil.copyfile(source, scratch / (name + suffix)).open("rb") as stream:
                files[suffix] = hashlib.file_digest(stream, "sha256").hexdigest()
        parts[name] = _fingerprint(files)
    return _fingerprint(parts)


def _authority(inputs: RollbackInputs, scratch: Path) -> tuple[ar.Authority, str]:
    try:
        if inputs.authority.resolve().is_relative_to(inputs.stores_dir.resolve()):
            raise ValueError("Authority must be separate from the store snapshot")
        data = _read_small(inputs.authority)
        captured = scratch.parent / "authority.json"
        captured.write_bytes(data)
        auth = ar.read_authority(authority_path=captured)
        if not ar.is_reconciliation_complete(auth):
            raise _Refused(Reason.AUTHORITY)
        return auth, hashlib.sha256(data).hexdigest()
    except (OSError, ar.AuthorityUnavailableError, ValueError) as error:
        raise _Refused(Reason.AUTHORITY) from error


def _inspect_stores(scratch: Path, caps: dict[str, dict[str, object]], auth: ar.Authority) -> None:
    paths = {name: scratch / name for name in STORE_SCHEMA_CHECKS}
    report = evaluate_ops_health(paths, authority=auth, check_fts=False, isolated_snapshot=True)
    if report.reads_closed_stores:
        raise _Refused(Reason.SCHEMA)
    for name, path in paths.items():
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
            check = _check_additive if name in _ADDITIVE else _check_versioned
            check(db, name, caps[name])


def _revocations(auth: ar.Authority) -> Iterator[tuple[str, _Revocation]]:
    for field in _R6_FIELDS:
        value = getattr(auth, field)
        for entry in (value,) if isinstance(value, datetime) else value or ():
            yield field, entry


def _key(field: str, entry: _Revocation) -> str:
    payload = entry.isoformat() if isinstance(entry, datetime) else entry
    return f"{field}:{json.dumps(payload, separators=(',', ':'))}"


def _run_isolated_n1_probe(scratch: Path, reader: bytes) -> object:
    """Run the trusted bundle's probe in-process against scratch copies of the stores.

    Checksums and the rollback link establish consistency of the supplied ZIPs.
    The caller establishes their provenance before supplying executable code.
    """
    if not reader:
        raise _Refused(Reason.PROBE)
    authority = _decode(_read_small(scratch.parent / "authority.json"))
    path = scratch.parent / "n1_bundle" / _READER
    path.parent.mkdir(parents=True)
    path.write_bytes(reader)
    module_name = scratch.parent.name.replace("-", "_")
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise _Refused(Reason.PROBE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
        probe = getattr(module, "probe_revocations", None)
        if not callable(probe) or getattr(probe, "__module__", None) != module_name:
            raise _Refused(Reason.PROBE)
        return probe(scratch, authority)
    except _Refused:
        raise
    except Exception as error:
        # Bundled code can raise arbitrary exceptions. Fail the proof without printing its data.
        _LOG.warning("N-1 reader refused verification (%s)", type(error).__name__)
        raise _Refused(Reason.PROBE) from error
    finally:
        sys.modules.pop(module_name, None)


def _observations(path: Path, pins: tuple[object, ...]) -> dict[str, object]:
    record = _decode(_read_small(path))
    keys = "source_commit restore_generation authority_revision stores_sha256 authority_sha256"
    actual = tuple(record.get(key) for key in keys.split())
    if actual != pins or type(record.get("restore_generation")) is not int:
        raise ValueError("Observations are for another reader or restore")
    return _object(record.get("outcomes"))


def _confirm_denials(outcomes: object, required: set[str]) -> None:
    if not isinstance(outcomes, Mapping) or any(outcomes.get(key) != "denied" for key in required):
        raise ValueError("Missing N-1 denial")


def verify_release_rollback(
    inputs: RollbackInputs,
    *,
    reader_probe_json: Path | None = None,
) -> RollbackVerificationResult:
    """Verify bundles, compatibility and Tuesday reader denials offline."""
    stage = Reason.DIGEST
    try:
        _, (_, link, _) = _verified_bundle(inputs.candidate_zip)
        digest, (commit, _, reader) = _verified_bundle(inputs.previous_zip)
        if link is None:
            raise _Refused(Reason.LINK)
        if link != {"name": inputs.previous_zip.name, "sha256": digest}:
            raise _Refused(Reason.DIGEST)
        stage = Reason.UNKNOWN
        caps, supported = _compatibility(inputs.n1_compat_spec, commit)
        stage = Reason.SCHEMA
        with TemporaryDirectory(prefix="rollback-verify-") as directory:
            scratch = Path(directory) / "stores"
            stores_sha256 = _copy_snapshot(inputs.stores_dir, scratch)
            auth, authority_sha256 = _authority(inputs, scratch)
            _inspect_stores(scratch, caps, auth)
            if any(field not in supported for field, _ in _revocations(auth)):
                raise _Refused(Reason.UNSUPPORTED)
            required = {_key(field, entry) for field, entry in _revocations(auth)}
            stage = Reason.PROBE
            _confirm_denials(_run_isolated_n1_probe(scratch, reader), required)
            if reader_probe_json is not None:
                pins = (commit, auth.generation, auth.revision, stores_sha256, authority_sha256)
                _confirm_denials(_observations(reader_probe_json, pins), required)
    except _Refused as error:
        return RollbackVerificationResult(False, Reason(error.args[0]))
    except (*_INPUT_ERRORS, BadZipFile, sqlite3.Error, ZlibError, SystemExit):
        return RollbackVerificationResult(False, stage)
    return RollbackVerificationResult(True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for field in RollbackInputs.__dataclass_fields__:
        parser.add_argument("--" + field.replace("_", "-"), required=True, type=Path)
    parser.add_argument("--reader-probe-json", type=Path)
    parser.add_argument("--json", action="store_true")
    args = vars(parser.parse_args())
    json_output, probe = args.pop("json"), args.pop("reader_probe_json")
    result = verify_release_rollback(RollbackInputs(**args), reader_probe_json=probe)
    message = "PASS" if result.passed else f"REFUSED: {result.reason_code}"
    print(json.dumps(asdict(result)) if json_output else message)
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
