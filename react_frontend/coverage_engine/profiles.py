"""Project published handoffs and canonical recommendations for Coverage."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from fractions import Fraction
from typing import Any, Literal, TypedDict, Unpack

from deploy_workflow import cp2_scorecard, recommendation
from deploy_workflow.cp2_scorecard import Scorecard
from deploy_workflow.credit_os.source import parse_source
from deploy_workflow.drawn_names import Names
from deploy_workflow.method_scripts import _register_start
from deploy_workflow.owners.cp2h import COMBINED_SCALE
from deploy_workflow.reference_portfolios import Portfolio
from react_frontend.library_cards import _contains_reference

type Sections = Sequence[Mapping[str, Any]]
type RunState = Literal["Delivered", "Partial", "Unverified", "Test preview"]

_REGISTERS = tuple(
    _register_start(ident) for ident in (cp2_scorecard.SCORECARD_ID, cp2_scorecard.ASSESSMENT_ID)
)
_SOURCE_BEARING = re.compile(
    r"\b(?:register\s+T\d|sha256\b|[0-9a-f]{32,}\b|CP-\d+-[A-Z]+-\d+\b)", re.IGNORECASE
)
_WITHHELD = re.compile(r"\b(?:withheld|excluded|not disclosed)\b", re.IGNORECASE)
_LIST_MARKER = re.compile(r"^(?:[-*+]|\d+[.)])\s+")
_BASIS = re.compile(r"^[*_`]*Basis[*_`]*:", re.IGNORECASE)
_TICKER = re.compile(r"(.+?) \([A-Z][A-Z0-9./-]* [A-Z]{2}\)")
_WATCH = re.compile(r"\s*\*[+-]?$")
_RATING_LABELS = {rank: symbol for symbol, rank in COMBINED_SCALE["S&P"].items()}
_RATING_LABELS[22] = "SD/RD"


@dataclass(frozen=True)
class ScorecardProfile:
    factors: dict[str, int | None]
    bases: dict[str, str]
    gaps: tuple[str, ...]
    assessments: dict[str, str]
    scorecard: Scorecard | None


@dataclass(frozen=True)
class RunEligibility:
    state: RunState
    include_in_cohort_default: bool
    allow_saved_views: bool


@dataclass(frozen=True)
class ReaderProjection:
    module_code: str
    bottom_line: str | None
    key_findings: tuple[str, ...]
    contrary_evidence: tuple[str, ...]
    limitations: tuple[str, ...]
    committee_challenge: tuple[str, ...]
    events: tuple[dict[str, str], ...]
    withheld_event_count: int
    excluded_source_bearing_count: int


def _sections(markdown: str | None, sections: Sections | None) -> Sections:
    return sections if sections is not None else parse_source(markdown or "")


def _findings(sections: Sections) -> Iterator[Mapping[str, Any]]:
    """Read Findings subsections, also accepting an isolated slice of those subsections."""
    in_findings = True
    for section in sections:
        level = section["level"]
        if level <= 2:
            in_findings = level == 2 and section["heading"] == "Findings"
        elif in_findings and level == 3:
            yield section


def _pipe_line(cells: Sequence[str]) -> str:
    escaped = [re.sub(r"(?<!\\)\|", r"\\|", cell) for cell in cells]
    return "| " + " | ".join(escaped) + " |"


def _register_markdown(sections: Sections) -> str:
    lines: list[str] = []
    for section in sections:
        heading = f"{'#' * section['level']} {section['heading']}"
        lines.append(heading)
        if any(register.match(heading) for register in _REGISTERS):
            for block in section["blocks"]:
                if block["type"] == "table":
                    headers = block["headers"]
                    lines.extend((_pipe_line(headers), _pipe_line(["---"] * len(headers))))
                    lines.extend(_pipe_line(row["cells"]) for row in block["rows"])
                    lines.append("")
    return "\n".join(lines)


def extract_scorecard(
    *, markdown: str | None = None, sections: Sequence[Mapping[str, Any]] | None = None
) -> ScorecardProfile:
    """Read the scorecard and preserve the parser's distinction between absent and malformed."""
    text = _register_markdown(sections) if sections is not None else markdown or ""
    card = cp2_scorecard.parse_scorecard(text)
    if card is None:
        return ScorecardProfile({}, {}, (), {}, None)
    return ScorecardProfile(
        factors={row.factor: row.level for row in card.factors},
        bases={row.factor: row.basis for row in card.factors},
        gaps=tuple(row.factor for row in card.factors if row.level is None),
        assessments={row.name: row.view or cp2_scorecard.NOT_ASSESSED for row in card.assessments},
        scorecard=card,
    )


class _Reference(TypedDict):
    ref_scope: Literal["standing", "run", "none"]
    ref_key: str | None
    ref_content_sha256: str | None
    ref_as_of: str | None


def _recommendation_name(level: int | None) -> str | None:
    return None if level is None else recommendation.RECOMMENDATION_NAMES[level - 1]


def evaluate_portfolio_recommendation(
    *,
    scorecard: Scorecard | None,
    instruments: Sequence[recommendation.Instrument],
    portfolio: Portfolio | None,
    issuer: recommendation.Issuer | None = None,
    sector: str | None = None,
    **reference: Unpack[_Reference],
) -> dict[str, Any]:
    """Present the canonical portfolio reading for the explicitly selected reference."""
    scope = reference["ref_scope"]
    result: dict[str, Any] = {
        "referenceScope": scope,
        "referenceKey": reference["ref_key"],
        "referenceContentSha256": reference["ref_content_sha256"],
        "referenceAsOf": reference["ref_as_of"],
        "chosenInstrumentId": None,
        "chosenInstrumentName": None,
        "creditScore": None,
        "valuationScore": None,
        "rawCellRecommendation": None,
        "finalRecommendation": None,
        "capped": False,
        "capReason": None,
        "unreadLimits": [],
    }
    if scope == "none" or portfolio is None:
        return dict(result, status="na", statusReason="No recommendation reference available.")
    if scorecard is None:
        return dict(result, status="blank", statusReason="No credit scorecard supplied.")
    credit = recommendation.credit_score(scorecard)
    if sector is not None:
        issuer = replace(issuer or recommendation.Issuer(), sector=sector)
    reading = recommendation.portfolio_reading(credit, instruments, portfolio, issuer)
    chosen = reading.instrument.name if reading.instrument else None
    return dict(
        result,
        status="na" if reading.status == "n/a" else reading.status,
        statusReason=reading.reason,
        chosenInstrumentId=chosen,
        chosenInstrumentName=chosen,
        creditScore=credit.score,
        valuationScore=reading.valuation.score if reading.valuation else None,
        rawCellRecommendation=_recommendation_name(reading.uncapped),
        finalRecommendation=_recommendation_name(reading.recommendation),
        capped=bool(reading.capped_by),
        capReason="; ".join(limit.reason for limit in reading.capped_by) or None,
        unreadLimits=[limit.limit.parameter for limit in reading.not_read],
    )


def evaluate_instrument_proposal(
    *,
    scorecard: Scorecard | None,
    instrument: recommendation.Instrument,
    index_portfolio: Portfolio | None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "chosenInstrumentId": instrument.name,
        "chosenInstrumentName": instrument.name,
        "creditScore": None,
        "valuationScore": None,
        "rawCellRecommendation": None,
        "finalRecommendation": None,
        "capped": False,
        "capReason": None,
        "unreadLimits": [],
    }
    if scorecard is None:
        return dict(result, status="blank", statusReason="No credit scorecard supplied.")
    credit = recommendation.credit_score(scorecard)
    reading = recommendation.instrument_proposal(
        credit,
        instrument,
        loan_index=index_portfolio if instrument.asset_type == "loan" else None,
        hy_index=index_portfolio if instrument.asset_type == "bond" else None,
    )
    final = _recommendation_name(reading.recommendation)
    return dict(
        result,
        status=reading.status,
        statusReason=reading.reason,
        creditScore=credit.score,
        valuationScore=reading.valuation.score if reading.valuation else None,
        rawCellRecommendation=final,
        finalRecommendation=final,
    )


def _table_rows(section: Mapping[str, Any]) -> Iterator[dict[str, str]]:
    for block in section["blocks"]:
        if block["type"] == "table":
            for row in block["rows"]:
                yield dict(zip(block["headers"], row["cells"], strict=True))


def extract_clearance(
    *, markdown: str | None = None, sections: Sequence[Mapping[str, Any]] | None = None
) -> str | None:
    for section in _findings(_sections(markdown, sections)):
        if section["heading"].casefold() == "clearance verdict":
            for row in _table_rows(section):
                if row.get("Item", "").strip("*_ ").casefold() == "status":
                    return row.get("Value")
    return None


def _paragraphs(section: Mapping[str, Any]) -> Iterator[str]:
    for block in section["blocks"]:
        if block["type"] != "text" or block["text"].lstrip().startswith(("~~~", "```")):
            continue
        lines = (_LIST_MARKER.sub("", line.strip()) for line in block["text"].splitlines())
        parts = [line for line in lines if line and not _BASIS.match(line)]
        if parts:
            yield "\n".join(parts)


def extract_posture(
    *, markdown: str | None = None, sections: Sequence[Mapping[str, Any]] | None = None
) -> str | None:
    lead = None
    for section in _findings(_sections(markdown, sections)):
        if section["heading"].casefold() != "portfolio posture":
            continue
        for paragraph in _paragraphs(section):
            if match := re.search(
                r"Final Sizing Posture:\s*([^\n.]+)", re.sub(r"[*_`]", "", paragraph)
            ):
                return match[1].strip()
            if lead is None:
                lead = paragraph.splitlines()[0].removeprefix("Lead:").strip()
    return lead


def extract_run_changes(
    *, markdown: str | None = None, sections: Sequence[Mapping[str, Any]] | None = None
) -> dict[str, Any]:
    projection = extract_reader_projection(module_code="CP-8", markdown=markdown, sections=sections)
    return {
        "bottomLine": projection.bottom_line,
        "keyFindings": projection.key_findings,
        "limitations": projection.limitations,
    }


def rating_rank(agency: str, symbol: str) -> int | None:
    return COMBINED_SCALE.get(agency, {}).get(_WATCH.sub("", symbol.strip()))


def composite_rating_rank(pairs: Sequence[tuple[str, str]]) -> tuple[int | None, str]:
    rated = sorted(
        (rank, _WATCH.sub("", symbol.strip()))
        for agency, symbol in pairs
        if (rank := rating_rank(agency, symbol)) is not None
    )
    if not rated:
        return None, "NR"
    rank, symbol = rated[1] if len(rated) == 3 else rated[-1]
    return rank, symbol if len(rated) == 1 else _RATING_LABELS[rank]


def weighted_rating_average(items: Sequence[tuple[Decimal, int]]) -> tuple[int | None, str]:
    samples = [
        (Fraction(weight), rank)
        for weight, rank in items
        if weight.is_finite() and weight > 0 and rank in _RATING_LABELS
    ]
    if not samples:
        return None, "NR"
    total = sum(weight for weight, _ in samples)
    average = sum(weight * rank for weight, rank in samples) / total
    # Exact ROUND_HALF_UP for positive ranks, independent of Decimal context precision.
    rounded = int(average + Fraction(1, 2))
    return rounded, _RATING_LABELS[rounded]


def is_rating_at_or_below_b2(rank: int | None) -> bool:
    return rank is not None and 15 <= rank <= 23


def drawn_display_names(raw_names: Sequence[str]) -> dict[str, str]:
    names = Names({"coverage": raw_names})
    drawn = {raw: names.draw(raw, "coverage") for raw in raw_names}
    # RV names also close with Bloomberg equity tickers, e.g. "(ACME US)".
    tickers = {raw: match[1] for raw in drawn if (match := _TICKER.fullmatch(raw))}
    occupied = {name for raw, name in drawn.items() if raw not in tickers}
    for raw, base in tickers.items():
        name, number = base, 1
        while name in occupied:
            number += 1
            name = f"{base} · {number}"
        drawn[raw] = name
        occupied.add(name)
    return drawn


def classify_run_state(record: Mapping[str, Any], *, preview: bool = False) -> RunEligibility:
    if preview:
        return RunEligibility("Test preview", True, False)
    scope = str(record.get("assessmentScope") or "").strip().casefold()
    if record.get("publicationVerified") is not True or scope in {"", "unverified"}:
        return RunEligibility("Unverified", False, True)
    state: RunState = "Partial" if scope == "partial" else "Delivered"
    return RunEligibility(state, True, True)


_READER_HEADINGS = {
    "bottom line": "bottom",
    "key findings": "key",
    "contrary evidence and what would change the view": "contrary",
    "contrary evidence & change triggers": "contrary",
    "contrary evidence": "contrary",
    "limitations": "limits",
    "committee challenge": "committee",
}


def _reader_events(
    findings: Sections,
) -> tuple[tuple[dict[str, str], ...], int]:
    events: list[dict[str, str]] = []
    withheld = 0
    for section in findings:
        if not section["heading"].casefold().startswith("events:"):
            continue
        for row in _table_rows(section):
            if _WITHHELD.search(row.get("Status", "")):
                withheld += 1
            elif "Event" in row:
                events.append({key: value for key, value in row.items() if key != "Source"})
    return tuple(events), withheld


def extract_reader_projection(
    *,
    module_code: str,
    markdown: str | None = None,
    sections: Sequence[Mapping[str, Any]] | None = None,
) -> ReaderProjection:
    findings = list(_findings(_sections(markdown, sections)))
    passages: dict[str, list[str]] = {name: [] for name in _READER_HEADINGS.values()}
    excluded = 0
    for section in findings:
        field = _READER_HEADINGS.get(section["heading"].casefold())
        if field is None:
            continue
        for paragraph in _paragraphs(section):
            if _SOURCE_BEARING.search(paragraph) or _contains_reference(paragraph):
                excluded += 1
            else:
                passages[field].append(paragraph)
    events, withheld = _reader_events(findings)
    return ReaderProjection(
        module_code=module_code,
        bottom_line="\n\n".join(passages["bottom"]) or None,
        key_findings=tuple(passages["key"]),
        contrary_evidence=tuple(passages["contrary"]),
        limitations=tuple(passages["limits"]),
        committee_challenge=tuple(passages["committee"]),
        events=events,
        withheld_event_count=withheld,
        excluded_source_bearing_count=excluded,
    )
