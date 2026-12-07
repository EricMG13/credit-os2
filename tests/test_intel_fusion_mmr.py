"""Independent ordering cases for the D-PR-28 scale used by Signal Briefings."""

from datetime import UTC, datetime
from decimal import Decimal

from deploy_workflow.intel.fusion import Corroborator, FusionItem, LaneHit, fuse_items

PUBLISHED = datetime(2026, 12, 1, 10, tzinfo=UTC)


def test_mmr_compares_relevance_and_diversity_on_the_same_scale() -> None:
    merger = FusionItem(
        "B",
        "Northbridge financing merger",
        "m_and_a",
        "vendor",
        PUBLISHED,
        (LaneHit("vendor_email", 1), LaneHit("news", 1)),
        (Corroborator("B2", "wire", "Different transaction"),),
    )
    downgrade = FusionItem(
        "D",
        "Northbridge downgrade rating",
        "rating_action",
        "ratings",
        PUBLISHED,
        (LaneHit("ratings", 1),),
    )
    filing = FusionItem(
        "A",
        "Northbridge files results",
        "official_filing",
        "sec",
        PUBLISHED,
        (LaneHit("filing", 1),),
    )
    commentary = FusionItem(
        "C",
        "Latest broker commentary",
        "commentary",
        "news",
        PUBLISHED,
        (LaneHit("news", 2), LaneHit("web_search", 1)),
    )

    result = fuse_items((commentary, filing, downgrade, merger), apply_mmr=True, limit=2)

    # The downgrade shares 1 of 5 distinct words with the merger. Its adjusted
    # score is about 0.530, versus 0.471 for the filing and 0.425 for commentary.
    assert [(item.item_key, item.score) for item in result.items] == [
        ("B", Decimal("0.041311")),
        ("D", Decimal("0.031967")),
    ]


def test_zero_relevance_still_allows_diversity_to_break_ties() -> None:
    items = (
        FusionItem("A", "Northbridge results", "commentary", "source-a", PUBLISHED, ()),
        FusionItem("B", "Northbridge results", "commentary", "source-b", PUBLISHED, ()),
        FusionItem("C", "Sector review", "commentary", "source-c", PUBLISHED, ()),
    )

    result = fuse_items(items, apply_mmr=True, limit=2)

    assert [(item.item_key, item.score) for item in result.items] == [
        ("A", Decimal(0)),
        ("C", Decimal(0)),
    ]
