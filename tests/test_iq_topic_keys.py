"""Synthetic regressions for IQ topic keys and expansion, from key A."""

from typing import cast

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from deploy_workflow.iq import topic_keys
from deploy_workflow.iq.topic_keys import Catalogue, Expansion, Label, Pick, TopicRefused
from deploy_workflow.rv_book import BICS_HEADERS, RvRow, RvValue
from deploy_workflow.sector_taxonomy import classify_row


def _row(line: int, cells: dict[str, str], *, tab: str = "Example Desk") -> RvRow:
    return RvRow(tab, line, {header: RvValue(value) for header, value in cells.items()})


T5_6_PICKS = (
    Pick("issuer", "id:p", "public"),
    Pick("watchlist", "W1", "public"),
    Pick("sector", "sector:Sector A1", "public"),
)
T5_6_MEMBERS = {"W1": ("id:q", "id:p"), "sector:Sector A1": ("id:r", "id:q")}
T5_6_LABELS: dict[str, Label] = {"id:p": "public", "id:q": "public", "id:r": "public"}


def test_t5_01_catalogue_bloomberg_rows_only_synthetic_regression() -> None:
    """T5-1 synthetic regression for the Bloomberg-only catalogue."""
    mapped = _row(7, {}, tab="Mapped Tab")
    mapping = {"Mapped Tab": ("Mapped Industry", "Mapped Sector")}
    assert classify_row(mapped, mapping).taxonomy == "admin_mapping"
    rows = (
        _row(2, {"Industry": "Industry A", "Sector": "Sector A1"}),
        _row(3, {"Industry": "Industry A", "Sector": "Sector A2"}),
        _row(4, {"Industry": "Industry A", "Sector": "Sector A1"}),
        _row(5, {"Industry": "Industry A"}),
        _row(6, dict(zip(BICS_HEADERS, ("BICS Sector", "BICS Industry"), strict=True))),
        mapped,
        _row(8, {"Industry": "#N/A", "Sector": "Error Row Sector"}),
    )
    assert topic_keys.catalogue(iter(rows)) == Catalogue(
        ("Industry A",), ("Sector A1", "Sector A2")
    )


def test_t5_02_text_kept_as_written_synthetic_regression() -> None:
    """T5-2 synthetic regression for exact desk spelling and catalogue order."""
    rows = (
        _row(2, {"Industry": "Industry a"}),
        _row(3, {"Industry": "Industry A"}),
        _row(4, {"Industry": "Industry A "}),
    )
    assert topic_keys.catalogue(rows) == Catalogue(("Industry A", "Industry a", "Industry A "), ())


def test_t5_03_key_for_synthetic_regression() -> None:
    """T5-3 synthetic regression for topic keys and invalid text."""
    assert topic_keys.key_for("sector", "Sector A1") == "sector:Sector A1"
    assert topic_keys.key_for("industry", "Industry A") == "industry:Industry A"
    for text in ("", "Sector\nA1", "Sector\x7fA1", "Sector\x85A1"):
        with pytest.raises(ValueError):
            topic_keys.key_for("sector", text)


def test_t5_04_kind_of_and_parse_synthetic_regression() -> None:
    """T5-4 synthetic regression for kind recognition and first-colon parsing."""
    keys = ("id:p", "name:Example P", "run:f1", "sector:Sector A1")
    assert tuple(map(topic_keys.kind_of, keys)) == ("issuer", "issuer", "issuer", "sector")
    with pytest.raises(ValueError):
        topic_keys.kind_of("bics:x")
    assert topic_keys.parse("sector:A:B") == ("sector", "A:B")


def test_t5_05_market_refused_synthetic_regression() -> None:
    """T5-5 synthetic regression for the fixed market refusal across entry points."""
    market_key = "market:IDX1"
    for operation in (
        lambda: topic_keys.key_for("market", "IDX1"),
        lambda: topic_keys.key_for(market_key, "IDX1"),
        lambda: topic_keys.kind_of(market_key),
        lambda: topic_keys.parse(market_key),
        lambda: topic_keys.expand((Pick("market", market_key, "public"),), {}, {}),
        lambda: topic_keys.expand((Pick("sector", market_key, "public"),), {}, {}),
        lambda: topic_keys.expand((Pick("market", "sector:Sector A1", "public"),), {}, {}),
    ):
        with pytest.raises(TopicRefused) as refused:
            operation()
        assert (refused.value.code, str(refused.value)) == (
            "market_topics_disabled",
            "market_topics_disabled",
        )


def test_t5_06_expand_order_and_duplicates_synthetic_regression() -> None:
    """T5-6 synthetic regression for deduplication across three pick kinds."""
    assert topic_keys.expand(T5_6_PICKS, T5_6_MEMBERS, T5_6_LABELS) == Expansion(
        ("id:p", "id:q", "id:r"), "public"
    )


def test_t5_07_first_appearance_not_sorted_synthetic_regression() -> None:
    """T5-7 synthetic regression for first appearance and distinct issuer keys."""
    picks = (
        Pick("industry", "industry:Industry A", "public"),
        Pick("issuer", "id:p", "public"),
        Pick("issuer", "id:r", "public"),
    )
    members = {"industry:Industry A": ("id:r", "id:q", "id:u2", "id:u1")}
    labels: dict[str, Label] = {
        "id:r": "public",
        "id:q": "public",
        "id:u2": "public",
        "id:u1": "public",
        "id:p": "public",
    }
    assert topic_keys.expand(picks, members, labels) == Expansion(
        ("id:r", "id:q", "id:u2", "id:u1", "id:p"), "public"
    )


def test_t5_08_private_member_makes_private_synthetic_regression() -> None:
    """T5-8 synthetic regression for a duplicate private issuer from a public pick."""
    picks = (
        Pick("sector", "sector:Sector A2", "public"),
        Pick("issuer", "id:s", "public"),
    )
    members = {"sector:Sector A2": ("id:t", "id:s")}
    assert topic_keys.expand(picks, members, {"id:s": "private", "id:t": "public"}) == Expansion(
        ("id:t", "id:s"), "private"
    )


def test_t5_09_private_pick_makes_private_synthetic_regression() -> None:
    """T5-9 synthetic regression for a private pick of a public issuer."""
    picks = (Pick("issuer", "id:p", "private"),)
    assert topic_keys.expand(picks, {}, {"id:p": "public"}) == Expansion(("id:p",), "private")


def test_t5_10_missing_label_or_members_synthetic_regression() -> None:
    """T5-10 synthetic regression for missing mappings and fixed error messages."""
    labels: dict[str, Label] = {"id:p": "public", "id:q": "public"}
    with pytest.raises(KeyError, match="^'missing issuer label'$"):
        topic_keys.expand(T5_6_PICKS, T5_6_MEMBERS, labels)
    with pytest.raises(KeyError, match="^'missing topic members'$"):
        topic_keys.expand(T5_6_PICKS, {"sector:Sector A1": ("id:r", "id:q")}, T5_6_LABELS)
    private_first = (Pick("issuer", "id:p", "private"), *T5_6_PICKS[1:])
    with pytest.raises(KeyError, match="^'missing issuer label'$"):
        topic_keys.expand(private_first, T5_6_MEMBERS, labels)


def test_t5_11_no_picks_synthetic_regression() -> None:
    """T5-11 synthetic regression for an empty public expansion."""
    assert topic_keys.expand((), {}, {}) == Expansion((), "public")


def test_r_9_market_still_unsupported_with_flag_on_synthetic_regression(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-9, synthetic regression. Changing the flag makes market an unknown topic kind."""
    monkeypatch.setattr(topic_keys, "MARKET_TOPICS_ENABLED", True)
    with pytest.raises(ValueError):
        topic_keys.key_for("market", "IDX1")
    with pytest.raises(ValueError):
        topic_keys.kind_of("market:IDX1")
    with pytest.raises(ValueError):
        topic_keys.parse("market:IDX1")


def test_r_10_unknown_pick_kind_raises_synthetic_regression() -> None:
    """R-10, synthetic regression. An unknown kind is refused even when its key has members."""
    picks = (Pick("bics", "bics:x", "public"),)
    with pytest.raises(ValueError):
        topic_keys.expand(picks, {"bics:x": ("id:p",)}, {"id:p": "public"})


@settings(max_examples=100)
@given(
    pick_labels=st.lists(st.sampled_from(("public", "private")), min_size=2, max_size=5),
    p_label=st.sampled_from(("public", "private")),
    q_label=st.sampled_from(("public", "private")),
    members=st.lists(st.sampled_from(("id:p", "id:q")), max_size=5),
)
@example(
    pick_labels=["private", "public", "public"],
    p_label="public",
    q_label="public",
    members=["id:p", "id:q"],
)
def test_r_11_expansion_label_matches_picks_and_yielded_issuers_synthetic_regression(
    pick_labels: list[Label], p_label: Label, q_label: Label, members: list[str]
) -> None:
    """R-11, synthetic regression. Any private pick or yielded issuer makes it private."""
    picks = tuple(
        Pick("watchlist", f"W{number}", label) for number, label in enumerate(pick_labels, start=1)
    )
    members_by_pick = {pick.key: members for pick in picks}
    result = topic_keys.expand(picks, members_by_pick, {"id:p": p_label, "id:q": q_label})
    expected_private = (
        "private" in pick_labels
        or ("id:p" in members and p_label == "private")
        or ("id:q" in members and q_label == "private")
    )
    assert result.label == ("private" if expected_private else "public")


def test_m1_label_not_exactly_public_is_private_synthetic_regression() -> None:
    """M1, synthetic regression. A label that is not exactly public makes the expansion private."""
    public_pick = (Pick("issuer", "id:p", "public"),)
    public_label: dict[str, Label] = {"id:p": "public"}
    expected = Expansion(("id:p",), "private")
    for value in ("", "Private", "PRIVATE", "unrecognised", "synthetic", 0, False):
        label = cast(Label, value)
        assert topic_keys.expand(public_pick, {}, {"id:p": label}) == expected
        assert topic_keys.expand((Pick("issuer", "id:p", label),), {}, public_label) == expected
        assert topic_keys.expand((Pick("watchlist", "W1", label),), {"W1": ()}, {}) == Expansion(
            (), "private"
        )

    missing = cast(Label, None)
    assert topic_keys.expand((Pick("issuer", "id:p", missing),), {}, public_label) == expected
    with pytest.raises(KeyError, match="^'missing issuer label'$"):
        topic_keys.expand(public_pick, {}, {"id:p": missing})
    assert topic_keys.expand(public_pick, {}, public_label) == Expansion(("id:p",), "public")


def test_l1_bloomberg_key_text_checked_on_parse_synthetic_regression() -> None:
    """L1, synthetic regression. Parsing validates the text of Bloomberg keys."""
    for key in ("sector:", "industry:", "sector:\x00", "sector:A\nB", "industry:A\x7f"):
        with pytest.raises(ValueError):
            topic_keys.parse(key)
        with pytest.raises(ValueError):
            topic_keys.kind_of(key)

    for key in ("sector:Sector A1", "industry:Industry A ", "sector:A:B"):
        assert topic_keys.key_for(*topic_keys.parse(key)) == key
