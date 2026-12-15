"""RV-book dimensions shared by Coverage's market read and its D-13 benchmark: the seniority
grouping, the Rating cell split and the representative-tranche order. Pure; moved from
`react_frontend.coverage_market` and `react_frontend.coverage_engine.analytics` (B2.1), renamed
public (`row_ratings`, `is_error_text`); `tranche_order` takes plain values (size, rank,
tranche id)."""

from __future__ import annotations

from decimal import Decimal
from typing import TypeGuard

from deploy_workflow.rv_book import RvValue, is_error, number_in_bounds

# The RV book's Rating cell is "<Moody's> / <S&P>", in that order (B-O1); no dates, no Fitch.
_RATING_SEPARATOR = " / "
_RATING_AGENCIES = ("Moody's", "S&P")
# R15-26: the written words that mean each seniority, whole text, case-insensitive.
_SENIORITY_WORDS = {
    "1L": ("1l", "1st lien", "first lien"),
    "2L": ("2l", "2nd lien", "second lien"),
    "secured": ("secured", "senior secured", "sr secured"),
    "unsecured": ("unsecured", "senior unsecured", "sr unsecured"),
}
_SENIORITY = {
    word: (rank, name)
    for rank, (name, words) in enumerate(_SENIORITY_WORDS.items())
    for word in words
}
# B-O2 (owner, 2026-12-02): the RV book writes "1L Gtd Sr. Secd", "2L Gtd Sr. Secd", "1L SuperP
# Sr. Secd" and the like. The leading lien token decides the group; R15-26's whole-text words above
# are tried first and keep their groups. Any other word keeps its own text as its group (C-B-O2a).
_LIEN_TOKENS = {"1l": (0, "1L"), "2l": (1, "2L")}
_OTHER = 4


def _seniority_of(written: str) -> tuple[int, str]:
    """(rank, group): R15-26's whole-text words, else the leading lien token (B-O2), else rank 4
    and the text as written."""
    folded = written.strip().casefold()
    known = _SENIORITY.get(folded)
    if known is not None:
        return known
    first = folded.split(maxsplit=1)[0] if folded else ""
    return _LIEN_TOKENS.get(first, (_OTHER, written))


def seniority_rank(written: str) -> int:
    """0 for 1L, 1 for 2L, 2 secured, 3 unsecured, 4 any other wording (R15-26, B-O2)."""
    return _seniority_of(written)[0]


def seniority_group(written: str) -> str:
    """The market-group label of a written seniority: 1L, 2L, secured or unsecured for the words
    that mean them (R15-26) and for a Ranking led by a lien token (B-O2), else the text as
    written."""
    return _seniority_of(written)[1]


def is_error_text(text: str) -> bool:
    """Trimmed Rating text (a whole cell or one half of it) that is empty or an error token by
    `rv_book.is_error`: not supplied."""
    return not text or is_error(text)


def row_ratings(cell: RvValue) -> list[tuple[str, str, str | None]]:
    """The Rating cell split on its one " / ": Moody's, then S&P, `date` None. A cell that is not
    text, or has no or more than one separator, gives no ratings; an error-token half or a half
    that is exactly `-` is left out."""
    if not isinstance(cell.value, str):
        return []
    halves = [half.strip() for half in cell.value.split(_RATING_SEPARATOR)]
    if len(halves) != len(_RATING_AGENCIES):
        return []
    return [
        (agency, half, None)
        for agency, half in zip(_RATING_AGENCIES, halves, strict=True)
        if half != "-" and not is_error_text(half)
    ]


def finite(value: object) -> TypeGuard[Decimal]:
    return not isinstance(value, bool) and isinstance(value, Decimal) and number_in_bounds(value)


def tranche_order(size: Decimal | None, rank: int, tranche_id: str) -> tuple[Decimal, int, str]:
    """D-13 representative order: largest Size first (missing or non-finite as zero, a negative
    Size last), then seniority rank, then the stable tranche id."""
    size = size if finite(size) else Decimal(0)
    order = size.copy_negate() if size > 0 else Decimal(size < 0)
    return order, rank, tranche_id
