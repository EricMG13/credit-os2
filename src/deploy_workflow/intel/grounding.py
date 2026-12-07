"""Deterministic issuer entity grounding over public identifiers."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

_WS_RE = re.compile(r"\s+")
_MC = r"\w\u0300-\u036f\u1dc0-\u1dff"


@dataclass(frozen=True)
class IssuerEntity:
    issuer_id: str
    canonical_name: str
    aliases: tuple[str, ...] = ()
    legal_borrower_names: tuple[str, ...] = ()
    tickers: tuple[str, ...] = ()
    cik: str | None = None
    bloomberg_loan_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class GroundingMatch:
    issuer_id: str
    matched_field: str
    matched_value: str


def _has_phrase(text: str, val: str) -> bool:
    c = _WS_RE.sub(" ", unicodedata.normalize("NFC", val).strip())
    if not c:
        return False
    pat = rf"(?i)(?<![{_MC}])" + r"\s+".join(re.escape(p) for p in c.split(" ")) + rf"(?![{_MC}])"
    return re.search(pat, text) is not None


def _match_one(text: str, e: IssuerEntity) -> set[GroundingMatch]:
    found: set[GroundingMatch] = set()
    groups = (
        ("canonical_name", (e.canonical_name,)),
        ("aliases", e.aliases),
        ("legal_borrower_names", e.legal_borrower_names),
        ("bloomberg_loan_ids", e.bloomberg_loan_ids),
    )
    for field, vals in groups:
        found.update(GroundingMatch(e.issuer_id, field, v) for v in vals if _has_phrase(text, v))
    for tk in e.tickers:
        t = unicodedata.normalize("NFC", tk).strip()
        if t and re.search(rf"(?<![{_MC}$])\$?{re.escape(t)}(?![{_MC}])", text):
            found.add(GroundingMatch(e.issuer_id, "tickers", tk))
    digits = "".join(ch for ch in (e.cik or "") if ch.isdigit())
    if digits:
        n10, s = digits.zfill(10), digits.lstrip("0") or "0"
        if re.search(rf"(?i)(?<![{_MC}])(?:{n10}|CIK[\s:#-]*0*{s})(?![{_MC}])", text):
            found.add(GroundingMatch(e.issuer_id, "cik", n10))
    return found


def match_entities(text: str, entities: Sequence[IssuerEntity]) -> tuple[GroundingMatch, ...]:
    """Return deterministic, sorted entity matches across text."""
    ntext = unicodedata.normalize("NFC", text)
    matches = {m for e in entities for m in _match_one(ntext, e)}
    return tuple(sorted(matches, key=lambda m: (m.issuer_id, m.matched_field, m.matched_value)))
