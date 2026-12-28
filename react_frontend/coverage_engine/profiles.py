"""Project published handoffs and canonical recommendations for Coverage."""

from __future__ import annotations

import re
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from fractions import Fraction
from itertools import chain
from typing import Any, Literal, TypedDict, TypeGuard, Unpack

from deploy_workflow import cp2_scorecard, recommendation
from deploy_workflow.credit_os.handoff_fields import STATED_GAP
from deploy_workflow.credit_os.source import parse_source
from deploy_workflow.drawn_names import Names
from deploy_workflow.method_scripts import _register_start
from deploy_workflow.owners.cp2h import COMBINED_SCALE
from deploy_workflow.prose_checks import without_lead_lines
from deploy_workflow.reference_portfolios import Portfolio
from deploy_workflow.rv_book import number_in_bounds
from react_frontend.library_cards import _contains_reference

type Sections = Sequence[Mapping[str, Any]]
type RunState = Literal["Delivered", "Partial", "Unverified", "Test preview"]

_REGISTERS = tuple(
    _register_start(ident) for ident in (cp2_scorecard.SCORECARD_ID, cp2_scorecard.ASSESSMENT_ID)
)
_SOURCE_BEARING = re.compile(
    r"\b(?:CP-(?:[0-8][A-Z]?|DR|L10|MODEL|MEMO|[A-Z0-9]+-[A-Z]+-\d+)"
    r"|register\s+T\d+[A-Z]*"
    r"|T(?:\d+[A-Z]*|[A-Z]{1,2})\.\d+|sha256|[0-9a-f]{32,})\b|\([A-Z]\d{2,3}\)",
    re.IGNORECASE,
)
_WITHHELD = re.compile(r"(?i)\b(?:withheld|excluded|not disclosed|not assessable(?=:))\b")
_EVENT_GAP = re.compile(r"(?i)\b(?:withheld|not assessable(?=:))\b|^(?:excluded|not disclosed)\b")
_CLEARANCE = re.compile(r"(?im)^(?:clearance decision|status):[ \t]*([^\s.–—][^.\n–—]*)")
_LIST_MARKER = re.compile(r"^(?:[-*+]|\d+[.)])\s+")
_BASIS = re.compile(r"^[*_`]*Basis[*_`]*:", re.IGNORECASE)
_TICKER = re.compile(
    r"(.+?) \((?=[A-Z0-9./-]*[A-Z]|(?:[./-]*[0-9]){3})[A-Z0-9][A-Z0-9./-]* "
    r"(?!LP|AG|SA|BV|NV|GP|KG|SE|AB|AS|OY|CO|PC|PA|LL)[A-Z]{2}\)"
)
_WATCH = re.compile(r"\s*\*[+-]?$")
_ASSESSMENT_PATHWAYS = ("credit_snapshot", "deep_credit_assessment", "lite_credit_assessment")
_RATING_LABELS = {rank: symbol for symbol, rank in COMBINED_SCALE["S&P"].items()} | {22: "SD/RD"}


@dataclass(frozen=True)
class ScorecardProfile:
    factors: dict[str, int | None]
    bases: dict[str, str]
    gaps: tuple[str, ...]
    assessments: dict[str, str]
    scorecard: cp2_scorecard.Scorecard | None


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


def _findings(markdown: str | None, sections: Sections | None) -> Iterator[Mapping[str, Any]]:
    """Read Findings subsections, also accepting an isolated slice of those subsections."""
    in_findings = True
    for section in sections if sections is not None else parse_source(markdown or ""):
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


def _proposal_fields(name: str | None = None) -> dict[str, Any]:
    return {
        "chosenInstrumentId": name,
        "chosenInstrumentName": name,
        "creditScore": None,
        "valuationScore": None,
        "rawCellRecommendation": None,
        "finalRecommendation": None,
        "capped": False,
        "capReason": None,
        "unreadLimits": [],
    }


def evaluate_portfolio_recommendation(
    *,
    scorecard: cp2_scorecard.Scorecard | None,
    instruments: Sequence[recommendation.Instrument],
    portfolio: Portfolio | None,
    issuer: recommendation.Issuer | None = None,
    sector: str | None = None,
    **reference: Unpack[_Reference],
) -> dict[str, Any]:
    """Present the canonical portfolio reading for the explicitly selected reference."""
    scope = reference["ref_scope"]
    result = dict(
        referenceScope=scope,
        referenceKey=reference["ref_key"],
        referenceContentSha256=reference["ref_content_sha256"],
        referenceAsOf=reference["ref_as_of"],
        **_proposal_fields(),
    )
    if scope == "none" or portfolio is None:
        return dict(result, status="na", statusReason="No recommendation reference available.")
    if scorecard is None:
        return dict(result, status="blank", statusReason="No credit scorecard supplied.")
    credit = recommendation.credit_score(scorecard)
    if sector is not None:
        issuer = replace(issuer or recommendation.Issuer(), sector=sector)
    reading = recommendation.portfolio_reading(credit, instruments, portfolio, issuer)
    chosen = reading.instrument
    return dict(
        result,
        status="na" if reading.status == "n/a" else reading.status,
        statusReason=reading.reason,
        chosenInstrumentId=(chosen.key or chosen.name) if chosen else None,
        chosenInstrumentName=chosen.name if chosen else None,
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
    scorecard: cp2_scorecard.Scorecard | None,
    instrument: recommendation.Instrument,
    index_portfolio: Portfolio | None,
) -> dict[str, Any]:
    result = _proposal_fields(instrument.name)
    if scorecard is None:
        return dict(result, status="blank", statusReason="No credit scorecard supplied.")
    credit = recommendation.credit_score(scorecard)
    index_kind = {"loan": "loan_index", "bond": "hy_index"}.get(instrument.asset_type)
    if index_portfolio is not None and index_portfolio.kind != index_kind:
        index_portfolio = None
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
                yield dict(zip(block["headers"], row["cells"], strict=False))


def extract_clearance(
    *, markdown: str | None = None, sections: Sections | None = None
) -> str | None:
    decision = None
    for section in _findings(markdown, sections):
        heading = re.sub(r"^t5b\.8(?:\s*[-–—:]\s*|\s+)", "", section["heading"].casefold())
        if heading not in ("clearance verdict", "clearance decision", "integrity verdict"):
            continue
        for row in _table_rows(section):
            cells = {key.strip("*_` ").casefold(): value for key, value in row.items()}
            if cells.get("item", "").strip("*_` ").casefold() == "status" and "value" in cells:
                return cells["value"].strip("*_` ")
        if heading == "clearance decision" and decision is None:
            prose = "\n".join(_paragraphs(section)).replace("**", "")
            match = _CLEARANCE.search(prose)
            decision = match[1].strip() if match else None
    return decision


def _paragraphs(section: Mapping[str, Any], *, include_lead: bool = False) -> Iterator[str]:
    for block in section["blocks"]:
        if block["type"] != "text" or block["text"].lstrip().startswith(("~~~", "```")):
            continue
        lines = list(enumerate(block["text"].splitlines(), 1))
        if not include_lead:
            lines = without_lead_lines(lines)
        body = (_LIST_MARKER.sub("", line.strip()) for _, line in lines)
        parts = [line for line in body if line and not _BASIS.match(line)]
        if parts:
            yield "\n".join(parts)


def extract_posture(*, markdown: str | None = None, sections: Sections | None = None) -> str | None:
    lead = None
    for section in _findings(markdown, sections):
        if section["heading"].casefold() != "portfolio posture":
            continue
        for paragraph in _paragraphs(section, include_lead=True):
            if match := re.search(
                r"(?m)Final Sizing Posture:[ \t]*([^\n]+?)(?:\.(?=\s|$)|$)",
                re.sub(r"[*_`]", "", paragraph),
            ):
                return match[1].strip()
            if lead is None:
                lead = paragraph.splitlines()[0].removeprefix("Lead:").strip()
    return lead


def extract_run_changes(
    *, markdown: str | None = None, sections: Sections | None = None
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


def weighted_rating_average(
    items: Sequence[tuple[Decimal, int]], min_count: int = 3
) -> tuple[int | None, str]:
    samples = [
        (Fraction(weight), rank)
        for weight, rank in items
        if type(rank) is int and rank in _RATING_LABELS
        if isinstance(weight, Decimal) and number_in_bounds(weight) and weight > 0
    ]
    if len(samples) < max(1, min_count):
        return None, "NR"
    total = sum(weight for weight, _ in samples)
    average = sum(weight * rank for weight, rank in samples) / total
    # Exact ROUND_HALF_UP for positive ranks, independent of Decimal context precision.
    rounded = int(average + Fraction(1, 2))
    return rounded, _RATING_LABELS[rounded]


def is_rating_at_or_below_b2(rank: int | None) -> bool:
    return rank is not None and 15 <= rank <= 23


def has_display_name(value: object) -> TypeGuard[str]:
    """Qualify a written name before any display suffix can make an empty base look non-blank."""
    if not isinstance(value, str):
        return False
    base = Names({}).draw(value.strip()).replace("**", "")
    ticker = _TICKER.fullmatch(base)
    return bool((ticker[1] if ticker else base).strip())


def drawn_display_names(
    raw_names: Sequence[str], *, reserved: Collection[str] = ()
) -> dict[str, str]:
    names = Names({"coverage": [raw.strip() for raw in raw_names]})
    identities = {raw: names.draw(raw.strip()).replace("**", "") for raw in raw_names}
    assigned: dict[str, str] = {}
    # A written spelling belongs to its original name even when that name appears later.
    taken = {raw.strip().replace("**", "") for raw in raw_names}
    for raw, identity in identities.items():
        if identity not in assigned:
            # Passing the code-free spelling drops Names' numbering for the combined pass.
            base = names.draw(raw.strip(), written=identity).replace("**", "")
            if match := _TICKER.fullmatch(base):
                base = match[1]
            name, number = base, 1
            spelling = raw.strip().replace("**", "")
            while name in reserved or (name in taken and name != spelling):
                number += 1
                name = f"{base} · {number}"
            assigned[identity] = name
            taken.add(name)
    return {raw: assigned[identity] for raw, identity in identities.items()}


def classify_run_state(record: Mapping[str, Any], *, preview: bool = False) -> RunEligibility:
    if preview:
        return RunEligibility("Test preview", False, False)
    scope = str(record.get("assessmentScope") or "").strip().casefold()
    if record.get("publicationVerified") is not True or scope in {"", "unverified"}:
        return RunEligibility("Unverified", False, True)
    pathway, lead = record.get("pathway"), record.get("lead")
    custom = pathway == "custom" and isinstance(lead, Mapping) and lead.get("module") == "CP-2"
    assessment = lead and (pathway in _ASSESSMENT_PATHWAYS or custom)
    delivered = scope == "standard" and (pathway is None or assessment)
    return RunEligibility("Delivered" if delivered else "Partial", True, True)


_READER_HEADINGS = {
    "bottom line": "bottom",
    "key findings": "key",
    "contrary evidence and what would change the view": "contrary",
    "contrary evidence & change triggers": "contrary",
    "contrary evidence": "contrary",
    "limitations": "limits",
    "committee challenge": "committee",
}


def _is_source_bearing(text: str) -> bool:
    return bool(_SOURCE_BEARING.search(text)) or _contains_reference(text)


def _reader_events(findings: Sections) -> tuple[tuple[dict[str, str], ...], int, int]:
    events: list[dict[str, str]] = []
    withheld = excluded = 0
    sections = (s for s in findings if s["heading"].casefold().startswith("events:"))
    for row in chain.from_iterable(map(_table_rows, sections)):
        kept = {k: v for k, v in row.items() if k.strip("*_` ").casefold() != "source"}
        cells = {key.strip("*_` ").casefold(): value.strip("*_` ") for key, value in kept.items()}
        event, status = cells.get("event", ""), cells.get("status", "")
        if not event or STATED_GAP.match(event) or STATED_GAP.match(status):
            continue
        if _WITHHELD.search(status) or any(map(_EVENT_GAP.search, cells.values())):
            withheld += 1
        elif any(_is_source_bearing(value) for value in kept.values()):
            excluded += 1
        else:
            events.append(kept)
    return tuple(events), withheld, excluded


def extract_reader_projection(
    *,
    module_code: str,
    markdown: str | None = None,
    sections: Sections | None = None,
) -> ReaderProjection:
    findings = list(_findings(markdown, sections))
    passages: dict[str, list[str]] = {name: [] for name in _READER_HEADINGS.values()}
    excluded = 0
    for section in findings:
        if (field := _READER_HEADINGS.get(section["heading"].casefold())) is None:
            continue
        for paragraph in _paragraphs(section):
            if _is_source_bearing(paragraph):
                excluded += 1
            else:
                passages[field].append(paragraph)
    events, withheld, excluded_events = _reader_events(findings)
    return ReaderProjection(
        module_code=module_code,
        bottom_line="\n\n".join(passages["bottom"]) or None,
        key_findings=tuple(passages["key"]),
        contrary_evidence=tuple(passages["contrary"]),
        limitations=tuple(passages["limits"]),
        committee_challenge=tuple(passages["committee"]),
        events=events,
        withheld_event_count=withheld,
        excluded_source_bearing_count=excluded + excluded_events,
    )
