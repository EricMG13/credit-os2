"""V4-R-07, V4-R-21, V4-R-26: one sentence-context rule for CP-3 and CP-4."""

import hashlib
from datetime import date

import pytest

from deploy_vii.business_context import Quote
from deploy_vii.contracts import Run, Source, Span
from deploy_vii.cp3_relative_value import MarketEvidence, _market_row
from deploy_vii.cp4_legal import sentence_context
from deploy_vii.preparation import PreparedPack

_TALK = "an observed row quotes a sentence of indicative talk"


def _source(span: str, source_id: str = "MKT") -> Source:
    return Source(
        source_id=source_id,
        name="Document",
        status="ready",
        sha256=hashlib.sha256(span.encode()).hexdigest(),
        spans=(Span(locator="p1", text=span),),
        extraction_status="complete",
    )


def _observed_issues(span: str, quote: str) -> list[str]:
    source = _source(span)
    run = Run(
        run_id="r1",
        issuer_id="i1",
        issuer_name="Issuer",
        as_of=date(2025, 12, 31),
        case_kind="synthetic",
    )
    row = MarketEvidence(
        source_id="MKT",
        kind="observed",
        quote=Quote(source_id="MKT", locator="p1", quote=quote),
        as_of="December 15, 2025",
        limitation=None,
    )
    pack = PreparedPack(run=run, sources=(source,))
    return _market_row("market_evidence[0]", row, frozenset({"MKT"}), {"MKT": source.sha256}, pack)[
        0
    ]


@pytest.mark.parametrize("abbreviation", ["Mr.", "Inc.", "Sec.", "No."])
def test_abbreviation_stop_does_not_cut_talk_sentence(abbreviation: str) -> None:
    span = f"Price talk from {abbreviation} Jones put the Term Loan B at 99.50 bid."
    issues = _observed_issues(span, "Jones put the Term Loan B at 99.50 bid")
    assert any(_TALK in i for i in issues)


def test_hyphen_wrapped_quote_still_reads_the_talk_sentence() -> None:
    span = "Price talk is 7.25% area on the senior-\nsecured notes on December 15, 2025."
    issues = _observed_issues(span, "senior-secured notes")
    assert any(_TALK in i for i in issues)


@pytest.mark.parametrize(
    "separator",
    [" \u200b", "\u200b ", " \ufeff", " \u2060", " \u200e"],
)
def test_invisible_character_does_not_join_two_sentences(separator: str) -> None:
    first = "The Leverage Ratio shall not exceed 4.50 to 1.00."
    span = first + separator + "The Interest Cover Ratio shall be at least 2.00 to 1.00."
    quote = Quote(source_id="D1", locator="p1", quote=first)
    assert sentence_context(quote, [_source(span, "D1")]) == first
