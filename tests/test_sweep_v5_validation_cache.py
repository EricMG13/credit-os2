"""validate_financial_review is a pure function of its two serialised inputs: equal content is
validated once (work count), different content is not served from the cache. Expected values are
hand-written; scope: the synthetic Northbridge case of test_financial_workflow, no issuer
evidence."""

from datetime import timedelta

import pytest
from test_statement_history_undated import _review

import deploy_vii.financial_validation as fv


@pytest.fixture(autouse=True)
def _fresh_cache():
    cache = getattr(fv, "_validated", None)
    if cache is not None:
        cache.cache_clear()
    yield
    if cache is not None:
        cache.cache_clear()


def _inputs():
    return _review()


def _count_book_issues(monkeypatch):
    calls: list[str] = []
    real = fv.book_issues

    def counted(book):
        calls.append(book.book_id)
        return real(book)

    monkeypatch.setattr(fv, "book_issues", counted)
    return calls


def test_equal_content_is_validated_once(monkeypatch):
    pack, review = _inputs()
    calls = _count_book_issues(monkeypatch)
    first = fv.validate_financial_review(pack, review)
    second = fv.validate_financial_review(pack.model_copy(), review.model_copy())
    assert len(calls) == len(review.books) == 1
    assert first == second


def test_different_content_is_not_served_from_the_cache(monkeypatch):
    pack, review = _inputs()
    calls = _count_book_issues(monkeypatch)
    fv.validate_financial_review(pack, review)
    other = review.model_copy(update={"as_of": review.as_of - timedelta(days=1)})
    result = fv.validate_financial_review(pack, other)
    assert "Financial review run/issuer/date/method identity mismatch" in result
    assert len(calls) == 2


def test_an_invalid_contract_still_reports_invalid():
    pack, review = _inputs()
    broken = review.model_copy(update={"as_of": "not a date"})
    (message,) = fv.validate_financial_review(pack, broken)
    assert message.startswith("Invalid financial contract:")
