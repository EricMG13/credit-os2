"""The shared-passcode lock keys on the object id of an Entra pair and never raises for an
invited account, whose identity key is 32 hex characters and not a pair."""

from __future__ import annotations

import json
import secrets
from datetime import UTC, datetime

from deploy_workflow.accounts import registration, store


def _account(identity_key: str) -> store.Account:
    return store.Account(
        1, identity_key, "Name", "n@example.org", None, None, "reader",
        datetime(2026, 12, 14, tzinfo=UTC), False,
    )  # fmt: skip


def test_a_pair_keys_on_its_object_id() -> None:
    for tenant, object_id in (("t-1", "o-1"), ('ten"ant', "ob\\ject"), ("a/b", "c,d]")):
        key = json.dumps([tenant, object_id], separators=(",", ":"))
        assert registration._lock_key(_account(key)) == object_id


def test_an_invited_account_keys_on_its_identity_key() -> None:
    key = secrets.token_hex(16)
    assert len(key) == 32
    assert registration._lock_key(_account(key)) == key
