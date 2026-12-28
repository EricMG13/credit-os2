"""V2-Q36 round 1: the pre-filled hashes read an amount as exactly as the validator does.

Answer key: the same document with each amount written as a string (which `Number` reads as the
digits written). The float-read hash was `...679`, which the exact re-read in the binding checks
refuses.
"""

import json
from typing import Any, cast

import pytest

from deploy_vii.cp1_workflow import FinancialSubmission
from deploy_vii.financial_contracts import FacilityObservation, FinancialReview
from deploy_vii.live.schema import exact_json, json_object
from deploy_vii.live.submission import _parsed_hash, _Resolver

AMOUNT = "1234567.8912345678"
CIT = {"source_id": "s1", "source_sha256": "a" * 64, "locator": "p1", "quote": "Term loan"}
DISCLOSURE = {"status": "not_disclosed", "explanation": "not disclosed", "citations": [CIT]}


def _observation(oid: str, amount: str | None) -> dict[str, Any]:
    if amount is None:
        return {
            "observation_id": oid,
            "status": "missing",
            "amount": None,
            "citations": [],
            "reason": "not stated",
        }
    return {"observation_id": oid, "status": "known", "amount": amount, "citations": [CIT]}


def _facility(amount: str) -> dict[str, Any]:
    return {
        "facility_id": "tl_b",
        "facility_name": "Term Loan B",
        "period_id": "FY2024",
        "facility_type": "TERM LOAN",
        "currency": "EUR",
        "carrying_value": _observation("o1", None),
        "principal": _observation("o2", amount),
        "drawn_amount": _observation("o3", None),
        "commitment": _observation("o4", None),
        "secured_status": "SECURED",
        "seniority": "SENIOR",
        "lease_classification": "NOT_LEASE",
        "margin_or_coupon": "E+3.25%",
        "maturity_date": "2030-06-30",
        "maturity_limitation": None,
        "rate_type": "FLOATING",
        "reference_rate": "EURIBOR",
        "spread_bps": _observation("o5", None),
        "floor_bps": _observation("o6", None),
        "fixed_rate": _observation("o7", None),
        "annual_amortisation": _observation("o8", None),
        "terms_citations": [CIT],
    }


def _book(amount: str) -> dict[str, Any]:
    period = {
        "period_id": "FY2024",
        "fiscal_year": "2024",
        "fiscal_quarter": None,
        "period_type": "FY",
        "start_date": "2024-01-01",
        "end_date": "2024-12-31",
        "day_count": 366,
        "audit_status": "AUDITED",
        "currency": "EUR",
        "unit": "UNITS",
        "accounting_basis": "IFRS",
        "entity_perimeter": "Group",
        "citations": [CIT],
    }
    return {
        "book_id": "b1",
        "entity_perimeter": "Group",
        "accounting_basis": "IFRS",
        "currency": "EUR",
        "unit": "UNITS",
        "periods": [period],
        "accounts": [
            {"metric_id": "revenue", "period_id": "FY2024", "value": _observation("o1", amount)}
        ],
        "addbacks": [],
        "segments": [],
        "kpis": [],
        "facilities": [],
        "pro_forma": [],
        "segment_allocation": [],
        "addback_disclosure": DISCLOSURE,
        "segment_disclosure": DISCLOSURE,
    }


def _as_number_text(document: dict[str, Any]) -> dict[str, Any]:
    """The document as the pre-fill sees it: model text parsed by `json_object` (amounts as
    number literals)."""
    text = json.dumps(document).replace(f'"{AMOUNT}"', AMOUNT)
    return cast(dict[str, Any], json_object(text))


def test_facility_hash_is_the_exact_amounts_hash() -> None:
    expected = FacilityObservation.model_validate_json(json.dumps(_facility(AMOUNT))).content_hash()
    assert _parsed_hash(FacilityObservation, _as_number_text(_facility(AMOUNT))) == expected


def test_financial_review_hash_is_the_exact_amounts_hash() -> None:
    review = {
        "pack_sha256": "b" * 64,
        "run_id": "r1",
        "issuer_id": "i1",
        "as_of": "2025-03-31",
        "books": [_book(AMOUNT)],
        "analysis": [],
    }
    expected = FinancialReview.model_validate_json(json.dumps(review)).content_hash()
    assert _parsed_hash(FinancialReview, _as_number_text(review)) == expected


def test_observation_hash_in_the_book_is_the_exact_amounts_hash() -> None:
    resolver = _Resolver(cast(Any, None), {})
    parsed = resolver._book(_as_number_text(_book(AMOUNT)))
    assert parsed is not None
    expected = (
        FinancialReview.model_validate_json(
            json.dumps(
                {
                    "pack_sha256": "b" * 64,
                    "run_id": "r1",
                    "issuer_id": "i1",
                    "as_of": "2025-03-31",
                    "books": [_book(AMOUNT)],
                    "analysis": [],
                }
            )
        )
        .books[0]
        .accounts[0]
        .value.content_hash()
    )
    assert parsed.observations[("FY2024", "revenue")] == expected


@pytest.mark.parametrize("amount", ["1250.5", "1234567.25"])
def test_amount_a_float_holds_keeps_its_hash(amount: str) -> None:
    text_doc = json_object(json.dumps(_facility(amount)).replace(f'"{amount}"', amount))
    assert isinstance(text_doc, dict)
    assert (
        _parsed_hash(FacilityObservation, text_doc)
        == FacilityObservation.model_validate_json(exact_json(text_doc)).content_hash()
    )


# Round 2: an amount's spelling depends only on that amount, not on the rest of its parse root.
@pytest.mark.parametrize("literal", ["800.0", "7.905e2", "1250.50"])
def test_prefilled_hashes_match_the_row_and_book_inside_a_review_with_an_unholdable_amount(
    literal: str,
) -> None:
    held, other = _book("1234567.8912345678"), _book(literal)
    other["book_id"] = "b2"
    other["facilities"] = [_facility(literal)]
    review = {
        "pack_sha256": "b" * 64,
        "run_id": "r1",
        "issuer_id": "i1",
        "as_of": "2025-03-31",
        "books": [held, other],
        "analysis": [],
    }
    submission = {
        "context_step_sha256": "c" * 64,
        "financial": review,
        "definition": {"financial_review_sha256": "d" * 64, "book_id": "b1"},
        "binding": {
            "financial_review_sha256": "d" * 64,
            "source_context_review_sha256": "e" * 64,
            "books": [{"book_id": "b1", "entity_id": "e1"}],
        },
    }
    text = json.dumps(submission).replace('"1234567.8912345678"', "1234567.8912345678")
    text = text.replace(f'"{literal}"', literal)
    parsed = FinancialSubmission.model_validate_json(text).financial
    document = cast(dict[str, Any], json_object(text))
    book = cast(list[dict[str, Any]], cast(dict[str, Any], document["financial"])["books"])[1]
    facility = cast(list[dict[str, Any]], book["facilities"])[0]
    assert (
        _parsed_hash(FacilityObservation, facility) == parsed.books[1].facilities[0].content_hash()
    )
    prefilled = _Resolver(cast(Any, None), {})._book(book)
    assert prefilled is not None
    assert prefilled.observations[("FY2024", "revenue")] == (
        parsed.books[1].accounts[0].value.content_hash()
    )
