"""Verify and record narrowly scoped owner authority for IQ publication."""

import hashlib
import hmac
import json
import logging
import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Final

from deploy_workflow.accounts.store import utc_text, write_transaction
from deploy_workflow.iq import claims_policy

OWNER_VERIFICATION_KEY_FINGERPRINT: Final[str] = ""
ACTIVATION_KEY = "iq_publication_activation"
REVOKED_ENVELOPES_KEY = "iq_publication_revoked_envelopes"
CONTROLLED_PROOF = "d04a_controlled_proof"
HELD = "owner_decisions_pending"
_SHA = re.compile(r"[0-9a-f]{40}")
_ENVELOPE_DIGEST = re.compile(r"[0-9a-f]{64}")
_HEX = re.compile(r"[0-9a-fA-F]+")
_LOG = logging.getLogger(__name__)
_ENVELOPE_FIELDS = {"signed_payload", "public_key_hex", "signature_hex"}
_FIELDS = frozenset(
    {
        "version",
        "state",
        "policy_digest",
        "build_sha",
        "venue",
        "allowed_authors",
        "allowed_audience",
        "expires_at",
    }
)

# RFC 8032 §§5.1.1–5.1.4. Extended Edwards coordinates avoid a field
# inversion on each addition. Verification operates only on public inputs.
_P = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, -1, _P) % _P
_ROOT_MINUS_ONE = pow(2, (_P - 1) // 4, _P)
type _Point = tuple[int, int, int, int]
_IDENTITY: _Point = (0, 1, 1, 0)


def _decode_point(encoded: bytes) -> _Point | None:
    packed = int.from_bytes(encoded, "little")
    sign, y = packed >> 255, packed & (2**255 - 1)
    if y >= _P:
        return None
    y_squared = y * y % _P
    square = (y_squared - 1) * pow((_D * y_squared + 1) % _P, _P - 2, _P) % _P
    x = pow(square, (_P + 3) // 8, _P)
    if x * x % _P != square:
        x = x * _ROOT_MINUS_ONE % _P
    if x * x % _P != square or (x == 0 and sign):
        return None
    if x % 2 != sign:
        x = _P - x
    return x, y, 1, x * y % _P


def _add(left: _Point, right: _Point) -> _Point:
    x1, y1, z1, t1 = left
    x2, y2, z2, t2 = right
    a = (y1 - x1) * (y2 - x2) % _P
    b = (y1 + x1) * (y2 + x2) % _P
    c, d = 2 * _D * t1 * t2 % _P, 2 * z1 * z2 % _P
    e, f, g, h = b - a, d - c, d + c, b + a
    return e * f % _P, g * h % _P, f * g % _P, e * h % _P


def _multiply(point: _Point, scalar: int) -> _Point:
    result = _IDENTITY
    while scalar:
        if scalar & 1:
            result = _add(result, point)
        scalar >>= 1
        point = _add(point, point)
    return result


def _equal(left: _Point, right: _Point) -> bool:
    return (left[0] * right[2] - right[0] * left[2]) % _P == 0 and (
        left[1] * right[2] - right[1] * left[2]
    ) % _P == 0


def _base_point() -> _Point:
    point = _decode_point(bytes.fromhex("58" + "66" * 31))
    if point is None:
        raise RuntimeError("The Ed25519 base point failed to decode.")
    return point


_BASE = _base_point()


def verify_ed25519(public_key: bytes, message: bytes, signature: bytes) -> bool:
    """Verify a pure Ed25519 signature using RFC 8032 §5.1.7."""
    if len(public_key) != 32 or len(signature) != 64:
        return False
    encoded_r = signature[:32]
    scalar = int.from_bytes(signature[32:], "little")
    public, nonce = _decode_point(public_key), _decode_point(encoded_r)
    if scalar >= _L or public is None or nonce is None:
        return False
    if _equal(_multiply(public, 8), _IDENTITY):
        return False
    challenge = int.from_bytes(hashlib.sha512(encoded_r + public_key + message).digest(), "little")
    expected = _add(_multiply(nonce, 8), _multiply(public, 8 * (challenge % _L)))
    return _equal(_multiply(_BASE, 8 * scalar), expected)


@dataclass(frozen=True)
class PublicationConfig:
    build_sha: str
    venue: str
    trusted_key_fingerprint: str = OWNER_VERIFICATION_KEY_FINGERPRINT


@dataclass(frozen=True)
class Grant:
    allowed_authors: tuple[int, ...]
    allowed_audience: tuple[int, ...]
    expires_at: datetime

    @property
    def policy(self) -> claims_policy.PolicyV2:
        return replace(claims_policy.SHIPPED_V2, approved=True)


class ActivationRefused(ValueError):
    pass


def canonical_json(value: object) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )


def _envelope_digest(envelope: dict[str, object]) -> str:
    normalized = {
        "signed_payload": envelope["signed_payload"],
        "public_key_hex": str(envelope["public_key_hex"]).lower(),
        "signature_hex": str(envelope["signature_hex"]).lower(),
    }
    return hashlib.sha256(canonical_json(normalized).encode("ascii")).hexdigest()


def _try_envelope_digest(raw: str | None) -> str | None:
    if raw is None:
        return None
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict) and parsed.keys() == _ENVELOPE_FIELDS:
            return _envelope_digest(parsed)
    except (ValueError, RecursionError):
        return None
    return None


def audience_ids(value: object) -> tuple[int, ...]:
    if not isinstance(value, list) or not value:
        raise ActivationRefused("invalid_audience")
    if any(type(item) is not int or not 0 < item < 2**53 for item in value):
        raise ActivationRefused("invalid_audience")
    if len(value) != len(set(value)):
        raise ActivationRefused("invalid_audience")
    return tuple(sorted(value))


def _hex(value: object, size: int) -> bytes:
    if not isinstance(value, str) or len(value) != size or _HEX.fullmatch(value) is None:
        raise ActivationRefused("invalid_activation")
    return bytes.fromhex(value)


def _matches(value: object, reference: str) -> bool:
    return isinstance(value, str) and value.isascii() and hmac.compare_digest(value, reference)


def _validate_scope(payload: dict[str, object], config: PublicationConfig) -> None:
    if payload.get("state") != CONTROLLED_PROOF:
        raise ActivationRefused("authority_state_not_permitted")
    if set(payload) != _FIELDS or payload.get("version") != "1":
        raise ActivationRefused("invalid_activation")
    if not _matches(payload["policy_digest"], claims_policy.SHIPPED_V2.policy_digest):
        raise ActivationRefused("authority_policy_mismatch")
    if _SHA.fullmatch(config.build_sha) is None or not _matches(
        payload["build_sha"], config.build_sha
    ):
        raise ActivationRefused("authority_build_mismatch")
    if (
        not config.venue.strip()
        or config.venue.strip().casefold() in {"production", "desk", "unconfigured"}
        or payload["venue"] != config.venue
    ):
        raise ActivationRefused("authority_venue_mismatch")


def _validate_expiry(value: object, now: datetime) -> datetime:
    if not isinstance(value, str) or not value.endswith(("+00:00", "Z")):
        raise ActivationRefused("invalid_activation")
    try:
        expiry = datetime.fromisoformat(value)
    except ValueError:
        raise ActivationRefused("invalid_activation") from None
    if expiry.utcoffset() != timedelta(0) or now.utcoffset() is None or now >= expiry:
        raise ActivationRefused("authority_expired")
    return expiry


def _validate(envelope: object, config: PublicationConfig, now: datetime) -> Grant:
    if not config.trusted_key_fingerprint:
        raise ActivationRefused(HELD)
    if not isinstance(envelope, dict) or envelope.keys() != _ENVELOPE_FIELDS:
        raise ActivationRefused("invalid_activation")
    payload = envelope["signed_payload"]
    if not isinstance(payload, dict):
        raise ActivationRefused("invalid_activation")
    _validate_scope(payload, config)
    expiry = _validate_expiry(payload["expires_at"], now)
    grant = Grant(
        audience_ids(payload["allowed_authors"]), audience_ids(payload["allowed_audience"]), expiry
    )
    key = _hex(envelope["public_key_hex"], 64)
    fingerprint = _hex(config.trusted_key_fingerprint, 64)
    if not hmac.compare_digest(hashlib.sha256(key).digest(), fingerprint):
        raise ActivationRefused("authority_key_mismatch")
    signature = _hex(envelope["signature_hex"], 128)
    if not verify_ed25519(key, canonical_json(payload).encode("ascii"), signature):
        raise ActivationRefused("invalid_signature")
    return grant


def _setting(db: sqlite3.Connection, key: str = ACTIVATION_KEY) -> str | None:
    row = db.execute("SELECT value_json FROM adm_settings WHERE key = ?", (key,)).fetchone()
    return str(row[0]) if row is not None else None


def _revoked_digests(db: sqlite3.Connection) -> set[str]:
    raw = _setting(db, REVOKED_ENVELOPES_KEY)
    if raw is None:
        return set()
    try:
        digests = json.loads(raw)
    except (ValueError, RecursionError):
        raise ActivationRefused("invalid_activation") from None
    if not isinstance(digests, list) or any(
        not isinstance(digest, str) or _ENVELOPE_DIGEST.fullmatch(digest) is None
        for digest in digests
    ):
        raise ActivationRefused("invalid_activation")
    return set(digests)


def _audit_revoked_digests(db: sqlite3.Connection) -> set[str]:
    rows = db.execute(
        """SELECT action, before_json, after_json FROM adm_audit_log
           WHERE target = ? AND action IN (?, ?) AND before_json IS NOT NULL""",
        (ACTIVATION_KEY, "publication_activation_revoke", "publication_activation_record"),
    ).fetchall()
    digests: set[str] = set()
    for action, before_json, after_json in rows:
        before_digest = _try_envelope_digest(before_json)
        if before_digest is None:
            continue
        if (
            action == "publication_activation_revoke"
            or before_digest != _try_envelope_digest(after_json)
        ):
            digests.add(before_digest)
    return digests


def _audit_recorded_digests(db: sqlite3.Connection) -> set[str]:
    rows = db.execute(
        """SELECT after_json FROM adm_audit_log
           WHERE target = ? AND action = ? AND after_json IS NOT NULL""",
        (ACTIVATION_KEY, "publication_activation_record"),
    )
    digests: set[str] = set()
    for (after_json,) in rows:
        if (digest := _try_envelope_digest(after_json)) is not None:
            digests.add(digest)
    return digests


def _all_revoked_digests(db: sqlite3.Connection) -> set[str]:
    return _revoked_digests(db) | _audit_revoked_digests(db)


def active_grant(
    host_db: sqlite3.Connection, *, config: PublicationConfig, now: datetime
) -> Grant | None:
    if not config.trusted_key_fingerprint or (raw := _setting(host_db)) is None:
        return None
    try:
        parsed = json.loads(raw)
        grant = _validate(parsed, config, now)
        if _envelope_digest(parsed) in _all_revoked_digests(host_db):
            _LOG.warning("Stored publication activation is revoked by history.")
            return None
        return grant
    except (ValueError, RecursionError):
        return None


def verify_activation(
    host_db: sqlite3.Connection,
    *,
    actor_id: int,
    audience_ids: Sequence[int],
    config: PublicationConfig,
    now: datetime,
) -> claims_policy.PolicyV2 | None:
    grant = active_grant(host_db, config=config, now=now)
    return grant.policy if grant is not None and permits(grant, actor_id, audience_ids) else None


def permits(grant: Grant, actor_id: int, intended: Sequence[int]) -> bool:
    return (
        type(actor_id) is int
        and actor_id in grant.allowed_authors
        and bool(intended)
        and all(type(item) is int for item in intended)
        and len(set(intended)) == len(intended)
        and set(intended).issubset(grant.allowed_audience)
    )


def _write_setting(
    db: sqlite3.Connection, key: str, value_json: str, actor_id: int, stamp: str
) -> None:
    db.execute(
        """INSERT INTO adm_settings (key, value_json, updated_by, updated_at) VALUES (?, ?, ?, ?)
           ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,
           updated_by=excluded.updated_by, updated_at=excluded.updated_at""",
        (key, value_json, actor_id, stamp),
    )


def _write_activation(
    db: sqlite3.Connection, value: object, actor_id: int, stamp: str, action: str
) -> None:
    before, after = _setting(db), canonical_json(value)
    _write_setting(db, ACTIVATION_KEY, after, actor_id, stamp)
    db.execute(
        """INSERT INTO adm_audit_log
           (actor_id, action, target, before_json, after_json, reason, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (actor_id, action, ACTIVATION_KEY, before, after, "IQ controlled publication proof", stamp),
    )


def record_activation(
    db: sqlite3.Connection,
    envelope: object,
    *,
    actor_id: int,
    config: PublicationConfig,
    now: datetime,
) -> None:
    with write_transaction(db):
        _validate(envelope, config, now)
        if not isinstance(envelope, dict):
            raise ActivationRefused("invalid_activation")
        current = _setting(db)
        new_digest = _envelope_digest(envelope)
        digests = _all_revoked_digests(db)
        if new_digest in digests:
            raise ActivationRefused("authority_revoked")
        if (old_digest := _try_envelope_digest(current)) is not None and old_digest != new_digest:
            digests.add(old_digest)
        stamp = utc_text(now)
        if digests:
            _write_setting(
                db, REVOKED_ENVELOPES_KEY, canonical_json(sorted(digests)), actor_id, stamp
            )
        _write_activation(db, envelope, actor_id, stamp, "publication_activation_record")


def _is_revoked_marker(raw: str) -> bool:
    try:
        current = json.loads(raw)
    except (ValueError, RecursionError):
        return False
    return (
        isinstance(current, dict)
        and current.keys() == {"revoked", "revoked_at"}
        and current["revoked"] is True
        and isinstance(current["revoked_at"], str)
    )


def revoke_activation(db: sqlite3.Connection, *, actor_id: int, now: datetime) -> None:
    stamp = utc_text(now)
    with write_transaction(db):
        current = _setting(db)
        digest = _try_envelope_digest(current)
        if current is not None and digest is None and not _is_revoked_marker(current):
            _LOG.warning("Existing publication activation value was malformed during revoke.")
        try:
            digests = _all_revoked_digests(db)
        except ActivationRefused:
            _LOG.warning("Existing publication revocation register was malformed during revoke.")
            digests = _audit_revoked_digests(db)
        if digest is not None:
            digests.add(digest)
        digests.update(_audit_recorded_digests(db))
        _write_setting(db, REVOKED_ENVELOPES_KEY, canonical_json(sorted(digests)), actor_id, stamp)
        _write_activation(
            db,
            {"revoked": True, "revoked_at": stamp},
            actor_id,
            stamp,
            "publication_activation_revoke",
        )
