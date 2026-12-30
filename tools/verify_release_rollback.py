"""Verify an offline release rollback against a quiescent nine-store snapshot.

Retained N-1 observations on an isolated copy of the supplied snapshot use a JSON
object with source_commit, restore_generation, authority_revision and outcomes.
Outcome keys are '<authority field>:<compact JSON value>', with pairs as arrays
and cutoff times as UTC ISO-8601 strings.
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
from stat import S_ISLNK, S_ISREG
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile, ZipInfo
from zlib import error as CompressionError

from deploy_workflow.storage_core.external_authority import (
    Authority,
    AuthorityUnavailableError,
    is_reconciliation_complete,
    read_authority,
)

_TEXT_LIMIT = 16 * 1024 * 1024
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
_COLUMNS = {"origin_state", "origin_cause", "revision_id"} | {
    "restore_generation", "pending_marker", "create_result"
}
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
    "revoked_grants",
    "suspended_connectors",
    "disabled_accounts",
    "revoked_feature_grants",
    "withdrawn_notes",
    "invalidated_sessions_before",
    "invalidated_previews_before",
    "revoked_signal_sources",
    "revoked_desk_memberships",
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
    def __init__(self, reason: Reason) -> None:
        super().__init__(reason)
        self.reason = reason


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


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def _object(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def _decode(data: bytes) -> dict[str, object]:
    return _object(json.loads(data.decode("utf-8"), object_pairs_hook=_unique))


def _safe_member(entry: ZipInfo) -> bool:
    name = entry.filename
    parts = name.split("/")
    return (
        entry.orig_filename == name
        and not S_ISLNK(entry.external_attr >> 16)
        and "\\" not in name
        and ":" not in name
        and all(part and not part.endswith((".", " ")) for part in parts)
        and (not name.lower().endswith((".json", ".txt")) or entry.file_size <= _TEXT_LIMIT)
    )


def _read_bundle(archive: ZipFile) -> tuple[str, object]:
    entries = archive.infolist()
    names = {entry.filename for entry in entries}
    distinct = len({name.casefold() for name in names})
    if distinct != len(entries) or not all(map(_safe_member, entries)):
        raise ValueError("Duplicate or unsafe archive members")
    if not {_COMMIT, _MANIFEST, _ROLLBACK} <= names or archive.testzip() is not None:
        raise ValueError("Invalid archive members")
    commit_bytes = archive.read(_COMMIT)
    if not re.fullmatch(rb"[0-9a-f]{40}\n", commit_bytes):
        raise ValueError("Invalid bundle commit")
    commit = commit_bytes[:-1].decode("ascii")
    manifest = _decode(archive.read(_MANIFEST))
    rollback = _decode(archive.read(_ROLLBACK))
    files = _object(manifest.get("files"))
    if manifest.get("source_commit") != commit or rollback.get("source_commit") != commit:
        raise ValueError("Conflicting bundle commits")
    if files.keys() != names - {_MANIFEST}:
        raise ValueError("Manifest inventory mismatch")
    for name, expected in files.items():
        with archive.open(name) as member:
            if hashlib.file_digest(member, "sha256").hexdigest() != expected:
                raise ValueError("Manifest digest mismatch")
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
    except (OSError, EOFError, ValueError, BadZipFile, RuntimeError, CompressionError) as error:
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
            _cap(caps[name].get("max_version"))
        for name in _ADDITIVE:
            _strings(caps[name].get("required_columns"))
        _strings(caps["screens.db"].get("required_tables"))
        iq = caps["iq.db"]
        families = _object(iq.get("families"))
        if iq.get("journal_mode") != "delete" or not _IQ_FAMILIES <= families.keys():
            raise ValueError("Incomplete IQ capabilities")
        for version in families.values():
            _cap(version)
        return caps, _strings(spec.get("supported_r6_fields"))
    except (OSError, ValueError, RecursionError) as error:
        raise _Refused(Reason.UNKNOWN) from error


def _cap(value: object) -> int:
    if type(value) is not int or value < 0:
        raise ValueError("Invalid version capability")
    return value


def _readonly(path: Path) -> closing[sqlite3.Connection]:
    return closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True))


def _version(value: object) -> int:
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]*", value):
        return int(value)
    if type(value) is int and value > 0:
        return value
    raise ValueError("Invalid SQLite version")


def _check_version(db: sqlite3.Connection, name: str, cap: dict[str, object]) -> None:
    query = _VERSIONS[name]
    version: int | None = None
    if query is not None:
        row = db.execute(query).fetchone()
        version = _version(row[0] if row is not None else None)
    if query != _META:
        pragma = _version(db.execute("PRAGMA user_version").fetchone()[0])
        if version is not None and version != pragma:
            raise ValueError("Conflicting store versions")
        version = pragma
    if version is None or version > _cap(cap["max_version"]):
        raise ValueError("Reader does not support store version")


def _check_iq(db: sqlite3.Connection, cap: dict[str, object]) -> None:
    if db.execute("PRAGMA journal_mode").fetchone()[0] != cap["journal_mode"]:
        raise ValueError("IQ requires DELETE journal mode")
    suffix = "_schema_version"
    sql = "SELECT key, value FROM meta WHERE substr(key, ?) = ?"
    rows = db.execute(sql, (-len(suffix), suffix))
    actual = {key.removesuffix(suffix): _version(value) for key, value in rows}
    families = _object(cap["families"])
    if not _IQ_FAMILIES <= actual.keys() or any(
        name not in families or version > _cap(families[name]) for name, version in actual.items()
    ):
        raise ValueError("Reader does not support IQ family versions")


def _check_additive(db: sqlite3.Connection, name: str, cap: dict[str, object]) -> None:
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
    required = _ADDITIVE[name]
    if name == "screens.db":
        supported = _strings(cap["required_tables"])
        if not required <= supported <= tables:
            raise ValueError("Reader does not support the screens tables")
    columns = _strings(cap["required_columns"])
    actual = {row[0] for row in db.execute("SELECT name FROM pragma_table_info(?)", (name[:-3],))}
    receipt = db.execute(
        "SELECT 1 FROM pragma_table_info('save_operations') WHERE name = 'binding_digest'"
    ).fetchone()
    if not required <= tables or not _COLUMNS <= columns <= actual or receipt is None:
        raise ValueError("Reader does not support the additive store schema")


def _copy_store(source: Path, target: Path) -> None:
    if source.parent.is_symlink():
        raise OSError("Linked store directory")
    _regular(source)
    shutil.copyfile(source, target)
    # The snapshot may include committed changes not yet checkpointed into the WAL database.
    for suffix in ("-wal", "-journal"):
        sidecar = source.with_name(source.name + suffix)
        if sidecar.exists() or sidecar.is_symlink():
            _regular(sidecar)
            shutil.copyfile(sidecar, target.with_name(target.name + suffix))


def _inspect_stores(root: Path, scratch: Path, caps: dict[str, dict[str, object]]) -> None:
    try:
        if root.is_symlink():
            raise OSError("Linked snapshot directory")
        for name, cap in caps.items():
            target = scratch / name
            target.parent.mkdir(exist_ok=True)
            _copy_store(root / name, target)
            with _readonly(target) as db:
                if name in _ADDITIVE:
                    _check_additive(db, name, cap)
                else:
                    _check_version(db, name, cap)
                if name == "iq.db":
                    _check_iq(db, cap)
    except (OSError, ValueError, TypeError, sqlite3.Error) as error:
        raise _Refused(Reason.SCHEMA) from error


def _authority(inputs: RollbackInputs, scratch: Path) -> Authority:
    try:
        _regular(inputs.authority)
        auth = read_authority(
            authority_path=inputs.authority.absolute(), outside=(scratch, inputs.stores_dir)
        )
        with _readonly(scratch / "host_private.db") as db:
            row = db.execute(
                "SELECT generation, authority_revision FROM host_restore_state WHERE singleton = 1"
            ).fetchone()
        if row is None or type(row[0]) is not int or not isinstance(row[1], str):
            raise ValueError("Missing restore pins")
        if not is_reconciliation_complete(
            auth, expected_generation=row[0], expected_revision=row[1]
        ):
            raise ValueError("Restore pins disagree with external authority")
    except (OSError, AuthorityUnavailableError, ValueError, sqlite3.Error) as error:
        raise _Refused(Reason.AUTHORITY) from error
    return auth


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


def _observations(path: Path, commit: str, auth: Authority) -> dict[str, object]:
    record = _decode(_read_small(path))
    generation = record.get("restore_generation")
    if (
        record.get("source_commit") != commit
        or type(generation) is not int
        or generation != auth.generation
        or record.get("authority_revision") != auth.revision
    ):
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
            scratch = Path(directory)
            _inspect_stores(inputs.stores_dir, scratch, caps)
            auth = _authority(inputs, scratch)
            required = set(_denials(auth, supported))
            try:
                outcomes: Mapping[str, object]
                if reader_probe is not None and reader_probe_json is None:
                    outcomes = reader_probe(scratch, auth)
                elif reader_probe_json is not None and reader_probe is None:
                    outcomes = _observations(reader_probe_json, commit, auth)
                else:
                    raise ValueError("Supply one N-1 observation source")
                if not isinstance(outcomes, Mapping) or any(
                    outcomes.get(key) != "denied" for key in required
                ):
                    raise ValueError("Missing N-1 denial")
            except (OSError, ValueError, sqlite3.Error, RuntimeError) as error:
                raise _Refused(Reason.PROBE) from error
    except _Refused as error:
        return RollbackVerificationResult(False, error.reason)
    except OSError:
        return RollbackVerificationResult(False, Reason.SCHEMA)
    return RollbackVerificationResult(True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    inputs_flags = ("candidate-zip", "previous-zip", "stores-dir", "n1-compat-spec", "authority")
    for flag in (*inputs_flags, "reader-probe-json"):
        parser.add_argument(f"--{flag}", required=True, type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    inputs = RollbackInputs(
        args.candidate_zip, args.previous_zip, args.stores_dir, args.n1_compat_spec, args.authority
    )
    result = verify_release_rollback(inputs, reader_probe_json=args.reader_probe_json)
    if args.json:
        print(json.dumps(asdict(result)))
    else:
        print("PASS" if result.passed else f"REFUSED: {result.reason_code}")
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
