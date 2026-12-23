"""Shared issuer identities and public search projections."""

import sqlite3
from pathlib import Path
from typing import Final

from deploy_workflow.storage_core import _check_database_paths, _checked_local_folder, _open_sqlite

SHARED_CATALOG_FILE: Final = "shared_catalog.db"
SHARED_CATALOG_SCHEMA_VERSION: Final = 1

_TABLES = frozenset(
    {
        "issuers",
        "issuer_aliases",
        "issuer_identity_candidates",
        "instrument_figi_map",
        "public_lib_facts",
        "fts_public_passages",
        "fts_signal",
    }
)

_DDL = (
    """CREATE TABLE IF NOT EXISTS issuers (
        issuer_id TEXT PRIMARY KEY,
        canonical_name TEXT NOT NULL,
        sector TEXT,
        bics_code TEXT,
        updated_at TEXT NOT NULL
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS issuer_aliases (
        alias_norm TEXT PRIMARY KEY,
        issuer_id TEXT NOT NULL REFERENCES issuers(issuer_id),
        source TEXT NOT NULL,
        created_at TEXT NOT NULL
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS issuer_identity_candidates (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        raw_name TEXT NOT NULL,
        normalized_name TEXT NOT NULL,
        candidate_issuer_id TEXT REFERENCES issuers(issuer_id),
        figi TEXT,
        match_kind TEXT NOT NULL CHECK (
            match_kind IN ('exact_figi', 'name_candidate', 'unmatched')
        ),
        state TEXT NOT NULL CHECK (state IN ('pending', 'approved', 'rejected')),
        reviewed_by INTEGER,
        updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS instrument_figi_map (
        figi TEXT PRIMARY KEY,
        issuer_id TEXT NOT NULL REFERENCES issuers(issuer_id),
        isin TEXT,
        ticker TEXT,
        asset_class TEXT NOT NULL CHECK (asset_class IN ('loan', 'bond')),
        seniority_bucket TEXT NOT NULL,
        currency TEXT NOT NULL,
        updated_at TEXT NOT NULL
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS public_lib_facts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        issuer_id TEXT NOT NULL,
        run_folder TEXT NOT NULL,
        run_digest TEXT NOT NULL,
        module TEXT NOT NULL,
        metric_key TEXT NOT NULL,
        period TEXT NOT NULL,
        value_exact TEXT,
        unit TEXT,
        currency TEXT,
        lifecycle TEXT NOT NULL CHECK (
            lifecycle IN ('staged', 'published', 'superseded', 'revoked', 'withheld')
        ),
        source_locator TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""",
    """CREATE VIRTUAL TABLE IF NOT EXISTS fts_public_passages USING fts5(
        passage_id UNINDEXED, issuer_id UNINDEXED, run_folder UNINDEXED, run_digest UNINDEXED,
        source_name UNINDEXED, page_ref UNINDEXED, body, tokenize='unicode61'
    )""",
    """CREATE VIRTUAL TABLE IF NOT EXISTS fts_signal USING fts5(
        item_id UNINDEXED, issuer_id UNINDEXED, source_id UNINDEXED, ai_epoch UNINDEXED,
        excerpt_epoch UNINDEXED, kind UNINDEXED, title, excerpt, tokenize='unicode61'
    )""",
)


def open_shared_catalog(folder: Path, *, read_only: bool = False) -> sqlite3.Connection:
    """Open the shared catalog, creating it only for a trusted host writer."""
    folder = _checked_local_folder(folder)
    if not read_only:
        folder.mkdir(parents=True, exist_ok=True)
    path = folder / SHARED_CATALOG_FILE
    _check_database_paths(path)
    return _open_sqlite(path, (SHARED_CATALOG_SCHEMA_VERSION, _DDL), _TABLES, read_only=read_only)
