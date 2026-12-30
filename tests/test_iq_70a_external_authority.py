"""AE-70A-03: versioned external authority validation and preservation."""

import json
import traceback
from datetime import UTC, datetime
from pathlib import Path

import pytest

from deploy_workflow.storage_core.external_authority import (
    AUTHORITY_ENV,
    Authority,
    AuthorityUnavailableError,
    advance_generation,
    is_reconciliation_complete,
    issuer_grant_key,
    read_authority,
)

_NOW = datetime(2026, 1, 7, 12, tzinfo=UTC)
_MESSAGE = "The library cannot be read right now."
_LEGACY: dict[str, object] = {
    "authority_revision": "ar-1",
    "restore_generation": 7,
    "dated_at": "2026-01-07T09:00:00Z",
    "revoked_grants": [{"actor_id": 17, "issuer_id": "ID:ACME"}],
    "suspended_connectors": ["Retired"],
}
_LEGACY_JSON_PREFIX = json.dumps(_LEGACY)[:-1]
_TIMESTAMP_FIELDS = ("invalidated_sessions_before", "invalidated_previews_before")
_EXTENDED: dict[str, object] = {
    "disabled_accounts": [21, 17, 21],
    "revoked_feature_grants": [{"actor_id": 17, "feature": "STRAẞE"}],
    "withdrawn_notes": [43, "note-draft", "044"],
    "invalidated_sessions_before": "2026-01-07T11:30:00+02:00",
    "invalidated_previews_before": "2026-01-07T14:00:00+02:00",
    "revoked_signal_sources": ["SOURCE-1"],
    "revoked_desk_memberships": [{"actor_id": 21, "desk_id": "Desk-A"}],
    "reconciliation_complete": True,
}


def _write(path: Path, record: dict[str, object]) -> Path:
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def _read(path: Path) -> Authority:
    return read_authority(authority_path=path, clock=lambda: _NOW)


def test_unset_authority_env_preserves_missing_key_cause(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(AUTHORITY_ENV, raising=False)
    with pytest.raises(AuthorityUnavailableError) as caught:
        read_authority()

    assert str(caught.value) == _MESSAGE
    cause = caught.value.__cause__
    assert isinstance(cause, KeyError)
    assert cause.args == (AUTHORITY_ENV,)


def test_legacy_json_and_positional_authority(tmp_path: Path) -> None:
    grants = frozenset({(17, "ACME"), (17, "acme")})
    connectors = frozenset({"Retired"})
    path = tmp_path / "authority.json"
    legacy = _read(_write(path, _LEGACY))
    four_args = Authority("ar-1", 7, _NOW, grants)
    five_args = Authority("ar-1", 7, _NOW, grants, connectors)

    without_connectors = _LEGACY.copy()
    del without_connectors["suspended_connectors"]
    assert _read(_write(path, without_connectors)) == four_args
    assert legacy == five_args
    assert four_args.suspended_connectors == frozenset()
    assert legacy.revoked_grants == grants
    assert legacy.revoked_issuers(17) == {"acme"}
    assert legacy.revoked_issuers(21) == set()
    assert issuer_grant_key("NAME:Acme Corp") == "name:acme corp"
    assert legacy.disabled_accounts == frozenset()
    assert legacy.revoked_feature_grants == frozenset()
    assert legacy.withdrawn_notes == frozenset()
    assert legacy.invalidated_sessions_before is None
    assert legacy.invalidated_previews_before is None
    assert legacy.revoked_signal_sources == frozenset()
    assert legacy.revoked_desk_memberships == frozenset()
    assert legacy.reconciliation_complete is None
    assert is_reconciliation_complete(legacy) is False
    assert is_reconciliation_complete(four_args) is False
    assert is_reconciliation_complete(five_args) is False
    assert is_reconciliation_complete(None) is False


def test_full_authority_is_normalized_and_bound_to_restore_state(tmp_path: Path) -> None:
    authority = _read(_write(tmp_path / "authority.json", _LEGACY | _EXTENDED))

    assert authority.disabled_accounts == frozenset({17, 21})
    assert authority.revoked_feature_grants == frozenset({(17, "strasse")})
    assert authority.withdrawn_notes == frozenset({"43", "note-draft", "044"})
    sessions_before = authority.invalidated_sessions_before
    previews_before = authority.invalidated_previews_before
    assert sessions_before == datetime(2026, 1, 7, 9, 30, tzinfo=UTC)
    assert previews_before == _NOW
    assert sessions_before is not None and sessions_before.tzinfo is UTC
    assert previews_before is not None and previews_before.tzinfo is UTC
    assert authority.revoked_signal_sources == frozenset({"SOURCE-1"})
    assert authority.revoked_desk_memberships == frozenset({(21, "Desk-A")})
    assert authority.reconciliation_complete is True
    assert is_reconciliation_complete(authority) is True
    assert is_reconciliation_complete(authority, expected_generation=7) is True
    assert is_reconciliation_complete(authority, expected_revision="ar-1") is True
    assert is_reconciliation_complete(authority, expected_generation=7, expected_revision="ar-1")
    assert not is_reconciliation_complete(
        authority, expected_generation=8, expected_revision="ar-1"
    )
    assert not is_reconciliation_complete(
        authority, expected_generation=7, expected_revision="ar-1p"
    )


@pytest.mark.parametrize("boolean_pin", [True, False])
def test_reconciliation_rejects_boolean_generations(boolean_pin: bool) -> None:
    authority = Authority("ar-1", int(boolean_pin), _NOW, frozenset(), reconciliation_complete=True)
    assert not is_reconciliation_complete(authority, expected_generation=boolean_pin)


@pytest.mark.parametrize(
    ("revision", "generation"), [(" \t\u2003", 7), ("ar-1", -1), ("ar-1", 1 << 63)]
)
def test_invalid_authority_pins_fail_closed(revision: str, generation: int) -> None:
    record = Authority(revision, generation, _NOW, frozenset(), reconciliation_complete=True)
    assert not is_reconciliation_complete(record)


@pytest.mark.parametrize("completion", [None, False])
def test_pending_authority_does_not_complete_reconciliation(
    tmp_path: Path, completion: bool | None
) -> None:
    payload = _LEGACY | dict.fromkeys(_TIMESTAMP_FIELDS)
    if completion is not None:
        payload["reconciliation_complete"] = completion
    authority = _read(_write(tmp_path / "authority.json", payload))
    assert authority.invalidated_sessions_before is None
    assert authority.invalidated_previews_before is None
    assert authority.reconciliation_complete is completion
    assert not is_reconciliation_complete(
        authority, expected_generation=7, expected_revision="ar-1"
    )


def test_advance_generation_preserves_wire_values_and_parsed_fields(tmp_path: Path) -> None:
    record = _LEGACY | _EXTENDED | {"additional_metadata": {"opaque": ["leave as entered"]}}
    path = _write(tmp_path / "authority.json", record)
    original = _read(path)
    advanced = advance_generation((tmp_path / "backup",), authority_path=path)
    assert advanced.generation == 8
    assert json.loads(path.read_text(encoding="utf-8")) == record | {"restore_generation": 8}
    reread = _read(path)
    assert reread.generation == 8
    for field in _EXTENDED:
        assert getattr(advanced, field) == getattr(original, field)
        assert getattr(reread, field) == getattr(original, field)
    assert is_reconciliation_complete(reread, expected_generation=8, expected_revision="ar-1")


@pytest.mark.parametrize(
    ("field", "invalid"),
    [
        ("disabled_accounts", None),
        ("disabled_accounts", "17"),
        ("disabled_accounts", [True]),
        ("disabled_accounts", [0]),
        ("disabled_accounts", [-1]),
        ("disabled_accounts", [1.0]),
        ("disabled_accounts", ["17"]),
        ("revoked_feature_grants", {}),
        ("revoked_feature_grants", [17]),
        ("revoked_feature_grants", [{"actor_id": True, "feature": "IQ"}]),
        ("revoked_feature_grants", [{"actor_id": 0, "feature": "IQ"}]),
        ("revoked_feature_grants", [{"actor_id": -1, "feature": "IQ"}]),
        ("revoked_feature_grants", [{"actor_id": 17, "feature": " IQ"}]),
        ("revoked_feature_grants", [{"actor_id": 17, "feature": ""}]),
        ("revoked_feature_grants", [{"actor_id": 17}]),
        ("revoked_feature_grants", [{"actor_id": 17, "feature": "IQ", "extra": True}]),
        ("withdrawn_notes", {}),
        ("withdrawn_notes", [True]),
        ("withdrawn_notes", [0]),
        ("withdrawn_notes", [-1]),
        ("withdrawn_notes", [1.0]),
        ("withdrawn_notes", [" "]),
        ("withdrawn_notes", ["note "]),
        ("revoked_signal_sources", "source-1"),
        ("revoked_signal_sources", [1]),
        ("revoked_signal_sources", [""]),
        ("revoked_signal_sources", [" source-1"]),
        ("revoked_desk_memberships", None),
        ("revoked_desk_memberships", ["Desk-A"]),
        ("revoked_desk_memberships", [{"actor_id": True, "desk_id": "Desk-A"}]),
        ("revoked_desk_memberships", [{"actor_id": 0, "desk_id": "Desk-A"}]),
        ("revoked_desk_memberships", [{"actor_id": -1, "desk_id": "Desk-A"}]),
        ("revoked_desk_memberships", [{"actor_id": 17, "desk_id": "Desk-A "}]),
        ("revoked_desk_memberships", [{"actor_id": 17, "desk_id": " "}]),
        ("revoked_desk_memberships", [{"desk_id": "Desk-A"}]),
        ("revoked_desk_memberships", [{"actor_id": 17, "desk_id": "Desk-A", "extra": 1}]),
        ("reconciliation_complete", 0),
        ("reconciliation_complete", 1),
        ("reconciliation_complete", "true"),
        ("reconciliation_complete", None),
        ("authority_revision", " \t\u2003"),
        ("restore_generation", -1),
        ("restore_generation", 1 << 63),
        ("revoked_grants", [{"actor_id": 17, "issuer_id": ""}]),
        ("revoked_grants", [{"actor_id": 17, "issuer_id": "   "}]),
        ("revoked_grants", [{"actor_id": 17, "issuer_id": "id:"}]),
        ("revoked_grants", [{"actor_id": 17, "issuer_id": "id:   "}]),
        ("revoked_grants", [{"actor_id": 17, "issuer_id": "id:id:foo"}]),
        ("revoked_grants", [{"actor_id": 17, "issuer_id": " ID: id:foo "}]),
        ("suspended_connectors", [" Retired"]),
    ],
)
def test_invalid_values_fail_closed(tmp_path: Path, field: str, invalid: object) -> None:
    path = _write(tmp_path / "authority.json", _LEGACY | _EXTENDED | {field: invalid})
    with pytest.raises(AuthorityUnavailableError) as caught:
        _read(path)
    assert str(caught.value) == _MESSAGE


@pytest.mark.parametrize("issuer", ["acme ", "id: acme", " ID: Acme "])
def test_issuer_grants_normalize_padding(tmp_path: Path, issuer: str) -> None:
    record = _LEGACY | {"revoked_grants": [{"actor_id": 17, "issuer_id": issuer}]}
    authority = _read(_write(tmp_path / "authority.json", record))
    assert authority.revoked_issuers(17) == {"acme"}
    assert issuer_grant_key(issuer) == "acme"


@pytest.mark.parametrize("offset", ["+02", "+0200", "+020000", "+02:00", "+02:00:00"])
def test_timestamp_offsets_normalize_both_fields(tmp_path: Path, offset: str) -> None:
    payload = _LEGACY | dict.fromkeys(_TIMESTAMP_FIELDS, "20260107T133000" + offset)
    authority = _read(_write(tmp_path / "authority.json", payload))
    for field in _TIMESTAMP_FIELDS:
        assert getattr(authority, field).isoformat() == "2026-01-07T11:30:00+00:00"


def test_trailing_zero_timestamp_precision_is_exact(tmp_path: Path) -> None:
    payload = _LEGACY | dict.fromkeys(_TIMESTAMP_FIELDS, "2026-01-07T11:00:00.123456000Z")
    authority = _read(_write(tmp_path / "authority.json", payload))
    expected = datetime(2026, 1, 7, 11, 0, 0, 123456, tzinfo=UTC)
    assert authority.invalidated_sessions_before == authority.invalidated_previews_before
    assert authority.invalidated_previews_before == expected


@pytest.mark.parametrize("field", _TIMESTAMP_FIELDS)
@pytest.mark.parametrize(
    "invalid",
    [
        True,
        1,
        "",
        "2026-01-07T10:00:00",
        "2026-01-07T14:00:01+02:00",
        "0001-01-01T00:00:00+01:00",
        "2026-01-07T13:30:00+01:60",
        "20260107T133000+0160",
        "2026-01-07T11:00:00.0000009Z",
        "2026-01-07T11:00:00,1234567Z",
    ],
)
def test_invalid_timestamps_fail_closed(tmp_path: Path, field: str, invalid: object) -> None:
    path = _write(tmp_path / "authority.json", _LEGACY | _EXTENDED | {field: invalid})
    with pytest.raises(AuthorityUnavailableError) as caught:
        _read(path)
    assert str(caught.value) == _MESSAGE


def test_refuses_symlink_and_authority_inside_backup(tmp_path: Path) -> None:
    path = _write(tmp_path / "authority.json", _LEGACY)
    link = tmp_path / "link.json"
    link.symlink_to(path)
    with pytest.raises(AuthorityUnavailableError) as caught:
        _read(link)
    assert str(caught.value) == _MESSAGE

    backup = tmp_path / "backup"
    backup.mkdir()
    path = _write(backup / "authority.json", _LEGACY)
    with pytest.raises(AuthorityUnavailableError) as caught:
        read_authority(authority_path=path, outside=(backup,), clock=lambda: _NOW)
    assert str(caught.value) == _MESSAGE


def test_missing_authority_does_not_expose_os_error(tmp_path: Path) -> None:
    path = tmp_path / "private-authority-path.json"
    with pytest.raises(AuthorityUnavailableError) as caught:
        _read(path)
    assert str(caught.value) == _MESSAGE
    assert path.name not in "".join(traceback.format_exception(caught.value))


@pytest.mark.parametrize(
    "content",
    [
        "{",
        "[]",
        _LEGACY_JSON_PREFIX + ',"disabled_accounts":[17,true],"disabled_accounts":[21]}',
        _LEGACY_JSON_PREFIX + ',"reconciliation_complete":false,"reconciliation_complete":true}',
        _LEGACY_JSON_PREFIX + ',"metadata":{"key":false,"key":true}}',
        _LEGACY_JSON_PREFIX + ',"metadata":[NaN]}',
        _LEGACY_JSON_PREFIX + ',"metadata":[Infinity]}',
        _LEGACY_JSON_PREFIX + ',"metadata":[-Infinity]}',
    ],
)
def test_rejects_malformed_authority_record(tmp_path: Path, content: str) -> None:
    path = tmp_path / "authority.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(AuthorityUnavailableError) as caught:
        _read(path)
    assert str(caught.value) == _MESSAGE


def test_generation_lock_conflict_does_not_mutate_authority(tmp_path: Path) -> None:
    path = _write(tmp_path / "authority.json", _LEGACY | _EXTENDED)
    path.with_suffix(".json.restore-lock").mkdir()
    with pytest.raises(AuthorityUnavailableError) as caught:
        advance_generation((), authority_path=path)
    assert str(caught.value) == _MESSAGE
    assert json.loads(path.read_text(encoding="utf-8")) == _LEGACY | _EXTENDED
