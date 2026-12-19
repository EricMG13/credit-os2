"""ENGINE-R-001: pin `validate_source_context` and `source_context` outputs.

Each case mutates one valid review; the exact issue tuple (or the exact report) is the pin.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Callable
from typing import Any

import pytest

from deploy_vii.contracts import Run, Source, Span
from deploy_vii.preparation import PreparedPack
from deploy_vii.source_context import (
    SourceContextReview,
    source_context,
    validate_source_context,
)

SHA_FIN = "a" * 64
SHA_OTH = "b" * 64
QUOTE_FIN = "Currency: USD; amounts in millions."
QUOTE_OTH = "The issuer is Example Group."


def make_pack(*, with_missing: bool = False) -> PreparedPack:
    sources = [
        Source(
            source_id="fin",
            name="fin.pdf",
            status="ready",
            sha256=SHA_FIN,
            spans=(Span(locator="page:1", text=QUOTE_FIN),),
            extraction_status="complete",
            limitation="Quarterly figures only",
        ),
        Source(
            source_id="oth",
            name="oth.pdf",
            status="ready",
            sha256=SHA_OTH,
            spans=(Span(locator="page:1", text=QUOTE_OTH),),
            extraction_status="complete",
        ),
    ]
    if with_missing:
        sources.append(
            Source(
                source_id="gone",
                name="gone.pdf",
                status="missing",
                limitation="Not supplied",
            )
        )
    run = Run.model_validate_json(
        json.dumps(
            {
                "run_id": "run1",
                "issuer_id": "iss",
                "issuer_name": "Example Group",
                "as_of": "2026-06-30",
                "case_kind": "synthetic",
            }
        )
    )
    return PreparedPack(run=run, sources=tuple(sources))


def cite(source: str) -> dict[str, str]:
    sha, quote = (SHA_FIN, QUOTE_FIN) if source == "fin" else (SHA_OTH, QUOTE_OTH)
    return {"source_id": source, "source_sha256": sha, "locator": "page:1", "quote": quote}


def scope(scope_id: str = "fy25", **over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "scope_id": scope_id,
        "entity_id": "issuer",
        "period_label": "FY2025",
        "period_kind": "historical_duration",
        "start_date": "2025-01-01",
        "end_date": "2025-12-31",
        "currency": "USD",
        "unit": "MILLIONS",
        "entity_perimeter": "group",
        "accounting_basis": "IFRS",
        "citations": [cite("fin")],
    }
    base.update(over)
    return base


def base_review(pack: PreparedPack) -> dict[str, Any]:
    return {
        "pack_sha256": pack.content_hash(),
        "entities": [
            {
                "entity_id": "issuer",
                "name": "Example Group",
                "entity_type": "group",
                "roles": ["issuer", "borrower", "guarantor_group", "restricted_group"],
                "fiscal_year_end": "December 31",
                "citations": [cite("oth")],
            }
        ],
        "sources": [
            {
                "source_id": "fin",
                "classification": "financial",
                "document_type": "Statements",
                "published_on": "2026-04-01",
                "evidence_class": "audited_financial_statements",
                "evidence_rationale": "Audited",
                "analytical_use": "Historical",
                "citations": [cite("fin")],
                "scopes": [scope()],
                "event_scan": "no_events_identified",
                "event_scan_explanation": "No events disclosed",
                "event_scan_citations": [cite("fin")],
            },
            {
                "source_id": "oth",
                "classification": "nonfinancial",
                "document_type": "Note",
                "published_on": "2026-02-01",
                "evidence_class": "internal",
                "evidence_rationale": "Identity",
                "analytical_use": "Identity",
                "citations": [cite("oth")],
                "event_scan": "unassessed",
                "event_scan_explanation": "Not event evidence",
            },
        ],
    }


def event(event_id: str = "ev1", **over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "event_id": event_id,
        "reporting_scope_id": "fy25",
        "event_date": "2026-03-01",
        "known_on": "2026-03-05",
        "status": "completed",
        "description": "Refinancing closed",
        "effect": "Extends maturity",
        "citations": [cite("fin")],
    }
    base.update(over)
    return base


def to_review(data: dict[str, Any]) -> SourceContextReview:
    return SourceContextReview.model_validate_json(json.dumps(data))


Mutation = Callable[[dict[str, Any]], None]


def _src(data: dict[str, Any], i: int = 0) -> dict[str, Any]:
    return data["sources"][i]


def _with_event(data: dict[str, Any], **over: Any) -> None:
    data["events"] = [event(**over)]
    _src(data)["event_scan"] = "events_identified"
    _src(data)["event_ids"] = ["ev1"]


def _financial_events(data: dict[str, Any]) -> None:
    _with_event(data)


def _bad_event_attachment(data: dict[str, Any]) -> None:
    _with_event(data, citations=[cite("oth")])


def _entity_blank(data: dict[str, Any]) -> None:
    data["entities"].append(
        {
            "entity_id": "ghost",
            "name": None,
            "entity_type": "unknown",
            "roles": [],
            "fiscal_year_end": None,
            "citations": [],
        }
    )


def _entity_dupes(data: dict[str, Any]) -> None:
    data["entities"][0]["roles"] = ["issuer", "issuer"]
    data["entities"][0]["citations"] = []
    data["entities"][0]["limitations"] = [" "]
    data["entities"].append(copy.deepcopy(data["entities"][0]))


def _source_bad_flags(data: dict[str, Any]) -> None:
    s = _src(data)
    s["classification"] = "unassessed"
    s["published_on"] = "2027-01-01"
    s["citations"] = [cite("oth")]
    s["event_scan_citations"] = []
    s["event_scan_explanation"] = " "
    s["limitations"] = [" "]


def _classification_without_type(data: dict[str, Any]) -> None:
    s = _src(data, 1)
    s["document_type"] = None
    s["citations"] = []


def _scope_bad(data: dict[str, Any]) -> None:
    s = _src(data)
    s["scopes"] = [
        scope(
            "s1",
            entity_id="nobody",
            start_date="2026-01-01",
            end_date="2025-01-01",
            citations=[cite("oth")],
            limitations=[" "],
        ),
        scope(
            "s2",
            period_kind="period_end",
            start_date="2025-01-01",
            end_date="2026-12-31",
            currency=None,
            unit=None,
        ),
        scope("s3", end_date="2026-03-01", entity_perimeter=None, accounting_basis=" "),
        scope("s4", period_kind="forecast", end_date="2030-01-01"),
    ]


def _scope_dup(data: dict[str, Any]) -> None:
    _src(data)["scopes"] = [scope("dup"), scope("dup", currency="EUR", unit="THOUSANDS")]
    _src(data, 1)["scopes"] = [scope("o1", citations=[cite("oth")], currency="GBP")]


def _event_scan_bad(data: dict[str, Any]) -> None:
    s = _src(data)
    s["event_scan"] = "events_identified"
    s["event_ids"] = ["nope", "nope"]


def _event_scan_disagree(data: dict[str, Any]) -> None:
    _src(data)["event_scan"] = "no_events_identified"
    data["events"] = [event()]
    _src(data)["event_ids"] = ["ev1"]


def _event_bad_dates(data: dict[str, Any]) -> None:
    _with_event(data, event_date="2025-06-01", known_on="2027-01-01")


def _event_future_completed(data: dict[str, Any]) -> None:
    _with_event(data, event_date="2026-08-01", known_on="2026-03-05")


def _event_no_scope(data: dict[str, Any]) -> None:
    _with_event(data, reporting_scope_id="missing-scope")


def _event_unscanned(data: dict[str, Any]) -> None:
    data["events"] = [event(), event("ev2", known_on="2026-03-05")]
    _src(data)["event_scan"] = "events_identified"
    _src(data)["event_ids"] = ["ev1"]
    data["events"][1]["citations"] = [cite("oth")]


def _event_dup(data: dict[str, Any]) -> None:
    data["events"] = [event(), event()]


def _event_after_publication(data: dict[str, Any]) -> None:
    _with_event(data, known_on="2026-04-01")
    _src(data)["published_on"] = "2026-03-10"


def _review_limits(data: dict[str, Any]) -> None:
    data["limitations"] = ["  ", "Real limitation"]
    data["entities"][0]["limitations"] = ["Entity note"]


def _absence(data: dict[str, Any]) -> None:
    _src(data)["analytical_use"] = "Pages 1 to 1 are not in the extraction"
    _src(data)["analytical_use"] = "page 1 is missing from the extraction"


def _wrong_pack_hash(data: dict[str, Any]) -> None:
    data["pack_sha256"] = "c" * 64


def _wrong_cited_quote(data: dict[str, Any]) -> None:
    _src(data)["citations"][0]["quote"] = "Not in the source"


def _missing_source_assessed(data: dict[str, Any]) -> None:
    data["sources"].append(
        {
            "source_id": "gone",
            "classification": "financial",
            "document_type": "Gone",
            "published_on": "2026-01-01",
            "evidence_class": "internal",
            "evidence_rationale": "x",
            "analytical_use": "x",
            "citations": [],
            "scopes": [scope("g1", citations=[cite("fin")])],
            "event_scan": "no_events_identified",
            "event_scan_explanation": "x",
        }
    )


def _drop_source(data: dict[str, Any]) -> None:
    data["sources"].pop()


def _gaps_missing_source(data: dict[str, Any]) -> None:
    data["sources"].append(
        {
            "source_id": "gone",
            "classification": "unassessed",
            "document_type": None,
            "published_on": None,
            "evidence_class": None,
            "evidence_rationale": "Not supplied",
            "analytical_use": "None",
            "citations": [],
            "event_scan": "unassessed",
            "event_scan_explanation": "Source unavailable",
        }
    )
    data["limitations"] = ["Review-level limit"]


def _gaps_partial_scopes(data: dict[str, Any]) -> None:
    _src(data)["limitations"] = ["Source limit"]
    _src(data)["scopes"] = [
        scope(
            "p1", period_kind="unspecified", currency=None, unit=None, limitations=["Scope limit"]
        ),
        scope("p2", period_kind="forecast", start_date=None, end_date=None, currency="EUR"),
        scope("p3", period_kind="unspecified", entity_perimeter=None, accounting_basis=None),
        scope(
            "p4",
            period_kind="period_end",
            start_date=None,
            end_date="2025-12-31",
            currency="GBP",
            unit="THOUSANDS",
        ),
    ]
    data["entities"][0]["roles"] = ["issuer"]
    data["entities"][0]["limitations"] = ["Entity limit"]
    data["entities"].append(
        {
            "entity_id": "lonely",
            "name": "Lonely",
            "entity_type": "legal_entity",
            "roles": ["other"],
            "fiscal_year_end": "June 30",
            "citations": [cite("oth")],
        }
    )
    _src(data, 1)["published_on"] = None


def _blocked_status(data: dict[str, Any]) -> None:
    data["sources"][0]["classification"] = "nonfinancial"
    data["sources"][0]["scopes"] = []
    data["entities"][0]["roles"] = ["issuer", "borrower"]


def _unassessed_with_scope(data: dict[str, Any]) -> None:
    s = _src(data, 1)
    s["classification"] = "unassessed"
    s["scopes"] = [scope("o1", citations=[cite("oth")])]


CASES: dict[str, tuple[Mutation, bool]] = {
    "valid": (lambda d: None, False),
    "valid_with_event": (_financial_events, False),
    "gaps_missing_source": (_gaps_missing_source, True),
    "gaps_partial_scopes": (_gaps_partial_scopes, False),
    "blocked_status": (_blocked_status, False),
    "wrong_pack_hash": (_wrong_pack_hash, False),
    "wrong_cited_quote": (_wrong_cited_quote, False),
    "entity_blank": (_entity_blank, False),
    "entity_dupes": (_entity_dupes, False),
    "source_bad_flags": (_source_bad_flags, False),
    "classification_without_type": (_classification_without_type, False),
    "unassessed_with_scope": (_unassessed_with_scope, False),
    "scope_bad": (_scope_bad, False),
    "scope_dup": (_scope_dup, False),
    "event_scan_bad": (_event_scan_bad, False),
    "event_scan_disagree": (_event_scan_disagree, False),
    "event_bad_attachment": (_bad_event_attachment, False),
    "event_bad_dates": (_event_bad_dates, False),
    "event_future_completed": (_event_future_completed, False),
    "event_no_scope": (_event_no_scope, False),
    "event_unscanned": (_event_unscanned, False),
    "event_dup": (_event_dup, False),
    "event_after_publication": (_event_after_publication, False),
    "review_limits": (_review_limits, False),
    "absence": (_absence, False),
    "drop_source": (_drop_source, False),
    "missing_source_assessed": (_missing_source_assessed, True),
}


def build(name: str) -> tuple[PreparedPack, SourceContextReview]:
    mutate, with_missing = CASES[name]
    pack = make_pack(with_missing=with_missing)
    data = base_review(pack)
    mutate(data)
    return pack, to_review(data)


EXPECTED_ISSUES: dict[str, tuple[str, ...]] = {
    "absence": ("Absence claim contradicts extraction coverage: page:1 to page:1 retained in fin",),
    "blocked_status": (),
    "classification_without_type": (
        "Source metadata requires located content: oth",
        "Source classification requires type and located content: oth",
    ),
    "drop_source": ("Assess every prepared source exactly once",),
    "entity_blank": ("Incomplete entity context requires limitation: ghost",),
    "entity_dupes": (
        "Duplicate entity identity",
        "Duplicate entity role: issuer",
        "Entity assertions require located content: issuer",
        "Empty limitation text: issuer",
        "Duplicate entity role: issuer",
        "Entity assertions require located content: issuer",
        "Empty limitation text: issuer",
    ),
    "event_after_publication": ("Event knowledge date is after cited publication: fin ev1",),
    "event_bad_attachment": (
        "Event attachment lacks evidence from source: fin ev1",
        "Event knowledge date is after cited publication: oth ev1",
        "Event evidence omitted by source scan: oth ev1",
    ),
    "event_bad_dates": (
        "Event is not after reporting period: ev1",
        "Subsequent event is not known at as-of date: ev1",
        "Event knowledge date is after cited publication: fin ev1",
    ),
    "event_dup": (
        "Duplicate subsequent-event identity",
        "Subsequent event is absent from source scans: ev1",
        "Event evidence omitted by source scan: fin ev1",
        "Subsequent event is absent from source scans: ev1",
        "Event evidence omitted by source scan: fin ev1",
    ),
    "event_future_completed": (
        "Subsequent event is not known at as-of date: ev1",
        "Completion evidence precedes event date: ev1",
    ),
    "event_no_scope": ("Subsequent event requires a dated historical scope: ev1",),
    "event_scan_bad": ("Duplicate or unknown source event: fin",),
    "event_scan_disagree": ("Event scan conclusion and references disagree: fin",),
    "event_unscanned": (
        "Subsequent event is absent from source scans: ev2",
        "Event knowledge date is after cited publication: oth ev2",
        "Event evidence omitted by source scan: oth ev2",
    ),
    "gaps_missing_source": (),
    "gaps_partial_scopes": (),
    "missing_source_assessed": (
        "Unavailable source cannot supply assessed context: gone",
        "Source metadata requires located content: gone",
        "Source classification requires type and located content: gone",
        "Reporting scope cites another source: g1",
        "Event scan requires located evidence: gone",
    ),
    "review_limits": ("Empty limitation text: review",),
    "scope_bad": (
        "Unknown scope entity: s1",
        "Reporting scope cites another source: s1",
        "Reversed reporting dates: s1",
        "Empty limitation text: s1",
        "Period-end scope cannot have a start date: s2",
        "Historical reporting scope ends after as-of date: s2",
        "Historical reporting scope ends after publication: s2",
        "Financial scope lacks currency: s2",
        "Financial scope lacks unit: s2",
        "Financial scope lacks entity_perimeter: s3",
        "Financial scope lacks accounting_basis: s3",
    ),
    "scope_dup": (
        "Duplicate reporting scope identity",
        "Financial scopes of one entity disagree on currency: issuer dup vs dup",
        "Financial scopes of one entity disagree on unit: issuer dup vs dup",
    ),
    "source_bad_flags": (
        "Unassessed source cannot supply evidence tier or reporting scope: fin",
        "Source publication is after as-of date: fin",
        "Source context cites another source: fin",
        "Empty limitation text: fin",
        "Empty event scan explanation: fin",
        "Event scan requires located evidence: fin",
    ),
    "unassessed_with_scope": (
        "Unassessed source cannot supply evidence tier or reporting scope: oth",
    ),
    "valid": (),
    "valid_with_event": (),
    "wrong_cited_quote": (
        (
            "Quote/locator mismatch: quote not found under fin page:1 (normalised whitespace, "
            'quote marks and dashes): "Not in the source"'
        ),
    ),
    "wrong_pack_hash": ("Source context does not bind current prepared pack",),
}
# (status, gap count, sha256 of the report's JSON)
EXPECTED_REPORTS: dict[str, tuple[str, int, str]] = {
    "blocked_status": (
        "blocked",
        8,
        "ddb18a03e689f155016d45e04efc65f323ea10c407d95babeb0b5b41cf89b995",
    ),
    "gaps_missing_source": (
        "restricted",
        11,
        "c76430538d2cc573a4c215161c95c846e5c98e24ef3ce954f1c76ab1cdfac512",
    ),
    "gaps_partial_scopes": (
        "restricted",
        16,
        "e581a0a6c3602875ea8ef22199e11ab24c669777c343eff19585a2164cf1faba",
    ),
    "valid": ("restricted", 3, "d3b87cdba94480fffd0e4b6dea82f268d24c8b027c3d1de788cdf04c79c292fc"),
    "valid_with_event": (
        "restricted",
        4,
        "9fd6a58ba587f3667d8d6d010b431c5b56a0a55aaa59b8091f9162d5b0a58eae",
    ),
}


@pytest.mark.parametrize("name", list(CASES))
def test_validate_source_context_issues_are_pinned(name: str) -> None:
    pack, review = build(name)
    assert validate_source_context(pack, review) == EXPECTED_ISSUES[name]


@pytest.mark.parametrize("name", list(EXPECTED_REPORTS))
def test_source_context_report_is_pinned(name: str) -> None:
    pack, review = build(name)
    report = source_context(pack, review)
    digest = hashlib.sha256(report.model_dump_json().encode()).hexdigest()
    assert (report.status, len(report.gaps), digest) == EXPECTED_REPORTS[name]


def test_source_context_raises_the_joined_issues() -> None:
    pack, review = build("scope_bad")
    with pytest.raises(ValueError) as caught:
        source_context(pack, review)
    assert str(caught.value) == "; ".join(EXPECTED_ISSUES["scope_bad"])


def test_invalid_contract_is_reported_not_raised() -> None:
    pack, review = build("valid")
    broken = review.model_copy(update={"pack_sha256": "short"})
    issues = validate_source_context(pack, broken)
    assert len(issues) == 1
    assert issues[0].startswith("Invalid source context contract: ")
