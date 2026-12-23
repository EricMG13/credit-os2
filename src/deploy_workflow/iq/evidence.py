"""Deterministic P2 evidence coverage check for IQ workflows."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Literal

EvidenceOutcome = Literal["use_run", "use_run_with_gap", "use_files", "draft_run"]
Dimension = Literal["scope", "event_id", "event_date", "period", "instrument", "terms_version"]
DimensionOutcome = Literal["verified", "mismatch", "not_recorded", "not_supplied", "not_applicable"]
GapField = Dimension | Literal["event"]


@dataclass(frozen=True)
class EvidenceGap:
    field: GapField
    reason: str


@dataclass(frozen=True)
class EvidenceQuery:
    event: str = ""
    period: str | None = None
    instrument: str | None = None
    terms_version: str | None = None
    event_date: str | None = None
    scope: str | None = None
    event_id: str | None = None


@dataclass(frozen=True)
class EvidenceRun:
    folder: str
    digest: str
    as_of: str
    period: str | None
    instruments: tuple[str, ...] | None
    terms_version: str | None
    label: str
    scope: str | None = None
    event_id: str | None = None
    event_date: str | None = None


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
    dimensions: dict[Dimension, DimensionOutcome] = field(default_factory=dict)


def _parse_iso_date(raw: str | None) -> date | None:
    s = raw.strip() if isinstance(raw, str) else ""
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            return date.fromisoformat(s)
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}[Tt ]\d{2}:.+", s):
            dt = datetime.fromisoformat(s)
            return dt.astimezone(UTC) if dt.tzinfo is not None else dt
    except (ValueError, OverflowError):
        return None
    return None


def _event_after_run(ev: date, as_of: date) -> bool:
    if isinstance(ev, datetime) and isinstance(as_of, datetime):
        return ev.replace(tzinfo=ev.tzinfo or UTC) > as_of.replace(tzinfo=as_of.tzinfo or UTC)
    ev_d = ev.date() if isinstance(ev, datetime) else ev
    return ev_d > (as_of.date() if isinstance(as_of, datetime) else as_of)


def _field_gap(
    field: GapField, asked: str | None, actual: Sequence[str] | str | None, mismatch: str
) -> EvidenceGap | None:
    if asked is None:
        return None
    if actual is None:
        return EvidenceGap(field, "not_recorded_in_run")
    bad = (
        actual.strip() != asked.strip()
        if isinstance(actual, str)
        else asked.strip().casefold() not in {x.strip().casefold() for x in actual}
    )
    return EvidenceGap(field, mismatch) if bad else None


def _run_gaps(q: EvidenceQuery, r: EvidenceRun) -> tuple[EvidenceGap, ...]:
    as_of, ev = _parse_iso_date(r.as_of), _parse_iso_date(q.event_date)
    ev_g = (
        EvidenceGap("event", "unreadable_date")
        if as_of is None or (q.event_date is not None and ev is None)
        else EvidenceGap("event", "event_after_run")
        if ev is not None and _event_after_run(ev, as_of)
        else None
    )
    fg = _field_gap
    pg = fg("period", q.period, r.period, "period_mismatch")
    ig = fg("instrument", q.instrument, r.instruments, "instrument_mismatch")
    tg = fg("terms_version", q.terms_version, r.terms_version, "terms_version_mismatch")
    sg = fg("scope", q.scope, r.scope, "scope_mismatch")
    eg = fg("event_id", q.event_id, r.event_id, "event_id_mismatch")
    return tuple(g for g in (ev_g, pg, ig, tg, sg, eg) if g is not None)


def _date_outcome(q: EvidenceQuery, r: EvidenceRun | None) -> DimensionOutcome:
    if q.event_date is None:
        return "not_supplied"
    asked = _parse_iso_date(q.event_date)
    if asked is None:
        return "mismatch"
    if r is None:
        return "not_recorded"
    if (cutoff := _parse_iso_date(r.as_of)) is not None and _event_after_run(asked, cutoff):
        return "mismatch"
    if (recorded := _parse_iso_date(r.event_date)) is None:
        return "not_recorded"
    equal = not (_event_after_run(asked, recorded) or _event_after_run(recorded, asked))
    return "verified" if equal else "mismatch"


def _dimensions(q: EvidenceQuery, r: EvidenceRun | None) -> dict[Dimension, DimensionOutcome]:
    result: dict[Dimension, DimensionOutcome] = {"event_date": _date_outcome(q, r)}
    fields: tuple[tuple[Dimension, str | None, Sequence[str] | str | None], ...] = (
        ("scope", q.scope, r.scope if r else None),
        ("event_id", q.event_id, r.event_id if r else None),
        ("period", q.period, r.period if r else None),
        ("instrument", q.instrument, r.instruments if r else None),
        ("terms_version", q.terms_version, r.terms_version if r else None),
    )
    issuer_scope = q.scope is not None and q.scope.strip().casefold() == "issuer"
    for name, asked, actual in fields:
        if asked is None:
            result[name] = (
                "not_applicable"
                if issuer_scope and name in ("instrument", "terms_version")
                else "not_supplied"
            )
        elif actual is None:
            result[name] = "not_recorded"
        else:
            result[name] = "mismatch" if _field_gap(name, asked, actual, "mismatch") else "verified"
    return result


def check_evidence(
    query: EvidenceQuery, latest_run: EvidenceRun | None, files: Sequence[EvidenceFile]
) -> EvidenceResult:
    """Check whether a retained run or attached files cover the analyst's ask."""
    att = tuple(f for f in files if f.state == "attached")
    priv = (latest_run is not None and latest_run.label != "public") or any(
        f.mark != "public" for f in att
    )
    dimensions = _dimensions(query, latest_run)
    if latest_run is None:
        out: EvidenceOutcome = "use_files" if att else "draft_run"
        return EvidenceResult(
            out, "no run", ("use_files", "draft_run"), (), None, None, priv, dimensions
        )
    gaps = _run_gaps(query, latest_run)
    structured = any(v is not None for v in (query.scope, query.event_id, latest_run.event_date))
    date_outcome = dimensions["event_date"]
    if (
        structured
        and date_outcome in ("mismatch", "not_recorded")
        and not any(g.field == "event" for g in gaps)
    ):
        gaps += (EvidenceGap("event", date_outcome),)
    off: tuple[EvidenceOutcome, ...] = ("use_run_with_gap", "draft_run") if gaps else ("use_run",)
    lbl = "run with gap" if gaps else "run"
    return EvidenceResult(
        off[0], lbl, off, gaps, latest_run.folder, latest_run.digest, priv, dimensions
    )
