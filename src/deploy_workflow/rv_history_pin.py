"""Pin eligible stored RV history into a new run's inputs."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections import Counter
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal

from pydantic import model_validator

from deploy_vii.contracts import Contract
from deploy_workflow.workflow import _put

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
        fields = (self.selected_snapshot_date, self.max_quote_date, self.content_sha256, self.path)
        if self.gap is not None and all(value is None for value in fields):
            return self
        if (
            self.gap is None
            and self.selected_snapshot_date
            and self.max_quote_date
            and re.fullmatch(r"[a-fA-F0-9]{64}", self.content_sha256 or "")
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


def _eligible_tranches(
    db: sqlite3.Connection, snapshot_date: str, issuers: set[str], start: date, end: date
) -> list[_Tranche]:
    rows = db.execute(
        """SELECT * FROM rv_history_instruments WHERE workbook_as_of_date = ?
        AND identity_kind IN ('figi', 'bloomberg') ORDER BY seniority_rank, tranche_key""",
        (snapshot_date,),
    )
    tranches = []
    for row in rows:
        names = (row["borrower_name"], row["company"])
        quote = _calendar_date(row["quote_date"])
        if quote is None or not start <= quote <= end:
            continue
        if not any(name is not None and name.strip().casefold() in issuers for name in names):
            continue
        tranches.append(
            {
                "trancheKey": row["tranche_key"],
                "identityKind": row["identity_kind"],
                "borrowerName": row["borrower_name"],
                "company": row["company"],
                "currency": row["currency"],
                "compositeRating": row["composite_rating"],
                "compositeRank": row["composite_rank"],
                "quoteDate": quote.isoformat(),
                "seniorityRank": row["seniority_rank"],
                "metrics": json.loads(row["metrics_json"]),
            }
        )
    return tranches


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
                "sourceWorkbookSha256": source_hash,
                "tranches": tranches,
            }
    return None


def _check_inputs(run_dir: Path) -> Path:
    inputs = run_dir / "inputs"
    if run_dir.is_symlink() or inputs.is_symlink():
        raise ValueError("rv_snapshot: run directory and inputs must not be symlinks")
    return inputs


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
        _put(target, raw)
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
    return tuple(pins)


def pin_run_rv_snapshots(
    market_db: Path, run_dir: Path, request: PinRequest
) -> tuple[RvSnapshotPin, ...]:
    """Read one view of the market store and pin current and prior cutoffs in order."""
    if len(request.prior_runs) > MAX_PRIOR_PINS:
        raise ValueError(f"rv_snapshot: at most {MAX_PRIOR_PINS} priors may be pinned")
    if request.window_days < 0:
        raise ValueError("rv_snapshot: window_days must be nonnegative")
    _check_inputs(run_dir)
    if market_db.is_symlink():
        raise ValueError("rv_snapshot: market store must not be a symlink")
    if not market_db.exists():
        return _pin_at_cutoffs(None, run_dir, request)
    uri = f"{market_db.absolute().as_uri()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=5.0)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        rows = db.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")
        tables = {row[0] for row in rows}
        has_history = {"rv_snapshots", "rv_history_instruments"} <= tables
        return _pin_at_cutoffs(db if has_history else None, run_dir, request)


def _target(run_dir: Path, path: str) -> Path:
    if not _PIN_PATH.fullmatch(path):
        raise ValueError("rv_snapshot: invalid path under inputs")
    inputs = _check_inputs(run_dir)
    target = run_dir / path
    if target.is_symlink() or not target.resolve().is_relative_to(inputs.resolve()):
        raise ValueError("rv_snapshot: artifact path must stay inside inputs without symlinks")
    if target.exists() and not target.is_file():
        raise ValueError("rv_snapshot: artifact must be a regular file")
    return target


def verify_pinned_rv_snapshots(run_dir: Path, pins: Sequence[RvSnapshotPin]) -> None:
    """Verify retained file bytes without opening the market store."""
    for pin in pins:
        if pin.gap is not None:
            continue
        try:
            raw = _target(run_dir, pin.path or "").read_bytes()
        except OSError as error:
            raise ValueError("rv_snapshot: pinned artifact is missing or unreadable") from error
        if hashlib.sha256(raw).hexdigest() != pin.content_sha256:
            raise ValueError("rv_snapshot: pinned artifact SHA-256 changed")
