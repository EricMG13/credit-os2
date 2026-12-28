"""Work-count guard: identical review text is parsed once, not per find_book call."""

import pytest
from pydantic import ValidationError
from test_statement_history_undated import _review

import deploy_vii.financial_validation as fv
from deploy_vii.financial_contracts import FinancialReview
from deploy_vii.model_interface import model_interface
from deploy_vii.statement_history import statement_history


@pytest.fixture(autouse=True)
def _fresh_caches():
    fv._parsed_review.cache_clear()
    fv._validated.cache_clear()
    yield
    fv._parsed_review.cache_clear()
    fv._validated.cache_clear()


def test_identical_review_text_is_parsed_once(monkeypatch):
    pack, review = _review()
    book_id = review.books[0].book_id
    calls: list[str] = []
    original = FinancialReview.model_validate_json.__func__

    def counting(cls, data, *args, **kwargs):
        calls.append(data)
        return original(cls, data, *args, **kwargs)

    monkeypatch.setattr(FinancialReview, "model_validate_json", classmethod(counting))
    for _ in range(5):
        fv.find_book(review, book_id)
    statement_history(pack, review, book_id)
    model_interface(pack, review, book_id)
    assert len(set(calls)) == 1
    assert len(calls) <= 1  # hand bound: one distinct text, one parse


@pytest.mark.filterwarnings("ignore::UserWarning")
def test_invalid_review_raises_validation_error_every_call():
    _, review = _review()
    broken = FinancialReview.model_construct(**{**dict(review), "pack_sha256": 5})
    for _ in range(2):
        with pytest.raises(ValidationError):
            fv.find_book(broken, review.books[0].book_id)


def test_unknown_book_raises_every_call():
    _, review = _review()
    for _ in range(2):
        with pytest.raises(ValueError, match="^Unknown financial book: nope$"):
            fv.find_book(review, "nope")


def test_returns_equal_review_and_matching_book():
    _, review = _review()
    book_id = review.books[-1].book_id
    got, book = fv.find_book(review, book_id)
    assert got == FinancialReview.model_validate_json(review.model_dump_json())
    assert book.book_id == book_id
