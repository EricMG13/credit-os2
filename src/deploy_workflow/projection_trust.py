"""Project the Trust Strip from sealed CP-0 coverage and independent CP-5 review."""

from __future__ import annotations

import json
import logging
import re
from collections import Counter
from collections.abc import Collection, Iterator, Mapping
from itertools import groupby

from deploy_vii.context import CONTEXT_SOURCE_ID, RunContext, effective_deal_stage
from deploy_vii.cp4_legal import _sentence_ends
from deploy_vii.live.schema import json_object
from deploy_vii.registry import audited, is_audit_id
from deploy_workflow import prose_checks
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
_MONEY_CLAIM = re.compile(rf"(?:{_FINANCIALS}|{_CAPITAL})", re.IGNORECASE)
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
    r"\b(?:no(?!\.\s*\d)|not|never|neither|without|absen(?:t|ce)|lack(?:s|ing)?|"
    r"missing|pending|unavailable|"
    r"unknown|omitted|excluded|left out|none|n[/.]a|tbd|await(?:ed|ing)|"
    r"un(?:audited|signed|executed)|"
    r"(?:was|were|is|are|has|have)n['’]t|to follow)\b",
    re.IGNORECASE,
)
_HYPOTHETICAL = re.compile(
    r"\b(?:if|unless|could|would|might|may|hypothetical(?:ly)?|counterfactual|"
    r"illustrative|proposed|expected|assuming|for example|(?:to|will|should) be "
    r"(?:supplied|provided|executed|signed|published|issued|prepared))\b",
    re.IGNORECASE,
)
_SPECULATIVE = re.compile(
    r"\b(?:forecasts?|projections?|assumptions?|estimates?)\b",
    re.IGNORECASE,
)
_ZERO_DEBT = re.compile(r"\bno outstanding debt\b", re.IGNORECASE)
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")
_SOURCE_PARAGRAPH_BREAK = re.compile(r"\f|(?:\r?\n[ \t]*){2,}|^[ \t]*\|[^\r\n\f]*", re.MULTILINE)
_NEXT_SOURCE_LINE = re.compile(r"\r?\n[ \t]*([^\r\n\f]*)")
_CONTINUATION = re.compile(
    r"[,;:()\[\]—–]|"
    r"(?:is|are|was|were|has|have|had|will|would|can|could|may|might|should|must)\b",
    re.IGNORECASE,
)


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


def _source_excerpt(row: Mapping[str, object], sources: Mapping[str, bytes]) -> tuple[str, bytes]:
    source = row["source"]
    quote = _quote(row["excerpt"])
    if not isinstance(source, str) or source == CONTEXT_SOURCE_ID:
        raise ValueError("Unknown issuer source")
    if (source_text := sources.get(source)) is None:
        raise ValueError("Unknown issuer source")
    return quote, source_text


def _whole_statement(quote: str, source: bytes) -> bool:
    """Accept a complete sentence or a standalone source record such as a title or table row."""
    text = source.decode("utf-8")
    if _whole_prose_statement(quote, text):
        return True
    record = rf"(?:^|(?<=\f))[ \t]*{re.escape(quote)}[ \t]*(?=\r?$|\f)"
    structured = prose_checks.HEADING.fullmatch(quote) is not None or (
        quote.startswith("|") and quote.endswith("|")
    )
    return any(
        structured or _standalone_source_record(text, match)
        for match in re.finditer(record, text, re.MULTILINE)
    )


def _standalone_source_record(text: str, match: re.Match[str]) -> bool:
    # Extracted titles and records can be adjacent without an empty line. A predicate or
    # lowercase continuation still belongs to the same statement across a physical wrap.
    following = _NEXT_SOURCE_LINE.match(text, match.end())
    if (
        following
        and (tail := following[1].lstrip())
        and (tail[0].islower() or _CONTINUATION.match(tail) or _NEGATIVE.match(tail))
    ):
        return False
    end = match.start() - 1
    if end < 0 or text[end] != "\n":
        return True
    start = max(text.rfind("\n", 0, end), text.rfind("\f", 0, end)) + 1
    lead = text[start:end].rstrip()
    return not lead.endswith((",", ";")) and (
        not lead
        or lead.endswith((".", "!", "?"))
        or not (_NEGATIVE.search(lead) or _HYPOTHETICAL.search(lead))
    )


def _whole_prose_statement(quote: str, source: str) -> bool:
    """A physical wrap can occur anywhere within an issuer sentence."""
    for paragraph in _SOURCE_PARAGRAPH_BREAK.split(source):
        if quote not in paragraph:
            continue
        ends = set(_sentence_ends(paragraph))
        for match in re.finditer(re.escape(quote), paragraph):
            before = paragraph[: match.start()].rstrip()
            if match.end() in ends and (not before or len(before) in ends):
                return True
    return False


def _affirmative(statement: str, cue: str) -> bool:
    text = _ZERO_DEBT.sub("", statement) if cue == _CAPITAL else statement
    return (
        _NEGATIVE.search(text) is None
        and _HYPOTHETICAL.search(prose_checks.DATE.sub("", text)) is None
        and (cue not in {_FINANCIALS, _CAPITAL} or _SPECULATIVE.search(text) is None)
    )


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
    quote, source = _source_excerpt(_object(row, ("source", "excerpt")), sources)
    flat = " ".join(quote.split())
    if not _whole_statement(quote, source) or not _affirmative(flat, cue):
        raise ValueError("Excerpt does not establish an affirmative source fact")
    if not (match := re.search(cue, flat, re.IGNORECASE)):
        raise ValueError("Excerpt does not support the stated document fact")
    if minimum_audited_years and not _two_audited_years(flat[match.start() :]):
        raise ValueError("Excerpt does not establish at least two audited fiscal years")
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


_CLAIM_SECTIONS = frozenset({"Findings", "Calculations", "Gaps"})
_FORECAST_VERSIONS = {
    "CP-1": ("cpos-forecast-inputs/1",),
    "CP-2G": ("cpos-forecast-inputs/1", "cpos-forecast-inputs/2"),
}
_FORECAST_CONTAINERS = {"base": dict, "base_drivers": dict, "years": list, "scope_limits": list}
_FORECAST_REQUIRED = {*_FORECAST_CONTAINERS, "schema_version", "downside_shock"}
_FORECAST_FIELDS = _FORECAST_REQUIRED | {
    "upside_drivers",
    "downside_drivers",
    "facilities",
    "scale",
    "currency",
    "forecast_lines",
}
# The forecast owner lives above this layer. Keep its CP-1 decline shape in sync with
# cpos_forecast._require_layer1_decline and compare against the owner's acceptance in tests.
_LAYER1_DRIVERS = frozenset(
    {
        "revenue_growth",
        "ebitda_margin",
        "capex_pct_revenue",
        "tax_wc_pct_revenue",
        "interest_rate",
        "dividends",
        "debt_repayment",
    }
)
_LAYER1_NULL_FIELDS = (
    "downside_shock",
    "upside_drivers",
    "downside_drivers",
    "facilities",
    "forecast_lines",
)
_LIST = re.compile(r"(?:[-*+]|\d+[.)])\s+")
_TABLE_DIVIDER = re.compile(r"\|(?:[ \t]*:?-+:?[ \t]*\|)+")
_SOURCE_DIVIDER = re.compile(rb"^" + _TABLE_DIVIDER.pattern.encode() + rb"\r?$", re.MULTILINE)
_ABSENCE = re.compile(
    r"(?:no ([\w /-]+) (?:was|were) (?:supplied|provided|reported|available)|"
    r"([\w /-]+) (?:is|are|was|were) (?:still )?(?:pending|unknown|unavailable|missing|"
    r"not (?:yet )?(?:due|available|supplied|provided|reported|disclosed|recorded)))"
    r"[.!]?",
    re.IGNORECASE,
)
_COMPOUND_GAP = re.compile(
    r"\b(?:and|or|but|is|are|was|were|has|have|had|can|will|did|does|rose|fell)\b",
    re.IGNORECASE,
)
_UNASSESSED_ROW = re.compile(
    r"\|\s*([\w /-]+)\s*\|\s*Not (?:scored|assessed)\s*\|\s*([^|]+?)\s*\|", re.IGNORECASE
)
_EXECUTED_DOCUMENT = r"executed (?:credit agreement|indenture)"
_FINAL_OFFERING = r"final (?:offering memorandum|om|indenture)"
_COMPLIANCE_CERT = r"compliance cert(?:ificate)?"
_FUTURE_DOCUMENTS: Mapping[DealStage, str] = {
    "pre_launch": rf"{_EXECUTED_DOCUMENT}|{_FINAL_OFFERING}|final pricing|{_COMPLIANCE_CERT}",
    "marketed": rf"{_EXECUTED_DOCUMENT}|final pricing|(?:post-close )?{_COMPLIANCE_CERT}",
    "priced": rf"{_EXECUTED_DOCUMENT}|first (?:post-close )?{_COMPLIANCE_CERT}",
    "executed": rf"first post-close {_COMPLIANCE_CERT}",
    "secondary": r"(?!)",
}


def _authored_lines(text: str) -> list[str]:
    lines = prose_checks._physical_lines(text.lstrip("\ufeff").lstrip())
    if lines and lines[0].rstrip() == "---":
        end = next((n for n, line in enumerate(lines[1:], 1) if line.rstrip() == "---"), None)
        if end is None:
            raise ValueError("Unclosed handoff front matter")
        return lines[end + 1 :]
    return lines


def _is_forecast_document(document: Mapping[str, object], source: str) -> bool:
    if (
        document.get("schema_version") not in _FORECAST_VERSIONS[source]
        or not document.keys() <= _FORECAST_FIELDS
    ):
        return False
    if source == "CP-1" and isinstance(drivers := document.get("base_drivers"), dict):
        paths: list[object] = [
            row.get("values") if isinstance(row, dict) else None for row in drivers.values()
        ]
        if not any(
            isinstance(path, list) and any(value is not None for value in path) for path in paths
        ):
            return _is_layer1_decline(document, drivers.keys(), paths)
    return _FORECAST_REQUIRED <= document.keys() and all(
        isinstance(document[key], kind) for key, kind in _FORECAST_CONTAINERS.items()
    )


def _is_layer1_decline(
    document: Mapping[str, object], driver_names: Collection[str], paths: list[object]
) -> bool:
    limits = document.get("scope_limits")
    return (
        driver_names == _LAYER1_DRIVERS
        and all(path == [None, None, None] for path in paths)
        and isinstance(limits, list)
        and bool(limits)
        and all(isinstance(limit, str) and limit.strip() for limit in limits)
        and all(document.get(key) is None for key in _LAYER1_NULL_FIELDS)
        and (document.get("base") is None or isinstance(document["base"], dict))
        and (document.get("years") is None or isinstance(document["years"], list))
    )


def _forecast_fence(lines: list[prose_checks._Visible], source: str) -> set[int]:
    """Identify the forecast wire block; forecast acceptance checks its inputs separately."""
    headings = [line for line in lines if line.raw.strip() == prose_checks.FORECAST_HEADING]
    if len(headings) != 1 or headings[0].skipped or headings[0].text != headings[0].raw:
        return set()
    section = prose_checks._forecast_block_lines("\n".join(line.raw for line in lines))
    fenced = [line for line in lines if line.number in section and line.skipped]
    if (
        len(fenced) < 3
        or fenced[0].raw != "```json"
        or fenced[-1].raw.rstrip(" \t") != "```"
        or sum(lines[n - 1].raw.count("```") for n in section) != 2
    ):
        return set()
    payload = "\n".join(line.raw for line in fenced[1:-1])
    document = json_object(payload)
    if document is None or not _is_forecast_document(document, source):
        return set()
    json.loads(payload, object_pairs_hook=_unique_keys)
    return {line.number for line in fenced}


def _claim_lines(text: str, forecast_source: str | None) -> Iterator[str]:
    """Read the authored scope, with headings as boundaries and no prompt or source index."""
    lines = prose_checks._visible(list(enumerate(_authored_lines(text), 1)))
    machine = _forecast_fence(lines, forecast_source) if forecast_source else set()
    section = ""
    found_findings = False
    for line in lines:
        value = line.text.strip()
        if line.skipped:
            if section == "Findings" and line.number in machine:
                yield ""
            elif section in _CLAIM_SECTIONS:
                raise ValueError("Fenced content in the grounding inventory scope")
            continue
        if heading := prose_checks.HEADING.fullmatch(value):
            level, title = heading.groups()
            if len(level) <= 2:
                section = title if level == "##" else ""
                found_findings |= section == "Findings"
            yield ""
        elif section in _CLAIM_SECTIONS and (value or not line.raw.strip()):
            yield value
    if not found_findings:
        raise ValueError("No authored Findings section to audit")


def _block_kind(line: str) -> str:
    return "table" if line.startswith("|") else "text" if line else ""


def _prose_units(lines: Iterator[str]) -> Iterator[str]:
    paragraph: list[str] = []
    for line in lines:
        if (marker := _LIST.match(line)) is not None:
            if paragraph:
                yield _paragraph_unit(paragraph)
            paragraph = [line[marker.end() :]]
        else:
            paragraph.append(line)
    if paragraph:
        yield _paragraph_unit(paragraph)


def _paragraph_unit(lines: list[str]) -> str:
    if len(lines) > 1 and lines[-1].startswith(prose_checks.BASIS):
        lines = lines[:-1]
    return "\n".join(lines)


def _claim_units(text: str, forecast_source: str | None) -> Iterator[tuple[str, str | None]]:
    for kind, lines in groupby(_claim_lines(text, forecast_source), key=_block_kind):
        if kind == "text":
            yield from ((unit, None) for unit in _prose_units(lines))
        elif kind == "table":
            yield from _table_units(lines)


def _table_units(lines: Iterator[str]) -> Iterator[tuple[str, str]]:
    header, divider = next(lines), next(lines, "")
    width = len(prose_checks._cells(header))
    if _TABLE_DIVIDER.fullmatch(divider) is None or len(prose_checks._cells(divider)) != width:
        raise ValueError("Unresolved table in the grounding inventory scope")
    for row in lines:
        if _TABLE_DIVIDER.fullmatch(row) is not None or len(prose_checks._cells(row)) != width:
            raise ValueError("Unresolved table row in the grounding inventory scope")
        yield row, header


def _claim_inventory(text: str, forecast_source: str | None) -> dict[str, str | None]:
    inventory: dict[str, str | None] = {}
    for claim, header in _claim_units(text, forecast_source):
        if claim in inventory:
            raise ValueError("An authored claim has more than one location")
        inventory[claim] = header
    return inventory


def _table_support(claim: str, header: str, source: bytes) -> bool:
    """Bind the complete source row to the same columns, including their units and periods."""
    table_start = re.escape(header.encode()) + rb"\r?\n" + _TABLE_DIVIDER.pattern.encode()
    pattern = rb"(?:^|(?<=\f))" + table_start + rb"\r?\n((?:\|[^\r\n\f]*\r?\n)*?)"
    pattern += re.escape(claim.encode()) + rb"(?=\r?$|\f)"
    matches = re.finditer(pattern, source, re.MULTILINE)
    return any(_SOURCE_DIVIDER.search(match[1]) is None for match in matches)


def _verified_claim(
    claim: str, header: str | None, row: Mapping[str, object], sources: Mapping[str, bytes]
) -> bool:
    excerpt, source = _source_excerpt(row, sources)
    if claim != excerpt:
        return False
    if header is not None:
        return _table_amounts_have_units(claim, header) and _table_support(claim, header, source)
    flat = " ".join(claim.split())
    return _prose_amounts_have_units(flat) and _whole_prose_statement(claim, source.decode("utf-8"))


def _prose_amounts_have_units(claim: str) -> bool:
    for match in _MONEY_CLAIM.finditer(claim):
        # Read beyond the cue so a currency or unit following the amount stays attached.
        figures = prose_checks._figures_with_spans(claim[match.start() :], passage=True)
        width = match.end() - match.start()
        if any(offset < width and not (figure.unit or figure.ccy) for figure, offset, _ in figures):
            return False
    return True


def _table_amounts_have_units(claim: str, header: str) -> bool:
    if _MONEY_CLAIM.match(claim.lstrip("| ")) is None:
        return True
    columns = prose_checks._cells(header)
    cells = prose_checks._cells(claim)
    unit_columns = [n for n, column in enumerate(columns) if prose_checks._is_unit_header(column)]
    override, _, unit, currency = prose_checks._row_unit_override(claim, unit_columns)
    dimensions = [
        unit or currency
        if override
        else prose_checks._declared_unit(column) or prose_checks._declared_ccy(column, bare=True)
        for column in columns[1:]
    ]
    return all(
        figure["u1"] or figure["u2"] or dimension
        for column, cell, dimension in zip(columns[1:], cells[1:], dimensions, strict=True)
        if not prose_checks._is_non_value_header(column)
        and (figure := prose_checks.NUMBER.fullmatch(cell)) is not None
    )


def _valid_exclusion(claim: str, verdict: str, stage: DealStage) -> bool:
    if verdict not in {"expected_absence", "insufficient_info"}:
        return True
    if verdict == "insufficient_info" and (row := _UNASSESSED_ROW.fullmatch(claim)):
        if _COMPOUND_GAP.search(row[1]):
            return False
        claim = row[2]
    match = _ABSENCE.fullmatch(claim)
    if match is None or _COMPOUND_GAP.search(match[1] or match[2]):
        return False
    return (
        verdict == "insufficient_info"
        or re.fullmatch(
            rf"(?:the )?(?:{_FUTURE_DOCUMENTS[stage]})", match[1] or match[2], re.IGNORECASE
        )
        is not None
    )


def _count_verdicts(rows: Mapping[str, Mapping[str, object]]) -> Counter[str]:
    counts: Counter[str] = Counter()
    disclosures: set[str] = set()
    for claim, row in rows.items():
        verdict = str(row["verdict"])
        if verdict == "insufficient_info":
            # An unassessed register can repeat one disclosure across several physical rows.
            gap = _UNASSESSED_ROW.fullmatch(claim)
            disclosures.add(gap[2] if gap else claim)
        else:
            counts[verdict] += 1
    counts["insufficient_info"] = len(disclosures)
    return counts


def _claim_counts(
    claims: list[object],
    text: str,
    sources: Mapping[str, bytes],
    stage: DealStage,
    forecast_source: str | None,
) -> Counter[str]:
    by_claim: dict[str, Mapping[str, object]] = {}
    inventory = _claim_inventory(text, forecast_source)
    for item in claims:
        if not isinstance(item, dict):
            raise TypeError("Invalid claim row")
        verdict: object = item.get("verdict")
        if not isinstance(verdict, str) or verdict not in _VERDICTS:
            raise ValueError("Unknown claim verdict")
        keys = ("claim", "verdict")
        row = _object(item, (*keys, "source", "excerpt") if verdict == "verified" else keys)
        claim = _quote(row["claim"])
        if claim not in inventory:
            raise ValueError("Claim does not match a complete authored unit")
        if verdict == "verified" and not _verified_claim(claim, inventory[claim], row, sources):
            raise ValueError("Source does not bind the complete verified claim")
        if not _valid_exclusion(claim, verdict, stage):
            raise ValueError("Claim is not an applicable standalone disclosure")
        if by_claim.setdefault(claim, row) != row:
            raise ValueError("Conflicting reviews of the same claim")
    if by_claim.keys() != inventory.keys():
        raise ValueError("The claim inventory does not cover the authored scope")
    return _count_verdicts(by_claim)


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
    handoffs: Mapping[str, str],
    sources: Mapping[str, bytes],
    qa_modules: Collection[str],
    stage: DealStage,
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
    forecast_source = "CP-2G" if "CP-2G" in handoffs else "CP-1"
    return tuple(
        _score_claims(
            _claim_counts(
                rows,
                handoffs[module],
                sources,
                stage,
                module if module == forecast_source else None,
            )
        )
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
    stage = effective_deal_stage(context.run)
    try:
        evidence = _evidence(stage, analytical.get("CP-0", ""), sources)
    except (TypeError, ValueError, RecursionError):
        _LOG.warning("Trust Strip withheld invalid CP-0 document coverage")
        evidence = None
    try:
        groundings = _groundings(analytical, sources, qa_modules, stage)
    except (TypeError, ValueError, RecursionError):
        _LOG.warning("Trust Strip withheld invalid or incomplete CP-5 grounding review")
        groundings = ()
    if not arrays and evidence is None and not groundings:
        return None
    return rollup_trust_strip(
        evidence, groundings, blockers, blockers_complete=arrays == len(analytical)
    )
