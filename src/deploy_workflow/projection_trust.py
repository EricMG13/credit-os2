"""Project the Trust Strip from sealed CP-0 coverage and independent CP-5 review."""

from __future__ import annotations

import json
import logging
import re
from collections import Counter
from collections.abc import Collection, Mapping

from deploy_vii.context import CONTEXT_SOURCE_ID, RunContext, effective_deal_stage
from deploy_vii.registry import audited, is_audit_id
from deploy_workflow.confidence import (
    evidence_axis,
    grounding_axis,
    rollup_trust_strip,
    stage_evidence_checklist,
)
from deploy_workflow.handoff_contract import (
    ReadinessBlockersAbsent,
    parse_readiness_blockers,
)
from deploy_workflow.valuation_engine.dtos import (
    DealStage,
    EvidenceAxisDto,
    GroundingAxisDto,
    ReadinessBlocker,
    TrustStripDto,
)

DOCUMENT_COVERAGE_FIELD = "document_coverage"
GROUNDING_REVIEW_FIELD = "grounding_review"
SOLVENCY_FACTS = ("solvency_financials", "solvency_capital_structure")
MAX_EXCERPT = 1000
MAX_REVIEW_CLAIMS = 250
MAX_AUTHORITY_LINE = 192_000
_VERDICTS = frozenset(
    {
        "verified",
        "unverified",
        "critical",
        "material",
        "minor",
        "expected_absence",
        "insufficient_info",
    }
)
_LOG = logging.getLogger(__name__)

_AUDIT = (
    r"\b(?:we (?:have )?audited[^.!?]{0,140}\b(?:financial statements|balance sheets|accounts)"
    r"|audited (?:historical )?(?:(?:consolidated )?financial statements|accounts))\b"
)
_YEAR = r"(?:19|20)[0-9]{2}"
_AUDIT_DURATION = re.compile(
    r"\b(?:(?:each of the |for the )(?:last )?(?:two|three|four|five|[2-9]) "
    r"(?:consecutive )?(?:fiscal |financial )?years|covering (?:two|three|[2-9]) "
    r"(?:fiscal |financial )?years)\b",
    re.IGNORECASE,
)
_AUDIT_YEARS = re.compile(
    rf"\byears ended\s.{{0,35}}?\b({_YEAR})\b\s*(?:,|and|/|&| )+\s*\b({_YEAR})\b",
    re.IGNORECASE,
)
_AMOUNT = (
    rf"(?:(?:[A-Z]{{3}}\s+|[$€£]\s*)[-(]?\d[\d,.]*"
    rf"|[-(]?(?!{_YEAR}\b)\d[\d,.]*|\d[\d,.]*\s*(?:million|billion|[mb]\b))"
)
_FINANCIALS = (
    rf"\b(?:net sales|revenues?|ebitda|operating income|cash (?:flow|and cash equivalents))"
    rf"\b\s*(?::|\||of\b|was\b|were\b)?\s*{_AMOUNT}\b"
)
_CAPITAL = (
    rf"\b(?:(?:total |gross |net |outstanding )?debt|borrowings|term loans?|revolving (?:credit )?"
    rf"facilit(?:y|ies)|senior (?:secured |unsecured )?notes)\b\s*"
    rf"(?::|\||of\b|was\b|were\b)?\s*{_AMOUNT}\b|\b(?:no outstanding debt|debt[- ]free)\b"
)
_RATING = r"\b(?:rating agency|credit rating|rating (?:report|action)|credit opinion|presale)\b"
_RV = r"\b(?:rv book|relative value|peer (?:spreads?|comparables)|sector comparables)\b"
_INTERIM = r"\b(?:quarterly|interim|form 10-q|(?:three|six|nine) months ended)\b"
_EXECUTED = (
    r"\b(?:executed|signed) (?:credit agreement|indenture)\b"
    r"|\b(?:credit agreement|indenture)\b.{0,90}\b(?:executed|signed)\b"
)
# Positive cues for the CP-0 excerpt, in the stage checklist's order. CP-0 supplies the
# document classification and confirms that any date-sensitive item is current for the run.
_DOCUMENT_CUES: Mapping[DealStage, tuple[str, ...]] = {
    "pre_launch": (
        r"\b(?:preliminary financial|teaser|investor (?:deck|presentation))",
        r"\b(?:capital structure|capitalization|financing summary|deal summary)\b",
        _RV,
        rf"\bmanagement (?:summary|overview)\b|{_RATING}",
    ),
    "marketed": (
        r"\b(?:preliminary offering (?:memorandum|circular)|preliminary om|lender presentation)\b",
        _AUDIT,
        r"\b(?:summary of (?:principal |indicative )?terms|summary terms|term sheet)\b",
        r"\b(?:price talk|pricing talk|initial price guidance|indicative pricing)\b",
        r"\b(?:management (?:model|forecasts?|projections?)|financial projections)\b",
        _RATING,
        _RV,
        _INTERIM,
    ),
    "priced": (
        r"\b(?:final offering (?:memorandum|circular)|final om|final term sheet)\b",
        r"\b(?:final pric(?:ing|e)|pricing supplement|priced at)\b",
        _AUDIT,
        r"\bpro[- ]forma (?:cap table|capitalization|capitalisation|capital structure)\b",
        _RATING,
        _RV,
        _INTERIM,
    ),
    "executed": (
        _EXECUTED,
        _AUDIT,
        r"\b(?:cap table|capitalization|capitalisation|capital structure)\b",
        r"\b(?:facility register|debt schedule|schedule of (?:facilities|indebtedness))\b",
        _INTERIM,
        _RATING,
        _RV,
    ),
    "secondary": (
        _AUDIT,
        _INTERIM,
        _EXECUTED,
        rf"{_RV}|\b(?:market pric(?:ing|es?)|(?:discount margin|oas|z-spread)\s*[:=]\s*\d)\b",
        r"\b(?:earnings (?:release|presentation|transcript|call)|results presentation)\b",
        _RATING,
        r"\b(?:compliance certif(?:icate|ication)|covenant calculat(?:ion|ions))\b",
    ),
}
_NEGATIVE = re.compile(
    r"\b(?:un(?:audited|signed|executed)|no (?:executed|signed|audited|price talk)|"
    r"not (?:yet )?(?:audited|signed|executed|available|"
    r"provided|supplied|received|due)|pending|to be (?:supplied|provided|executed|signed))\b",
    re.IGNORECASE,
)
_SPECULATIVE = re.compile(
    r"\b(?:could|would|forecast|projections?|hypothetical|illustrative|proposed|expected)\b",
    re.IGNORECASE,
)
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("Duplicate authority key")
    return values


def _object(value: object, keys: Collection[str]) -> dict[str, object]:
    if not isinstance(value, dict) or value.keys() != set(keys):
        raise ValueError("Unexpected authority fields")
    return value


def _authority(text: str, field: str, payload_key: str) -> object:
    """Read a v1 JSON object only from closed, leading handoff front matter."""
    lines = iter(text.lstrip("\ufeff").lstrip().split("\n"))
    if next(lines, "").rstrip() != "---":
        return None
    payload = None
    for line in lines:
        if line.rstrip() == "---":
            break
        key, _, value = line.partition(":")
        if key.rstrip() == field:
            if payload is not None or len(line) > MAX_AUTHORITY_LINE:
                raise ValueError("Duplicate or oversized authority line")
            payload = value
    else:
        return None
    if payload is None:
        return None
    versioned = _object(
        json.loads(payload, object_pairs_hook=_unique_keys), ("version", payload_key)
    )
    if type(versioned["version"]) is not int or versioned["version"] != 1:
        raise ValueError("Unsupported authority version")
    if not isinstance(versioned[payload_key], dict):
        raise TypeError("Expected a keyed authority object")
    return versioned[payload_key]


def _quote(value: object) -> str:
    if not isinstance(value, str) or not 0 < len(value) <= MAX_EXCERPT or value != value.strip():
        raise ValueError("Invalid excerpt")
    return value


def _source_excerpt(
    row: Mapping[str, object], sources: Mapping[str, bytes], *, whole_statement: bool = False
) -> str:
    source = row["source"]
    quote = _quote(row["excerpt"])
    if not isinstance(source, str) or source == CONTEXT_SOURCE_ID or source not in sources:
        raise ValueError("Unknown issuer source")
    raw = quote.encode("utf-8")
    source_text = sources[source]
    matches = _whole_statement(raw, source_text) if whole_statement else raw in source_text
    if not matches:
        raise ValueError("Excerpt does not match the issuer source")
    return quote


def _whole_statement(quote: bytes, source: bytes) -> bool:
    """Keep adjacent qualifications with the source line or sentence the model quotes."""
    start = rb"(?:^|(?<=[.!?]))[ \t]*"
    end = rb"(?:[ \t]*\r?$|(?<=[.!?])[ \t])"
    return re.search(start + re.escape(quote) + end, source, re.MULTILINE) is not None


def _two_audited_years(audit_scope: str) -> bool:
    sentence = _SENTENCE_BREAK.split(audit_scope, maxsplit=1)[0]
    if _AUDIT_DURATION.search(sentence):
        return True
    return any(first != second for first, second in _AUDIT_YEARS.findall(sentence))


def _document_present(
    row: object, sources: Mapping[str, bytes], cue: str, *, minimum_audited_years: bool = False
) -> bool:
    if row is None:
        return False  # A completed CP-0 checklist explicitly confirms absence from the bundle.
    quote = _source_excerpt(_object(row, ("source", "excerpt")), sources, whole_statement=True)
    flat = " ".join(quote.split())
    if _NEGATIVE.search(flat) or not (match := re.search(cue, flat, re.IGNORECASE)):
        raise ValueError("Excerpt does not support the stated document fact")
    if minimum_audited_years and not _two_audited_years(flat[match.start() :]):
        raise ValueError("Excerpt does not establish at least two audited fiscal years")
    if cue in {_FINANCIALS, _CAPITAL} and _SPECULATIVE.search(flat):
        raise ValueError("Excerpt is insufficient for a reported solvency fact")
    return True


def _evidence(
    stage: DealStage, intake: str, sources: Mapping[str, bytes]
) -> EvidenceAxisDto | None:
    facts = _authority(intake, DOCUMENT_COVERAGE_FIELD, "facts")
    if facts is None or not (sources.keys() - {CONTEXT_SOURCE_ID}):
        return None
    checklist = stage_evidence_checklist(stage)
    keys = (*checklist, *SOLVENCY_FACTS)
    rows = _object(facts, keys)
    cues = (*_DOCUMENT_CUES[stage], _FINANCIALS, _CAPITAL)
    present = {
        key: _document_present(
            rows[key],
            sources,
            cue,
            minimum_audited_years=stage in {"marketed", "priced"} and cue == _AUDIT,
        )
        for key, cue in zip(keys, cues, strict=True)
    }
    return _score_evidence(stage, checklist, present)


def _score_evidence(
    stage: DealStage, checklist: Mapping[str, str], present: Mapping[str, bool]
) -> EvidenceAxisDto:
    core = [present[key] for key in checklist if key.startswith("core_")]
    supporting = [present[key] for key in checklist if key.startswith("supporting_")]
    return evidence_axis(
        stage,
        core=(sum(core), len(core)),
        supp=(sum(supporting), len(supporting)),
        solvency_core_ok=all(present[key] for key in SOLVENCY_FACTS),
        missing_due=tuple(name for key, name in checklist.items() if not present[key]),
    )


_CLAIM_SECTION = re.compile(r"^## (?:Findings|Calculations|Gaps)\s*$", re.MULTILINE)
_NEXT_SECTION = re.compile(r"^## ", re.MULTILINE)


def _claim_sections(text: str) -> tuple[str, ...]:
    return tuple(
        _NEXT_SECTION.split(text[heading.end() :], maxsplit=1)[0]
        for heading in _CLAIM_SECTION.finditer(text)
    )


def _claim_counts(claims: list[object], text: str, sources: Mapping[str, bytes]) -> Counter[str]:
    by_claim: dict[str, Mapping[str, object]] = {}
    sections = _claim_sections(text)
    for item in claims:
        if not isinstance(item, dict):
            raise TypeError("Invalid claim row")
        verdict: object = item.get("verdict")
        if not isinstance(verdict, str) or verdict not in _VERDICTS:
            raise ValueError("Unknown claim verdict")
        keys = ("claim", "verdict")
        row = _object(item, (*keys, "source", "excerpt") if verdict == "verified" else keys)
        claim = _quote(row["claim"])
        if len(claim) < 12 or not any(claim in section for section in sections):
            raise ValueError("Claim does not match the reviewed handoff")
        if verdict == "verified":
            _source_excerpt(row, sources)
        if by_claim.setdefault(claim, row) != row:
            raise ValueError("Conflicting reviews of the same claim")
    return Counter(str(row["verdict"]) for row in by_claim.values())


def _module_claims(value: object) -> list[object]:
    record = _object(value, ("complete", "claims"))
    claims = record["claims"]
    if record["complete"] is not True or not isinstance(claims, list):
        raise ValueError("The claim inventory is incomplete")
    return claims


def _score_claims(counts: Counter[str]) -> GroundingAxisDto:
    return grounding_axis(
        total_claims=counts.total(),
        verified_assessable=counts["verified"],
        expected_absences=counts["expected_absence"],
        insufficient_info_disclosures=counts["insufficient_info"],
        findings={key: counts[key] for key in ("critical", "material", "minor")},
    )


def _groundings(
    handoffs: Mapping[str, str], sources: Mapping[str, bytes], qa_modules: Collection[str]
) -> tuple[GroundingAxisDto, ...]:
    reviewed = audited(tuple(handoffs))
    if (
        not reviewed
        or not set(reviewed).issubset(qa_modules)
        or any(not handoffs[module] for module in reviewed)
    ):
        return ()
    payload = _authority(handoffs["CP-5"], GROUNDING_REVIEW_FIELD, "modules")
    if payload is None:
        return ()
    modules = _object(payload, reviewed)
    claims = {module: _module_claims(value) for module, value in modules.items()}
    if sum(map(len, claims.values())) > MAX_REVIEW_CLAIMS:
        raise ValueError("The claim inventory exceeds the wire limit")
    return tuple(
        _score_claims(_claim_counts(rows, handoffs[module], sources))
        for module, rows in claims.items()
    )


def _blockers(handoffs: Mapping[str, str]) -> tuple[list[ReadinessBlocker], int]:
    blockers: list[ReadinessBlocker] = []
    arrays = 0
    for module, text in handoffs.items():
        try:
            if not text.lstrip("\ufeff").lstrip().startswith("---"):
                continue
            rows = parse_readiness_blockers(text, required=True)
            if any(row.module != module for row in rows):
                raise ValueError("Blocker does not name its handoff module")
        except ReadinessBlockersAbsent:
            continue
        except (TypeError, ValueError, RecursionError):
            _LOG.warning("Trust Strip withheld readiness blockers from %s", module)
            continue
        arrays += 1
        blockers.extend(rows)
    return blockers, arrays


def _analytical_handoffs(handoffs: Mapping[str, bytes]) -> dict[str, str]:
    analytical = {}
    for module, raw in handoffs.items():
        if module in {"CP-8", "CP-MODEL"} or is_audit_id(module):
            continue
        try:
            analytical[module] = raw.decode("utf-8")
        except UnicodeDecodeError:
            _LOG.warning("Trust Strip cannot read the %s handoff", module)
            analytical[module] = ""
    return analytical


def trust_projection(
    context: RunContext,
    handoffs: Mapping[str, bytes],
    sources: Mapping[str, bytes],
    qa_modules: Collection[str],
) -> TrustStripDto | None:
    """Use sealed handoffs, UTF-8 issuer text and exact handoff pins from the accepted CP-5 request.

    The caller verifies the input seals and supplies the verified source IDs and text bodies.
    Only include a QA module if its accepted bytes match what the accepted CP-5 request reviewed.
    """
    if context.run.run_type not in {"primary", "secondary"}:
        return None
    analytical = _analytical_handoffs(handoffs)
    blockers, arrays = _blockers(analytical)
    try:
        evidence = _evidence(effective_deal_stage(context.run), analytical.get("CP-0", ""), sources)
    except (TypeError, ValueError, RecursionError):
        _LOG.warning("Trust Strip withheld invalid CP-0 document coverage")
        evidence = None
    try:
        groundings = _groundings(analytical, sources, qa_modules)
    except (TypeError, ValueError, RecursionError):
        _LOG.warning("Trust Strip withheld invalid or incomplete CP-5 grounding review")
        groundings = ()
    if not arrays and evidence is None and not groundings:
        return None
    return rollup_trust_strip(
        evidence, groundings, blockers, blockers_complete=arrays == len(analytical)
    )
