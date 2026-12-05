"""Pin eligible stored RV history into a new run's inputs."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import sys
from collections import Counter
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal

from pydantic import model_validator

from deploy_vii.contracts import Contract
from deploy_workflow.library_index import json_object
from deploy_workflow.workflow import WorkflowError, _put

MAX_PRIOR_PINS = 25
DEFAULT_WINDOW_DAYS = 7
_PIN_PATH = re.compile(r"inputs/rv_snapshot_[a-zA-Z0-9_-]+\.json")
type _Role = Literal["current", "prior"]
type _Tranche = dict[str, Any]


class RvSnapshotPin(Contract):
    role: _Role
    folder: str
    requested_as_of: str
    selected_snapshot_date: str | None = None
    max_quote_date: str | None = None
    content_sha256: str | None = None
    path: str | None = None
    gap: str | None = None

    @model_validator(mode="after")
    def complete_pin(self) -> RvSnapshotPin:
        as_of = _calendar_date(self.requested_as_of)
        if as_of is None:
            raise ValueError("rv_snapshot: requested_as_of must be an ISO date")
        fields = (self.selected_snapshot_date, self.max_quote_date, self.content_sha256, self.path)
        if self.gap and self.gap.strip() and all(value is None for value in fields):
            return self
        if (
            self.gap is None
            and _within_pin_window(self.selected_snapshot_date, as_of)
            and _within_pin_window(self.max_quote_date, as_of)
            and re.fullmatch(r"[0-9a-f]{64}", self.content_sha256 or "")
            and _PIN_PATH.fullmatch(self.path or "")
        ):
            return self
        raise ValueError("rv_snapshot: expected a gap or complete snapshot details and path")


@dataclass(frozen=True)
class PinRequest:
    current_folder: str
    current_as_of: date
    prior_runs: tuple[tuple[str, date], ...] = ()
    issuer_names: tuple[str, ...] = ()
    window_days: int = DEFAULT_WINDOW_DAYS


def _calendar_date(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return None
    return day if day.isoformat() == value else None


def _within_pin_window(value: str | None, as_of: date) -> bool:
    day = _calendar_date(value)
    return day is not None and 0 <= (as_of - day).days <= DEFAULT_WINDOW_DAYS


def _validated_metrics(raw: str) -> dict[str, str]:
    try:
        metrics = json.loads(raw)
        if isinstance(metrics, dict) and all(
            isinstance(key, str) and key and isinstance(value, str) and Decimal(value).is_finite()
            for key, value in metrics.items()
        ):
            return metrics
    except (ValueError, InvalidOperation, TypeError) as error:
        raise ValueError("rv_snapshot: invalid metrics_json") from error
    raise ValueError("rv_snapshot: invalid metrics_json")


def _eligible_tranches(
    db: sqlite3.Connection, snapshot_date: str, issuers: set[str], start: date, end: date
) -> list[_Tranche]:
    rows = db.execute(
        """SELECT * FROM rv_history_instruments WHERE workbook_as_of_date = ?
        AND identity_kind IN ('figi', 'bloomberg_id') ORDER BY seniority_rank, tranche_key""",
        (snapshot_date,),
    )
    borrower_rows, company_rows = [], []
    for row in rows:
        quote = _calendar_date(row["quote_date"])
        if quote is None or not start <= quote <= end:
            continue
        borrower = (row["borrower_name"] or "").strip().casefold()
        if borrower in issuers:
            borrower_rows.append(row)
        elif (row["company"] or "").strip().casefold() in issuers:
            company_rows.append((borrower, row))
    if not borrower_rows and len({borrower for borrower, _ in company_rows}) != 1:
        return []
    return [
        {
            "trancheKey": row["tranche_key"],
            "identityKind": row["identity_kind"],
            "borrowerName": row["borrower_name"],
            "company": row["company"],
            "currency": row["currency"],
            "compositeRating": row["composite_rating"],
            "compositeRank": row["composite_rank"],
            "quoteDate": row["quote_date"],
            "seniorityRank": row["seniority_rank"],
            "metrics": _validated_metrics(row["metrics_json"]),
        }
        for row in borrower_rows or [row for _, row in company_rows]
    ]


def _canonical_json(body: dict[str, Any]) -> bytes:
    return json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _select_snapshot(
    db: sqlite3.Connection, issuers: set[str], end: date, window_days: int
) -> dict[str, Any] | None:
    start = date.fromordinal(max(1, end.toordinal() - window_days))
    requested = end.isoformat()
    snapshots = db.execute(
        """SELECT workbook_as_of_date, content_sha256 FROM rv_snapshots
        WHERE date_source != 'read_time' AND workbook_as_of_date BETWEEN ? AND ?
        ORDER BY workbook_as_of_date DESC""",
        (start.isoformat(), requested),
    )
    for snapshot_date, source_hash in snapshots:
        if _calendar_date(snapshot_date) is None:
            continue
        tranches = _eligible_tranches(db, snapshot_date, issuers, start, end)
        if tranches:
            return {
                "requestedAsOf": requested,
                "selectedSnapshotDate": snapshot_date,
                "maxQuoteDate": max(tranche["quoteDate"] for tranche in tranches),
                "snapshotContentSha256": source_hash,
                "tranches": tranches,
            }
    return None


def _refuse_symlink_ancestors(path: Path, label: str) -> None:
    path = path.absolute()
    system_aliases = ("var", "tmp", "etc") if sys.platform == "darwin" else ()
    system_links = {Path("/", name) for name in system_aliases}
    parts = reversed((path, *path.parents))
    if any(part.is_symlink() for part in parts if part not in system_links):
        raise ValueError(f"rv_snapshot: {label} must not traverse a symlink")


def _pin_path(role: _Role, folder: str, requested: str, used: Counter[str]) -> str:
    stem = f"rv_snapshot_{role}"
    if role == "prior":
        slug = re.sub(r"[^a-z0-9]+", "-", folder.lower()).strip("-")[:80] or "run"
        stem += f"_{slug}"
    base = f"{stem}_{requested}"
    used[base] += 1
    if used[base] > 1:
        folder_hash = hashlib.sha256(folder.encode()).hexdigest()[:8]
        base += f"_{folder_hash}_{used[base]}"
    return f"inputs/{base}.json"


def _pin_at_cutoffs(
    db: sqlite3.Connection | None, run_dir: Path, request: PinRequest
) -> tuple[RvSnapshotPin, ...]:
    issuers = {name.strip().casefold() for name in request.issuer_names if name.strip()}
    cutoffs: list[tuple[_Role, str, date]] = [
        ("current", request.current_folder, request.current_as_of)
    ]
    cutoffs.extend(("prior", folder, day) for folder, day in request.prior_runs)
    used: Counter[str] = Counter()
    pins = []
    artifacts = []
    for role, folder, day in cutoffs:
        requested = day.isoformat()
        body = _select_snapshot(db, issuers, day, request.window_days) if db and issuers else None
        if body is None:
            gap = f"No stored RV snapshot in window for {requested}"
            pins.append(RvSnapshotPin(role=role, folder=folder, requested_as_of=requested, gap=gap))
            continue
        path = _pin_path(role, folder, requested, used)
        target = _target(run_dir, path)
        # The artifact hashes its canonical payload; the manifest hashes the full artifact.
        body["contentSha256"] = hashlib.sha256(_canonical_json(body)).hexdigest()
        raw = _canonical_json(body)
        if target.exists() and target.read_bytes() != raw:
            raise WorkflowError("identity_mismatch")
        artifacts.append((target, raw))
        pins.append(
            RvSnapshotPin(
                role=role,
                folder=folder,
                requested_as_of=requested,
                selected_snapshot_date=body["selectedSnapshotDate"],
                max_quote_date=body["maxQuoteDate"],
                content_sha256=hashlib.sha256(raw).hexdigest(),
                path=path,
            )
        )
    for target, raw in artifacts:
        _put(target, raw)
    return tuple(pins)


def pin_run_rv_snapshots(
    market_db: Path, run_dir: Path, request: PinRequest
) -> tuple[RvSnapshotPin, ...]:
    """Read one view of the market store and pin current and prior cutoffs in order."""
    if len(request.prior_runs) > MAX_PRIOR_PINS:
        raise ValueError(f"rv_snapshot: at most {MAX_PRIOR_PINS} priors may be pinned")
    if type(request.window_days) is not int or not 0 <= request.window_days <= DEFAULT_WINDOW_DAYS:
        raise ValueError("rv_snapshot: window_days must be an integer from 0 to 7")
    _refuse_symlink_ancestors(run_dir / "inputs", "inputs")
    _refuse_symlink_ancestors(market_db, "market store")
    if not market_db.exists():
        return _pin_at_cutoffs(None, run_dir, request)
    uri = f"{market_db.absolute().as_uri()}?mode=ro"
    if not any(Path(f"{market_db}-{suffix}").exists() for suffix in ("wal", "shm")):
        uri += "&immutable=1"
    with closing(sqlite3.connect(uri, uri=True, timeout=5.0)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only = ON")
        db.execute("BEGIN")
        rows = db.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")
        tables = {row[0] for row in rows}
        has_history = {"rv_snapshots", "rv_history_instruments"} <= tables
        return _pin_at_cutoffs(db if has_history else None, run_dir, request)


def _target(run_dir: Path, path: str) -> Path:
    if not _PIN_PATH.fullmatch(path):
        raise ValueError("rv_snapshot: invalid path under inputs")
    target = run_dir / path
    _refuse_symlink_ancestors(target, "artifact path")
    if not target.resolve().is_relative_to((run_dir / "inputs").resolve()):
        raise ValueError("rv_snapshot: artifact path must stay inside inputs")
    if target.exists() and not target.is_file():
        raise ValueError("rv_snapshot: artifact must be a regular file")
    return target


def verify_pinned_rv_snapshots(run_dir: Path, pins: Sequence[RvSnapshotPin]) -> None:
    """Verify retained file bytes without opening the market store."""
    _refuse_symlink_ancestors(run_dir / "inputs", "inputs")
    for pin in pins:
        if pin.gap is not None:
            continue
        try:
            raw = _target(run_dir, pin.path or "").read_bytes()
        except OSError as error:
            raise ValueError("rv_snapshot: pinned artifact is missing or unreadable") from error
        if hashlib.sha256(raw).hexdigest() != pin.content_sha256:
            raise ValueError("rv_snapshot: pinned artifact SHA-256 changed")
        body = json_object(raw, "rv_snapshot: artifact")
        if (
            body.get("requestedAsOf") != pin.requested_as_of
            or body.get("selectedSnapshotDate") != pin.selected_snapshot_date
            or body.get("maxQuoteDate") != pin.max_quote_date
        ):
            raise ValueError("rv_snapshot: manifest metadata mismatches artifact")
