"""Verify an offline release rollback against a quiescent nine-store snapshot.

Probe JSON pins source_commit, restore_generation, authority_revision, stores_sha256 and
authority_sha256 (raw file hash). Store fingerprints hash sorted compact JSON [name, digest]
pairs. Each store digest hashes the same pairs keyed by suffix ("", "-wal", "-journal").
Outcome keys are 'field:<compact JSON value>', with cutoffs as UTC ISO-8601 strings.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sqlite3
from collections.abc import Callable, Iterator, Mapping
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from stat import S_IFMT, S_IFREG, S_ISREG
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile, ZipInfo
from zlib import error as ZlibError

from deploy_workflow.storage_core.external_authority import (
    Authority,
    AuthorityUnavailableError,
    _reject_json_constant,
    _unique_json_object,
    is_reconciliation_complete,
    read_authority,
)

_TEXT_LIMIT = 16 * 1024**2
_MEMBER_LIMIT = 256 * 1024**2
_ARCHIVE_LIMIT = 1024**3
_ENTRY_LIMIT = 10_000
_COMMIT = "SOURCE-COMMIT.txt"
_MANIFEST = "bundle-manifest.json"
_ROLLBACK = "rollback.json"
_META = "SELECT value FROM meta WHERE key = 'schema_version'"
_SCHEMA_META = "SELECT value FROM schema_meta WHERE key = 'schema_version'"
_VERSIONS: dict[str, str | None] = {
    **dict.fromkeys(("accounts.db", "iq.db", "library.db", "signal.db"), _META),
    **dict.fromkeys(("host_private.db", "shared_catalog.db"), _SCHEMA_META),
    "_engine/market.sqlite": None,
}
_COLUMNS = (
    {"origin_state", "origin_cause", "revision_id"}
    | {"restore_generation", "pending_marker", "create_result"}
)
_ADDITIVE = {
    "watchlists.db": {"watchlists", "save_operations"},
    "screens.db": {"screens", "screen_app_refs", "baselines", "notifications"}
    | {"market_cut_over", "market_matched", "save_operations"},
}
_IQ_FAMILIES = (
    {"chat", "iq1b", "iq1bfork", "iq1bqueue", "thesis", "iq2chat"}
    | {"iq2workbench", "iq2stepholds", "iq2notes", "publications", "monitoring", "scenarios"}
)
_REVOCATIONS = (
    ("revoked_grants", "suspended_connectors", "disabled_accounts", "revoked_feature_grants")
    + ("withdrawn_notes", "invalidated_sessions_before", "invalidated_previews_before")
    + ("revoked_signal_sources", "revoked_desk_memberships")
)


class Reason(StrEnum):
    DIGEST = "digest_mismatch"
    LINK = "missing_rollback_link"
    UNKNOWN = "unknown_n1_compatibility"
    SCHEMA = "incompatible_schema_downgrade"
    AUTHORITY = "authority_incomplete"
    UNSUPPORTED = "unsupported_n1_revocation"
    PROBE = "n1_revocation_enforcement_failed"


class _Refused(ValueError):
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


def _decode(data: bytes | bytearray) -> dict[str, object]:
    value: object = json.loads(
        data.decode(), object_pairs_hook=_unique_json_object, parse_constant=_reject_json_constant
    )
    return _object(value)


def _safe_member(entry: ZipInfo) -> bool:
    name = entry.filename
    return (
        entry.orig_filename == name
        and S_IFMT(entry.external_attr >> 16) in (0, S_IFREG)
        # These methods support bounded decompression in ZipExtFile.
        and entry.compress_type in (ZIP_STORED, ZIP_DEFLATED)
        and re.search(r"[\x00-\x1f\x7f\\:]", name) is None
        and all(part and not part.endswith((".", " ")) for part in name.split("/"))
    )


def _read_bundle(archive: ZipFile) -> tuple[str, object]:
    entries = archive.infolist()
    if (
        len(entries) > _ENTRY_LIMIT
        or len({entry.filename.casefold() for entry in entries}) != len(entries)
        or not all(map(_safe_member, entries))
    ):
        raise ValueError("Invalid archive inventory")
    metadata = {name: bytearray() for name in (_COMMIT, _MANIFEST, _ROLLBACK)}
    hashes: dict[str, str] = {}
    remaining = _ARCHIVE_LIMIT
    for entry in entries:
        name = entry.filename
        member_limit = _TEXT_LIMIT if name.lower().endswith((".json", ".txt")) else _MEMBER_LIMIT
        limit = min(remaining, member_limit)
        if entry.file_size > limit:
            raise ValueError("Oversized archive member")
        digest, size = hashlib.sha256(), 0
        with archive.open(entry) as member:
            while chunk := member.read(65536):
                size += len(chunk)
                if size > limit:
                    raise ValueError("Oversized archive member")
                digest.update(chunk)
                if name in metadata:
                    metadata[name].extend(chunk)
        if size != entry.file_size:
            raise ValueError("Archive member size mismatch")
        hashes[name] = digest.hexdigest()
        remaining -= size
    if not re.fullmatch(rb"[0-9a-f]{40}\n", metadata[_COMMIT]):
        raise ValueError("Invalid bundle commit")
    commit = metadata[_COMMIT][:-1].decode("ascii")
    manifest, rollback = _decode(metadata[_MANIFEST]), _decode(metadata[_ROLLBACK])
    if manifest.get("source_commit") != commit or rollback.get("source_commit") != commit:
        raise ValueError("Conflicting bundle commits")
    hashes.pop(_MANIFEST, None)
    if manifest.get("files") != hashes:
        raise ValueError("Manifest inventory or digest mismatch")
    return commit, rollback.get("previous_bundle")


def _verified_bundle(path: Path) -> tuple[str, str, object]:
    try:
        _regular(path)
        receipt = _read_small(path.with_name(f"{path.name}.sha256"))
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if receipt != f"{digest}  {path.name}\n".encode():
                raise ValueError("Bundle checksum mismatch")
            with ZipFile(stream) as archive:
                commit, link = _read_bundle(archive)
    except (OSError, EOFError, ValueError, TypeError, BadZipFile, RuntimeError, ZlibError) as error:
        raise _Refused(Reason.DIGEST) from error
    return commit, digest, link


def _strings(value: object) -> set[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError("Expected a list of strings")
    return set(value)


def _compatibility(path: Path, commit: str) -> tuple[dict[str, dict[str, object]], set[str]]:
    try:
        spec = _decode(_read_small(path))
        entries = _object(spec.get("stores"))
        store_keys = _VERSIONS.keys() | _ADDITIVE.keys()
        if spec.get("source_commit") != commit or entries.keys() != store_keys:
            raise ValueError("Compatibility does not cover this revision and all nine stores")
        caps = {name: _object(entry) for name, entry in entries.items()}
        for name in _VERSIONS:
            _version(caps[name].get("max_version"))
        for name in _ADDITIVE:
            _strings(caps[name].get("required_columns"))
        _strings(caps["screens.db"].get("required_tables"))
        families = _object(caps["iq.db"].get("families"))
        if caps["iq.db"].get("journal_mode") != "delete" or not _IQ_FAMILIES <= families.keys():
            raise ValueError("Incomplete IQ capabilities")
        for version in families.values():
            _version(version)
        return caps, _strings(spec.get("supported_r6_fields"))
    except (OSError, TypeError, ValueError, RecursionError) as error:
        raise _Refused(Reason.UNKNOWN) from error


def _readonly(path: Path) -> closing[sqlite3.Connection]:
    return closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True))


def _version(value: object, *, stored: bool = False) -> int:
    if stored and isinstance(value, str) and re.fullmatch(r"[1-9][0-9]*", value):
        value = int(value)
    if type(value) is not int or value < int(stored):
        raise ValueError("Invalid schema version")
    return value


def _check_versioned(db: sqlite3.Connection, name: str, cap: dict[str, object]) -> None:
    query = _VERSIONS[name]
    version = _version(db.execute(query or "PRAGMA user_version").fetchone()[0], stored=True)
    if query == _SCHEMA_META and version != db.execute("PRAGMA user_version").fetchone()[0]:
        raise ValueError("Conflicting store versions")
    if version > _version(cap["max_version"]):
        raise ValueError("Reader does not support store version")
    if name != "iq.db":
        return
    if db.execute("PRAGMA journal_mode").fetchone()[0] != cap["journal_mode"]:
        raise ValueError("IQ requires DELETE journal mode")
    suffix = "_schema_version"
    sql = "SELECT key, value FROM meta WHERE substr(key, ?) = ?"
    rows = db.execute(sql, (-len(suffix), suffix))
    actual = {key.removesuffix(suffix): _version(value, stored=True) for key, value in rows}
    families = _object(cap["families"])
    if _IQ_FAMILIES - actual.keys() or any(
        version > _version(families.get(family)) for family, version in actual.items()
    ):
        raise ValueError("Reader does not support IQ family versions")


def _check_additive(db: sqlite3.Connection, name: str, cap: dict[str, object]) -> None:
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
    required = _ADDITIVE[name]
    supported = _strings(cap["required_tables"]) if name == "screens.db" else required
    columns = _strings(cap["required_columns"])
    actual = {row[0] for row in db.execute("SELECT name FROM pragma_table_info(?)", (name[:-3],))}
    receipt = db.execute(
        "SELECT 1 FROM pragma_table_info('save_operations') WHERE name = 'binding_digest'"
    ).fetchone()
    if not required <= supported <= tables or not _COLUMNS <= columns <= actual or receipt is None:
        raise ValueError("Reader does not support the additive store schema")


def _fingerprint(parts: Mapping[str, str]) -> str:
    canonical = json.dumps(sorted(parts.items()), separators=(",", ":")).encode()
    return hashlib.sha256(canonical).hexdigest()


def _inspect_stores(root: Path, scratch: Path, caps: dict[str, dict[str, object]]) -> str:
    parts: dict[str, str] = {}
    try:
        if root.is_symlink() or (root / "_engine").is_symlink():
            raise OSError("Linked snapshot directory")
        for name, cap in caps.items():
            target = scratch / name
            target.parent.mkdir(parents=True, exist_ok=True)
            files: dict[str, str] = {}
            for suffix in ("", "-wal", "-journal"):
                source = root / (name + suffix)
                if suffix and not (source.exists() or source.is_symlink()):
                    continue
                _regular(source)
                with shutil.copyfile(source, scratch / (name + suffix)).open("rb") as stream:
                    files[suffix] = hashlib.file_digest(stream, "sha256").hexdigest()
            parts[name] = _fingerprint(files)
            with _readonly(target) as db:
                check = _check_additive if name in _ADDITIVE else _check_versioned
                check(db, name, cap)
    except (OSError, ValueError, TypeError, sqlite3.Error) as error:
        raise _Refused(Reason.SCHEMA) from error
    return _fingerprint(parts)


def _authority(inputs: RollbackInputs, scratch: Path) -> tuple[Authority, str]:
    try:
        if inputs.authority.resolve().is_relative_to(inputs.stores_dir.resolve()):
            raise ValueError("Authority must be separate from the store snapshot")
        data = _read_small(inputs.authority)
        captured = scratch.parent / "authority.json"
        captured.write_bytes(data)
        auth = read_authority(authority_path=captured)
        with _readonly(scratch / "host_private.db") as db:
            row = db.execute(
                "SELECT generation, authority_revision FROM host_restore_state WHERE singleton = 1"
            ).fetchone()
        gen, rev = row if row is not None else (None, None)
        if type(gen) is not int or not isinstance(rev, str):
            raise TypeError("Missing or invalid restore pins")
        if not is_reconciliation_complete(auth, expected_generation=gen, expected_revision=rev):
            raise ValueError("Restore pins disagree with external authority")
    except (OSError, AuthorityUnavailableError, TypeError, ValueError, sqlite3.Error) as error:
        raise _Refused(Reason.AUTHORITY) from error
    return auth, hashlib.sha256(data).hexdigest()


def _denials(auth: Authority, supported: set[str]) -> Iterator[str]:
    for field in _REVOCATIONS:
        value = getattr(auth, field)
        if not value:
            continue
        if field not in supported:
            raise _Refused(Reason.UNSUPPORTED)
        entries = (value.isoformat(),) if isinstance(value, datetime) else value
        for entry in entries:
            yield f"{field}:{json.dumps(entry, separators=(',', ':'))}"


def _observations(
    path: Path, commit: str, auth: Authority, stores_sha256: str, authority_sha256: str
) -> dict[str, object]:
    record = _decode(_read_small(path))
    keys = "source_commit restore_generation authority_revision stores_sha256 authority_sha256"
    expected = (commit, auth.generation, auth.revision, stores_sha256, authority_sha256)
    actual = tuple(record.get(key) for key in keys.split())
    if actual != expected or type(record.get("restore_generation")) is not int:
        raise ValueError("Observations are for another reader or restore")
    return _object(record.get("outcomes"))


def verify_release_rollback(
    inputs: RollbackInputs,
    *,
    reader_probe: Callable[[Path, Authority], Mapping[str, str]] | None = None,
    reader_probe_json: Path | None = None,
) -> RollbackVerificationResult:
    """Verify bundles, compatibility and Tuesday reader denials offline."""
    try:
        _, _, link = _verified_bundle(inputs.candidate_zip)
        commit, digest, _ = _verified_bundle(inputs.previous_zip)
        if link is None:
            raise _Refused(Reason.LINK)
        if link != {"name": inputs.previous_zip.name, "sha256": digest}:
            raise _Refused(Reason.DIGEST)
        caps, supported = _compatibility(inputs.n1_compat_spec, commit)
        with TemporaryDirectory(prefix="rollback-verify-") as directory:
            scratch = Path(directory) / "stores"
            stores_sha256 = _inspect_stores(inputs.stores_dir, scratch, caps)
            auth, authority_sha256 = _authority(inputs, scratch)
            required = set(_denials(auth, supported))
            try:
                outcomes: Mapping[str, object]
                if reader_probe is not None and reader_probe_json is None:
                    outcomes = reader_probe(scratch, auth)
                elif reader_probe_json is not None and reader_probe is None:
                    outcomes = _observations(
                        reader_probe_json, commit, auth, stores_sha256, authority_sha256
                    )
                else:
                    raise ValueError("Supply one N-1 observation source")
                if not isinstance(outcomes, Mapping) or any(
                    outcomes.get(key) != "denied" for key in required
                ):
                    raise ValueError("Missing N-1 denial")
            except (OSError, TypeError, ValueError, sqlite3.Error, RuntimeError) as error:
                raise _Refused(Reason.PROBE) from error
    except _Refused as error:
        return RollbackVerificationResult(False, Reason(error.args[0]))
    except OSError:
        return RollbackVerificationResult(False, Reason.SCHEMA)
    return RollbackVerificationResult(True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    inputs_flags = ("candidate-zip", "previous-zip", "stores-dir", "n1-compat-spec", "authority")
    for flag in (*inputs_flags, "reader-probe-json"):
        parser.add_argument(f"--{flag}", required=True, type=Path)
    parser.add_argument("--json", action="store_true")
    args = vars(parser.parse_args())
    json_output, probe = args.pop("json"), args.pop("reader_probe_json")
    result = verify_release_rollback(RollbackInputs(**args), reader_probe_json=probe)
    message = "PASS" if result.passed else f"REFUSED: {result.reason_code}"
    print(json.dumps(asdict(result)) if json_output else message)
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
