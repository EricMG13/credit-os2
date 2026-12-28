"""Verify the analyst inputs store's backup before installing the chat schema."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from deploy_workflow import platform_io
from deploy_workflow.iq import install

BACKUP = "iq.db.before-chat-1"
CopyFailed = install.CopyFailed
table_digests = install.table_digests
_verify = install._verify
_read_write = install._read_write
_identifier = install._identifier
_require_writable = install._require_writable

__all__ = [
    "BACKUP",
    "CopyFailed",
    "_identifier",
    "_read_write",
    "_require_writable",
    "_verify",
    "platform_io",
    "sqlite3",
    "table_digests",
    "verified_copy",
]


def verified_copy(live: Path) -> Path:
    """Back up the committed live database while the installer holds its write lock."""
    return install.verified_copy(live, BACKUP)


install._register_default_copy(verified_copy, BACKUP)
