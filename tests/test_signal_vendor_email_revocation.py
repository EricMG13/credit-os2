"""A committed vendor policy change immediately takes effect on the filtered HTTP feed."""

from pathlib import Path

import pytest
from test_signal_feed_window_market import _live_cards, _seed_vendor_story

from deploy_workflow.signal import store


@pytest.mark.parametrize("flag", ["ai_permitted", "shared_excerpt_permitted"])
def test_vendor_policy_write_withdraws_feed_ai(
    tmp_path: Path, request: pytest.FixtureRequest, flag: str
) -> None:
    db, loop, source, story = _seed_vendor_story(tmp_path, request)
    before = _live_cards(loop.root, loop)[story]
    assert before["ai"]["line"] == "Vendor AI insight."

    store.set_source_policy(db, source, **{flag: False})

    after = _live_cards(loop.root, loop)[story]
    assert {"ai", "strength", "stage", "ratingMoves", "tags"}.isdisjoint(after)
    assert after["display_only_url"] == before["display_only_url"]
