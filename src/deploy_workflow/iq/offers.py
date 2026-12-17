"""Resolve monitor offers from a signed sheet and the live series catalogue."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from deploy_workflow.iq.feeds import LIVE_FEEDS, SeriesId, Unmonitorable, is_live


@dataclass(frozen=True)
class SourcedLine:
    claim_id: str
    issuer_key: str
    metric: str
    unit: str


@dataclass(frozen=True)
class DerivedLine:
    claim_id: str
    issuer_key: str
    metric: str
    unit: str
    operation: str
    periods: tuple[str, ...]


@dataclass(frozen=True)
class AcceptedLine:
    claim_id: str


SignedLine = SourcedLine | DerivedLine | AcceptedLine


@dataclass(frozen=True)
class SignedSheet:
    sheet_id: int
    signer_id: int
    idea_id: int
    version_n: int
    state: Literal["signed", "superseded", "withdrawn"]
    issuers: tuple[str, ...]
    lines: tuple[SignedLine, ...]


@dataclass(frozen=True)
class CatalogueRow:
    issuer_key: str
    metric: str
    unit: str
    series: SeriesId


@dataclass(frozen=True)
class LineOffer:
    claim_id: str
    series: tuple[SeriesId, ...]
    reason: Literal["not_signed", "not_checked", "derived", "no_live_feed"] | None


@dataclass(frozen=True)
class NameOffer:
    issuer_key: str
    lines: tuple[LineOffer, ...]
    reason: Literal["not_signed", "no_claim"] | None


@dataclass(frozen=True)
class Offer:
    names: tuple[NameOffer, ...]
    accepted: tuple[LineOffer, ...]


def _line_offer(
    line: SignedLine, signed: bool, catalogue: Sequence[CatalogueRow], live: frozenset[str]
) -> LineOffer:
    if not signed:
        return LineOffer(line.claim_id, (), "not_signed")
    if isinstance(line, AcceptedLine):
        return LineOffer(line.claim_id, (), "not_checked")
    if isinstance(line, DerivedLine):
        return LineOffer(line.claim_id, (), "derived")

    series = tuple(
        row.series
        for row in catalogue
        if row.issuer_key == line.issuer_key
        and row.metric == line.metric
        and row.unit == line.unit
        and is_live(row.series.feed_id, live)
    )
    return LineOffer(line.claim_id, series, None if series else "no_live_feed")


def offer_at_signing(
    sheet: SignedSheet, catalogue: Sequence[CatalogueRow], live: frozenset[str] = LIVE_FEEDS
) -> Offer:
    """Show every listed issuer in sheet order and accepted claims separately."""
    signed = sheet.state == "signed"
    issuer_lines: dict[str, list[LineOffer]] = {issuer_key: [] for issuer_key in sheet.issuers}
    accepted: list[LineOffer] = []
    for line in sheet.lines:
        if isinstance(line, AcceptedLine):
            accepted.append(_line_offer(line, signed, catalogue, live))
        elif line.issuer_key in issuer_lines:
            issuer_lines[line.issuer_key].append(_line_offer(line, signed, catalogue, live))

    names: list[NameOffer] = []
    for issuer_key in sheet.issuers:
        lines = tuple(issuer_lines[issuer_key])
        reason: Literal["not_signed", "no_claim"] | None = "not_signed"
        if signed:
            reason = None if lines else "no_claim"
        names.append(NameOffer(issuer_key, lines, reason))
    return Offer(tuple(names), tuple(accepted))


# Task 4 fixes the signature shared with the future monitor route.
def check_monitor(  # noqa: PLR0913
    sheet: SignedSheet,
    actor_id: int,
    issuer_key: str,
    claim_id: str,
    series: SeriesId,
    catalogue: Sequence[CatalogueRow],
    live: frozenset[str] = LIVE_FEEDS,
) -> None:
    """Require the signer and a series offered for the requested issuer and claim."""
    if actor_id != sheet.signer_id:
        raise Unmonitorable("not_signer")
    if sheet.state != "signed":
        raise Unmonitorable("not_signed")
    if not any(line.claim_id == claim_id for line in sheet.lines):
        raise Unmonitorable("unknown_claim")

    for name in offer_at_signing(sheet, catalogue, live).names:
        if name.issuer_key == issuer_key and any(
            line.claim_id == claim_id and series in line.series for line in name.lines
        ):
            return
    raise Unmonitorable("not_offered")
