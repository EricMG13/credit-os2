"""Host entitlement authority and restore epoch, kept outside the SQLite backup."""

import json
import os
import re
import shutil
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TypeGuard

from .protocols import StoreError

AUTHORITY_ENV = "CREDIT_OS_IQ_AUTHORITY"
_MAX_SQLITE_INT = (1 << 63) - 1
_UNAVAILABLE = "The library cannot be read right now."
_OFFSET_SUFFIX = re.compile(
    r"(?:[Zz]|[+-](?:[01][0-9]|2[0-3])(?:(?::[0-5][0-9]){1,2}|(?:[0-5][0-9]){1,2})?)\Z"
)
_SUB_MICROSECOND = re.compile(r"[.,][0-9]{6}[0-9]*[1-9]")


class AuthorityUnavailableError(StoreError):
    """The external entitlement record could not be trusted."""


@dataclass(frozen=True)
class Authority:
    revision: str
    generation: int
    now: datetime
    revoked_grants: frozenset[tuple[int, str]]
    suspended_connectors: frozenset[str] = frozenset()
    disabled_accounts: frozenset[int] = frozenset()
    revoked_feature_grants: frozenset[tuple[int, str]] = frozenset()
    withdrawn_notes: frozenset[str] = frozenset()
    invalidated_sessions_before: datetime | None = None
    invalidated_previews_before: datetime | None = None
    revoked_signal_sources: frozenset[str] = frozenset()
    revoked_desk_memberships: frozenset[tuple[int, str]] = frozenset()
    reconciliation_complete: bool | None = None

    def revoked_issuers(self, actor_id: int) -> set[str]:
        return {issuer_grant_key(key) for actor, key in self.revoked_grants if actor == actor_id}


def is_reconciliation_complete(
    authority: Authority | None,
    *,
    expected_generation: int | None = None,
    expected_revision: str | None = None,
) -> bool:
    """Require a completed authority record matching any supplied restore pins."""
    return (
        isinstance(authority, Authority)
        and authority.reconciliation_complete is True
        and _valid_revision(authority.revision)
        and _valid_generation(authority.generation)
        and (
            expected_generation is None
            or (type(expected_generation) is int and authority.generation == expected_generation)
        )
        and (expected_revision is None or authority.revision == expected_revision)
    )


def _valid_revision(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and bool(value.strip())


def _valid_generation(value: object) -> TypeGuard[int]:
    return type(value) is int and 0 <= value <= _MAX_SQLITE_INT


def read_authority(
    *,
    clock: Callable[[], datetime] | None = None,
    outside: Iterable[Path] = (),
    authority_path: Path | None = None,
) -> Authority:
    return _read(clock, outside, authority_path)[2]


def _read(
    clock: Callable[[], datetime] | None, outside: Iterable[Path], path: Path | None = None
) -> tuple[Path, dict[str, object], Authority]:
    if path is None:
        try:
            path = Path(os.environ[AUTHORITY_ENV])
        except KeyError as error:
            raise AuthorityUnavailableError(_UNAVAILABLE) from error

    try:
        if not path.is_absolute() or path.is_symlink():
            raise ValueError
        path = path.resolve(strict=True)
        if not path.is_file() or any(path.is_relative_to(root.resolve()) for root in outside):
            raise ValueError
        content = path.read_text(encoding="utf-8")
        raw: object = json.loads(
            content, object_pairs_hook=_unique_json_object, parse_constant=_reject_json_constant
        )
        if not isinstance(raw, dict):
            raise TypeError
        now = clock() if clock is not None else datetime.now(UTC)
        return path, raw, _parse_authority(raw, now)
    except (OSError, KeyError, TypeError, ValueError, OverflowError, RecursionError):
        raise AuthorityUnavailableError(_UNAVAILABLE) from None


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _reject_json_constant(_: str) -> None:
    raise ValueError


def _parse_authority(raw: dict[str, object], now: datetime) -> Authority:
    revision, generation = raw["authority_revision"], raw["restore_generation"]
    if not _valid_revision(revision) or not _valid_generation(generation):
        raise ValueError
    if now.utcoffset() is None:
        raise ValueError
    if _timestamp(raw["dated_at"]) > now:
        raise ValueError
    now = now.astimezone(UTC)
    return Authority(
        revision=revision,
        generation=generation,
        now=now,
        revoked_grants=_issuer_grants(raw["revoked_grants"]),
        suspended_connectors=_identifiers(raw.get("suspended_connectors", [])),
        disabled_accounts=frozenset(
            _positive_int(value) for value in _entries(raw.get("disabled_accounts", []))
        ),
        revoked_feature_grants=_actor_keys(
            raw.get("revoked_feature_grants", []), "feature", casefold=True
        ),
        withdrawn_notes=frozenset(
            _note_id(value) for value in _entries(raw.get("withdrawn_notes", []))
        ),
        invalidated_sessions_before=_optional_timestamp(
            raw.get("invalidated_sessions_before"), now
        ),
        invalidated_previews_before=_optional_timestamp(
            raw.get("invalidated_previews_before"), now
        ),
        revoked_signal_sources=_identifiers(raw.get("revoked_signal_sources", [])),
        revoked_desk_memberships=_actor_keys(raw.get("revoked_desk_memberships", []), "desk_id"),
        reconciliation_complete=_completion(raw),
    )


def _entries(value: object) -> list[object]:
    if not isinstance(value, list):
        raise TypeError
    return value


def _positive_int(value: object) -> int:
    if type(value) is not int or not 1 <= value <= _MAX_SQLITE_INT:
        raise ValueError
    return value


def _identifier(value: object) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError
    return value


def _identifiers(value: object) -> frozenset[str]:
    return frozenset(_identifier(entry) for entry in _entries(value))


def _actor_keys(value: object, key: str, *, casefold: bool = False) -> frozenset[tuple[int, str]]:
    expected_keys = {"actor_id", key}
    pairs: set[tuple[int, str]] = set()
    for entry in _entries(value):
        if not isinstance(entry, dict) or entry.keys() != expected_keys:
            raise ValueError
        actor = _positive_int(entry["actor_id"])
        identifier = _identifier(entry[key])
        pairs.add((actor, identifier.casefold() if casefold else identifier))
    return frozenset(pairs)


def _note_id(value: object) -> str:
    if isinstance(value, str):
        return _identifier(value)
    return str(_positive_int(value))


def _optional_timestamp(value: object, now: datetime) -> datetime | None:
    if value is None:
        return None
    stamp = _timestamp(value)
    if stamp > now:
        raise ValueError
    return stamp


def _timestamp(value: object) -> datetime:
    """Read a UTC instant only when datetime can represent it exactly."""
    if not isinstance(value, str):
        raise TypeError
    if _OFFSET_SUFFIX.search(value) is None or _SUB_MICROSECOND.search(value) is not None:
        raise ValueError
    stamp = datetime.fromisoformat(value[:-1] + "Z" if value.endswith("z") else value)
    if stamp.utcoffset() is None:
        raise ValueError
    return stamp.astimezone(UTC)


def _completion(raw: dict[str, object]) -> bool | None:
    if "reconciliation_complete" not in raw:
        return None
    complete = raw["reconciliation_complete"]
    if type(complete) is not bool:
        raise ValueError
    return complete


def strip_id_prefix(issuer: str) -> str:
    return issuer[3:] if issuer[:3].casefold() == "id:" else issuer


def issuer_grant_key(issuer: str) -> str:
    rest = strip_id_prefix(issuer)
    if rest[:5].casefold() == "name:":
        return "name:" + rest[5:].casefold()
    return rest if ":" in rest else rest.casefold()


def _issuer_grants(value: object) -> frozenset[tuple[int, str]]:
    revoked: set[tuple[int, str]] = set()
    for grant in _entries(value):
        if not isinstance(grant, dict):
            raise TypeError
        actor, issuer = _positive_int(grant["actor_id"]), _identifier(grant["issuer_id"])
        rest = _identifier(strip_id_prefix(issuer))
        if strip_id_prefix(rest) != rest:
            # Keep the wire spelling so consumers still strip exactly one prefix.
            revoked.add((actor, issuer))
        else:
            revoked.add((actor, issuer_grant_key(issuer)))
            revoked.add((actor, rest))
    return frozenset(revoked)


def advance_generation(outside: Iterable[Path], *, authority_path: Path | None = None) -> Authority:
    try:
        outside = tuple(outside)
        path, _, _ = _read(None, outside, authority_path)
        lock = path.with_suffix(path.suffix + ".restore-lock")
        lock.mkdir(mode=0o700)
        try:
            _, raw, current = _read(None, outside, path)
            if current.generation == _MAX_SQLITE_INT:
                raise AuthorityUnavailableError(_UNAVAILABLE)
            raw["restore_generation"] = current.generation + 1
            with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temp = Path(stream.name)
                try:
                    stream.write(json.dumps(raw, allow_nan=False).encode())
                    stream.flush()
                    shutil.copymode(path, temp)
                    os.fsync(stream.fileno())
                    stream.close()
                    temp.replace(path)
                finally:
                    temp.unlink(missing_ok=True)
            if os.name == "posix":
                directory = os.open(path.parent, os.O_RDONLY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            return _read(None, outside, path)[2]
        finally:
            lock.rmdir()
    except (OSError, RecursionError, ValueError):
        raise AuthorityUnavailableError(_UNAVAILABLE) from None
