"""Ordinary WatchlistManager edit requests retain admin-managed presets."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from account_fixtures import account as value_account

from deploy_workflow.accounts import watchlists

AT = datetime(2026, 12, 6, tzinfo=UTC)
ADMIN = value_account(
    1,
    "Admin Owner",
    "admin@example.org",
    "admin",
    tenant_id="desk",
    object_id="one",
    given_name="Admin Owner",
    created_at=AT,
)


def _store(tmp_path: Path) -> watchlists.WatchlistStore:
    folder = tmp_path / "accounts"
    folder.mkdir(mode=0o700)
    return watchlists.WatchlistStore(folder)


def test_admin_form_rename_preserves_shared_preset_when_omitted(tmp_path: Path) -> None:
    store = _store(tmp_path)
    created = store.create(
        ADMIN,
        {"name": "Core", "kind": "issuers", "items": ["tdg"], "shared": True, "preset": True},
        now=AT,
    )
    # The admin form submits these fields; it has no preset control.
    form_payload = {
        "name": "Core renamed",
        "kind": "issuers",
        "items": ["tdg"],
        "shared": True,
        "deskDefault": False,
    }

    updated = store.update(
        ADMIN,
        created["id"],
        form_payload,
        expected_revision=created["revision"],
        now=AT,
    )

    assert updated["name"] == "Core renamed"
    assert updated["preset"] is True


def test_admin_can_explicitly_clear_own_shared_preset(tmp_path: Path) -> None:
    store = _store(tmp_path)
    created = store.create(
        ADMIN,
        {"name": "Core", "kind": "issuers", "items": ["tdg"], "shared": True, "preset": True},
        now=AT,
    )
    updated = store.update(
        ADMIN,
        created["id"],
        {
            "name": "Core",
            "kind": "issuers",
            "items": ["tdg"],
            "shared": True,
            "deskDefault": False,
            "preset": False,
        },
        expected_revision=created["revision"],
        now=AT,
    )
    assert updated["preset"] is False
