"""Host entitlement authority and restore epoch, kept outside the SQLite backup."""

import json
import os
import shutil
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from .protocols import StoreError

AUTHORITY_ENV = "CREDIT_OS_IQ_AUTHORITY"
_MAX_GENERATION = 2**63 - 1


class AuthorityUnavailableError(StoreError):
    """The external entitlement record could not be trusted."""


@dataclass(frozen=True)
class Authority:
    revision: str
    generation: int
    now: datetime
    revoked_grants: frozenset[tuple[int, str]]
    suspended_connectors: frozenset[str] = frozenset()

    def revoked_issuers(self, actor_id: int) -> set[str]:
        return {issuer_grant_key(key) for actor, key in self.revoked_grants if actor == actor_id}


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
    try:
        path = Path(os.environ[AUTHORITY_ENV]) if path is None else path
        if not path.is_absolute() or path.is_symlink():
            raise ValueError
        path = path.resolve(strict=True)
        if not path.is_file() or any(path.is_relative_to(root.resolve()) for root in outside):
            raise ValueError
        raw = json.loads(path.read_text(encoding="utf-8"))
        revision, generation = raw["authority_revision"], raw["restore_generation"]
        dated = datetime.fromisoformat(raw["dated_at"])
        now = clock() if clock is not None else datetime.now(UTC)
        if not isinstance(revision, str) or not revision or type(generation) is not int:
            raise ValueError
        if not 0 <= generation <= _MAX_GENERATION or now.utcoffset() is None or dated > now:
            raise ValueError
        grants = raw["revoked_grants"]
        if not isinstance(grants, list):
            raise TypeError
        revoked: set[tuple[int, str]] = set()
        for grant in grants:
            actor, issuer = _grant(grant)
            revoked.add((actor, issuer))
            # Restore also deletes grants stored under the original case-sensitive key.
            raw_id = grant["issuer_id"]
            revoked.add((actor, raw_id[3:] if raw_id[:3].casefold() == "id:" else raw_id))
        suspended = raw.get("suspended_connectors", [])
        if not isinstance(suspended, list) or any(
            not isinstance(connector, str)
            or not connector.strip()
            or connector != connector.strip()
            for connector in suspended
        ):
            raise ValueError
        authority = Authority(
            revision, generation, now.astimezone(UTC), frozenset(revoked), frozenset(suspended)
        )
        return path, raw, authority
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise AuthorityUnavailableError("The library cannot be read right now.") from error


def issuer_grant_key(issuer: str) -> str:
    if issuer[:3].casefold() == "id:":
        return issuer[3:].casefold()
    if issuer[:5].casefold() == "name:":
        return "name:" + issuer[5:].casefold()
    return issuer if ":" in issuer else issuer.casefold()


def _grant(grant: object) -> tuple[int, str]:
    if not isinstance(grant, dict):
        raise TypeError
    actor, issuer = grant["actor_id"], grant["issuer_id"]
    if type(actor) is not int or not isinstance(issuer, str):
        raise ValueError
    normalized = issuer_grant_key(issuer)
    if not normalized:
        raise ValueError
    return actor, normalized


def advance_generation(outside: Iterable[Path], *, authority_path: Path | None = None) -> Authority:
    outside = tuple(outside)
    path, _, _ = _read(None, outside, authority_path)
    lock = path.with_suffix(path.suffix + ".restore-lock")
    try:
        lock.mkdir(mode=0o700)
        try:
            _, raw, current = _read(None, outside, path)
            if current.generation == _MAX_GENERATION:
                raise AuthorityUnavailableError("The library cannot be read right now.")
            raw["restore_generation"] = current.generation + 1
            with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temp = Path(stream.name)
                try:
                    stream.write(json.dumps(raw).encode())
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
    except OSError as error:
        raise AuthorityUnavailableError("The library cannot be read right now.") from error
