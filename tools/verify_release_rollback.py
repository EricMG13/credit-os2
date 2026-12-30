"""Verify an offline release rollback against a quiescent nine-store snapshot."""

import argparse
import hashlib
import json
import re
import shutil
import sqlite3
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack, closing
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path
from stat import S_IFMT, S_IFREG, S_ISREG
from tempfile import TemporaryDirectory
from typing import Literal
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile, ZipInfo
from zlib import error as ZlibError

from deploy_workflow.accounts.watchlists import _JOURNAL_FIELDS
from deploy_workflow.storage_core import external_authority as ar
from deploy_workflow.storage_core.external_authority import Authority
from deploy_workflow.storage_core.ops_health import (
    STORE_SCHEMA_CHECKS,
    check_edition_grant,
    evaluate_ops_health,
)

_TEXT_LIMIT, _MEMBER_LIMIT, _ARCHIVE_LIMIT = 16 * 1024**2, 256 * 1024**2, 1024**3
_COMMIT, _MANIFEST, _ROLLBACK = "SOURCE-COMMIT.txt", "bundle-manifest.json", "rollback.json"
_SCHEMA_VERSION = "SELECT value FROM meta WHERE key='schema_version'"
_ADDITIVE = {"watchlists.db", "screens.db"}
_USER_VERSION = {"host_private.db", "shared_catalog.db", "_engine/market.sqlite"}
_HOST = "host_private.db"
_VISIBLE = {
    "withdrawn_notes": """SELECT 1 FROM research_notes n WHERE n.idea_id=? AND n.status!='withdrawn'
        AND NOT EXISTS (SELECT 1 FROM pub_withdrawals WHERE note_id=n.idea_id)""",
    "revoked_desk_memberships": "SELECT 1 FROM desk_roster WHERE account_id=? AND desk_id=? "
    "AND status='active'",
    "suspended_connectors": "SELECT 1 FROM connector_state WHERE connector_id=? "
    "AND status NOT IN ('suspended','retired')",
    "revoked_feature_grants": "SELECT 1 FROM user_feature_grants WHERE user_id=? "
    "AND fold(feature)=? AND enabled=1",
    "revoked_signal_sources": "SELECT 1 FROM sources WHERE id=? AND ai_permitted=1",
}
_PROBE_STORES = {"withdrawn_notes": "iq.db", "revoked_signal_sources": "signal.db"}
_GRANTS = ("revoked_grants", "disabled_accounts")
_CUTOFFS = ("invalidated_sessions_before", "invalidated_previews_before")
_INPUT_ERRORS = (OSError, EOFError, ValueError, TypeError, RuntimeError)
type _Revocation = int | str | tuple[int, str] | datetime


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
    return (
        entry.orig_filename == entry.filename
        and S_IFMT(entry.external_attr >> 16) in (0, S_IFREG)
        # These methods support bounded decompression in ZipExtFile.
        and entry.compress_type in (ZIP_STORED, ZIP_DEFLATED)
        and _safe_path(entry.filename)
    )


def _read_bundle(archive: ZipFile) -> tuple[str, dict[str, object] | None]:
    entries = archive.infolist()
    if (
        len(entries) > 10_000
        or len({entry.filename.casefold() for entry in entries}) != len(entries)
        or sum(e.file_size for e in entries) > _ARCHIVE_LIMIT
        or not all(map(_safe_member, entries))
    ):
        raise ValueError("Invalid archive inventory")
    hashes: dict[str, str] = {}
    metadata = dict.fromkeys((_COMMIT, _MANIFEST, _ROLLBACK), b"")
    for entry in entries:
        name = entry.filename
        member_limit = _TEXT_LIMIT if name.lower().endswith((".json", ".txt")) else _MEMBER_LIMIT
        if entry.file_size > member_limit:
            raise ValueError("Oversized archive member")
        with archive.open(entry) as member:
            hasher = hashlib.sha256()
            if name in metadata:
                metadata[name] = member.read(entry.file_size + 1)
                hasher.update(metadata[name])
            while chunk := member.read(65536):
                hasher.update(chunk)
            hashes[name] = hasher.hexdigest()
            if member.tell() != entry.file_size:
                raise ValueError("Archive member size mismatch")
    source = metadata[_COMMIT]
    if not re.fullmatch(rb"[0-9a-f]{40}\n", source):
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
            return commit, None
        case {"name": str(name), "sha256": str(link_sha), **extra}:
            safe = _safe_path(name) and not re.search(r"/|\.\.", name)
            if not extra and safe and re.fullmatch(r"[0-9a-f]{64}", link_sha):
                return commit, {"name": name, "sha256": link_sha}
    raise ValueError("Invalid previous bundle link")


def _verified_bundle(path: Path) -> tuple[str, str, dict[str, object] | None]:
    _regular(path)
    checksum = _read_small(path.with_name(f"{path.name}.sha256"))
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if checksum != f"{digest}  {path.name}\n".encode():
            raise ValueError("Bundle checksum mismatch")
        with ZipFile(stream) as archive:
            commit, link = _read_bundle(archive)
            return commit, digest, link


def _strings(value: object) -> set[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise _Refused(Reason.UNKNOWN)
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


def _readonly(path: Path) -> closing[sqlite3.Connection]:
    return closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True))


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


def _authority(inputs: RollbackInputs, scratch: Path) -> tuple[Authority, str]:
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


def _inspect_stores(scratch: Path, caps: dict[str, dict[str, object]], auth: Authority) -> None:
    paths = {name: scratch / name for name in STORE_SCHEMA_CHECKS}
    report = evaluate_ops_health(paths, authority=auth, check_fts=False, isolated_snapshot=True)
    if report.reads_closed_stores:
        raise _Refused(Reason.SCHEMA)
    for name, path in paths.items():
        with _readonly(path) as db:
            check = _check_additive if name in _ADDITIVE else _check_versioned
            check(db, name, caps[name])


def _revocations(auth: Authority) -> Iterator[tuple[str, _Revocation]]:
    for field in (*_GRANTS, *_CUTOFFS, *_VISIBLE):
        value = getattr(auth, field)
        for entry in (value,) if isinstance(value, datetime) else value or ():
            yield field, entry


def _key(field: str, entry: _Revocation) -> str:
    payload = entry.isoformat() if isinstance(entry, datetime) else entry
    return f"{field}:{json.dumps(payload, separators=(',', ':'))}"


def _cutoff_allows(db: sqlite3.Connection, auth: Authority, field: str, cutoff: datetime) -> bool:
    if field == "invalidated_sessions_before":
        rows = db.execute(
            "SELECT s.expires_at,s.created_at FROM sessions s JOIN accounts a ON a.id=s.account_id "
            "WHERE a.disabled=0 AND s.expires_at!=s.created_at"
        )
        return any(
            datetime.fromisoformat(expires) > auth.now and datetime.fromisoformat(created) < cutoff
            for expires, created in rows
        )
    # Starter handles and operation capabilities both have a one-hour lifetime.
    rows = db.execute(
        "SELECT expires_at FROM iq_starter_handles WHERE generation=? "
        "UNION ALL SELECT expires_at FROM iq_operation_capabilities WHERE generation=?",
        (auth.generation, auth.generation),
    )
    return any(auth.now < datetime.fromisoformat(e) < cutoff + timedelta(hours=1) for (e,) in rows)


def _access_open(
    stores: Mapping[str, sqlite3.Connection], auth: Authority, field: str, entry: _Revocation
) -> bool:
    host = stores[_HOST]
    if isinstance(entry, datetime):
        db = stores["accounts.db"] if field == "invalidated_sessions_before" else host
        return _cutoff_allows(db, auth, field, entry)
    if field in _VISIBLE:
        db = stores[_PROBE_STORES.get(field, _HOST)]
        args = entry if isinstance(entry, tuple) else (entry,)
        return db.execute(_VISIBLE[field], args).fetchone() is not None
    # An account-wide check uses the public issuer scope and needs no edition revision.
    actor, issuer = entry if isinstance(entry, tuple) else (int(entry), "id:")
    label: Literal["private", "public"] = "private" if field == "revoked_grants" else "public"
    return not check_edition_grant(
        host, auth, actor_id=actor, issuer_id=issuer, revision_id="", mnpi_label=label
    ).access_closed


def _run_isolated_n1_probe(
    scratch_dir: Path, auth: Authority, n1_zip: Path, n1_commit: str
) -> Mapping[str, str]:
    """Observe live denials using the local reader contract for the verified bundle."""
    with ExitStack() as stack:
        stores = {
            name: stack.enter_context(_readonly(scratch_dir / name))
            for name in (_HOST, "iq.db", "signal.db", "accounts.db")
        }
        stores[_HOST].create_function("fold", 1, str.casefold, deterministic=True)
        return {
            _key(field, entry): "allowed" if _access_open(stores, auth, field, entry) else "denied"
            for field, entry in _revocations(auth)
        }


def _observations(path: Path, pins: tuple[object, ...]) -> dict[str, object]:
    record = _decode(_read_small(path))
    keys = "source_commit restore_generation authority_revision stores_sha256 authority_sha256"
    actual = tuple(record.get(key) for key in keys.split())
    if actual != pins or type(record.get("restore_generation")) is not int:
        raise ValueError("Observations are for another reader or restore")
    return _object(record.get("outcomes"))


def _confirm_denials(outcomes: Mapping[str, object], required: set[str]) -> None:
    if not isinstance(outcomes, Mapping) or any(outcomes.get(key) != "denied" for key in required):
        raise ValueError("Missing N-1 denial")


def verify_release_rollback(
    inputs: RollbackInputs,
    *,
    reader_probe: Callable[[Path, Authority], Mapping[str, str]] | None = None,
    reader_probe_json: Path | None = None,
) -> RollbackVerificationResult:
    """Verify bundles, compatibility and Tuesday reader denials offline."""
    stage = Reason.DIGEST
    try:
        _, _, link = _verified_bundle(inputs.candidate_zip)
        commit, digest, _ = _verified_bundle(inputs.previous_zip)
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
            outcomes = (
                _run_isolated_n1_probe(scratch, auth, inputs.previous_zip, commit)
                if reader_probe is None
                else reader_probe(scratch, auth)
            )
            _confirm_denials(outcomes, required)
            if reader_probe_json is not None:
                pins = (commit, auth.generation, auth.revision, stores_sha256, authority_sha256)
                _confirm_denials(_observations(reader_probe_json, pins), required)
    except _Refused as error:
        return RollbackVerificationResult(False, Reason(error.args[0]))
    except (*_INPUT_ERRORS, BadZipFile, sqlite3.Error, ZlibError):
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
