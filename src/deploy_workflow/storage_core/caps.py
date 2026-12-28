"""Resolve new-run caps and enforce the separate ceiling on admitted runs."""

import json
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from decimal import Decimal, InvalidOperation
from pathlib import Path
from types import MappingProxyType
from typing import cast

from deploy_vii.contracts import PATHWAY_CAP_USD, PathwayId
from deploy_workflow.storage_core import host_private
from deploy_workflow.storage_core.protocols import StoreError

# Owner rulings, independent of the launcher defaults in deploy_vii.contracts.
RULED_CAPS_USD: Mapping[str, int] = MappingProxyType(
    {
        "lite_credit_assessment": 20,
        "credit_snapshot": 30,
        "deep_credit_assessment": 50,
        "earnings_update": 20,
        "relative_value": 20,
        "covenant_refinancing": 20,
        "distressed_restructuring": 20,
        "portfolio_decision": 20,
        "short_snapshot": 20,
        "credit_screening": 10,
        "custom": 50,
    }
)


class CapResolutionError(StoreError):
    """A new run cannot be priced from the configured host settings."""


def _read_setting(pathway: str, folder: Path, shared_root: Path | None) -> Decimal | None:
    try:
        with closing(
            host_private.open_host_private(folder, shared_root=shared_root, read_only=True)
        ) as db:
            row = db.execute(
                "SELECT value_json FROM adm_settings WHERE key = ?", (f"cap_usd.{pathway}",)
            ).fetchone()
    except (StoreError, OSError, sqlite3.Error) as error:
        raise CapResolutionError("Run cap settings could not be read.") from error
    if row is None:
        return None
    try:
        raw = json.loads(row[0], parse_int=Decimal, parse_float=Decimal)
        if not isinstance(raw, (str, Decimal)):
            raise TypeError("the cap setting must be a USD amount")
        return Decimal(raw)
    except (TypeError, ValueError, InvalidOperation) as error:
        raise CapResolutionError("The configured run cap is not a USD amount.") from error


def new_run_cap(
    pathway: str,
    *,
    host_private_dir: Path | None = None,
    shared_root: Path | None = None,
    fallback_caps: Mapping[str, Decimal] | None = None,
) -> Decimal:
    """Resolve a cap at intake. The fallback table is only for hosts without a configured store."""
    ceiling = Decimal(RULED_CAPS_USD[pathway])
    default = PATHWAY_CAP_USD[cast(PathwayId, pathway)]
    if host_private_dir is None:
        cap = default if fallback_caps is None else fallback_caps[pathway]
    else:
        setting = _read_setting(pathway, host_private_dir, shared_root)
        cap = min(default, ceiling) if setting is None else setting
    if not cap.is_finite() or not 1 <= cap <= ceiling:
        raise CapResolutionError("The configured run cap is outside its ruled bounds.")
    return cap


def admitted_run_ceiling(pinned_cap: int | Decimal, pathway: str) -> Decimal:
    """Bound a previously admitted cap without consulting current host settings."""
    ceiling = Decimal(RULED_CAPS_USD[pathway])
    pinned = Decimal(pinned_cap)
    if not pinned.is_finite() or pinned < 1:
        raise ValueError("The pinned run cap must be at least USD 1.")
    return min(pinned, ceiling)


def new_run_caps_map(
    *, host_private_dir: Path | None = None, shared_root: Path | None = None
) -> Mapping[str, Decimal]:
    return {
        pathway: new_run_cap(pathway, host_private_dir=host_private_dir, shared_root=shared_root)
        for pathway in RULED_CAPS_USD
    }
