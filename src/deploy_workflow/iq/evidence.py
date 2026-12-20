"""Deterministic P2 evidence coverage check for IQ workflows."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

EvidenceOutcome = Literal["use_run", "use_run_with_gap", "use_files", "draft_run"]
GapField = Literal["event", "period", "instrument", "terms_version"]


@dataclass(frozen=True)
class EvidenceGap:
    field: GapField
    reason: str


@dataclass(frozen=True)
class EvidenceQuery:
    event: str
    period: str | None
    instrument: str | None
    terms_version: str | None
    event_date: str | None = None


@dataclass(frozen=True)
class EvidenceRun:
    folder: str
    digest: str
    as_of: str
    period: str | None
    instruments: tuple[str, ...] | None
    terms_version: str | None
    label: str


@dataclass(frozen=True)
class EvidenceFile:
    id: int
    name: str
    mark: str
    state: str
    sha256: str


@dataclass(frozen=True)
class EvidenceResult:
    outcome: EvidenceOutcome
    label: str
    offers: tuple[EvidenceOutcome, ...]
    gaps: tuple[EvidenceGap, ...]
    run_folder: str | None
    run_digest: str | None
    private_input: bool


def _parse_iso_date(raw: str | None) -> date | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return datetime.fromisoformat(raw.strip()).date()
    except ValueError:
        return None


def _run_gaps(q: EvidenceQuery, r: EvidenceRun) -> tuple[EvidenceGap, ...]:
    gaps: list[EvidenceGap] = []
    as_of, ev = _parse_iso_date(r.as_of), _parse_iso_date(q.event_date)
    if as_of is None or (q.event_date is not None and ev is None):
        gaps.append(EvidenceGap("event", "unreadable_date"))
    elif ev is not None and ev > as_of:
        gaps.append(EvidenceGap("event", "event_after_run"))
    checks: tuple[tuple[GapField, str | None, str | None, str], ...] = (
        ("period", q.period, r.period, "period_mismatch"),
        ("terms_version", q.terms_version, r.terms_version, "terms_version_mismatch"),
    )
    for field, asked, actual, mismatch in checks:
        if asked is not None and actual is None:
            gaps.append(EvidenceGap(field, "not_recorded_in_run"))
        elif asked is not None and actual is not None and actual.strip() != asked.strip():
            gaps.append(EvidenceGap(field, mismatch))
    if q.instrument is not None and r.instruments is None:
        gaps.append(EvidenceGap("instrument", "not_recorded_in_run"))
    elif q.instrument is not None and r.instruments is not None:
        if q.instrument.strip().casefold() not in {x.strip().casefold() for x in r.instruments}:
            gaps.append(EvidenceGap("instrument", "instrument_mismatch"))
    return tuple(gaps)


def check_evidence(
    query: EvidenceQuery, latest_run: EvidenceRun | None, files: Sequence[EvidenceFile]
) -> EvidenceResult:
    """Check whether a retained run or attached files cover the analyst's ask."""
    attached = tuple(f for f in files if f.state == "attached")
    priv = (latest_run is not None and latest_run.label != "public") or any(
        f.mark != "public" for f in attached
    )
    if latest_run is None:
        out: EvidenceOutcome = "use_files" if attached else "draft_run"
        return EvidenceResult(out, "no run", ("use_files", "draft_run"), (), None, None, priv)
    gaps = _run_gaps(query, latest_run)
    offers: tuple[EvidenceOutcome, ...] = (
        ("use_run_with_gap", "draft_run") if gaps else ("use_run",)
    )
    lbl = "run with gap" if gaps else "run"
    return EvidenceResult(offers[0], lbl, offers, gaps, latest_run.folder, latest_run.digest, priv)
