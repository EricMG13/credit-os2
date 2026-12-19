"""Weighted RRF fusion, independent corroboration, and MMR diversity."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Decimal
from types import MappingProxyType


def _dec_map(raw: str) -> Mapping[str, Decimal]:
    return MappingProxyType({k: Decimal(v) for k, v in (pair.split("=") for pair in raw.split())})


LANE_WEIGHTS = _dec_map(
    "regulator=1.30 ratings=1.30 filing=1.25 vendor_email=1.15 "
    "research=1.00 news=0.95 web_search=0.85"
)
CATEGORY_MULTIPLIER = _dec_map(
    "rating_action=1.50 default_lme=1.50 regulator_decision=1.40 official_filing=1.40 "
    "m_and_a=1.20 covenant=1.20 primary_issuance=1.15 earnings=1.10 commentary=0.80"
)
TIER1 = ("rating_action", "default_lme", "regulator_decision", "official_filing")
TIER1_SOLID_CATEGORIES = frozenset(TIER1)
RRF_K, MMR_LAMBDA, SYNDICATION_JACCARD = 60, Decimal("0.75"), Decimal("0.75")
_TOK_RE, _QUANT = re.compile(r"[^\W_]+"), Decimal("0.000001")
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class LaneHit:
    lane: str
    rank: int


@dataclass(frozen=True)
class Corroborator:
    item_key: str
    publisher_family: str
    title: str
    folded_into: str | None = None


@dataclass(frozen=True)
class FusionItem:
    item_key: str
    title: str
    event_category: str
    publisher_family: str
    published_at_utc: datetime
    lane_hits: tuple[LaneHit, ...]
    corroborators: tuple[Corroborator, ...] = ()


@dataclass(frozen=True)
class ScoredItem:
    item_key: str
    score: Decimal
    confidence: str
    independent_corroborators: int


@dataclass(frozen=True)
class FusionOutcome:
    items: tuple[ScoredItem, ...]
    nothing_solid: bool
    closest_weak_item: str | None


def title_jaccard(a: str, b: str) -> Decimal:
    """Canonically normalized Unicode alphanumeric token Jaccard similarity."""
    ta, tb = (
        set(_TOK_RE.findall(unicodedata.normalize("NFC", text).casefold())) for text in (a, b)
    )
    return Decimal(len(ta & tb)) / Decimal(len(ta | tb)) if (ta and tb) else Decimal(0)


def _family(name: str) -> str:
    """Publisher family key: NFKC, casefold, whitespace collapsed and stripped."""
    return " ".join(unicodedata.normalize("NFKC", name).casefold().split())


def _same_src(a: tuple[str, str, str, str | None], b: tuple[str, str, str, str | None]) -> bool:
    if a[0] == b[0] or a[1] == b[1] or (b[3] is not None and b[3] == a[0]):
        return True
    return (a[3] is not None and a[3] in (b[0], b[3])) or title_jaccard(
        a[2], b[2]
    ) >= SYNDICATION_JACCARD


def count_independent_corroborators(item: FusionItem) -> int:
    """Count distinct non-syndicated, non-folded publisher corroboration groups."""
    nodes: list[tuple[str, str, str, str | None]] = [
        (item.item_key, _family(item.publisher_family), item.title, None)
    ]
    nodes.extend(
        (c.item_key, _family(c.publisher_family), c.title, c.folded_into)
        for c in item.corroborators
    )
    parent = list(range(len(nodes)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            if (ri := find(i)) != (rj := find(j)) and _same_src(nodes[i], nodes[j]):
                parent[rj] = ri
    return len({find(i) for i in range(len(nodes))})


def score_item(item: FusionItem) -> ScoredItem:
    """Compute exact Decimal Weighted RRF score and materiality confidence."""
    if item.event_category not in CATEGORY_MULTIPLIER:
        raise ValueError(f"Unknown event_category: {item.event_category}")
    rrf_sum, seen_lanes = Decimal(0), set[str]()
    for h in item.lane_hits:
        if h.rank < 1 or h.lane not in LANE_WEIGHTS or h.lane in seen_lanes:
            raise ValueError(f"Invalid or duplicate lane hit: {h}")
        seen_lanes.add(h.lane)
        rrf_sum += LANE_WEIGHTS[h.lane] / Decimal(RRF_K + h.rank)
    score = (CATEGORY_MULTIPLIER[item.event_category] * rrf_sum).quantize(
        _QUANT, rounding=ROUND_HALF_EVEN
    )
    indep = count_independent_corroborators(item)
    solid = indep >= 2 or item.event_category in TIER1_SOLID_CATEGORIES
    return ScoredItem(item.item_key, score, "solid" if solid else "not_solid", indep)


def _utc_us(dt: datetime) -> int:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("published_at_utc must be timezone-aware")
    d = dt.astimezone(UTC) - _EPOCH
    return (d.days * 86_400 + d.seconds) * 1_000_000 + d.microseconds


def _mmr_rerank(ordered: list[tuple[ScoredItem, str]], target: int) -> list[ScoredItem]:
    if target <= 0 or not ordered:
        return []
    chosen = [ordered[0][0]]
    if target == 1 or len(ordered) == 1:
        return chosen
    rem, max_sim = list(range(1, len(ordered))), [Decimal(0)] * len(ordered)
    last_title = ordered[0][1]
    top_score = ordered[0][0].score or Decimal(1)
    # Multiplying the adjusted score by top_score avoids rounding a division
    # when comparing normalized relevance against title similarity.
    diversity_weight = (Decimal(1) - MMR_LAMBDA) * top_score
    while len(chosen) < target and rem:
        for idx in rem:
            max_sim[idx] = max(max_sim[idx], title_jaccard(ordered[idx][1], last_title))
        best_pos = max(
            range(len(rem)),
            key=lambda p: (
                MMR_LAMBDA * ordered[rem[p]][0].score - diversity_weight * max_sim[rem[p]]
            ),
        )
        best = rem.pop(best_pos)
        chosen.append(ordered[best][0])
        last_title = ordered[best][1]
    return chosen


def fuse_items(
    items: Sequence[FusionItem], *, apply_mmr: bool = False, limit: int | None = None
) -> FusionOutcome:
    """Score, rank deterministically, optionally MMR-rerank, and compute confidence floor."""
    if limit is not None and limit < 0:
        raise ValueError("limit must be non-negative")
    rows = sorted(
        [(score_item(it), _utc_us(it.published_at_utc), it.title) for it in items],
        key=lambda r: (-r[0].score, -r[1], r[0].item_key),
    )
    all_scored = [s for s, _, _ in rows]
    nothing_solid = not any(s.confidence == "solid" for s in all_scored)
    closest_weak = all_scored[0].item_key if (nothing_solid and all_scored) else None
    target = len(rows) if limit is None else min(limit, len(rows))
    ranked = _mmr_rerank([(s, t) for s, _, t in rows], target) if apply_mmr else all_scored[:target]
    return FusionOutcome(tuple(ranked), nothing_solid, closest_weak)
