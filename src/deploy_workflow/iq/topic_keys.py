"""Identify Bloomberg topics and expand picks into an ordered issuer list."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal, NamedTuple
from unicodedata import category

from ..rv_book import RvRow
from ..sector_taxonomy import classify_row

MARKET_TOPICS_ENABLED: Final = False
_ISSUER_PREFIXES = ("id", "name", "run")
_BLOOMBERG_KINDS = ("sector", "industry")

Label = Literal["public", "private"]


class TopicRefused(Exception):
    def __init__(self, code: Literal["market_topics_disabled", "not_a_topic_page"]) -> None:
        super().__init__(code)
        self.code = code


def _reject_market(kind_or_key: str) -> None:
    if kind_or_key == "market" or kind_or_key.startswith("market:"):
        if not MARKET_TOPICS_ENABLED:
            raise TopicRefused("market_topics_disabled")
        raise ValueError("unknown topic kind")


def _check_text(text: str) -> None:
    if not text or any(category(character) == "Cc" for character in text):
        raise ValueError("invalid topic text")


def key_for(kind: str, text: str) -> str:
    _reject_market(kind)
    if kind not in _BLOOMBERG_KINDS:
        raise ValueError("unknown topic kind")
    _check_text(text)
    return f"{kind}:{text}"


def kind_of(key: str) -> str:
    prefix, _ = parse(key)
    return "issuer" if prefix in _ISSUER_PREFIXES else prefix


def parse(key: str) -> tuple[str, str]:
    _reject_market(key)
    prefix, separator, text = key.partition(":")
    if not separator or prefix not in (*_ISSUER_PREFIXES, *_BLOOMBERG_KINDS):
        raise ValueError("unknown topic key prefix")
    if prefix in _BLOOMBERG_KINDS:
        _check_text(text)
    return prefix, text


@dataclass(frozen=True)
class Catalogue:
    industries: tuple[str, ...]
    sectors: tuple[str, ...]


def _sorted_texts(texts: set[str]) -> tuple[str, ...]:
    return tuple(sorted(texts, key=lambda text: (text.casefold(), text)))


def catalogue(rows: Iterable[RvRow]) -> Catalogue:
    industries: set[str] = set()
    sectors: set[str] = set()
    for row in rows:
        classification = classify_row(row)
        if classification.taxonomy == "bloomberg_industry":
            industries.add(classification.l1)
            if classification.l2 is not None:
                sectors.add(classification.l2)
    return Catalogue(_sorted_texts(industries), _sorted_texts(sectors))


class Pick(NamedTuple):
    kind: str
    key: str
    label: Label


class Expansion(NamedTuple):
    issuers: tuple[str, ...]
    label: Label


def _pick_issuers(pick: Pick, members: Mapping[str, Sequence[str]]) -> Sequence[str]:
    _reject_market(pick.kind)
    _reject_market(pick.key)
    if pick.kind == "issuer":
        return (pick.key,)
    if pick.kind not in ("watchlist", *_BLOOMBERG_KINDS):
        raise ValueError("unknown pick kind")
    issuers = members.get(pick.key)
    if issuers is None:
        raise KeyError("missing topic members")
    return issuers


def expand(
    picks: Sequence[Pick], members: Mapping[str, Sequence[str]], labels: Mapping[str, Label]
) -> Expansion:
    issuers: dict[str, None] = {}
    private = False
    for pick in picks:
        private |= pick.label != "public"
        for issuer in _pick_issuers(pick, members):
            _reject_market(issuer)
            if issuer in issuers:
                continue
            label = labels.get(issuer)
            if label is None:
                raise KeyError("missing issuer label")
            private |= label != "public"
            issuers[issuer] = None
    return Expansion(tuple(issuers), "private" if private else "public")
