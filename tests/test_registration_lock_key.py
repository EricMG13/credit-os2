"""The shared-passcode lock keys on a pair's object id; an invited 32-hex key is its own."""

from __future__ import annotations

import json
import secrets
from datetime import UTC, datetime

from deploy_workflow.accounts import registration, store

WHEN = datetime(2026, 12, 14, tzinfo=UTC)


def _key(identity_key: str) -> str:
    account = store.Account(
        1, identity_key, "N", "n@example.org", None, None, "reader", WHEN, False
    )
    return registration._lock_key(account)


def test_the_lock_key() -> None:
    for tenant, object_id in (("t-1", "o-1"), ('ten"ant', "ob\\ject"), ("a/b", "c,d]")):
        assert _key(json.dumps([tenant, object_id], separators=(",", ":"))) == object_id
    hexed = secrets.token_hex(16)
    assert _key(hexed) == hexed
